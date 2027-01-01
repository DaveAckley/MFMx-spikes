#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""runsum.py -- boil one MFMx run down to a small text file, and bundle it.

mfmxctl calls write_bundle() at shutdown: the run directory then holds
send-<RUNDIR>.tgz (about 0.2-2 MB: runsum.txt, the console transcript and the
small misc/ logs), so only that need be sent, not the 100 MB - 3 GB run
directory.  The same code runs by hand on an old run (ON the QB):

    scripts/runsum/runsum.py NAME.out MFMX-YYYYMMDD-HHMMSS/ [NAME.sum]
    scripts/runsum/runsum.py NAME.out MFMX-.../ --grep 'FROZEN|\\.sc' --max 80
    scripts/runsum/runsum.py NAME.out MFMX-.../ --bundle

It reads the console (NAME.out, or mfmxctl's own transcript), the run
directory's misc/ logs (BOLT, FEEDSTAT, LIVEAER, NUKE, SEED), the tile
logs ONCE (scan_tiles: ~3 GB for a 3.4 h run, the slow part) and all.mfmk
only after a bolt timeout (lamers) or with --grep, and writes: the build and command line, elapsed time, consensus
times per bolt kind and every timeout, feed pacing, the AER trend, zhd
health, nukes and seeds, anything that looks like trouble, and the tail
of the console.

--grep REGEX adds the matching lines (at most --max, default 60, each cut
to 200 columns) of the console and of all.mfmk, for a closer look at one
thing without sending the whole file.  Standard library only.
"""
import argparse
import collections
import os
import re
import sys
import tarfile
import time

import Records
from machine_clock import SENSOR_UNITS

TROUBLE = re.compile(
    r"FATAL|Aborted|Traceback|FROZEN|desync|BORKEN|"
    r"Error|failed|NO DATA", re.I)
# a real bolt timeout says `CMD(args) TIMEOUT`; matched in capitals only,
# so `bolt timeout CMD SECS` (settings) and `bolt timeouts: ...` (status)
# are not trouble (run 20261207-031627 counted 3, -034724 one)
TROUBLE_CASED = re.compile(r"TIMEOUT")
# a zero count is not trouble: zhd's summary says `0 desynced` every time
# (runs 20261205-203819, 20261206-024143 counted each one)
NOT_TROUBLE = re.compile(r"\b0 desynced")


def is_trouble(line):
    """A console line worth showing under 'trouble lines', for runs
    made before TROUBLE records (COMPAT(trouble-grep))."""
    if line.startswith("{") or "CONSENSUS" in line or \
       "abort-on-error" in line:
        return False
    rest = NOT_TROUBLE.sub("", line)
    return bool(TROUBLE.search(rest) or TROUBLE_CASED.search(rest))


def read_lines(path):
    try:
        with open(path, "r", errors="replace") as f:
            return f.read().split("\n")
    except OSError:
        return []


def misc_lines(misc, key):
    """The lines of misc/mfmxctl-KEY.mfmk, or of the .txt a run made
    before 2026-12-06 has instead (docs/MARKS.md sec 4)."""
    for ext in (".mfmk", ".txt"):       # COMPAT(misc-txt): the .txt
        p = os.path.join(misc, f"mfmxctl-{key}{ext}")
        if os.path.isfile(p):
            return read_lines(p)
    return []


def cut(s, n=200):
    return s if len(s) <= n else s[:n - 3] + "..."


def stats(vals):
    """(n, mean, max) of a list of floats."""
    if not vals:
        return 0, 0.0, 0.0
    return len(vals), sum(vals) / len(vals), max(vals)


def section(title):
    return ["", "== " + title]


# a command's line in the console.  COMPAT(untimed-prompt): before
# 2027-01-01 no time since launch ('12:34 ', '1d 12:34:56 ') came first
PROMPT = r"(?:(?:\d+d )?[\d:]+s? )?mfmx> "


def head_info(out, cmdline=None, elapsed=None):
    r = section("run")
    if cmdline:
        r.append(cut(cmdline.strip()))
    else:
        for l in out:
            if "python mfmxctl.py" in l or l.startswith("mfmxctl.py"):
                r.append(cut(l.strip()))
                break
    for l in out:
        if l.startswith("mfmxctl HEAD:"):
            r.append(cut(l.strip(), 160))
            break
    # which XULAM the build compiled (mfmxctl's banner since 2026-12-19;
    # an older run's console has none: say so, don't guess)
    xl = [l.strip() for l in out[:40]
          if l.startswith(("XULAM built:", "XULAM checkout now:"))]
    r += [cut(l, 160) for l in xl] or \
        ["XULAM built: not recorded (a run from before 2026-12-19)"]
    if elapsed is None:
        for l in reversed(out):
            m = re.search(r"Elapsed ([0-9.]+) sec", l)
            if m:
                elapsed = float(m.group(1))
                break
    if elapsed is not None:
        r.append(f"elapsed {elapsed:.0f} s ({elapsed / 3600:.2f} h)")
    for l in out:
        if re.match(PROMPT + r"(events|decay|policy|elide) ", l):
            r.append(l.strip())
    for l in out:
        m = re.match(PROMPT + "#", l)   # the script's first comment: its name
        if m:
            r.append("script: " + cut(l[m.end():].strip(), 160))
            break
    # 'start' says what it seeds since 2026-12-07 (decay, or the phys's
    # start element, or the EWP's default); before that, only `decay`
    seeding = [l.strip() for l in out if l.startswith("seeding type: ")]
    if seeding:
        r.append(seeding[-1])
    elif not any(re.match(PROMPT + "decay ", l) for l in out):
        # COMPAT(no-seeding-line): a console from before 2026-12-07
        r.append("decay: NOT SET (the default autoseed type applies, not 4)")
    return r


def bolt_records(misc, event):
    """The BOLT records of one event (fire, done, lamers, dump, slot)."""
    return [b for b in Records.records(
        misc_lines(misc, "BOLT"), "BOLT")
        if b.get("event") == event]


def bolts(misc):
    r = section("bolts (consensus seconds)")
    by = {}
    touts = []
    done = bolt_records(misc, "done")
    lamers = {}                 # seq -> ['bh1:35 lamers 1-3', ...]
    for b in bolt_records(misc, "lamers"):
        lamers.setdefault(b.get("seq"), []).append(
            f"{b.get('chip')}:{b.get('onphase')} lamers {b.get('tlbis')}")
    for b in done:
        if b.get("state") == "consensus":
            by.setdefault(b.get("cmd"), []).append(b.num("secs", "s"))
        elif b.get("state") == "timeout":
            touts.append(cut(f"#{b.get('seq')} {b.get('cmd')}("
                             f"{b.get('args', '')}) TIMEOUT {b.get('secs')} "
                             + "; ".join(lamers.get(b.get("seq"), [])), 240))
    if not done:                        # COMPAT(keytext)
        by, touts = bolts_before_records(misc)
    for k in sorted(by):
        n, mean, mx = stats(by[k])
        over = sum(1 for v in by[k] if v > 0.3)
        r.append(f"{k:14s} n={n} mean={mean:.3f} max={mx:.3f} "
                 f"over0.3s={over}")
    if not by:
        r.append("(no BOLT log)")
    r.append(f"timeouts: {len(touts)}")
    r.extend(touts[:5])
    return r


def bolts_before_records(misc):
    """bolts() for runs before the BOLT records (2026-12-06): the
    `BOLT:DONE #N CMD(args) STATE secs` lines.  COMPAT(keytext)"""
    by, touts = {}, []
    for l in misc_lines(misc, "BOLT"):
        m = re.match(r"BOLT:DONE #(\d+) (\w+)\(([^)]*)\) CONSENSUS ([0-9.]+)s",
                     l)
        if m:
            by.setdefault(m.group(2), []).append(float(m.group(4)))
        elif "TIMEOUT" in l and l.startswith("BOLT:DONE"):
            touts.append(cut(l, 240))
    return by, touts


def sixths(vals, fmt, agg=max):
    """vals split into 6 runs of windows in order, each summed up by agg
    -> 'a b c d e f' (fewer parts for fewer than 6 values)."""
    n = len(vals)
    k = min(6, n)
    parts = [vals[i * n // k:(i + 1) * n // k] for i in range(k)]
    return " ".join(fmt.format(agg(p)) for p in parts if p)


def feed(misc):
    r = section("feed (per 30 s window)")
    tot, real, dup, drop, owed, gap, wr = [], [], [], [], [], [], []
    kbps, kbpsmax = [], []          # the encoded stream (since 2026-12-09)
    sendq, sendqmax = [], []        # the RTMP leg's backlog (same day)
    nosock = 0                      # kbps windows without an RTMP socket
    resync = 0
    bad = []
    lines = misc_lines(misc, "FEEDSTAT")
    for w in Records.records(lines, "FEEDSTAT"):
        a, b = int(w.num("real")), int(w.num("dup"))
        real.append(a)
        dup.append(b)
        tot.append(a + b)
        gap.append(w.num("maxgap", "s"))
        wr.append(w.num("maxwrite", "s"))
        drop.append(int(w.num("drop")))
        resync += int(w.num("resync"))
        owed.append(w.num("owed"))
        if w.has("kbps"):
            kbps.append(w.num("kbps"))
            kbpsmax.append(w.num("kbpsmax"))
        if w.has("sendq"):
            sendq.append((len(tot), w.num("sendq", "B"),
                          w.num("sendqmax", "B"),
                          w.num("kbps") if w.has("kbps") else None))
        elif w.has("kbps"):
            nosock += 1
        if gap[-1] > 1.0:
            bad.append(len(tot))
    # COMPAT(keytext): runs before the FEEDSTAT records (2026-12-06):
    # 'FEEDSTAT:30s: ...'
    for l in lines if not tot else []:
        m = re.search(r"real (\d+) dup (\d+) maxgap ([0-9.]+)s "
                      r"maxwrite ([0-9.]+)s(?: drop (\d+) resync (\d+) "
                      r"owed ([0-9.]+))?", l)
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        real.append(a)
        dup.append(b)
        tot.append(a + b)
        gap.append(float(m.group(3)))
        wr.append(float(m.group(4)))
        if m.group(5) is not None:
            drop.append(int(m.group(5)))
            resync += int(m.group(6))
            owed.append(float(m.group(7)))
        if float(m.group(3)) > 1.0:
            bad.append(len(tot))
    if not tot:
        return r + ["(no FEEDSTAT log)"]
    r.append(f"windows {len(tot)}; real+dup mean {sum(tot)/len(tot):.1f} "
             f"min {min(tot)} max {max(tot)} (5 Hz = 150)")
    r.append(f"real mean {sum(real)/len(real):.1f}, "
             f"dup mean {sum(dup)/len(dup):.1f}")
    if drop:
        r.append(f"drops total {sum(drop)}, resyncs {resync}, "
                 f"owed max {max(owed):.1f}")
    r.append(f"maxgap {max(gap):.2f} s, maxwrite {max(wr):.2f} s; "
             f"windows with a gap over 1 s: {len(bad)}"
             + (f" (first at #{bad[0]}, last at #{bad[-1]})" if bad else ""))
    if kbps:
        worst = max(range(len(kbpsmax)), key=lambda i: kbpsmax[i])
        r.append(f"encoded stream (the local .flv's growth): mean "
                 f"{sum(kbps) / len(kbps):.0f} kbit/s, windows "
                 f"{min(kbps):.0f}..{max(kbps):.0f}; worst second "
                 f"{kbpsmax[worst]:.0f} kbit/s (window #{worst + 1}; "
                 f"{kbpsmax[worst] / 8 / 5:.0f} KB a frame at 5 fps)")
    if sendq:
        means = [s[1] for s in sendq]
        num, _, big, rate = max(sendq, key=lambda s: s[2])
        secs = (f", ~{big * 8 / 1000 / rate:.1f} s of stream at that "
                f"window's rate" if rate else "")
        r.append(f"RTMP send queue (ffmpeg's socket): mean "
                 f"{sum(means) / len(means) / 1000:.0f} KB, windows "
                 f"{min(means) / 1000:.0f}..{max(means) / 1000:.0f} KB; "
                 f"largest {big / 1000:.0f} KB (window #{num}{secs})")
    if nosock:
        r.append(f"windows with no RTMP socket (the leg down or "
                 f"reconnecting): {nosock}")
    if len(tot) >= 6:
        r.append("by sixths of the run (max per sixth):")
        if owed:
            r.append(f"  owed     {sixths(owed, '{:.1f}')}")
        r.append(f"  maxwrite {sixths(wr, '{:.2f}')} s")
        if len(kbps) >= 6:
            r.append(f"  kbit/s   {sixths(kbps, '{:.0f}')} (window means)")
        if len(sendq) >= 6:
            r.append(f"  sendq    "
                     f"{sixths([s[1] / 1000 for s in sendq], '{:.0f}')} KB "
                     f"(window means)")
    return r


def aer(misc):
    r = section("AER (LIVEAER, about 12 samples)")
    lines = misc_lines(misc, "LIVEAER")
    # the live line as people saw it, from each LIVEAER record; runs
    # before the records (2026-12-06) logged that line itself
    # (COMPAT(keytext): the `or` branch)
    ls = [liveaer_line(a) for a in Records.records(lines, "LIVEAER")] or \
         [l for l in lines if l.startswith("LIVEAER")]
    if not ls:
        return r + ["(no LIVEAER log)"]
    step = max(1, len(ls) // 12)
    pick = ls[::step]
    if ls[-1] not in pick:
        pick.append(ls[-1])
    return r + [cut(l, 100) for l in pick]


def liveaer_line(a):
    """'LIVEAER:114s [140/2] sAER_HD: 14.8, 17.7, 18.5' from a record,
    then '  events 271428685824' when it has the committed total
    (since 2026-12-13)."""
    keys = [k for k in a.fields if k.startswith("avg_")] + ["start"]
    figs = [a.get(k) for k in keys]
    hubs = a.get("hubs") + (f"/{a.get('occupied')}"
                            if a.has("occupied") else "")
    return (f"LIVEAER:{a.get('t')} "
            + ("FINAL " if a.get("tag", "") == "final" else "")
            + f"[{hubs}] {a.get('name')}: " + ", ".join(figs)
            + (f"  events {a.get('events')}" if a.has("events") else ""))


HOST_AICLK = re.compile(r" AICLK (\d+) MHz from (\S+)")
HOST_AICLK_HEAD = 32 << 20      #< those lines come at deploy, near the start


def host_aiclk(rundir):
    """The AI clock the host wrote into each HostBlock at deploy (tile
    milliseconds, CodeManager.cpp since e19c45f): its log lines are near
    the start of all.mfmk, so read only the head."""
    path = os.path.join(rundir, "all.mfmk")
    try:
        with open(path, "r", errors="replace") as f:
            head = f.read(HOST_AICLK_HEAD)
    except OSError:
        return []
    seen = {}
    for m in HOST_AICLK.finditer(head):
        key = f"{m.group(1)} MHz from {m.group(2)}"
        seen[key] = seen.get(key, 0) + 1
    r = section("AI clock given to the tiles (HostBlock, all.mfmk head)")
    if not seen:
        return r + [f"none found in the first {HOST_AICLK_HEAD >> 20} MB; "
                    "the 'cards' section's 'start' sample has the clock "
                    "the host read"]
    return r + [f"{k} x{n}" for k, n in sorted(seen.items())]


def cards(misc):
    """Every card's AI clock, temperature, power and VCORE from sysfs
    (machine_clock.py: after `clock busy`, every 5 min, and at shutdown):
    the range per card, and a flag when the clock moved during the run
    (a firmware throttle, or `clock idle`)."""
    lines = misc_lines(misc, "SENSORS")
    recs = list(Records.records(lines, "SENSORS"))
    if not recs:                        # COMPAT(keytext)
        return cards_before_records(lines)
    r = section("cards (sysfs: AI clock, temp, power, VCORE)")
    per = {}                    # chip -> key -> [values]
    samples = []                # (t, tag), in order, once each
    for rec in recs:
        when = (rec.get("t"), rec.get("tag"))
        if when not in samples:
            samples.append(when)
        d = per.setdefault(rec.get("chip"), {})
        for k, unit, _digits in SENSOR_UNITS:
            if rec.has(k):
                d.setdefault(k, []).append(rec.num(k, unit))
    r.append(f"{len(samples)} samples, {samples[0][0]} ({samples[0][1]}) "
             f"to {samples[-1][0]} ({samples[-1][1]})")
    return r + cards_ranges(per)


def cards_ranges(per):
    """One line per card: each sensor's range, CLOCK MOVED if it did."""
    r = []
    units = (("aiclk", "AICLK", "MHz", "{:.0f}"), ("temp", "temp", "C",
             "{:.1f}"), ("power", "power", "W", "{:.1f}"),
             ("vcore", "VCORE", "mV", "{:.0f}"))
    for chip in sorted(per):
        d = per[chip]
        bits = []
        for k, name, unit, fmt in units:
            if k in d:
                bits.append(f"{name} {fmt.format(min(d[k]))}.."
                            f"{fmt.format(max(d[k]))} {unit}")
        # the final sample is taken before the shutdown's `clock idle`
        moved = "aiclk" in d and min(d["aiclk"]) != max(d["aiclk"])
        r.append(f"{chip}: " + (", ".join(bits) or "no readings")
                 + ("  CLOCK MOVED during the run (throttle?)" if moved
                    else ""))
    return r


def cards_before_records(lines):
    """The 'cards' section for runs before 2026-12-06's SENSORS records:
    one `SENSORS:<secs>s <tag> bh0 k=v ... | bh1 ...` line per sample.
    COMPAT(keytext)"""
    ls = [l for l in lines if l.startswith("SENSORS:")]
    if not ls:
        return []
    r = section("cards (sysfs: AI clock, temp, power, VCORE)")
    per = {}                    # chip -> key -> [values]
    for l in ls:
        body = l[len("SENSORS:"):].split(" ", 2)
        if len(body) < 3:
            continue
        for part in body[2].split(" | "):
            f = part.split()
            if not f or not f[0].startswith("bh"):
                continue
            d = per.setdefault(f[0], {})
            for kv in f[1:]:
                k, _, v = kv.partition("=")
                try:
                    d.setdefault(k, []).append(float(v))
                except ValueError:
                    pass
    def when(l):
        f = l[len("SENSORS:"):].split(" ", 2)
        return f"{f[0]} ({f[1] if len(f) > 1 else '?'})"
    r.append(f"{len(ls)} samples, {when(ls[0])} to {when(ls[-1])}")
    return r + cards_ranges(per)


def misc_counts(misc):
    r = section("nukes and seeds")
    nuke = misc_lines(misc, "NUKE")
    seed = misc_lines(misc, "SEED")
    # records since 2026-12-06; the old lines (NUKE:SHOOT, SEED:) before
    # (COMPAT(keytext): the startswith counts)
    shots = sum(1 for n in Records.records(nuke, "NUKE")
                if n.get("event") == "shoot")
    shots += sum(1 for l in nuke if l.startswith("NUKE:SHOOT"))
    seeds = list(Records.records(seed, "SEED"))
    bad = sum(1 for s in seeds if s.get("ok") != "yes")
    n = len(seeds) + sum(1 for l in seed if l.startswith("SEED:"))
    r.append(f"nukes shot: {shots}; seeds logged: {n}"
             + (f" ({bad} refused)" if bad else ""))
    return r


def console(out, misc):
    r = section("console highlights")
    for l in reversed(out):
        if l.startswith("zhd:"):
            r.append("last zhd: " + cut(l, 240))
            break
    else:
        r.append("no zhd output in this run")
    for l in out:
        if l.startswith("seeded") or l.startswith("live AER final"):
            r.append(cut(l))
    recs = list(Records.records(misc_lines(misc, "TROUBLE"), "TROUBLE"))
    if any(t.get("what") == "open" for t in recs):
        return r + trouble_records(recs, out)
    # a run before TROUBLE records: grep the console
    # (COMPAT(trouble-grep))
    bad = [l for l in out if is_trouble(l)]
    r.append(f"trouble lines: {len(bad)} (first 25, last 10)")
    return r + first_last(bad)


# what no TROUBLE record can carry: the process dying, or another
# program's output.  Capitals as written, so `error`, `failed` in
# ordinary replies do not count.
CRASH = re.compile(r"FATAL|Aborted|Traceback|Segmentation fault|"
                   r"core dumped|Killed")


def first_last(lines, first=25, last=10):
    """The first `first` and last `last` of lines, cut, '...' between."""
    r = [cut(l.strip()) for l in lines[:first]]
    if len(lines) > first + last:
        r.append("...")
    r.extend(cut(l.strip()) for l in lines[max(first, len(lines) - last):])
    return r


def trouble_records(recs, out):
    """runsum's trouble list from the run's TROUBLE records (since
    2026-12-07), and console lines of crashes no record can hold."""
    bad = [t for t in recs if t.get("what") != "open"]
    kinds = collections.Counter(t.get("what") for t in bad)
    r = [f"trouble records: {len(bad)}"
         + (" (" + ", ".join(f"{k} {n}" for k, n in sorted(kinds.items()))
            + ")" if bad else "")
         + (" (first 25, last 10)" if bad else "")]
    r += first_last([f"{t.get('t')} {t.get('what')}: {t.get('note')}"
                     for t in bad])
    crash = [l for l in out if not l.startswith("{") and CRASH.search(l)]
    r.append(f"crash lines in the console: {len(crash)}")
    return r + first_last(crash, 10, 5)


def tail(out, n=40):
    keep = [l for l in out if l.strip() and not l.startswith("{")
            and not l.startswith("(100)")]
    return section(f"console tail ({n} lines, mark lines removed)") + \
        [cut(l) for l in keep[-n:]]


def grep(outpath, rundir, pat, mx):
    rx = re.compile(pat)
    r = section(f"grep /{pat}/ (max {mx} each)")
    for label, path in (("console", outpath),
                        ("all.mfmk", os.path.join(rundir, "all.mfmk"))):
        hits = []
        try:
            with open(path, "r", errors="replace") as f:
                for l in f:
                    if rx.search(l):
                        hits.append(cut(l.rstrip("\n")))
                        if len(hits) >= mx:
                            break
        except OSError:
            r.append(f"[{label}: not readable]")
            continue
        r.append(f"[{label}: {len(hits)} lines]")
        r.extend(hits)
    return r


# ---- tile logs (tiles/*.mfmk): ONE pass for every section below ----
# A 3.4 h run has ~3 GB of tile logs; reading them once per section (and
# twice for the hub marks, which EWP logs never have) took ~7 min on the
# QB at shutdown (OPEN_ISSUES 'SLOW EXIT').  scan_tiles reads each file
# once and keeps what hub_marks, physics_timing, cache_and_stack and
# bench_timing need; they only format.  A mark is ` .TAG:VALUE` (one per
# line); the value is the rest of the line without `}` and the final `.`.
# BOLTR_TORN:SEQ (T6PhaseLockedLoop.cpp, since 28fd6dc) is the one
# undotted tag: a T6 saw a PHASER bolt whose block was not yet complete
# and waited for the rest (OPEN_ISSUES lost-acks, FOURTH CASE).
# BOLTR_BADSUM:SEQ and BOLTR_SUMOK:SEQ:FAILS (hex, since 2026-12-12):
# the markers were complete but the body's checksum failed, so the T6
# waited; SUMOK when it passed after FAILS failed checks (PHASER.h).
TILE_TAG = re.compile(r" (?:\.(pt|bc|sw|bv|pb|cp|ct|ck|pf|pw|em|ed)|"
                      r"(BOLTR_TORN|BOLTR_BADSUM|BOLTR_SUMOK)):")
PT_WINDOW_SECS = 300            # the physics timing table's time step


class TileScan:
    """What the tile-log sections need, from one read of every file."""

    def __init__(self, window):
        self.window = window
        self.files = 0
        self.hub = {".cp:": [], ".ct:": [], ".ck:": []}  # first per file
        self.pt_tot = {}                        # type -> [events, ticks, insns]
        self.pt_tiles = {}                      # type -> set of paths
        self.pt_per = {}                        # window -> {type: events}
        self.bc = [0, 0, 0, 0, 0]               # COMPAT(bc-hits)
        self.bctiles = set()                    # COMPAT(bc-hits)
        self.bc4 = [0, 0, 0, 0]                 # the 2026-11-28 form
        self.bc4marks = 0
        self.bc4tiles = set()
        self.used = []
        self.head = []
        self.bv = {}                            # `.bv:` value -> marks
        self.pb_runs = {}                       # (name, v) -> [runs, ticks, insns]
        self.pb_order = []
        self.torn = 0                           # BOLTR_TORN marks
        self.torn_tiles = set()
        self.torn_seqs = {}                     # seq value -> marks
        self.badsum = 0                         # BOLTR_BADSUM marks
        self.badsum_tiles = set()
        self.badsum_seqs = {}                   # seq value -> marks
        self.sumok = 0                          # BOLTR_SUMOK marks
        self.sumok_fails = []                   # failed checks per SUMOK
        self.pf = {}                            # `.pf:` value -> marks
        self.pw = {}                            # `.pw:` value -> marks
        self.pf_tiles = set()
        self.prints = []                        # prints.Event, as logged
        self.prints_more = 0                    # ... past PRINTS_KEPT a file
        self.prints_dropped = 0
        self.prints_torn = 0


PRINTS_KEPT = 5000              #< a tile log's events with prints, at most


# The tile logs are read in parallel worker processes when there are many
# (20261212-164059, a 25 h run: one core at ~9 MB/s took most of an hour).
# Each worker scans a run of files into its own TileScan; they are merged
# in file order, so the result is the same as one serial pass (selftest
# checks it).
SCAN_WORKERS_MAX = 16
SCAN_PARALLEL_MIN = 16          #< fewer files than this: scan serially


def scan_tiles(rundir, window=PT_WINDOW_SECS, workers=None):
    import glob
    files = sorted(glob.glob(os.path.join(rundir, "tiles", "*.mfmk")))
    if workers is None:
        workers = min(SCAN_WORKERS_MAX, os.cpu_count() or 1)
    if workers > 1 and len(files) >= SCAN_PARALLEL_MIN:
        try:
            return _scan_parallel(files, window, workers)
        except Exception:
            pass                # no pool here: the serial pass below
    return _scan_files(files, window)


def _scan_parallel(files, window, workers):
    import concurrent.futures
    import multiprocessing
    n = workers * 4                     # runs of files, for load balance
    size = -(-len(files) // n)          # ceil: consecutive runs
    runs = [files[i:i + size] for i in range(0, len(files), size)]
    # spawn, not fork: mfmxctl calls this from a threaded process
    ctx = multiprocessing.get_context("spawn")
    with concurrent.futures.ProcessPoolExecutor(
            max_workers=workers, mp_context=ctx) as pool:
        parts = list(pool.map(_scan_files, runs, [window] * len(runs)))
    s = TileScan(window)                # map keeps order: as one pass
    for part in parts:
        _merge(s, part)
    return s


def _merge(s, t):
    """Add TileScan t into s (both from disjoint sets of files)."""
    s.files += t.files
    for k in s.hub:
        s.hub[k].extend(t.hub[k])
    for k, v in t.pt_tot.items():
        e = s.pt_tot.setdefault(k, [0, 0, 0])
        for i in range(3):
            e[i] += v[i]
    for k, v in t.pt_tiles.items():
        s.pt_tiles.setdefault(k, set()).update(v)
    for w, d in t.pt_per.items():
        sd = s.pt_per.setdefault(w, {})
        for k, v in d.items():
            sd[k] = sd.get(k, 0) + v
    s.bc = [a + b for a, b in zip(s.bc, t.bc)]
    s.bctiles |= t.bctiles
    s.bc4 = [a + b for a, b in zip(s.bc4, t.bc4)]
    s.bc4marks += t.bc4marks
    s.bc4tiles |= t.bc4tiles
    s.used.extend(t.used)
    s.head.extend(t.head)
    for name in t.pb_order:
        if name not in s.pb_order:
            s.pb_order.append(name)
    for k, v in t.pb_runs.items():
        e = s.pb_runs.setdefault(k, [0, 0, 0])
        for i in range(3):
            e[i] += v[i]
    for a, b in ((s.bv, t.bv), (s.torn_seqs, t.torn_seqs),
                 (s.badsum_seqs, t.badsum_seqs), (s.pf, t.pf),
                 (s.pw, t.pw)):
        for k, v in b.items():
            a[k] = a.get(k, 0) + v
    s.torn += t.torn
    s.torn_tiles |= t.torn_tiles
    s.badsum += t.badsum
    s.badsum_tiles |= t.badsum_tiles
    s.sumok += t.sumok
    s.sumok_fails.extend(t.sumok_fails)
    s.pf_tiles |= t.pf_tiles
    s.prints.extend(t.prints)
    s.prints_more += t.prints_more
    s.prints_dropped += t.prints_dropped
    s.prints_torn += t.prints_torn


def _scan_files(files, window):
    import prints
    s = TileScan(window)
    s.files = len(files)
    for path in files:
        first = {}
        now = None
        log = prints.Log(path)
        kept = 0
        try:
            with open(path, "r", errors="replace") as f:
                for l in f:
                    if l.startswith("---"):
                        try:
                            now = float(l.strip().strip("-"))
                        except ValueError:
                            pass
                        continue
                    m = TILE_TAG.search(l)
                    if m is None:
                        continue
                    tag = m.group(1)
                    if tag == "em" or tag == "ed":
                        log.now = now
                        e = log.feed(l)
                        if e is not None:
                            kept += 1
                            if kept <= PRINTS_KEPT:
                                s.prints.append(e)
                            else:
                                s.prints_more += 1
                        continue
                    v = l[m.end():].strip().rstrip("}")
                    if m.group(2) == "BOLTR_BADSUM":
                        v = v.rstrip(".")
                        s.badsum += 1
                        s.badsum_tiles.add(path)
                        s.badsum_seqs[v] = s.badsum_seqs.get(v, 0) + 1
                        continue
                    if m.group(2) == "BOLTR_SUMOK":
                        s.sumok += 1
                        try:
                            s.sumok_fails.append(
                                int(v.rstrip(".").split(":")[1], 16))
                        except (IndexError, ValueError):
                            pass        # torn mark
                        continue
                    if tag is None:
                        v = v.rstrip(".")
                        s.torn += 1
                        s.torn_tiles.add(path)
                        s.torn_seqs[v] = s.torn_seqs.get(v, 0) + 1
                        continue
                    if tag == "cp" or tag == "ct" or tag == "ck":
                        key = "." + tag + ":"
                        if key not in first:
                            first[key] = v.rstrip(".")
                        continue
                    v = v.rstrip(".")
                    if tag == "bv":
                        s.bv[v] = s.bv.get(v, 0) + 1
                    elif tag == "pf" or tag == "pw":
                        d = s.pf if tag == "pf" else s.pw
                        d[v] = d.get(v, 0) + 1
                        if tag == "pf":
                            s.pf_tiles.add(path)
                    elif tag == "pt":
                        _pt(s, path, v, now)
                    elif tag == "pb":
                        _pb(s, v)
                    else:
                        _bcsw(s, path, tag, v)
        except OSError:
            pass
        for key, v in first.items():
            s.hub[key].append(v)
        s.prints_dropped += log.dropped
        s.prints_torn += log.torn + (log.part is not None)
    return s


def _pt(s, path, v, now):
    try:
        t, n, ticks, ins = (int(x, 16) for x in v.split(":"))
    except ValueError:
        return                  # torn mark
    e = s.pt_tot.setdefault(t, [0, 0, 0])
    e[0] += n
    e[1] += ticks
    e[2] += ins
    s.pt_tiles.setdefault(t, set()).add(path)
    if now is not None:
        w = s.pt_per.setdefault(int(now // s.window), {})
        w[t] = w.get(t, 0) + n


def _pb(s, v):
    try:
        name, var, ticks, ins = v.split(":")
        ticks, ins = int(ticks, 16), int(ins, 16)
    except ValueError:
        return                  # torn mark
    if name not in s.pb_order:
        s.pb_order.append(name)
    e = s.pb_runs.setdefault((name, var), [0, 0, 0])
    e[0] += 1
    e[1] += ticks
    e[2] += ins


def _bcsw(s, path, tag, v):
    try:
        xs = [int(x, 16) for x in v.split(":")]
    except ValueError:
        return                  # torn mark
    if tag == "bc" and len(xs) == 5:    # COMPAT(bc-hits)
        s.bc = [a + b for a, b in zip(s.bc, xs)]
        s.bctiles.add(path)
    elif tag == "bc" and len(xs) == 4:
        s.bc4 = [a + b for a, b in zip(s.bc4, xs)]
        s.bc4marks += 1
        s.bc4tiles.add(path)
    elif tag == "sw" and len(xs) == 2:
        s.used.append(xs[0])
        s.head.append(xs[1])


def torn_bolts(s):
    """T6 BOLTR_TORN marks: PHASER bolts seen before their whole block
    had landed (each tile logs a bolt once).  Shown even when zero, since
    zero is the news; runs before 28fd6dc never log it."""
    if not s.files:
        return []
    r = section("torn bolts (T6 BOLTR_TORN and BOLTR_BADSUM marks, "
                "tiles/*.mfmk)")
    if not s.torn:
        r.append(f"markers: none in {s.files} tile logs "
                 "(logged since 28fd6dc)")
    else:
        top = sorted(s.torn_seqs.items(), key=lambda kv: -kv[1])[:8]
        r.append(f"markers: {s.torn} marks on {len(s.torn_tiles)} tiles, "
                 f"{len(s.torn_seqs)} distinct seq values (u8, wraps)")
        r.append("  most tiles per seq: " +
                 ", ".join(f"{v} x{n}" for v, n in top))
    if not s.badsum:
        r.append(f"body checksum: no waits in {s.files} tile logs "
                 "(checked since 2026-12-12)")
    else:
        top = sorted(s.badsum_seqs.items(), key=lambda kv: -kv[1])[:8]
        r.append(f"body checksum: {s.badsum} waits on "
                 f"{len(s.badsum_tiles)} tiles, {len(s.badsum_seqs)} "
                 f"distinct seq values (hex, wraps)")
        r.append("  most tiles per seq: " +
                 ", ".join(f"{v} x{n}" for v, n in top))
        fails = s.sumok_fails
        unresolved = s.badsum - s.sumok
        r.append(f"  resolved {s.sumok}"
                 + (f" (failed checks max {max(fails)}, "
                    f"mean {sum(fails) / len(fails):.0f})" if fails else "")
                 + (f"; {unresolved} never passed in the log"
                    if unresolved > 0 else ""))
    return r


# Physics failures (EWP `.pf:V.` and `.pw:W.`, DECIMAL, from
# srcs/cross/images/ewp/src/Physics.cpp: a FAIL inside an event, the
# event undone and its center erased; a bytecode fault is one, its kind
# named by the FAIL line, EwpPhysEnv::fault).  V = (FAIL code counted
# from DUMMY) << 9 | the center's type; W = file id << 16 | line, the
# file named by the run's build/FileIDs.py.  Each EWP logs its first 8
# failures, then every 1024th, so the counts are marks, not failures.
FAILCODES_H = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "shared",
    "include", "FailCodes.h"))


def fail_names(path=FAILCODES_H):
    """{code counted from DUMMY: name} from FailCodes.h ({} if absent)."""
    names = {}
    try:
        with open(path) as f:
            for l in f:
                m = re.match(r"XX\((\w+)\)", l.strip())
                if m:
                    names[len(names) + 1] = m.group(1)
    except OSError:
        pass
    return names


def file_paths(rundir):
    """{file id: path} from the run's build/FileIDs.py ({} if absent)."""
    p = os.path.join(rundir, "build", "FileIDs.py")
    scope = {}
    try:
        with open(p) as f:
            exec(compile(f.read(), p, "exec"), scope)
    except (OSError, SyntaxError):
        return {}
    return dict(scope.get("PATHS", {}))


def physics_failures(s, rundir, misc):
    """Every `.pf` / `.pw` mark, decoded.  Shown even when there are
    none, since none is the news (Liv 2026-12-10: so a run's tgz says
    whether the tile logs need sending)."""
    if not s.files:
        return []
    r = section("physics failures (EWP .pf/.pw marks, tiles/*.mfmk)")
    if not s.pf and not s.pw:
        return r + [f"none in {s.files} tile logs"]
    fails = fail_names()
    paths = file_paths(rundir)
    names = dict(NATIVE_NAMES)
    names.update(element_names(misc))
    r.append(f"{sum(s.pf.values())} .pf marks on {len(s.pf_tiles)} tiles "
             "(each EWP logs its first 8 failures, then every 1024th)")
    for v, n in sorted(s.pf.items(), key=lambda kv: -kv[1]):
        try:
            x = int(v)
        except ValueError:
            continue                    # torn mark
        code, t = x >> 9, x & 0x1ff
        r.append(f"  .pf:{v} x{n}: FAIL {fails.get(code, code)}, center "
                 f"type {t} ({names.get(t, 'type ' + str(t))})")
    for v, n in sorted(s.pw.items(), key=lambda kv: -kv[1]):
        try:
            x = int(v)
        except ValueError:
            continue
        fid, line = x >> 16, x & 0xffff
        p = paths.get(fid)
        r.append(f"  .pw:{v} x{n}: at {p or 'file ' + str(fid)}:{line}"
                 f"{source_line(p, line)}")
    return r


def physics_prints(s, misc):
    """What the phys printed (EWP `.em` marks; prints.py)."""
    if not s.files:
        return []
    import prints
    r = section("prints (EWP .em marks, tiles/*.mfmk)")
    phys = prints.Phys(prints.phys_path(misc), element_names(misc))
    events = sorted(s.prints, key=lambda e: e.when or 0.0)
    return r + prints.section(events, s.prints_dropped + s.prints_more,
                              s.prints_torn, phys)


TREE = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))


def source_line(path, line):
    """'  <- TEXT' of line `line` of tree file path ("/srcs/..."), or ''.
    (This tree's copy: the run's build may differ.)  For a bytecode
    fault it names the BF_ code (Physics.cpp EwpPhysEnv::fault)."""
    if not path:
        return ""
    try:
        with open(TREE + path, errors="replace") as f:
            for i, l in enumerate(f, 1):
                if i == line:
                    return "  <- " + l.strip()
    except OSError:
        pass
    return ""


# Hub init marks worth seeing in every summary (tiles/*.mfmk): per tag,
# how many hubs logged it and its most common values; for colon-separated
# hex fields also each field's min..max.  .cp = cache policy id, .ct =
# ewsnap live centers per center table (no corner, SE, SW, NW, NE), .ck =
# the ARC clocks a hub read at init, STATUS:AICLK:AXICLK:ARCCLK:LIMIT
# (ERISC_NOTES 9.20; AICLK decoded to MHz below: 800 idle, 1350 busy).
HUB_MARK_TAGS = (".cp:", ".ct:", ".ck:")
HUB_MARK_VALUES = 6


def hub_marks(s):
    r = section("hub marks (first per hub, tiles/*.mfmk)")
    if not s.files:
        return r + ["[no tile logs]"]
    for tag in HUB_MARK_TAGS:
        vals = s.hub[tag]
        if not vals:
            r.append(f"{tag} none of {s.files} tiles")
            continue
        common = {}
        for v in vals:
            common[v] = common.get(v, 0) + 1
        top = sorted(common.items(), key=lambda kv: -kv[1])
        shown = ", ".join(f"{v} x{n}" for v, n in top[:HUB_MARK_VALUES])
        more = "" if len(top) <= HUB_MARK_VALUES else \
            f", +{len(top) - HUB_MARK_VALUES} more"
        r.append(f"{tag} {len(vals)} of {s.files} tiles: {shown}{more}")
        fields = [v.split(":") for v in vals]
        if len(top) > 1 and all(len(f) == len(fields[0]) for f in fields):
            try:
                nums = [[int(x, 16) for x in f] for f in fields]
                rng = [f"{min(c)}..{max(c)}" for c in zip(*nums)]
                r.append(f"{tag} fields (decimal) min..max: "
                         + " ".join(rng))
            except ValueError:
                pass
    mhz = {}
    for v in s.hub[".ck:"]:
        f = v.split(":")
        if len(f) >= 2 and f[0] == "0":
            try:
                m = int(f[1], 16) & 0xffff
            except ValueError:
                continue
            mhz[m] = mhz.get(m, 0) + 1
    if mhz:
        r.append("hub AI clock at init (.ck, MHz): " +
                 ", ".join(f"{m} x{n}" for m, n in sorted(mhz.items())))
    return r


# Physics timing (EWP `.pt:TYPE:EVENTS:TICKS:INSNS.` marks, hex, from
# srcs/cross/images/ewp/src/Physics.cpp): summed over every tile log,
# mean AI clock cycles per event per physics type and bytecode
# instructions per event.  Types are named from the run's ELEMENT
# records (the phys it ran, since 2026-12-07); the native types are
# fixed.  A native type and its bytecode twin give the interpreter's
# overhead; the twin is found by its symbol (its number depends on the
# phys: 16.. since 2026-12-18, 7.. before).
NATIVE_NAMES = {2: "DReg native", 3: "Res native", 4: "FB1 native",
                5: "FB4 native"}
TWINS = ((4, "BF1"), (5, "BF4"), (2, "DR"), (3, "Re"))  # native, symbol
# runs without ELEMENT records: 7, 8 were bfb's bytecode FB1, FB4
# (COMPAT(pt-fixed-names))
OLD_PT_NAMES = {7: "FB1 bytecode", 8: "FB4 bytecode"}
OLD_TWINS = {4: 7, 5: 8}
PT_SLOTS = 4                    # Physics.h: types timed at once per EWP


def element_names(misc):
    """{type: 'SYM Name'} from the run's ELEMENT records ({} if none)."""
    names = {}
    for e in Records.records(misc_lines(misc, "ELEMENT"), "ELEMENT"):
        try:
            t = int(e.get("type"))
        except (KeyError, ValueError):
            continue
        words = [e.get("sym", ""), e.get("name", "")]
        names[t] = " ".join(w for w in words if w) or f"type {t}"
    return names


def twins(elements):
    """{native type: its bytecode twin's type}, by symbol from the
    ELEMENT names ('SYM Name'); with no records, the old fixed 7, 8."""
    if not elements:
        return dict(OLD_TWINS)
    by_sym = {v.split()[0]: t for t, v in elements.items() if v.split()}
    return {nat: by_sym[sym] for nat, sym in TWINS if sym in by_sym}


def physics_timing(s, misc):
    """The physics timing section, plus a table of timed events per type
    per s.window seconds of run time (from the `---SECS---` host time
    lines in each tile log), so a contest between types (e.g. 5 vs 8 in
    rounds after whole-grid nukes) can be read window by window."""
    tot, tiles, per, window = s.pt_tot, s.pt_tiles, s.pt_per, s.window
    if not tot:
        return []
    names = dict(NATIVE_NAMES)
    elements = element_names(misc)
    names.update(elements or OLD_PT_NAMES)
    r = section("physics timing (EWP .pt marks, AI clock cycles per event)")
    timed = [t for t in sorted(tot) if tot[t][0]]
    for t in timed:
        n, ticks, ins = tot[t]
        name = names.get(t, f"type {t}")
        extra = f", {ins / n:.1f} bytecode insns/event" if ins else ""
        r.append(f"type {t} ({name}): {n} events on {len(tiles[t])} tiles, "
                 f"{ticks / n:.0f} cycles/event{extra}")
    if len(timed) > PT_SLOTS:
        r.append(f"({len(timed)} types, {PT_SLOTS} timing slots per EWP: "
                 "event counts are a sample; cycles/event stay means)")
    # native vs its bytecode twin, the twin found by its symbol (another
    # phys's first elements are not bfb's)
    twin = twins(elements)
    for nat, _sym in TWINS:
        byt = twin.get(nat)
        if byt is None:
            continue
        if nat in tot and byt in tot and tot[nat][0] and tot[byt][0]:
            a = tot[nat][1] / tot[nat][0]
            b = tot[byt][1] / tot[byt][0]
            r.append(f"bytecode / native, {NATIVE_NAMES[nat].split()[0]}: "
                     f"{b / a:.2f}x")
    if per:
        types = sorted({t for w in per.values() for t in w})
        fb4 = twin.get(5)
        contest = fb4 is not None and 5 in types and fb4 in types
        r.append(f"timed events per {window} s window (millions"
                 + (f"; share = {fb4} / (5+{fb4}), bytecode FB4's part of "
                    "all FB4" if contest else "") + "):")
        r.append("  window s     " + "".join(f"{t:>9d}" for t in types)
                 + ("    share" if contest else ""))
        for k in sorted(per):
            w = per[k]
            five, eight = w.get(5, 0), w.get(fb4, 0)
            share = (f"{eight / (five + eight):9.2f}"
                     if contest and five + eight else "")
            r.append(f"  {k * window:5d}-{(k + 1) * window:<5d} "
                     + "".join(f"{w.get(t, 0) / 1e6:9.1f}" for t in types)
                     + share)
    return r


def host_colors(misc):
    """The host's getColor at the end of the run: the COLORS record the
    shutdown writes (Machine.colors_record, since 2026-12-08)."""
    recs = list(Records.records(misc_lines(misc, "COLORS"), "COLORS"))
    if not recs:
        return []
    c = recs[-1]
    r = section("host getColor (COLORS record at shutdown)")
    try:
        calls = int(c.get("calls"))
        hits = int(c.get("hits"))
    except (KeyError, ValueError):
        return r + [c.text]
    pct = 100.0 * hits / calls if calls else 0.0
    r.append(f"selector {c.get('selector', '?')}: {calls} calls, "
             f"{pct:.1f}% cache hits, faults {c.get('faults', '?')}")
    r.append(f"runs {c.get('runs', '?')} (cold {c.get('cold', '?')}, "
             f"collision {c.get('collision', '?')}, raced "
             f"{c.get('raced', '?')}), {c.get('perrun', '?')} per run, "
             f"{c.get('inruns', '?')} in runs")
    return r


def link_fec(misc):
    """Each eth-seam link end's FEC counts at bring-up and before the
    shutdown (LINKFEC records, machine_seams.link_fec_records; Liv
    2026-12-11): a link taking uncorrectable errors shows here by name,
    run after run, before it fails a smoke test.  Corrected counts are
    FEC at work, normal; uncorrected ones are frames lost."""
    recs = list(Records.records(misc_lines(misc, "LINKFEC"), "LINKFEC"))
    if not recs:
        return []
    ends = {}
    for rec in recs:
        key = (rec.get("chip", "?"), rec.get("eth", "?"))
        ends.setdefault(key, {})[rec.get("tag", "?")] = rec

    def num(rec, k):
        try:
            return int(rec.get(k)) if rec is not None else None
        except (KeyError, ValueError):
            return None

    r = section("eth links (LINKFEC: FEC counts per link end, at bring-up "
                "and before shutdown)")
    sick, du_all, dc_all = [], 0, 0
    for (chip, eth), tags in sorted(ends.items()):
        up, down = tags.get("up"), tags.get("down")
        u0, u1 = num(up, "fecu"), num(down, "fecu")
        c0, c1 = num(up, "fecc"), num(down, "fecc")
        r0, r1 = num(up, "retrain"), num(down, "retrain")
        if u0 is not None and u1 is not None:
            du_all += max(u1 - u0, 0)
        if c0 is not None and c1 is not None:
            dc_all += max(c1 - c0, 0)
        worst = max(v for v in (u0, u1, 0) if v is not None)
        retrained = r0 is not None and r1 is not None and r1 > r0
        if worst or retrained:
            peer = (down or up).get("peer", "?")
            sick.append((worst, f"  {chip}:eth{eth} (link to {peer}): "
                         f"uncorrected {u0 if u0 is not None else '-'} -> "
                         f"{u1 if u1 is not None else '-'}, corrected "
                         f"{c0 if c0 is not None else '-'} -> "
                         f"{c1 if c1 is not None else '-'}, retrain "
                         f"{r0 if r0 is not None else '-'} -> "
                         f"{r1 if r1 is not None else '-'}"))
    r.append(f"{len(ends)} link ends; during the run: {du_all} uncorrected, "
             f"{dc_all} corrected (FEC at work)")
    if not sick:
        r.append("no uncorrected FEC errors and no retraining on any link end")
    for _w, line in sorted(sick, key=lambda s: -s[0]):
        r.append(line)
    return r


def host_census(misc):
    """The census over the run: CENSUS records (one a minute, and the
    final one at shutdown; census.py, since 2026-12-09), about 12 of
    them, each as the overlay draws it (occupancy down, top 6)."""
    import census
    recs = list(Records.records(misc_lines(misc, "CENSUS"), "CENSUS"))
    if not recs:
        return []
    c = census.Census()
    types = []
    for e in Records.records(misc_lines(misc, "ELEMENT"), "ELEMENT"):
        try:
            types.append((int(e.get("type")), e.get("sym", ""),
                          e.get("name", "")))
        except (KeyError, ValueError):
            continue
    c.set_types(types)
    r = section("census (CENSUS records: % of sites, count, element)")
    n = len(recs)
    pick = recs if n <= 12 else [recs[i * (n - 1) // 11] for i in range(12)]
    for rec in pick:
        try:
            counts = census.parse_types(rec.get("types", ""))
        except ValueError:
            counts = {}
        sites = sum(counts.values())
        if not sites:
            r.append(rec.text)
            continue
        occ = sites - counts.get(0, 0)
        tag = " FINAL" if rec.get("tag", "") == "final" else ""
        r.append(f"{rec.get('t', '?')}{tag}: occupied "
                 f"{100.0 * occ / sites:.1f}%;  "
                 + ";  ".join(c.lines(counts, limit=6)))
    last = recs[-1]
    if last.has("scanmax"):
        r.append(f"host scan (QuietBox census, once a second): last "
                 f"{last.get('scan')}, worst {last.get('scanmax')}")
    return r


def cache_and_stack(s):
    """EWP chunk cache marks (ByteCache.h), hex, every 100,000 events
    per EWP: since 2026-11-28 `.bc:MISSES:SCANS:REFRESHES:BYTES.` (no
    hit count: a hint hit counts nothing), before that
    `.bc:HITS:MISSES:SCANS:REFRESHES:BYTES.` (before 2026-11-27 the third
    field was TOOBIG); and `.sw:USED:HEADROOM.` (hart B stack): cache
    totals and the worst stack seen."""
    bc, bctiles, bc4, bc4marks, bc4tiles = (s.bc, s.bctiles, s.bc4,
                                            s.bc4marks, s.bc4tiles)
    used, head, bv = s.used, s.head, s.bv
    if not bctiles and not bc4tiles and not used and not bv:
        return []
    r = section("code cache and hart B stack (EWP .bc and .sw marks)")
    if bctiles:                         # COMPAT(bc-hits)
        uses = bc[0] + bc[1]
        r.append(f"code cache: {uses} uses on {len(bctiles)} tiles; hits "
                 f"{bc[0] / max(uses, 1):.4%}, misses {bc[1]}, hits "
                 f"outside the MRU slot {bc[2]}, refreshes {bc[3]}, bytes "
                 f"copied {bc[4]}")
    if bc4tiles:
        ev = bc4marks * 100000
        r.append(f"code cache: {bc4marks} marks on {len(bc4tiles)} tiles "
                 f"(~{ev} events); misses {bc4[0]} "
                 f"({bc4[0] * 1e6 / max(ev, 1):.2f} per million events), "
                 f"hint misses found by scan {bc4[1]} "
                 f"({bc4[1] * 1e6 / max(ev, 1):.2f} per million), "
                 f"refreshes {bc4[2]}, bytes copied {bc4[3]}")
    if bv:
        r.append("BCP opens (.bv TRIED:OPEN:BENCH:TYPES:LOADED:SUM, hex; "
                 "0 = opened; LOADED 1 = physics from the host, SUM its "
                 "checksum; before 2026-11-28 step 3 the first four "
                 "only): " +
                 ", ".join(f"{v} x{n}" for v, n in
                           sorted(bv.items(), key=lambda kv: -kv[1])[:6]))
    if used:
        r.append(f"stack: high-water max {max(used)} bytes (median "
                 f"{sorted(used)[len(used) // 2]}), headroom min "
                 f"{min(head)} bytes, {len(used)} marks")
    return r


# BytePhys microbenchmark (EWP `.pb:NAME:V:TICKS:INSNS.` marks, TICKS and
# INSNS hex, from ewp/src/Physics.cpp runBench; programs from
# physics/bcpasm/benchgen.py).  V: L = program in L1 (as real physics
# runs), F = copied into fast RAM, N = a native load probe (INSNS = loads).
def bench_timing(s):
    runs, order = s.pb_runs, s.pb_order
    if not runs:
        return []
    r = section("bytecode microbenchmark (EWP .pb marks, AI clock cycles)")
    r.append("per pattern insn = (cycles - base cycles) / (insns - base "
             "insns); L = code in L1, F = in fast RAM")
    r.append(f"  {'bench':8s} {'runs':>5s} {'insns':>6s} {'L cyc':>8s} "
             f"{'F cyc':>8s} {'L/insn':>7s} {'F/insn':>7s}")

    def mean(name, var):
        e = runs.get((name, var))
        return (e[1] / e[0], e[2] / e[0], e[0]) if e else None

    bl, bf = mean("base", "L"), mean("base", "F")
    for name in order:
        lv, fv = mean(name, "L"), mean(name, "F")
        if lv is None:
            continue

        def per(x, b):
            if x is None or b is None:
                return "--"
            if name == "base":
                return f"{x[0] / x[1]:.1f}"
            return f"{(x[0] - b[0]) / (x[1] - b[1]):.1f}" \
                if x[1] > b[1] else "--"
        r.append(f"  {name:8s} {lv[2]:5d} {lv[1]:6.0f} {lv[0]:8.0f} "
                 f"{fv[0] if fv else 0:8.0f} {per(lv, bl):>7s} "
                 f"{per(fv, bf):>7s}")
    for name in order:
        nv = mean(name, "N")
        if nv:
            r.append(f"  probe {name}: {nv[0] / nv[1]:.1f} cycles per "
                     f"byte load (loop included), {nv[2]} runs")
    return r


# What a lamer's slowscan said about why it is stuck: STUCK? per hart,
# the BHANG! assert and its operands, the init sequencer's ded marks
# and hart masks, a FAIL, physics failure marks, and backtrace words
# that name a function.
LAMER_RX = re.compile(r"STUCK\?|BHANG|ded(When|What)|CALR0|FAIL|"
                      r"\(u32\) ?(memask|whomask|ps\.)|"
                      r"\.p[fw]:|!sp\[\d+\] = \S+ \{")
LAMER_MAX_LINES = 40            #< per lamer hub
LAMER_MAX_HUBS = 8


def parse_ints(s):
    """'1-3,7' -> [1, 2, 3, 7]; None if not that form (e.g. '?')."""
    xs = []
    for part in s.split(","):
        a, _, b = part.partition("-")
        if not a.isdigit() or (b and not b.isdigit()):
            return None
        xs.extend(range(int(a), int(b or a) + 1))
    return xs


def lamer_tags(misc):
    """[(chip, tlbi, tag)] of the hubs the timed-out bolts named, in
    order, from misc/mfmxctl-BOLT.mfmk and misc/PKTS.txt."""
    tags = {}
    for l in read_lines(os.path.join(misc, "PKTS.txt")):
        m = re.match(r"TILE chip=(\d+) tlbi=(\d+) .*tag=(\S+)", l)
        if m:
            tags[(int(m.group(1)), int(m.group(2)))] = m.group(3)
    named = [(b.get("chip")[2:], b.get("tlbis"))
             for b in bolt_records(misc, "lamers")]
    if not named and not bolt_records(misc, "done"):
        # COMPAT(keytext): runs before the BOLT records: the DONE ...
        # TIMEOUT lines
        for l in misc_lines(misc, "BOLT"):
            if l.startswith("BOLT:DONE") and "TIMEOUT" in l:
                named += re.findall(r"bh(\d+):\d+ acked, lamers (\S+)", l)
    seen = []
    for chip, tlbis in named:
        for t in parse_ints(tlbis) or []:
            k = (int(chip), t)
            if k not in [s[:2] for s in seen]:
                seen.append(k + (tags.get(k, f"bh{k[0]}:tlbi{t}"),))
    return seen


def lamer_failures(rundir, misc):
    """Why the hubs a timed-out bolt named are stuck, from their slowscan
    lines in the full all.mfmk (the bundle keeps only its tail).  A
    slowscan's HostBlock dump sits between `TAG[...]<<<` and `>>>TAG[`
    and its lines do not carry the tag, so lines are taken by block."""
    lam = lamer_tags(misc)
    if not lam:
        return []
    r = section("lamers (hubs that missed a bolt: slowscan evidence)")
    path = os.path.join(rundir, "all.mfmk")
    want = {tag: [] for (_c, _t, tag) in lam[:LAMER_MAX_HUBS]}
    seen = {tag: set() for tag in want}
    inside = None
    try:
        with open(path, "r", errors="replace") as f:
            for l in f:
                l = l.rstrip("\n")
                for tag in want:
                    if tag + "[" in l and "<<<" in l:
                        inside = tag
                    elif ">>>" + tag + "[" in l:
                        inside = None
                hit = inside
                if hit is None:
                    for tag in want:
                        if tag in l:
                            hit = tag
                            break
                if hit is None or not LAMER_RX.search(l):
                    continue
                # one copy of each distinct line (scans repeat them)
                key = re.sub(r"^\S+:\d+: [0-9.]+ ", "", l)
                if key in seen[hit] or len(want[hit]) >= LAMER_MAX_LINES:
                    continue
                seen[hit].add(key)
                want[hit].append(cut(l))
    except OSError:
        return r + ["[all.mfmk not readable]"]
    for c, t, tag in lam[:LAMER_MAX_HUBS]:
        r.append(f"[bh{c} tlbi {t} = {tag}: {len(want[tag])} lines]")
        r.extend(want[tag] or ["(no slowscan evidence in all.mfmk)"])
    if len(lam) > LAMER_MAX_HUBS:
        r.append(f"(and {len(lam) - LAMER_MAX_HUBS} more lamers)")
    return r


NOTCH_SIDES = (4, 8, 12, 16, 20, 24, 28)


def notches(misc):
    """Corner notches logged by `notch on` (notchwatch.py), with the
    control points (hub edge midpoints and centers) side by side: per
    kind, notches per point by size, so an excess at corners stands out.
    Nothing if never turned on."""
    lines = misc_lines(misc, "NOTCH")
    npts = {"corner": 117}              # COMPAT(notch-controls)
    points = list(Records.records(lines, "NOTCHPOINTS"))
    for p in points:
        npts = {k: int(p.num(k)) for k in p.fields}
    # rows: (kind, quad, side, line to show)
    rows = [(n.get("kind"), n.get("quad"), int(n.num("side")),
             notch_line(n)) for n in Records.records(lines, "NOTCH")]
    # COMPAT(keytext): runs before the NOTCH records (2026-12-06)
    for l in lines:
        m = re.search(r"NOTCHPOINTS:? (.*)", l)
        if m and not l.startswith("{"):
            w = m.group(1).split()
            npts = {w[i]: int(w[i + 1]) for i in range(0, len(w) - 1, 2)}
    rx = re.compile(r"NOTCH (?:scy \d+ )?(corner|edge|center) \(\d+,\d+\) "
                    r"(NW|NE|SW|SE) (\d+)x\d+ ")
    for l in lines:
        m = rx.search(l) if not l.startswith("{") else None
        if m:
            rows.append((m.group(1), m.group(2), int(m.group(3)), l))
    if not rows and not points and \
            not any("NOTCHPOINTS" in l for l in lines):
        return []
    r = section("corner notches (notch on; OPEN_ISSUES 'CORNER NOTCHES')")
    r.append("notches per point by largest empty side (count in "
             "parentheses); corner = the suspect, edge and center = "
             "FB background")
    r.append(f"  {'kind':7s} {'points':>6s} "
             + " ".join(f"{s_:>11d}" for s_ in NOTCH_SIDES)
             + f" {'all':>11s}")
    for kd in ("corner", "edge", "center"):
        if kd not in npts:
            continue
        p = max(npts[kd], 1)
        cnt = {s_: 0 for s_ in NOTCH_SIDES}
        for (k, _q, side, _l) in rows:
            if k == kd and side in cnt:
                cnt[side] += 1
        tot = sum(cnt.values())
        r.append(f"  {kd:7s} {npts[kd]:6d} "
                 + " ".join(f"{cnt[s_] / p:5.2f}({cnt[s_]:4d})"
                            for s_ in NOTCH_SIDES)
                 + f" {tot / p:5.2f}({tot:4d})")
    corner = [x for x in rows if x[0] == "corner"]
    quads = {}
    for (_k, q, _s, _l) in corner:
        quads[q] = quads.get(q, 0) + 1
    r.append("corner notches by square: "
             + ", ".join(f"{k}: {v}" for k, v in sorted(quads.items())))
    big = [x[3] for x in corner if x[2] >= 20]
    r.append(f"corner notches of side 20 or more: {len(big)} (first 12)")
    r.extend(cut(l) for l in big[:12])
    return r


def notch_line(n):
    """A NOTCH record in notchwatch.describe's words, for the list."""
    pct = lambda k: f"{round(n.num(k) * 100)}%"
    scy = f"scy {n.get('scy')} " if n.has("scy") else ""
    own = f" owner {n.get('owner')}" if n.has("owner") else ""
    return (f"{n.get('t', '')} NOTCH {scy}{n.get('kind')} ({n.get('x')},"
            f"{n.get('y')}) {n.get('quad')} {n.get('side')}x{n.get('side')}"
            f" fill {pct('before')} -> {pct('fill')}, outside band "
            f"{pct('outside')}; who {n.get('px')} {n.get('py')}{own}")


def summarize(out, rundir, cmdline=None, elapsed=None, pat=None, mx=60,
              outpath=None, timing=None):
    """The summary as a list of lines.  out: console lines.  timing, if
    given, is a dict that gets 'tiles': seconds spent on the tile logs."""
    misc = os.path.join(rundir, "misc")
    t0 = time.monotonic()
    tiles = scan_tiles(rundir)      # one pass over the tile logs
    if timing is not None:
        timing["tiles"] = time.monotonic() - t0
    lines = [f"runsum of {os.path.basename(rundir.rstrip('/'))}"]
    for part in (head_info(out, cmdline, elapsed), bolts(misc),
                 torn_bolts(tiles),
                 lamer_failures(rundir, misc), feed(misc),
                 aer(misc), cards(misc), link_fec(misc), misc_counts(misc),
                 notches(misc),
                 hub_marks(tiles), host_aiclk(rundir),
                 physics_timing(tiles, misc),
                 physics_failures(tiles, rundir, misc),
                 physics_prints(tiles, misc), host_colors(misc),
                 host_census(misc),
                 cache_and_stack(tiles),
                 bench_timing(tiles),
                 console(out, misc), tail(out)):
        lines.extend(part)
    if pat:
        lines.extend(grep(outpath, rundir, pat, mx))
    return lines


MARKS_TAIL_BYTES = 2 << 20      #< how much of the end of all.mfmk to bundle


def write_bundle(rundir, out, cmdline=None, elapsed=None, limit=8 << 20):
    """Write rundir/runsum.txt and rundir/send-<rundir name>.tgz (runsum.txt, console.txt
    without mark lines, the last 2 MB of all.mfmk as all-tail.mfmk,
    every misc/*.txt and *.mfmk up to `limit` bytes, and build/
    (FileIDs.py)).  Returns
    a one-line report."""
    misc = os.path.join(rundir, "misc")
    if not os.path.isdir(misc):
        return "run summary skipped: no misc directory"
    sumpath = os.path.join(rundir, "runsum.txt")
    wall0, t0, timing = time.time(), time.monotonic(), {}
    lines = summarize(out, rundir, cmdline, elapsed, timing=timing)
    # The summary's own share of the shutdown delay.  (elapsed, from
    # mfmxctl, runs from mfmxctl's start to the start of this.)
    lines += section("runsum timing")
    when = time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime(wall0))
    lines.append(f"started {when}, took {time.monotonic() - t0:.1f} s "
                 f"(tile logs {timing.get('tiles', 0.0):.1f} s)")
    with open(sumpath, "w") as f:
        f.write("\n".join(lines) + "\n")
    conpath = os.path.join(rundir, "console.txt")
    with open(conpath, "w") as f:
        f.write("\n".join(l for l in out if not l.startswith("{")) + "\n")
    # named for the run, so bundles from many runs can sit in one directory
    tgz = os.path.join(rundir, "send-"
                       + os.path.basename(rundir.rstrip("/")) + ".tgz")
    with tarfile.open(tgz, "w:gz") as t:
        t.add(sumpath, arcname="runsum.txt")
        t.add(conpath, arcname="console.txt")
        marks = os.path.join(rundir, "all.mfmk")     # the END of the marks
        if os.path.isfile(marks):
            # .mfmk last, so mfmx-log-jumpr-12.el opens it in its mode
            tailpath = os.path.join(rundir, "all-tail.mfmk")
            with open(marks, "rb") as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - MARKS_TAIL_BYTES))
                data = f.read()
            data = data[data.find(b"\n") + 1:]      # whole lines only
            with open(tailpath, "wb") as f:
                f.write(data)
            t.add(tailpath, arcname="all-tail.mfmk")
        for n in sorted(os.listdir(misc)):
            p = os.path.join(misc, n)
            if (n.endswith((".txt", ".mfmk"))
                    and os.path.getsize(p) <= limit):
                t.add(p, arcname="misc/" + n)
        # the build's file id table, to decode FID:LINE (docs/MARKS.md)
        build = os.path.join(rundir, "build")
        if os.path.isdir(build):
            for n in sorted(os.listdir(build)):
                p = os.path.join(build, n)
                if os.path.isfile(p) and os.path.getsize(p) <= limit:
                    t.add(p, arcname="build/" + n)
    return (f"run summary: {sumpath}; send {tgz} "
            f"({os.path.getsize(tgz) / 1024:.0f} KB; "
            f"{time.monotonic() - t0:.1f} s in all)")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out", help="NAME.out console capture")
    ap.add_argument("rundir", help="MFMX-YYYYMMDD-HHMMSS directory")
    ap.add_argument("dest", nargs="?", help="output file (default NAME.sum)")
    ap.add_argument("--grep", metavar="REGEX")
    ap.add_argument("--max", type=int, default=60)
    ap.add_argument("--bundle", action="store_true",
                    help="write runsum.txt and send-<RUNDIR>.tgz in the run directory")
    a = ap.parse_args(argv)
    if not os.path.isdir(os.path.join(a.rundir, "misc")):
        sys.exit(f"runsum: no {a.rundir}/misc")
    out = read_lines(a.out)
    if a.bundle:
        print(write_bundle(a.rundir, out))
        return 0
    lines = summarize(out, a.rundir, pat=a.grep, mx=a.max, outpath=a.out)
    dest = a.dest or re.sub(r"(\.out)?$", ".sum", a.out, count=1)
    with open(dest, "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"{dest}: {os.path.getsize(dest)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
