# EXPERIMENT: XULAM VM 2 gate: default (slices a-e) native vs bytecode, DReg 10 min, FB1 8 min, FB4 8 min, plus the .pb microbenchmark with memory levels, at 1350, policy bigsnap, shortcut (sAER_HD), ~27 min
# Why (XULAM MASTERPLAN phase 4 slice f, the gate): MFMx's EWP on VM
# 2 runs `default` with no measurable slowdown, and the QB L1 vs fast
# RAM microbenchmark.  Since 20261218-143809 (slices a-d) the EWP
# image grew 4.5 KB for slice e (classes, vcall, is, as); default uses
# none of it, so its figures should match that run:
#
#   type   native  bytecode cycles/event, insns/event  ratio
#   DReg   332     1831, 48.2                           5.52x
#   Res    201     705, 13.8                            3.50x
#   FB1    462     1804, 35.8                           3.91x
#   FB4    3281    14570, 534.0                         4.44x
#
# Cycles/event within a few percent; more than ~5% worse would be
# slice e costing something.  Bench atoms (type 7, `seed 10 7` in
# each phase) run 48 programs, 10 of them new (benchgen.py):
#   getrw getrp getra   the same member read through a WINDOW ref
#                       (site, fast RAM), a POOL ref (fast RAM) and
#                       an ARENA ref (L1), each ref from a local
#   setrw setrp setra   the same for a write
#   getri               an IMAGE constant (the .phys, in L1)
#   is as vcall         slice e's ops (vcall: + enter 2 2 + ret)
# The rest compare with VM 1's 20261211-035900 (L / F cycles per
# insn): base 32.5 / 19.7, add 29.3 / 20.8, getr1 44.3 / 35.7, setr1
# 56.6 / 45.2, addr1 81.1 / 69.6.  PLAN.md 'MEMORY LEVELS' guessed L1
# loads 3.5x fast RAM's: getra vs getrp says what a VM access pays.
# Read runsum 'physics timing', 'bytecode microbenchmark', 'code cache
# and stack' (`.sw` headroom ~2.4 KB), physics failures (none), 0
# bolt timeouts.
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
