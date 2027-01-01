# SPDX-License-Identifier: GPL-3.0-or-later
"""shell.py -- single-threaded command shell with periodic ticks.

No MFMx dependency, so it can be tested on its own.

Design (see the design discussion):
  * ONE Python thread.  stdin is read with select() + os.read() on the raw fd
    (not sys.stdin: its Python-level buffer defeats select on piped input),
    so periodic ticks run between lines, and while idle at the prompt.
  * Line editing is left to the front end (emacs comint, a terminal, ...).
  * A command that blocks (e.g. a long C++ call) blocks the ticks too.  That is
    the price of having no worker thread; keep blocking calls short, or make
    them asynchronous (fire + poll), which is what machine.py does for bolts.
  * Works under pdb: nothing here spawns threads.
"""
import collections
import os
import select
import shlex
import sys
import time

UNSET = object()        # a command that has not declared its maxargs


class Tick:
    def __init__(self, name, period, fn, enabled, help):
        self.name, self.period, self.fn = name, float(period), fn
        self.enabled, self.help = enabled, help
        self.due = 0.0
        self.count = 0
        self.errors = 0       # consecutive


class AbbrevError(ValueError):
    pass


def split_commands(line):
    """'start; wait 45; cycle start' -> ['start', 'wait 45', 'cycle
    start']: a line's commands, split at each ';' that shlex would see
    as plain text (Liv 2026-12-15): not inside '...' or "...", and not
    escaped as \\;.  Pieces are stripped; blank ones dropped."""
    parts, cur = [], []
    quote, esc = None, False
    for ch in line:
        if esc:                         # the char after a backslash
            esc = False
        elif ch == "\\" and quote != "'":
            esc = True                  # (shlex keeps it as an escape)
        elif quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == ";":
            parts.append("".join(cur))
            cur = []
            continue
        cur.append(ch)
    parts.append("".join(cur))
    return [p.strip() for p in parts if p.strip()]


class Transcript:
    """The console as said or echoed, for the run summary: the FIRST
    head lines (the build, the commands, the boot) and the LAST tail
    lines, with one line between saying how many were dropped.  Before
    2026-12-15 it was a plain deque of the last 200,000 lines, so a 25 h
    run (20261214-001859) lost its head, and runsum its build line and
    commands.  list(t) gives the lines in order."""

    def __init__(self, head=20_000, tail=200_000):
        self.head_max = head
        self.head = []
        self.tail = collections.deque(maxlen=tail)
        self.dropped = 0        # lines that fell out of the tail

    def append(self, line):
        if len(self.head) < self.head_max:
            self.head.append(line)
            return
        if len(self.tail) == self.tail.maxlen:
            self.dropped += 1
        self.tail.append(line)

    def extend(self, lines):
        for line in lines:
            self.append(line)

    def __len__(self):
        return len(self.head) + len(self.tail) + (1 if self.dropped else 0)

    def __iter__(self):
        yield from self.head
        if self.dropped:
            yield (f"[... {self.dropped} console lines dropped here: "
                   f"mfmxctl keeps the first {self.head_max} and the last "
                   f"{self.tail.maxlen} ...]")
        yield from self.tail


def time_text(secs):
    """45s, 33:20, 1:02:05, 1d 12:34:56."""
    d, s = divmod(int(secs), 86400)
    h, m, sec = s // 3600, s // 60 % 60, s % 60
    if d:
        return f"{d}d {h:02d}:{m:02d}:{sec:02d}"
    return (f"{h}:{m:02d}:{sec:02d}" if h
            else f"{m}:{sec:02d}" if m else f"{sec}s")


class Shell:
    MAX_TICK_ERRORS = 3

    def __init__(self, prompt="mfmx> ", fd=0, out=None, clock=time.monotonic,
                 wait_prompt="mfmx-waiting> "):
        self.prompt = prompt
        self.wait_prompt = wait_prompt     # shown while 'wait' polls input
        self.fd = fd
        self.out = out if out is not None else sys.stdout
        # everything said or echoed, kept for the summary written at shutdown
        self.transcript = Transcript()
        self.clock = clock
        self.born = clock()   # every prompt starts with the time since
        self.cmds = {}        # name -> (fn, help)
        self.maxargs = {}     # name -> the most arguments (None: any)
        self.aliases = {}     # name -> its aliases
        self.ticks = {}       # name -> Tick
        # (what, note) -> None: told of a command's or tick's exception
        # (mfmxctl: Machine.trouble, a TROUBLE record); None: nobody
        self.on_trouble = None
        self.buf = b""
        self.eof = False
        self._stop = False
        self._prompt_up = False
        self._need_prompt = True
        self._echo = not os.isatty(fd)   # make piped transcripts readable
        self.script = collections.deque()  # pending command-file lines (text)
        self.script_exit = False           # quit once command files are used up
        self.abort_on_error = False        # a failing script line ends the run
        self.aborted = False               # set when abort_on_error fired
        self._waiting = False              # inside 'wait' (no nested waits)
        # 'wait' executes lines typed meanwhile, but ONLY on a terminal.  On
        # a pipe or file every line is already buffered, so polling would run
        # the rest of the input at the first 'wait' instead of after it.
        self.poll_wait = os.isatty(fd)
        self._script_ran = False
        self.max_source_depth = 8
        self._source_depth = 0
        # other inputs served by the same select (netctl.Listener: fds()
        # and service(readable)); not while one of their commands runs
        self.listeners = []
        self._serving = False
        self._captures = []                # dispatch_capture's lists
        self.command("help", self._cmd_help, "help [CMD]: list commands, or show one",
                     maxargs=1)
        self.command("tick", self._cmd_tick,
                     "tick [NAME on|off|period SECS|now]: list or control periodic ticks",
                     maxargs=3)
        self.command("wait", self._cmd_wait,
                     "wait SECS: let ticks run for SECS; on a terminal, lines "
                     "typed meanwhile run (so 'quit' ends the wait), and the "
                     "prompt shows the time left (mfmx-waiting 33:20>)",
                     maxargs=1)
        self.command("source", self._cmd_source,
                     "source FILE: run the commands in FILE as if typed (comments with #)",
                     maxargs=1)
        self.command("echo", lambda a: " ".join(a),
                     "echo TEXT...: print TEXT (handy for annotating command files)",
                     maxargs=None)

    # ---- registration -------------------------------------------------------
    def command(self, name, fn, help, aliases=(), maxargs=UNSET):
        """fn(args:list[str]) -> str | None.  maxargs: the most arguments
        it takes; dispatch refuses a line with more (Liv 2026-12-07:
        `status MySettings.dat` ran status and said nothing).  None:
        any number (echo, shoot ...).  Every command must declare it,
        here or with set_maxargs; undeclared() lists any that did not."""
        self.cmds[name] = (fn, help)
        self.maxargs[name] = maxargs
        self.aliases[name] = tuple(aliases)
        for a in aliases:
            self.cmds[a] = (fn, f"alias for {name}")
            self.maxargs[a] = maxargs

    def set_maxargs(self, table):
        """{command: most arguments (None: any)} for commands registered
        without maxargs (each cmd_*.py keeps one table)."""
        for name, most in table.items():
            if name not in self.cmds:
                raise KeyError(f"set_maxargs: no command {name!r}")
            self.maxargs[name] = most
            for a in self.aliases.get(name, ()):
                self.maxargs[a] = most

    def undeclared(self):
        """Commands that never said how many arguments they take."""
        return sorted(n for n, m in self.maxargs.items() if m is UNSET)

    def add_listener(self, listener):
        self.listeners.append(listener)

    def add_tick(self, name, period, fn, enabled=True, help=""):
        t = Tick(name, period, fn, enabled, help)
        t.due = self.clock() + t.period
        self.ticks[name] = t
        return t

    # ---- output -------------------------------------------------------------
    def say(self, msg):
        """Print an asynchronous message (from a tick or command)."""
        if self._prompt_up:
            self.out.write("\n")
            self._prompt_up = False
            self._need_prompt = True
        self.out.write(msg if msg.endswith("\n") else msg + "\n")
        self.out.flush()
        lines = msg.rstrip("\n").split("\n")
        self.transcript.extend(lines)
        for c in self._captures:
            c.extend(lines)

    def stop(self):
        self._stop = True

    # ---- ticks --------------------------------------------------------------
    def _run_due(self):
        now = self.clock()
        for t in list(self.ticks.values()):
            if not t.enabled or now < t.due:
                continue
            t.due = now + t.period        # no catch-up after a long command
            try:
                t.fn()
                t.count += 1
                t.errors = 0
            except Exception as e:        # a bad tick must not kill the shell
                t.errors += 1
                self.say(f"[tick {t.name}] {type(e).__name__}: {e}")
                self._trouble("tick", f"tick {t.name}: "
                              f"{type(e).__name__}: {e}")
                if t.errors >= self.MAX_TICK_ERRORS:
                    t.enabled = False
                    self.say(f"[tick {t.name}] disabled after {t.errors} consecutive errors")

    def _until_next_tick(self, cap=0.5):
        now = self.clock()
        dues = [t.due for t in self.ticks.values() if t.enabled]
        if not dues:
            return cap
        return max(0.0, min(min(dues) - now, cap))

    def run_for(self, secs, poll_input=False):
        """Run ticks for secs.  With poll_input, lines typed meanwhile are
        executed as they arrive (so a typed 'quit' or 'stop' works during a
        long script 'wait'); a stop request ends the wait early.  At EOF
        nothing more is polled (select would return at once, forever)."""
        end = self.clock() + secs
        while True:
            self._run_due()
            if self._stop:
                return
            if poll_input:
                if not self._prompt_up:
                    # say() or a typed command took the prompt away
                    self.out.write(self.up_time() + " " +
                                   self.wait_prompt_left(end - self.clock()))
                    self.out.flush()
                    self._prompt_up = True
                self._run_typed()
                if self._stop:
                    return
            left = end - self.clock()
            if left <= 0:
                return
            nap = min(self._until_next_tick(), left)
            if poll_input and not self.eof:
                self._fill(nap)
            else:
                self._idle(nap)

    def up_time(self):
        """Time since launch, which starts every prompt (Liv 2027-01-01):
        '12:34 mfmx> ', '1d 12:34:56 mfmx-waiting 1:14> '.  As of when the
        prompt is drawn; the transcript has when the command ran."""
        return time_text(self.clock() - self.born)

    def wait_prompt_left(self, left):
        """The waiting prompt with the wait's time left (Liv 2026-12-07):
        'mfmx-waiting 45s> ', '33:20', '1:02:05'.  It is redrawn whenever
        output moves it, so it stays current while the cycle prints;
        with no output it waits for the next line."""
        s = max(0, int(left + 0.999))         # round up: 0 only at the end
        p = self.wait_prompt
        if p.endswith("> "):
            return f"{p[:-2]} {time_text(s)}> "
        return p

    def _run_typed(self):
        """Execute the complete lines already read from stdin."""
        while not self._stop:
            line = self._next_line()
            if line is None:
                return
            if self._echo:
                self._prompt_up = False
                self.out.write(line + "\n")
                self.out.flush()
                self.transcript.append(line)
            self._prompt_up = False     # the typed Enter moved to a new line
            self.dispatch(line)
            self._need_prompt = True

    # ---- input --------------------------------------------------------------
    def _next_line(self):
        i = self.buf.find(b"\n")
        if i >= 0:
            line, self.buf = self.buf[:i], self.buf[i + 1:]
            return line.decode("utf-8", "replace").rstrip("\r")
        if self.eof and self.buf:
            line, self.buf = self.buf, b""
            return line.decode("utf-8", "replace")
        return None

    def _listen_fds(self):
        if self._serving:
            return []
        return [f for l in self.listeners for f in l.fds()]

    def _serve(self, readable):
        """Let the listeners handle their readable sockets (their commands
        run here, between ticks, like typed lines)."""
        if not readable or self._serving:
            return
        self._serving = True
        try:
            for l in self.listeners:
                l.service(readable)
        finally:
            self._serving = False

    def _fill(self, timeout):
        lf = self._listen_fds()
        r, _, _ = select.select([self.fd] + lf, [], [], timeout)
        self._serve([s for s in r if s is not self.fd])
        if self.fd in r:
            data = os.read(self.fd, 65536)
            if data:
                self.buf += data
            else:
                self.eof = True

    def _idle(self, timeout):
        """Sleep, serving the listeners meanwhile (not stdin)."""
        lf = self._listen_fds()
        if not lf:
            time.sleep(timeout)
            return
        r, _, _ = select.select(lf, [], [], timeout)
        self._serve(r)

    # ---- command files ------------------------------------------------------
    def load_script(self, path, front=False, depth=1):
        """Queue the lines of a command file.  front=True runs them next
        (before any lines already queued) -- that is what 'source' wants, so
        nested files run in place.  depth bounds 'source' recursion.
        Raises OSError if the file is unreadable."""
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = [(depth, ln.rstrip("\r\n")) for ln in f]
        if front:
            self.script.extendleft(reversed(lines))
        else:
            self.script.extend(lines)
        self._script_ran = True
        return len(lines)

    def queue_line(self, line):
        """Queue one command line as a script line (mfmxctl -c CMD)."""
        self.script.append((1, line))
        self._script_ran = True

    def _next_script_line(self):
        if not self.script:
            self._source_depth = 0
            return None
        self._source_depth, text = self.script.popleft()
        return text

    def _cmd_source(self, args):
        if len(args) != 1:
            return "usage: source FILE"
        if self._source_depth + 1 > self.max_source_depth:
            return f"source: nested more than {self.max_source_depth} deep (a file sourcing itself?)"
        n = self.load_script(args[0], front=True, depth=self._source_depth + 1)
        return f"source {args[0]}: {n} lines"

    # ---- main loop ----------------------------------------------------------
    @staticmethod
    def resolve(word, choices, what="command"):
        """Exact match, else the unique choice that `word` is a prefix of.
        Aliases of the same command don't make a prefix ambiguous.  Raises AbbrevError(msg)."""
        if word in choices:
            return word
        hits = [c for c in choices if c.startswith(word)]
        if isinstance(choices, dict):
            fns = {id(choices[c][0]) if isinstance(choices[c], tuple) else c for c in hits}
            uniq = len(fns) == 1
        else:
            uniq = len(hits) == 1
        if hits and uniq:
            return hits[0]
        if hits:
            raise AbbrevError(f"ambiguous {what} {word!r}: {', '.join(sorted(hits))}")
        if isinstance(choices, dict):   # the command table: too many to list
            raise AbbrevError(f"unknown {what} {word!r}; try 'help'")
        # a keyword: say what it may be (Liv 2026-12-11), in the caller's order
        raise AbbrevError(f"unknown {what} {word!r}; one of: "
                          f"{', '.join(choices)}")

    def dispatch(self, line):
        """Run one command line: its commands, split at ';' outside
        quotes (split_commands; Liv 2026-12-15), in order, stopping at
        the first that fails.  A line that starts with '#' is a comment,
        and so is a piece after a ';' (`status  ; # why`).  Returns
        False if a command failed (parse error, unknown or ambiguous
        command, or an exception); True otherwise."""
        line = line.strip()
        if not line or line.startswith("#"):
            return True
        if ";" in line:
            for piece in split_commands(line):
                if not self.dispatch_one(piece):
                    return False
            return True
        return self.dispatch_one(line)

    def dispatch_one(self, line):
        """Run one command (no ';' splitting: dispatch did that)."""
        line = line.strip()
        if not line or line.startswith("#"):
            return True
        try:
            argv = shlex.split(line)
        except ValueError as e:
            self.say(f"parse error: {e}")
            return False
        name, args = argv[0].lower(), argv[1:]
        try:
            name = self.resolve(name, self.cmds, "command")
        except AbbrevError as e:
            self.say(str(e))
            return False
        most = self.maxargs.get(name)
        if most is not None and most is not UNSET and len(args) > most:
            usage = self.cmds[name][1].split(":", 1)[0]
            extra = " ".join(args[most:])
            self.say(f"{name}: too many arguments ({extra!r} is extra); "
                     f"usage: {usage}")
            return False
        ok = True
        try:
            out = self.cmds[name][0](args)
        except KeyboardInterrupt:
            out = "interrupted"
        except AbbrevError as e:
            out = str(e)
            ok = False
        except Exception as e:             # keep the shell alive
            out = f"error: {type(e).__name__}: {e}"
            ok = False
            self._trouble("command", f"{line}: {type(e).__name__}: {e}")
        if out:
            self.say(str(out))
        return ok

    def _trouble(self, what, note):
        """Tell on_trouble, if set; a failure there must not hide the
        first one."""
        if self.on_trouble is None:
            return
        try:
            self.on_trouble(what, note)
        except Exception as e:  # noqa: BLE001
            self.say(f"(trouble record failed: {type(e).__name__}: {e})")

    def dispatch_capture(self, line):
        """dispatch(line), also returning the lines it said (a list)."""
        cap = []
        self._captures.append(cap)
        try:
            ok = self.dispatch(line)
        finally:
            self._captures.remove(cap)
        return ok, cap

    def run(self):
        while not self._stop:
            try:
                if self._need_prompt:
                    self.out.write(f"{self.up_time()} {self.prompt}")
                    self.out.flush()
                    self._prompt_up, self._need_prompt = True, False
                # command-file lines take precedence over stdin; they are
                # echoed (stdin is not what typed them) and ticks keep
                # running between them, as they would between typed lines.
                line = self._next_script_line()
                from_script = line is not None
                if not from_script:
                    if self.script_exit and self._script_ran:
                        break               # command files used up: quit
                    line = self._next_line()
                if line is None:
                    if self.eof and self.listeners:
                        # stdin gone but a listener is up: keep serving
                        # it (and the ticks) until 'quit' or a signal
                        self._idle(self._until_next_tick())
                        self._run_due()
                        continue
                    if self.eof:
                        break
                    self._fill(self._until_next_tick())
                    self._run_due()
                    continue
                self._prompt_up = False
                if self._echo or from_script:
                    self.out.write(line + "\n")
                    self.out.flush()
                self.transcript.append(
                    f"{self.up_time()} {self.prompt}{line}")
                ok = self.dispatch(line)
                self._need_prompt = True
                if from_script and not ok and self.abort_on_error \
                   and not self._stop:
                    self.say(f"script aborted (--abort-on-error) at: {line.strip()}")
                    self.script.clear()
                    self.aborted = True
                    self._stop = True
                if from_script:
                    self._run_due()
            except KeyboardInterrupt:
                self.say("^C (type 'quit' to exit)")

    # ---- builtin commands -----------------------------------------------------
    def _cmd_help(self, args):
        if args:
            # abbreviated like any command (AbbrevError is reported by dispatch)
            name = self.resolve(args[0].lower(), self.cmds, "command")
            return self.cmds[name][1]
        return "commands:\n" + "\n".join(
            f"  {name:10s} {h.split(':', 1)[-1].strip() if ':' in h else h}"
            for name, (_, h) in sorted(self.cmds.items()) if not h.startswith("alias"))

    def _cmd_wait(self, args):
        if self._waiting:
            return "wait: already waiting (a typed wait inside a wait is refused)"
        self._waiting = True
        try:
            self.run_for(float(args[0]) if args else 1.0,
                         poll_input=self.poll_wait)
        finally:
            self._waiting = False
            if self.poll_wait and self._prompt_up:
                self.out.write("\n")     # leave the wait prompt behind
                self.out.flush()
                self._prompt_up = False

    def _cmd_tick(self, args):
        if not args:
            return "\n".join(
                f"  {t.name:10s} {'on ' if t.enabled else 'off'} every {t.period:g}s  "
                f"ran {t.count}x  {t.help}" for t in self.ticks.values()) or "no ticks"
        try:
            t = self.ticks[self.resolve(args[0], tuple(self.ticks), "tick")]
        except AbbrevError as e:
            if str(e).startswith("ambiguous"):
                return str(e)
            return f"no such tick {args[0]!r} (have: {', '.join(self.ticks)})"
        if len(args) < 2:
            return f"{t.name}: {'on' if t.enabled else 'off'} every {t.period:g}s"
        try:
            what = self.resolve(args[1].lower(), ("on", "off", "period", "now"), "tick option")
        except AbbrevError as e:
            return str(e) if str(e).startswith("ambiguous") else \
                "usage: tick NAME on|off|period SECS|now"
        if what in ("on", "off"):
            t.enabled = what == "on"
            t.errors = 0
            t.due = self.clock() + t.period
        elif what == "period" and len(args) > 2:
            t.period = float(args[2])
            t.due = self.clock() + t.period
        elif what == "now":
            t.fn()
            t.count += 1
        else:
            return "usage: tick NAME on|off|period SECS|now"
        return f"{t.name}: {'on' if t.enabled else 'off'} every {t.period:g}s"
