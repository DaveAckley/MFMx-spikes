# SPDX-License-Identifier: GPL-3.0-or-later
"""machine_bolts.py -- the Bolt record and the Machine methods that fire a
PHASER bolt, poll its acks and own its timeouts (see machine.py for the
async/legacy API notes)."""
import time

from machine_util import b36, fmt_ints
from Records import num

DEFAULT_TIMEOUTS = {"HOLD_AT_BIRTH": 60.0, "NEW_LEADER": 60.0, "RUN_EVENTS": 10.0}
FALLBACK_TIMEOUT = 30.0


def bolt_args(b):
    """A bolt's arguments as one record value ('2,1,0,0,0'), or None."""
    return ",".join(map(str, b.args)) or None


class Bolt:
    def __init__(self, seq, cmd_name, args, timeout, now):
        self.seq, self.cmd, self.args = seq, cmd_name, list(args)
        self.timeout, self.fired = timeout, now
        self.done = None
        self.state = "pending"      # pending|consensus|timeout|superseded
        self.nonce = None
        self.rows = []              # [(chip, nonce, onPhase, lamers|None)]

    def elapsed(self, now):
        return (self.done if self.done is not None else now) - self.fired

    def lamers(self):
        return {c: l for (c, _n, _o, l) in self.rows if l}

    def describe(self, now):
        s = f"#{self.seq} {self.cmd}({','.join(map(str, self.args))}) {self.state.upper()}"
        s += f" {self.elapsed(now):.3f}s"
        if self.state == "pending":
            s += f"/{self.timeout:g}s"
        for c, _n, o, l in self.rows:
            if l is None:
                s += f" bh{c}:{o} acked"
            elif l:
                s += f" bh{c}:{o} acked, lamers {fmt_ints(l)}"
        return s


class BoltMixin:
    """Machine methods: fire and poll bolts."""

    # ---- bolts ----------------------------------------------------------------------
    def timeout_for(self, cmd_name):
        return self.timeouts.get(cmd_name, FALLBACK_TIMEOUT)

    def fire(self, cmd_name, args=(), timeout=None):
        self.need_booted()
        try:
            cmd = getattr(self.M.PhaserBolt.Cmd, cmd_name)
        except AttributeError:
            raise ValueError(f"unknown PHASER command {cmd_name!r}; known: "
                             f"{', '.join(self.cmd_names())}") from None
        now = time.monotonic()
        prev = self.bolt
        if prev is not None and prev.state == "pending":
            prev.state, prev.done = "superseded", now
            self.say(f"bolt #{prev.seq} {prev.cmd} superseded before consensus")
        self.bolt_seq += 1
        b = Bolt(self.bolt_seq, cmd_name, args,
                 timeout if timeout is not None else self.timeout_for(cmd_name), now)
        self.bolt = b
        self.bolt_history.append(b)
        self.rec("BOLT", "BOLT", ("event", "fire"), ("seq", b.seq),
                 ("cmd", cmd_name), ("args", bolt_args(b)),
                 ("timeout", num(b.timeout, "s", 1)))
        # HOLD_AT_BIRTH and RUN_EVENTS also carry the HB mark mute table
        # (hbmute.py); b.args stay the command's own, as said and logged
        words = list(b.args) + self.hbmute.bolt_words(cmd_name)
        if self.async_api:
            b.nonce = self.qb.shootPHASER(cmd, words)
            self.poll_bolt()                 # may already be done (e.g. no chips)
        elif self.has_fire_phaser:
            self.qb.firePHASER(cmd, words)  # non-blocking L1 write
            # bolt stays "pending"; tick_bolts() settles via poll_bolt() -> onPhases()
        else:
            self.qb.shootPHASER(cmd, words)    # BLOCKS
            self._settle_legacy(b)
        return b

    def cmd_names(self):
        return [n for n in self.M.PhaserBolt.Cmd.__members__]

    def _settle_legacy(self, b):
        counts = self._parse_on_phases()
        bh_by_chip = {bh.getChipNumber(): bh for bh in self.bhs}
        b.rows = [(c, None, n,
                   None if n >= self.t6s
                   else list(bh_by_chip[c].getNonPhaseTLBIs()) if c in bh_by_chip
                   else ["?"])
                  for c, n in counts.items()]
        b.done = time.monotonic()
        b.state = "consensus" if all(n >= self.t6s for n in counts.values()) else "timeout"
        self._report(b)
        self._diagnose_if_timeout(b)

    def _parse_on_phases(self):
        out = {}
        for i, tok in enumerate(self.qb.onPhases().split("/")):
            if tok != "x":
                out[i] = int(tok)
        return out

    def poll_bolt(self):
        """Advance the pending bolt's state.  Returns True when it just finished.
        Supports three bolt modes:
          async_api      -- uses phaserStatus() (async C++ API)
          has_fire_phaser -- uses onPhases() polled by the transport thread
          legacy          -- bolt is already settled synchronously; no-op here"""
        b = self.bolt
        if b is None or b.state != "pending":
            return False
        now = time.monotonic()
        if self.async_api:
            b.rows = [tuple(r) for r in self.qb.phaserStatus()]
            if all(not l for (_c, _n, _o, l) in b.rows):
                b.state, b.done = "consensus", now
            elif now - b.fired > b.timeout:
                b.state, b.done = "timeout", now
            else:
                return False
        elif self.has_fire_phaser:
            # Transport thread keeps mOnPhase current; read it here.
            counts = self._parse_on_phases()
            if counts and all(n >= self.t6s for n in counts.values()):
                b.rows = [(c, None, n, []) for c, n in counts.items()]
                b.state, b.done = "consensus", now
            elif now - b.fired > b.timeout:
                counts = self._parse_on_phases()
                bh_by_chip = {bh.getChipNumber(): bh for bh in self.bhs}
                b.rows = [(c, None, n,
                           None if n >= self.t6s
                           else list(bh_by_chip[c].getNonPhaseTLBIs()) if c in bh_by_chip
                           else ["?"])
                          for c, n in counts.items()]
                b.state, b.done = "timeout", now
            else:
                return False
        else:
            return False   # legacy: bolt was settled synchronously by fire()
        self._report(b)
        self._diagnose_if_timeout(b)
        return True

    def _dump_lamers(self, b):
        """On a bolt timeout, dumpl1 the tiles behind it (bolt dump):
        'lamers' = the tiles that did not ack, 'chip' = every tile of
        each chip that has a lamer (so lamers can be compared with
        tiles that acked).  Done before the slowscan, while the state
        is freshest.  Reads only; never raises."""
        mode = self.dump_on_timeout
        if mode == "off":
            return
        tags = []
        for c, tlbis in sorted(b.lamers().items()):
            if mode == "chip":
                tlbis = range(self.t6s)
            for t in tlbis:
                if not isinstance(t, int):
                    continue        # '?': chip not reachable
                x, y = self.tlbi_to_noc(t)
                tags.append(f"at{c}{b36(x)}{b36(y)}")
        if not tags:
            return
        try:
            self.say(f"  dumping on timeout ({mode}): {self.dumpl1(tags)}")
            self.rec("BOLT", "BOLT", ("event", "dump"), ("seq", b.seq),
                     ("mode", mode), ("tiles", len(tags)),
                     ("dir", self.last_dump_dir))
        except Exception as e:  # noqa: BLE001 - diagnostics only
            self.say(f"  dump on timeout failed: {type(e).__name__}: {e}")

    def _report_host_slots(self, b):
        """On a bolt timeout, show what host RAM holds in each lamer's
        PHASER slot (plus two tiles that acked, for contrast): old nonce
        intact = the ack never arrived, TORN = it arrived partly.  Every
        slot goes to the BOLT log; the console gets one summary line per
        chip.  Reads only; never raises."""
        bh_by_chip = {bh.getChipNumber(): bh for bh in self.bhs}
        for c, lamers in sorted(b.lamers().items()):
            bh = bh_by_chip.get(c)
            lamers = [t for t in lamers if isinstance(t, int)]
            if bh is None or not lamers or \
               not hasattr(bh, "describePhaserSlots"):
                continue
            ackers = [t for t in range(self.t6s) if t not in lamers][:2]
            try:
                rows = list(bh.describePhaserSlots(lamers + ackers))
            except Exception as e:  # noqa: BLE001 - diagnostics only
                self.say(f"  host slots bh{c} failed: {type(e).__name__}: {e}")
                continue
            groups = {"lamers": {}, "acked": {}}
            for i, (t, row) in enumerate(zip(lamers + ackers, rows)):
                kind = "lamers" if i < len(lamers) else "acked"
                x, y = self.tlbi_to_noc(t)
                self.rec("BOLT", "BOLT", ("event", "slot"), ("seq", b.seq),
                         ("tile", f"at{c}{b36(x)}{b36(y)}"),
                         ("group", kind), ("row", row))
                key = row.split(" words")[0].split(" nonce ")[-1]
                key = "nonce " + key
                groups[kind][key] = groups[kind].get(key, 0) + 1
            parts = []
            for kind in ("lamers", "acked"):
                if groups[kind]:
                    parts.append(kind + ": " + ", ".join(
                        f"{k} x{n}" for k, n in sorted(groups[kind].items())))
            self.say(f"  host slots bh{c} (want {rows[0].split()[3]}): "
                     + "; ".join(parts))

    def _diagnose_if_timeout(self, b):
        if b.state == "timeout":
            try:
                self._report_host_slots(b)
            except Exception as e:  # noqa: BLE001 - diagnostics only
                self.say(f"  host slots failed: {type(e).__name__}: {e}")
        if b.state == "timeout" and self.released():
            self._dump_lamers(b)
        if b.state == "timeout" and self.diagnose:
            if not self.released():
                self.say("  (no diagnosis slowscan: T6s not released yet; 'scan' to force one)")
                return
            try:
                self.say(f"  diagnosing: slowscan -> {self.slowscan(1)}")
                # One slowscan reads one tile per chip, round robin, so a
                # single scan rarely reaches the lamers: keep scanning (the
                # hostblock path still works when an hn hart is hung).
                if self.start_scan_ticks is not None and self.start_scan_ticks():
                    self.say("  slowscan tick turned ON to sweep every tile "
                             "(one per chip per tick; see all.mfmk)")
            except Exception as e:
                self.say(f"  diagnosis failed: {type(e).__name__}: {e}")

    def _report(self, b):
        """The console line, and BOLT records: one `done`, then one
        `lamers` per chip that left tiles out (runsum's bolts and lamers
        sections read them)."""
        now = time.monotonic()
        self.rec("BOLT", "BOLT", ("event", "done"), ("seq", b.seq),
                 ("cmd", b.cmd), ("args", bolt_args(b)), ("state", b.state),
                 ("secs", num(b.elapsed(now), "s", 3)))
        for c, _n, o, l in b.rows:
            if l:
                self.rec("BOLT", "BOLT", ("event", "lamers"),
                         ("seq", b.seq), ("chip", f"bh{c}"),
                         ("onphase", o), ("tlbis", fmt_ints(l)))
        if b.state == "timeout":
            lamers = sum(1 for r in b.rows if r[3])
            self.trouble("timeout", f"bolt {b.describe(now)}",
                         ("seq", b.seq), ("cmd", b.cmd),
                         ("chips", lamers))
        self.say(f"bolt {b.describe(now)}")

    def tick_bolts(self):
        self.poll_bolt()
