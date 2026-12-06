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
import glob
import os
import subprocess
import time

import Records

# The kernel's per-card files (tt-kmd): tt_aiclk (MHz) and the hwmon
# sensors under device/hwmon/hwmon*/ (temp1_input millidegrees C,
# power1_input microwatts, in0_input mV).  All safe to read during a
# run.  MFMX_SYSFS_TT points elsewhere (the selftest's fake tree).
SYSFS_TT = "/sys/class/tenstorrent"
HWMON_FILES = (("temp", "temp1_input", 1000.0),
               ("power", "power1_input", 1e6),
               ("vcore", "in0_input", 1.0))
SENSOR_SECS = 300.0                 # the `sensors` tick (mfmxctl.py)
# SENSORS record fields: key, unit, decimals (runsum.cards reads them)
SENSOR_UNITS = (("aiclk", "MHz", 0),
                ("temp", "C", 1),
                ("power", "W", 1),
                ("vcore", "mV", 0))
# One more sample this long after 'start' (Liv 2026-12-06): the cards
# running cycles on a still empty (or just seeded) grid, between the
# 'clock busy' sample (no code yet) and the 5-minute ones (grid full)
SENSOR_AFTER_START = 30.0


def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None

# arcclk's source (srcs/host/arc, with ArcHost.h); the build installs the
# binary beside the MFMx module, and only without that is it compiled here
ARC_SRC = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(
    __file__)), "..", "..", "arc"))
ARCCLK_FLAGS = ["-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror"]

# arcclk output lines worth a line of their own in the command's answer
# (for people only: decisions use the ARCCLK result line, parse_arcclk)
VERDICTS = ("OK:", "BELOW", "NOT UP", "REFUSED", "released:", "REJECTED",
            "no response", "not ready", "failed")


def parse_arcclk(text):
    """arcclk's last-line `ARCCLK key=value ...` (arcclk.cpp RESULT LINE,
    a record body: docs/MARKS.md) as a dict, or {} if there is none (it
    crashed or timed out) or it is broken."""
    found = {}
    for line in text.splitlines():
        if line.startswith("ARCCLK "):
            try:
                found = Records.parse_body(line).fields
            except Records.RecordError:
                found = {}
    return found


def _arc_mhz(v):
    """An ARCCLK MHz field as a record value: '1350MHz', or None (left
    out) when arcclk did not read it ('-')."""
    return f"{v}MHz" if v and v.isdigit() else None


class ClockMixin:
    """Machine methods: the AI clock (needs clock_busy, clock_mock and
    arcclk_bin from Machine.__init__)."""

    def _arcclk_path(self):
        """The arcclk binary: arcclk_bin if set; else the one the build
        installed beside the MFMx module (srcs/host/arc/CMakeLists.txt);
        else (--mock, or a module built before 2026-12-06) compiled with
        g++ into the run directory, never into the source tree.
        COMPAT(arcclk-build): g++ when not --mock."""
        if self.arcclk_bin:
            return self.arcclk_bin
        if not self.clock_mock:
            mod = getattr(self.M, "__file__", None)
            if mod:
                inst = os.path.join(os.path.dirname(mod), "arcclk")
                if os.path.isfile(inst) and os.access(inst, os.X_OK):
                    self.arcclk_bin = inst
                    self.logkt("CLOCK", f"arcclk: {inst} (installed)")
                    return inst
        src = os.path.join(ARC_SRC, "arcclk.cpp")
        out = os.path.join(self.simDir, "arcclk")
        r = subprocess.run(["g++"] + ARCCLK_FLAGS + [src, "-o", out],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("arcclk did not build: "
                               + (r.stderr.strip()[-600:] or "g++ failed"))
        self.arcclk_bin = out
        self.logkt("CLOCK", f"arcclk: {out} (built from {src}"
                   + ("" if self.clock_mock else
                      "; none beside the MFMx module: rebuild with "
                      "build_all.sh") + ")")
        return out

    def _arcclk(self, chip, action):
        """Run arcclk on one chip; (ok, verdict line, all output).  Every
        output line goes to misc/<prefix>-CLOCK.mfmk for people, then one
        CLOCK record with arcclk's result for programs."""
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
        res = parse_arcclk(text)
        dash = lambda k: None if res.get(k, "-") == "-" else res[k]
        self.rec("CLOCK", "CLOCK", ("chip", f"bh{chip}"),
                 ("action", res.get("action", " ".join(action) or "read")),
                 ("ok", "yes" if ok else "no"),
                 ("result", res.get("result", "none")),
                 ("sent", res.get("sent", "maybe")),
                 ("mhz", _arc_mhz(res.get("mhz"))),
                 ("fmax", _arc_mhz(res.get("fmax"))),
                 ("mode", dash("mode")), ("fw", dash("fw")),
                 ("note", None if res else "no ARCCLK line: " + verdict))
        return ok, verdict, text

    def _chips(self):
        return [bh.getChipNumber() for bh in self.bhs]

    def _code_deployed(self):
        return (self.inited and bool(self.bhs)
                and any(p >= self.M.Step.HAS_T6_CODE_DEPLOYED
                        for _c, p in self.steps()))

    @staticmethod
    def _busy_maybe_sent(text):
        """Did arcclk's GO_BUSY (maybe) take effect?  Its result line says:
        sent=yes or maybe.  sent=none: it stopped before (device would not
        open, refused, rejected), so the card is untouched.  No result
        line at all (arcclk crashed or hung): assume it may have, so the
        card is released later (a release is always safe)."""
        res = parse_arcclk(text)
        return res.get("sent", "maybe") != "none"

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
        self.sensors_sample("clock busy")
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
            v = self.card_sensors(c)
            if self.clock_mock:
                mhz = "1350 (mock)" if c in self.clock_busy else "800 (mock)"
            else:
                mhz = str(v.get("aiclk", "unreadable"))
            more = "".join(f"  {k} " + fmt.format(v[k])
                           for k, fmt in (("temp", "{:.1f} C"),
                                          ("power", "{:.1f} W"),
                                          ("vcore", "{:.0f} mV"))
                           if k in v)
            out.append(f"bh{c}: AICLK {mhz} MHz{more}"
                       + ("  (busy, set by mfmxctl)" if c in self.clock_busy
                          else ""))
        return "\n".join(out)

    # ---- card sensors: one SENSORS line every SENSOR_SECS and at shutdown
    def card_sensors(self, chip):
        """{aiclk MHz, temp C, power W, vcore mV} for one card, whatever of
        it sysfs has."""
        base = os.path.join(os.environ.get("MFMX_SYSFS_TT", SYSFS_TT),
                            f"tenstorrent!{chip}")
        vals = {}
        v = _read(os.path.join(base, "tt_aiclk"))
        if v and v.isdigit():
            vals["aiclk"] = int(v)
        for h in sorted(glob.glob(os.path.join(base, "device", "hwmon",
                                               "hwmon*"))):
            for key, name, scale in HWMON_FILES:
                v = _read(os.path.join(h, name))
                if v is not None and key not in vals:
                    try:
                        vals[key] = int(v) / scale
                    except ValueError:
                        pass
        return vals

    def sensors_sample(self, when="tick"):
        """Log every card's clock, temperature, power and VCORE as one
        SENSORS record per card in misc/<prefix>-SENSORS.mfmk (runsum's
        'cards' section; docs/MARKS.md).  Returns the lines."""
        if not self.bhs:
            return None
        t = Records.num(self._run_secs(), "s")
        lines = []
        for c in self._chips():
            v = self.card_sensors(c)
            got = {k: Records.num(v[k], unit, digits)
                   for k, unit, digits in SENSOR_UNITS if k in v}
            lines.append(Records.record(
                "SENSORS", ("tag", when), ("t", t), ("chip", f"bh{c}"),
                *((k, got.get(k)) for k, _u, _d in SENSOR_UNITS),
                ("note", None if v else "no sysfs readings")))
        self.logrec("SENSORS", lines)
        return lines

    def tick_sensors(self):
        self.sensors_sample("tick")

    def tick_sensors_due(self):
        """The one-time sample SENSOR_AFTER_START after 'start' (armed
        there); checked every second, never waited for."""
        if self.sensor_due is not None and time.monotonic() >= self.sensor_due:
            self.sensor_due = None
            self.sensors_sample(f"start+{SENSOR_AFTER_START:.0f}s")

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
