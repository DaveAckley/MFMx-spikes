# SPDX-License-Identifier: GPL-3.0-or-later
"""machine_clock.py -- Machine methods for the AI clock: `clock busy` raises
every chip's clock to the firmware fmax with the arcclk probe (GO_BUSY,
every firmware limit still in charge; NEVER forced), `clock idle` puts it
back.  ERISC_NOTES 9.23.

Order: a chip reset (tt-smi -r, which boot and its link preflight run)
restarts the ARC and so undoes busy, and the host writes the clock into
every HostBlock at 'start' (CodeManager reads sysfs tt_aiclk).  So busy
goes AFTER boot and BEFORE 'start'; it is refused once the code is in.

Idle is reached on every way out short of kill -9: Machine.shutdown (run
from mfmxctl's finally: quit, --script-exit, abort, an exception,
SIGTERM/SIGHUP, Ctrl-C) ends with it, and an atexit hook repeats it if
anything was still left busy."""
import atexit
import os
import subprocess

PROBES = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(
    __file__)), "..", "..", "tools", "probes"))
ARCCLK_FLAGS = ["-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror"]

# arcclk output lines worth a line of their own in the command's answer
VERDICTS = ("OK:", "BELOW", "NOT UP", "REFUSED", "released:", "REJECTED",
            "no response", "not ready", "failed")


class ClockMixin:
    """Machine methods: the AI clock (needs clock_busy, clock_mock and
    arcclk_bin from Machine.__init__)."""

    def _arcclk_path(self):
        """The arcclk binary, (re)built with g++ when missing or older than
        its source (the QB build does not build the probes).  Under --mock
        it lives in the run directory, out of the tree."""
        src = os.path.join(PROBES, "arcclk.cpp")
        out = self.arcclk_bin
        if out is None:
            out = (os.path.join(self.simDir, "arcclk") if self.clock_mock
                   else os.path.join(PROBES, "arcclk"))
        if (not os.path.isfile(out)
                or os.path.getmtime(out) < os.path.getmtime(src)):
            r = subprocess.run(["g++"] + ARCCLK_FLAGS + [src, "-o", out],
                               capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError("arcclk did not build: "
                                   + (r.stderr.strip()[-600:] or "g++ failed"))
        return out

    def _arcclk(self, chip, action):
        """Run arcclk on one chip; (ok, verdict line, all output).  Every
        output line goes to misc/<prefix>-CLOCK.txt."""
        how = ["--mock"] if self.clock_mock else ["--dev", str(chip)]
        env = dict(os.environ)
        if self.clock_mock:          # a fake card per chip that remembers
            env["MOCK_STATE"] = f"{self.simDir}mock-clock{chip}.state"
            env.setdefault("MOCK_FW", "18")      # as the QB (2026-12-06)
        try:
            r = subprocess.run([self._arcclk_path()] + how + action,
                               capture_output=True, text=True, env=env,
                               timeout=30)
            ok, text = r.returncode == 0, r.stdout + r.stderr
        except subprocess.TimeoutExpired:
            ok, text = False, "arcclk: no answer in 30 s"
        lines = [l for l in text.splitlines() if l.strip()]
        for l in lines:
            self.logkt("CLOCK", f"bh{chip} {' '.join(action) or 'read'}: {l}")
        picked = [l.strip() for l in lines if any(v in l for v in VERDICTS)]
        verdict = picked[-1] if picked else (lines[-1].strip() if lines
                                             else "no output")
        return ok, verdict, text

    def _chips(self):
        return [bh.getChipNumber() for bh in self.bhs]

    def _code_deployed(self):
        return (self.inited and bool(self.bhs)
                and any(p >= self.M.Step.HAS_T6_CODE_DEPLOYED
                        for _c, p in self.steps()))

    @staticmethod
    def _busy_maybe_sent(text):
        """Did arcclk's GO_BUSY (maybe) reach the card?  It prints `sent
        AICLK_GO_BUSY` after an answer and `MAYBE SENT AICLK_GO_BUSY` when
        the request went out without a clean one.  Neither: arcclk stopped
        before it (device would not open, no TLB window, refused), so the
        card is untouched."""
        return ("sent    AICLK_GO_BUSY" in text
                or "MAYBE SENT AICLK_GO_BUSY" in text)

    def clock_busy_all(self):
        """GO_BUSY on every chip of the layout.  Any failure releases the
        chips that went (or may have gone) busy and raises (so
        --abort-on-error ends the run); a chip whose arcclk stopped before
        sending anything is left alone and not marked busy."""
        self.need_booted()
        if self._code_deployed():
            raise RuntimeError("clock busy: 'start' already wrote the clock "
                               "into the tiles; use it after boot, before "
                               "'start'")
        if not self.clock_atexit:
            atexit.register(self._clock_idle_at_exit)
            self.clock_atexit = True
        out, bad = [], []
        for c in self._chips():
            self.clock_busy.add(c)       # released even if it fails midway
            ok, verdict, text = self._arcclk(c, ["--busy"])
            if not ok and not self._busy_maybe_sent(text):
                self.clock_busy.discard(c)
                verdict += "  (nothing sent: card untouched)"
            out.append(f"bh{c}: {verdict}")
            if not ok:
                bad.append(c)
        if bad:
            rel = (self.clock_idle_all(only_busy=True) if self.clock_busy
                   else "no chip went busy: nothing to release")
            raise RuntimeError(f"clock busy failed on "
                               f"{' '.join(f'bh{c}' for c in bad)}:\n"
                               + "\n".join(out) + "\n" + rel)
        return "\n".join(out + ["clock: busy on every chip; 'start' gives "
                                "the tiles this clock (CodeManager, sysfs)"])

    def clock_idle_all(self, only_busy=False):
        """GO_LONG_IDLE on every chip of the layout, or (only_busy: the
        shutdown, the atexit hook, a failed busy) on those marked busy.
        Safe at any time: the clock only goes down.  A chip that fails
        stays marked busy, so the shutdown and the atexit hook try it
        again."""
        if not self.bhs:
            return "clock idle: no chips (not configured)"
        out = []
        chips = sorted(self.clock_busy) if only_busy else self._chips()
        for c in chips:
            ok, verdict, _t = self._arcclk(c, ["--release"])
            if ok:
                self.clock_busy.discard(c)
                out.append(f"bh{c}: {verdict}")
            else:
                out.append(f"bh{c}: !! release FAILED ({verdict}): check it "
                           f"(arcclk --dev {c} --release, or tt-smi -r)")
        return "\n".join(out)

    def clock_read(self):
        """Each chip's clock from sysfs (safe during a run; arcclk is not)."""
        if not self.bhs:
            return "clock: no chips (not configured)"
        out = []
        for c in self._chips():
            mhz = "?"
            if self.clock_mock:
                mhz = "1350 (mock)" if c in self.clock_busy else "800 (mock)"
            else:
                p = f"/sys/class/tenstorrent/tenstorrent!{c}/tt_aiclk"
                try:
                    with open(p) as f:
                        mhz = f.read().strip()
                except OSError as e:
                    mhz = f"unreadable ({e.strerror})"
            out.append(f"bh{c}: AICLK {mhz} MHz"
                       + ("  (busy, set by mfmxctl)" if c in self.clock_busy
                          else ""))
        return "\n".join(out)

    def clock_report(self):
        if not self.clock_busy:
            return "idle (not raised by mfmxctl)"
        return "busy on " + " ".join(f"bh{c}" for c in sorted(self.clock_busy))

    def clock_reset_done(self):
        """After a chip reset: the ARC restarted, so busy is gone."""
        if self.clock_busy:
            self.clock_busy.clear()
            return "chip reset: AI clock back to idle (busy undone)"
        return None

    def _clock_idle_at_exit(self):
        """atexit: release whatever is still busy (normally nothing: the
        shutdown already did)."""
        if not self.clock_busy:
            return
        try:
            print("exit: releasing the AI clock\n"
                  + self.clock_idle_all(only_busy=True), flush=True)
        except Exception as e:
            print(f"exit: AI clock release FAILED: {type(e).__name__}: {e};"
                  " run arcclk --release on every card, or tt-smi -r",
                  flush=True)
