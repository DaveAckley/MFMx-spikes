#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""census_test.py -- native test of the live census's logic (EWD
census.py, Liv 2026-12-09): the 4-character counts and 3-character
percents (truncated, never rounded), the symbols (Empty is '___'), the
three sorts both ways, the max lines with the rest folded into the last,
and the CENSUS record's fields; and the scan thread (census.Scanner):
scans on its own, take() the newest, paused while off, stop() waits out
a scan in progress, a failing scan ends it.  No hardware.
Run: python3 census_test.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "srcs", "host", "python", "EWD"))
import census     # noqa: E402

bad = 0
checks = 0


def check(ok, what):
    global bad, checks
    checks += 1
    if not ok:
        bad += 1
        print(f"FAIL {what}")


def eq(got, want, what):
    check(got == want, f"{what}: got {got!r}, want {want!r}")


# counts: 4 characters, truncated
for v, want in ((0, "  0 "), (7, "  7 "), (999, "999 "), (1000, "1.0K"),
                (1234, "1.2K"), (1999, "1.9K"), (9999, "9.9K"),
                (10000, " 10K"), (12345, " 12K"), (999999, "999K"),
                (1000000, "1.0M"), (2071440, "2.0M"), (999999999, "999M"),
                (10**9, "1.0G"), (123 * 10**12, "123T"), (5 * 10**15, "5.0P"),
                (2**64 - 1, " 18E")):
    eq(census.fmt_count(v), want, f"count {v}")
    eq(len(census.fmt_count(v)), 4, f"count {v} is 4 wide")

# percents: 3 characters, truncated; 100 only when it is every site
for c, s, want in ((0, 100, " 0%"), (9, 100, " 9%"), (99, 1000, " 9%"),
                   (10, 100, "10%"), (999, 1000, "99%"), (1, 1, "all"),
                   (2071439, 2071440, "99%"), (5, 0, " 0%")):
    eq(census.fmt_pct(c, s), want, f"pct {c}/{s}")

c = census.Census()
c.set_types([(7, "Gr", "Grass"), (9, None, "DReg"), (10, "", "Res"),
             (8, None, None)])
eq(c.symbol(0), "___", "Empty's symbol")
eq(c.symbol(7), "Gr", "a symbol")
eq(c.symbol(9), "DRe", "no symbol: the name's first 3")
eq(c.symbol(31), "31", "an unknown type: its number")
eq(c.name(0), "Empty", "Empty's name")

counts = {0: 600, 7: 300, 9: 60, 10: 30, 31: 10}    # 1000 sites
eq(c.lines(counts), ["60% 600  ___", "30% 300  Gr", " 6%  60  DRe",
                     " 3%  30  Res", " 1%  10  31"],
   "default: occupancy, descending")
c.set_sort("occupancy", "up")
eq([l[-3:].strip() for l in c.lines(counts)],
   ["31", "Res", "DRe", "Gr", "___"], "occupancy ascending")
c.set_sort("type")
eq(c.order, "up", "type sorts ascending by default")
eq([l[-3:].strip() for l in c.lines(counts)],
   ["___", "Gr", "DRe", "Res", "31"], "type ascending")
c.set_sort("type", "down")
eq([l[-3:].strip() for l in c.lines(counts)],
   ["31", "Res", "DRe", "Gr", "___"], "type descending")
c.set_sort("name")      # DReg, Empty, Grass, Res, type 31
eq([l[-3:].strip() for l in c.lines(counts)],
   ["DRe", "___", "Gr", "Res", "31"], "name ascending")
c.set_sort("name", "down")
eq([l[-3:].strip() for l in c.lines(counts)],
   ["31", "Res", "Gr", "___", "DRe"], "name descending")
c.set_sort("occupancy")
eq(c.order, "down", "occupancy sorts descending by default")

# ties: by type number
eq([t for t, _ in c.rows({7: 5, 0: 5, 9: 5})], [0, 7, 9],
   "ties go by type number")

# max lines: the first max - 1, then the rest
c.set_max(3)
eq(c.lines(counts), ["60% 600  ___", "30% 300  Gr", "10% 100  +3"],
   "max 3: two elements and the rest of three")
c.set_max(5)
eq(len(c.lines(counts)), 5, "max 5: all five fit, no rest line")
c.set_max(1)
eq(c.lines(counts), ["all 1.0K +5"], "max 1: everything is the rest")
for n in (0, census.MAX_LINES + 1):
    try:
        c.set_max(n)
        check(False, f"max {n} refused")
    except ValueError:
        check(True, f"max {n} refused")
for args in (("size",), ("type", "sideways")):
    try:
        c.set_sort(*args)
        check(False, f"sort {args} refused")
    except ValueError:
        check(True, f"sort {args} refused")

# a big grid: 1918 x 1080 sites
c.set_max(census.DEFAULT_MAX)
big = {0: 760000, 7: 2071440 - 760000}
eq(c.lines(big), ["63% 1.3M Gr", "36% 760K ___"], "the whole grid")
eq(c.lines({7: 2071440}), ["all 2.0M Gr"], "every site one element")

# the record and back
f = dict(c.record_fields(counts))
eq((f["sites"], f["occupied"], f["types"]),
   (1000, 400, "0:600,7:300,9:60,10:30,31:10"), "CENSUS record fields")
eq(census.parse_types(f["types"]), counts, "types field parses back")
check("400 occupied (40.00%)" in c.report(counts) and
      "Grass (type 7)" in c.report(counts), "the command's report")
check("no census yet" in census.Census().report(), "report before boot")

# the scan thread (census.Scanner, 2026-12-09): a fake scan that counts
# its calls and can be slow, paused or made to fail
import threading  # noqa: E402
import time  # noqa: E402

calls = []
state = {"on": True, "slow": 0.0, "fail": False}
inscan = threading.Event()


def fake_scan():
    inscan.set()
    if state["slow"]:
        time.sleep(state["slow"])
    if state["fail"]:
        raise RuntimeError("grid gone")
    calls.append(time.monotonic())
    inscan.clear()
    return {0: 900 - len(calls), 7: 100 + len(calls)}


def wait_for(cond, secs=3.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


sc = census.Scanner(fake_scan, enabled=lambda: state["on"], every=0.05)
check(sc.take() is None and not sc.running(), "nothing before start")
sc.start()
check(wait_for(lambda: len(calls) >= 3), "it scans on its own thread")
got = sc.take()
check(got is not None and got[0][0] + got[0][7] == 1000
      and got[1] >= 0.0, f"take(): the counts and the ms ({got})")
n = len(calls)
check(got[0][7] >= 100 + n - 1, "take() gives the newest scan")
state["on"] = False                     # `census off`: no scans
time.sleep(0.1)
sc.take()
check(sc.take() is None, "a take empties it (no scan in between)")
n = len(calls)
time.sleep(0.25)
check(len(calls) == n, f"enabled() False: no scans ({len(calls) - n})")
state["on"] = True
check(wait_for(lambda: len(calls) > n), "enabled again: scanning again")
# stop() waits out a scan in progress (the QuietBox must not go mid-scan)
state["slow"] = 0.4
check(wait_for(inscan.is_set), "a slow scan under way")
t0 = time.monotonic()
ended = sc.stop()
check(ended and not sc.running() and not inscan.is_set(),
      "stop() returns after the scan in progress finished")
check(time.monotonic() - t0 < 2.0, "and promptly")
n = len(calls)
time.sleep(0.2)
check(len(calls) == n, "no scan after stop()")
# a failing scan ends the thread, its error kept for the frame thread
state.update(slow=0.0, fail=True)
sc2 = census.Scanner(fake_scan, every=0.05).start()
check(wait_for(lambda: not sc2.running()) and
      isinstance(sc2.error, RuntimeError) and sc2.take() is None,
      f"a scan that raises: thread ends, error kept ({sc2.error!r})")
check(census.Scanner(fake_scan).stop(), "stop() before start() is fine")

print(f"census_test: {checks - bad}/{checks} checks passed")
sys.exit(1 if bad else 0)
