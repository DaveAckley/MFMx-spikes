# EXPERIMENT: XULAM phase 5 a1+a3 cost: default native vs bytecode (self as a ref everywhere, behave included), DReg 10 min, FB1 8 min, FB4 8 min, plus the .pb bench, at 1350, policy bigsnap, shortcut (sAER_HD), ~27 min
# Why (XULAM MASTERPLAN phase 5 a1 and a3, Liv "QB run of default
# first"): since XULAM 702f1df every function takes its self as a ref
# in local 0, behave too (the engine runs a c_behave stub: push self's
# ref, call behave, halt1), and `ew[n] = self.atomof` is `atomout` from
# a window ref instead of `copy`.  The same behavior (XULAM gate3), at
# more instructions; this run puts cycles on it.  The experiment is
# 20261218-200209's (the VM 2 gate) unchanged, so compare with it:
#
#   type   native  bytecode cycles/event, insns/event  ratio
#   DReg   330     1841, 48.3                           5.59x
#   Res    204     720, 13.8                            3.54x
#   FB1    474     1757, 35.7                           3.71x
#   FB4    3279    15041, 534.0                         4.59x
#
# Expected: every type's insns/event up by ~3 (call, ret, the self
# push; behave's enter takes one more argument) plus 2 per self-copy
# (FB4 copies itself in its loop); cycles/event up by roughly a call +
# ret (~100 cycles in the 20261218-200209 bench) per event: DReg and
# FB1 ~5%, Res ~15%, FB4 a few percent.  Native types unchanged.  The
# bench programs are hand-written (no compiler change): they should
# match 20261218-200209's table, a control.
# Read runsum 'physics timing', 'bytecode microbenchmark', 'code cache
# and stack' (`.sw` headroom ~2.4 KB: one more frame per event),
# physics failures (none), 0 bolt timeouts.
# Expect: the configure line `-- XULAM: .../XULAM (702f1df)` (or
# later); `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1;
# every `seeded` line N/N.  The grid nukes (radius 1150) clear it
# between phases.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh, with ../XULAM fetched to 702f1df first (an older
# XULAM builds the old code: nothing new to measure).
# DONE: 20261219-011843 ran this (from 19fb76a, the same commands):
# +10% DReg, +31% Res, +26% FB1, +25% FB4 cycles/event (CLOSED_ISSUES).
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
echo DREG: native type 2 vs bytecode DR, and bench atoms
seed 5 2
seed 5 DR
seed 10 7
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
seed 10 7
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
seed 10 7
wait 20
seed 3 5
seed 3 BF4
wait 430
zhd
status
quit close
