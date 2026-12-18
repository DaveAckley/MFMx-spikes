# EXPERIMENT: default on XULAM VM 2 (slices a-e): native vs bytecode, DReg (2 vs DR) 10 min, FB1 (4 vs BF1) 8 min, FB4 (5 vs BF4) 8 min, at 1350, policy bigsnap, shortcut (sAER_HD), ~27 min
# Why (OPEN_ISSUES 'VM 2 ON MFMx'): slice e (classes, vcall, is, as)
# grew the EWP image by 4.5 KB; no phys uses them yet, so behavior and
# cost should match 20261218-143809 (c574e62, XULAM 557bc5b, slices
# a-d), the same experiment:
#
#   type   native  bytecode cycles/event, insns/event  ratio
#   DReg   332     1831, 48.2                           5.52x
#   Res    201     705, 13.8                            3.50x
#   FB1    462     1804, 35.8                           3.91x
#   FB4    3281    14570, 534.0                         4.44x
#
# Insns/event the same; cycles/event within a few percent.  Read
# runsum 'physics timing' (the table above), 'code cache and stack'
# (`.sw` headroom was 2448 B, high water 816 B), physics failures
# (none), 0 bolt timeouts.
# Expect: the configure line `-- XULAM: .../XULAM (ce08baf)` (or
# later); `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1;
# every `seeded` line N/N.  The grid nukes (radius 1150) clear it
# between phases.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh, with ../XULAM fetched to ce08baf or later first
# (MFMx will not build against an older XULAM: BCP version 8).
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
