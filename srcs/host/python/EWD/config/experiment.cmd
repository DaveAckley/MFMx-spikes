# EXPERIMENT: default on XULAM: native vs XULAM bytecode, DReg (2 vs DR) 10 min, FB1 (4 vs BF1) 8 min, FB4 (5 vs BF4) 8 min, at 1350, policy bigsnap, shortcut (sAER_HD), ~27 min
# Why (OPEN_ISSUES 'MFMx ON XULAM, the rest'): mix is proven on the QB
# (20261218-002409); this measures bfb and dreg, the phys where XULAM's
# gate3 counts the most extra instructions (dreg 1.65x, bfb 1.45x).
# `physics default` (bfb + dreg) and each bytecode type seeded beside
# its native twin, so every phase has its own yardstick:
# - DReg: native 2 (makes native Res 3) vs bytecode DR (makes Re).
#   No recent QB timing for bytecode DReg exists; this is the first.
# - FB1: native 4 vs bytecode BF1.  20261210-153315 (old compiler):
#   bytecode 1371 cycles/event, 22.9 insns/event (2.90x native).
# - FB4: native 5 vs bytecode BF4.  20261210-153315: 9309 cycles/event,
#   370.0 insns/event (2.84x native).
# Read runsum 'physics timing': the bytecode types' insns/event and
# cycles/event, and their ratio to the native type's cycles/event.  As
# in mix (~46-47 cycles per instruction, before and after), cycles
# should follow instructions; a ratio to native well above old x
# (new insns / old insns) would mean the new code costs more per
# instruction.  Each pair shares the grid, so their counts differ;
# cycles/event is per event and does not care.
# Expect: the configure line `-- XULAM: .../XULAM (fd93feb)` (or
# later); `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1;
# every `seeded` line N/N; runsum physics failures none; 0 bolt
# timeouts.  The grid nukes (radius 1150) clear it between phases.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh with XULAM cloned beside MFMx as ../XULAM (as for
# 20261218-002409; no rebuild needed since).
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
