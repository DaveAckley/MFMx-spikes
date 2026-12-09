#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""host_module_check.py -- the REAL host module (MFMx, built by
host_build_test.sh), no hardware: it imports, its QuietBox comes up
unbooted, and the C++ census of that QuietBox's grid copy counts every
one of the 1918 x 1080 sites as Empty (QuietBox::census, 2026-12-09).
Run: python3 host_module_check.py DIR_WITH_THE_MODULE
"""
import sys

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
st = dict(qb.colorStats())
check(st.get("calls") == 0, f"no getColor calls yet: {st}")
qb.shutdown()
print(f"host_module_check: {checks - bad}/{checks} checks passed "
      f"(the real MFMx module)")
sys.exit(1 if bad else 0)
