# EXPERIMENT: default on XULAM VM 2 (slices a-d): native vs bytecode, DReg (2 vs DR) 10 min, FB1 (4 vs BF1) 8 min, FB4 (5 vs BF4) 8 min, at 1350, policy bigsnap, shortcut (sAER_HD), ~27 min
# Why (OPEN_ISSUES 'VM 2 ON MFMx'): the EWP now runs XULAM's VM 2
# (engine interface, thin XURefs, the pool and arena, IMAGE constants;
# the Machine in hart B fast RAM 932 B, was 508; elements numbered from
# 16 since de07066).  No phys uses the new storage yet, so this is the
# same experiment as 20261218-011648 (e5dfea0, XULAM fd93feb) and the
# figures should match it:
#
#   type   native  bytecode cycles/event, insns/event  ratio
#   DReg   331     1932, 52.2                           5.84x
#   Res    200     752, 13.8                            3.76x
#   FB1    447     1767, 35.8                           3.95x
#   FB4    3279    14570, 534.0                         4.44x
#
# Insns/event should be about the same (draws change in sequence, not
# statistics).  Cycles/event within a few percent; more than ~5% worse
# would be VM 2's dispatch or its larger Machine costing something.
# Read runsum 'physics timing' (the table above), 'code cache and
# stack' (`.sw`: hart B stack headroom ~2.47 KB expected, was ~2.9;
# high water was 816 B in 20261218-002409), physics failures (none),
# 0 bolt timeouts, and the `.pb` microbenchmark (getr/setr/addr carry
# 3 more code bytes: self's ref is a push32 now).
# Expect: the configure line `-- XULAM: .../XULAM (557bc5b)` (or
# later); `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1;
# every `seeded` line N/N.  The grid nukes (radius 1150) clear it
# between phases.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh, with ../XULAM fetched to 557bc5b or later first
# (MFMx will not build against an older XULAM: BCP version 7).
# The first comment line above is the experiment's name in runsum.txt.
tick slowscan off
policy bigsnap
events shortcut
elide on
grid off
grid crosses tiny
autoseed off
decay DR
dwell 2 4
physics default
clock busy
start
feed on
zoom auto
zoom shrink on
zhd
cycle repeat on
cycle start
wait 30
echo DREG: native type 2 vs bytecode DR
seed 5 2
seed 5 DR
wait 20
seed 5 2
seed 5 DR
wait 580
status
zhd
echo FB1: clear the grid, then native type 4 vs bytecode BF1
nuke 959 540 1150
wait 30
seed 3 4
seed 3 BF1
wait 20
seed 3 4
seed 3 BF1
wait 430
zhd
echo FB4: clear the grid, then native type 5 vs bytecode BF4
nuke 959 540 1150
wait 30
seed 3 5
seed 3 BF4
wait 20
seed 3 5
seed 3 BF4
wait 430
zhd
status
quit close
