# SPDX-License-Identifier: GPL-3.0-or-later
"""prints.py -- what a phys prints (xulam's DebugUtils, Logger, a Fail's
last words), from the EWPs' `.em` marks in tiles/*.mfmk (docs/MARKS.md).

  .em:TYPE:END:I:N:KIND:VALUE[:KIND:VALUE[:KIND:VALUE]].    all hex
        one event's N emits (XULAM's vm.h EmitWhat says what KIND is),
        up to three a mark, from number I on.  TYPE: the element whose
        event it was; END: 1 it ended well, 0 it changed nothing (halt0),
        2 it failed (so its atom is gone)
  .ed:EVENTS.   this many events' prints were not logged since the last
        `.em`: each EWP may log so many, then so many a while

A hub may still refuse an event (its window had changed meanwhile), and it
runs again elsewhere: what it printed stays printed.

Strings are numbers on the EWP, places in the phys: reading them takes the
.phys of the run (bcpfile.strings).  Pure logic but for reading files."""

import glob
import os
import re

MARK = re.compile(r" \.(em|ed):([0-9a-f:]+)\.")
ENDS = {0: " (no change)", 1: "", 2: " (FAILED)"}
STRING, INT, UNSIGNED, BITS, BOOL, UNARY, CHAR, TEXT, OBJECT, DATA = \
    range(1, 11)


def values(emits, text, name):
    """[(kind, value)] -> the printed things, as words.  text: a String's
    value -> its text, or None; name: a class id -> its name."""
    out = []
    run = ""                            # a TEXT so far
    obj = None                          # an OBJECT's [header, data...]
    for kind, v in emits:
        what, bits = kind >> 8, kind & 0xff
        if what == TEXT:
            run += "".join(chr(v >> 8 * i & 0xff) for i in range(bits // 8))
            if bits != 32:
                out.append(run)
                run = ""
        elif what in (OBJECT, DATA):
            if what == OBJECT:
                obj = [v]
            elif obj is not None:
                obj.append(v)
            if obj is not None and 32 * (len(obj) - 1) >= obj[0] >> 16:
                data = sum(w << 32 * i for i, w in enumerate(obj[1:]))
                out.append(f"{name(obj[0] & 0xffff)}{{{data:#x}}}")
                obj = None
        elif what == STRING:
            s = text(v)
            out.append(f"(String {v})" if s is None else s)
        elif what == INT:
            out.append(str(v - (1 << 32) if v >> 31 else v))
        elif what == BITS:
            out.append(f"{v:#x}")
        elif what == BOOL:
            out.append("true" if v else "false")
        elif what == CHAR:
            out.append(chr(v & 0xff))
        elif what in (UNSIGNED, UNARY):
            out.append(str(v))
        else:
            out.append(f"emit({kind},{v})")
    if run:
        out.append(run)
    return out


def printable(s):
    """One line, whatever was printed."""
    return "".join(c if " " <= c <= "~" else
                   {"\n": "\\n", "\t": "\\t"}.get(c, f"\\x{ord(c):02x}")
                   for c in s.strip("\n"))


class Event:
    """What one event printed."""

    def __init__(self, when, tile, type_, end, emits):
        self.when = when                #< the log's own time, or None
        self.tile = tile                #< at1c6
        self.type = type_
        self.end = end
        self.emits = emits

    def words(self, phys):
        return [printable(w) for w in values(self.emits, phys.text,
                                             phys.name)]

    def line(self, phys):
        return (f"{self.tile} {phys.name(self.type)}{ENDS.get(self.end, '')}:"
                f" {' '.join(self.words(phys))}")


class Phys:
    """The names and Strings of a run's .phys (none: numbers)."""

    def __init__(self, path=None, names=None):
        self.names = {0: "Empty"}
        self.strings = lambda v: None
        if path:
            import bcpfile
            try:
                for t in bcpfile.read(path)["types"]:
                    self.names[t["type"]] = t["name"] or t["symbol"]
                self.strings = bcpfile.strings(path)
            except (OSError, ValueError):
                pass
        for k, v in (names or {}).items():
            self.names.setdefault(k, v)

    def text(self, v):
        return self.strings(v)

    def name(self, i):
        return self.names.get(i) or (f"type{i}" if i < 512 else f"class{i}")


class Log:
    """One tile log's marks, line by line -> its events."""

    def __init__(self, path):
        self.tile = os.path.basename(path).split(".")[0]
        self.now = None
        self.part = None                #< an Event not whole yet, its N
        self.dropped = 0                #< events the EWP did not log
        self.torn = 0                   #< ones whose marks are not all here

    def feed(self, line):
        """A line of the log -> an Event now whole, or None."""
        if line.startswith("---"):
            try:
                self.now = float(line.strip().strip("-"))
            except ValueError:
                pass
            return None
        m = MARK.search(line)
        if m is None:
            return None
        try:
            v = [int(x, 16) for x in m[2].split(":")]
        except ValueError:
            return None
        if m[1] == "ed":
            self.dropped += v[0]
            return None
        if len(v) < 6 or len(v) % 2:
            self.torn += 1
            return None
        t, end, i, n = v[:4]
        emits = list(zip(v[4::2], v[5::2]))
        if i == 0:
            self.torn += self.part is not None
            self.part = (Event(self.now, self.tile, t, end, []), n)
        if self.part is None or len(self.part[0].emits) != i:
            self.torn += 1
            self.part = None
            return None
        e, n = self.part
        e.emits += emits
        if len(e.emits) < n:
            return None
        self.part = None
        return e


class Follower:
    """New prints in a run's tile logs, as the run goes on."""

    def __init__(self, rundir):
        self.dir = os.path.join(rundir, "tiles")
        self.logs = {}                  #< path -> [Log, bytes read, a cut line]
        self.count = 0

    def new(self, most=1 << 20):
        """The events since the last call (reading at most `most` bytes a
        file each time)."""
        out = []
        for path in glob.glob(os.path.join(self.dir, "*.mfmk")):
            st = self.logs.setdefault(path, [Log(path), 0, ""])
            try:
                if os.path.getsize(path) <= st[1]:
                    continue
                with open(path, "rb") as f:
                    f.seek(st[1])
                    b = f.read(most)
            except OSError:
                continue
            st[1] += len(b)
            if b" .e" not in b and not st[2] and b.endswith(b"\n") and \
                    b"---" not in b:
                continue
            lines = (st[2] + b.decode("latin-1")).split("\n")
            st[2] = lines.pop()
            for ln in lines:
                e = st[0].feed(ln)
                if e is not None:
                    out.append(e)
        out.sort(key=lambda e: e.when or 0.0)
        self.count += len(out)
        return out

    def dropped(self):
        return sum(st[0].dropped for st in self.logs.values())


def phys_path(misc):
    """The .phys a run loaded, as its PHYS log says; None if it does not."""
    for p in glob.glob(os.path.join(misc, "*-PHYS.txt")):
        try:
            with open(p, errors="replace") as f:
                m = re.search(r": physics (\S.*?), \d+ bytes, checksum",
                              f.read())
        except OSError:
            continue
        if m and os.path.isfile(m[1]):
            return m[1]
    return None


SECTION_KINDS = 30                      #< runsum: so many different lines
SECTION_LAST = 20                       #< ... and so many of the last events


def section(events, dropped, torn, phys):
    """runsum's 'prints' lines: every different thing said, how often, and
    the last events."""
    if not events and not dropped:
        return ["none"]
    tiles = {e.tile for e in events}
    out = [f"{len(events)} events printed, on {len(tiles)} tiles; "
           f"{dropped} more not logged (each EWP's limit)"
           + (f"; {torn} torn" if torn else "")]
    seen = {}
    for e in events:
        words = e.words(phys)
        k = (phys.name(e.type) + ENDS.get(e.end, ""),
             words[0] if words else "")
        s = seen.setdefault(k, [0, e])
        s[0] += 1
    out.append("by element and first thing printed (times, first seen):")
    for (who, what), (n, e) in sorted(seen.items(), key=lambda x: -x[1][0])[
            :SECTION_KINDS]:
        at = "" if e.when is None else f"{e.when:.0f}s "
        out.append(f"  x{n:<6d} {at}{e.tile} {who}: {what[:100]}")
    if len(seen) > SECTION_KINDS:
        out.append(f"  ... {len(seen) - SECTION_KINDS} more kinds")
    out.append(f"the last {min(SECTION_LAST, len(events))}:")
    for e in events[-SECTION_LAST:]:
        at = "" if e.when is None else f"{e.when:.0f}s "
        out.append(f"  {at}{e.line(phys)[:220]}")
    return out
