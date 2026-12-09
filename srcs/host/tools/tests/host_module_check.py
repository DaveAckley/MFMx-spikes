#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""host_module_check.py -- the REAL host module (MFMx, built by
host_build_test.sh), no hardware: it imports, its QuietBox comes up
unbooted, and the C++ census of that QuietBox's grid copy counts every
one of the 1918 x 1080 sites as Empty (QuietBox::census, 2026-12-09),
without holding the GIL (another Python thread runs during a scan).
Run: python3 host_module_check.py DIR_WITH_THE_MODULE
"""
import sys
import threading
import time

sys.path.insert(0, sys.argv[1])
import MFMx     # noqa: E402

bad = 0
checks = 0


def check(ok, what):
    global bad, checks
    checks += 1
    if not ok:
        bad += 1
        print(f"FAIL {what}")


qb = MFMx.QuietBox.get()
for name in ("census", "colorStats", "setColorSelector", "describeColors"):
    check(hasattr(qb, name), f"QuietBox has {name}")
c = dict(qb.census())
check(c == {0: 1918 * 1080}, f"an unbooted grid is all Empty: {c}")


# The census releases the GIL (run 20261209-065120: ~60 ms on the QB,
# and holding the GIL stalled the feed's pacer).  A worker thread scans
# back to back while this thread spins: if a scan held the GIL, this
# thread's longest stall would be about a whole scan.
def gil_stall():
    t0 = time.perf_counter()
    qb.census()
    scan = time.perf_counter() - t0
    done = threading.Event()

    def worker():
        end = time.perf_counter() + max(0.3, 20 * scan)
        while time.perf_counter() < end:
            qb.census()
        done.set()

    threading.Thread(target=worker, daemon=True).start()
    last, worst = time.perf_counter(), 0.0
    while not done.is_set():
        now = time.perf_counter()
        worst = max(worst, now - last)
        last = now
    return scan, worst


scan, worst = gil_stall()
print(f"  census {scan * 1000:.2f} ms; the other thread's longest stall "
      f"while it ran {worst * 1000:.2f} ms")
check(worst < 0.5 * scan or scan < 0.001,
      f"census releases the GIL: stall {worst * 1000:.2f} ms vs a scan's "
      f"{scan * 1000:.2f} ms")
st = dict(qb.colorStats())
check(st.get("calls") == 0, f"no getColor calls yet: {st}")
qb.shutdown()
print(f"host_module_check: {checks - bad}/{checks} checks passed "
      f"(the real MFMx module)")
sys.exit(1 if bad else 0)
