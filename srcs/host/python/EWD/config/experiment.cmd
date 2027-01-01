# EXPERIMENT: XULAM's BCP version 11 (symmap): soak8, DReg with bench atoms 5 min, XSym (symmetries, swap, class ids) 5 min, at 1350, policy bigsnap, shortcut (sAER_HD), ~13 min
# Why (Liv 2027-01-01): a phys that changes the event's symmetry maps every
# ew[n] through it, by the VM's new `symmap`.  XSym checks the event window
# and ClassUtils a second way on every event and FAULTS on a wrong answer.
#
# 1. IS EVERY ANSWER RIGHT?  'physics failures' must be none.
# 2. WHAT DOES symmap COST?  Bench `symmap` and `symmap0` (symmetry 0), each
#    with three cheap ops around it: compare `over`, `push8`.
# 3. WHAT DOES A PHYS WITH SYMMETRIES PAY?  DReg and Res here go through
#    one; they never use it.
#
#   type   before: cycles, insns (20270101-103542)   now: insns (xsim)
#   DReg   2170, 53.6                                ~65
#   Res    1004, 17.3                                ~24
#   XSym   new                                       ~2200
#
# Code cache: does XSym (a few KB of code; the cache holds 3) miss?
# Read runsum 'run' (XULAM built: the hash sent with this), 'physics failures',
# 'physics timing', 'code cache and hart B stack', 'bytecode
# microbenchmark', 'bolts'.
# Expect: `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1;
# every `seeded` line N/N.  The grid nukes (radius 1150) clear it
# between phases.
# DISK: the feed's local .flv, ~10 GB an hour: ~2 GB.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh with BOTH repos fetched: soak8 does not compile with
# an older XULAM.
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
physics soak8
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
wait 280
zhd
status
echo XSYM: clear the grid, then XSym (bytecode only), the event window
nuke 959 540 1150
wait 30
seed 10 XY
wait 20
seed 10 XY
wait 280
zhd
status
quit close
