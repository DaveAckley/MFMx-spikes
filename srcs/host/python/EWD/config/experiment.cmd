# EXPERIMENT: XULAM bitwise ops on the EWP: soak6 (soak5 + XBits), DReg with bench atoms 7 min, FB1, FB4, Wisp 5 min each, XBits 7 min, at 1350, policy bigsnap, shortcut (sAER_HD), ~31 min
# Why (Liv 2027-01-01, "a ~30min experiment for QB next"): XULAM
# 1ff5bf5 adds six EXT ops (and or xor shl shr popcount) and the
# compiler uses them; its Place refactor and five bug fixes come along.
# Three questions:
#
# 1. ARE THE OPS RIGHT ON THE EWP?  XBits (type 21, symbol XB) runs all
#    six on random words every event and works each answer out again by
#    plain arithmetic; one wrong bit divides by zero.  So: 'physics
#    failures' must be none.  On XULAM's xgrid it ran 20.9 M events
#    with 0 faults, and each op broken on purpose faulted at once.
#    No other phys of ours runs and, or or shr in behave: Wisp's does
#    xor, shl and popcount, and the masks are getColor's (the host).
#
# 2. `and` OR `mod` FOR A MASK?  In the microbenchmark compare L/insn
#    and F/insn of `and` (push 255; and: an EXT op, one more dispatch)
#    with `modmask` (push 256; mod: a primary op that divides).  The
#    compiler masks with `and` since 1ff5bf5; if modmask is the
#    cheaper, it should go back to mod.  `shl` and `popcnt` are new
#    too; compare sadd (an EXT op) and add.
#
# 3. DID ANYTHING ELSE MOVE?  Against 20261219-124145 (soak5, XULAM
#    c86cc1a):
#
#   type   native  bytecode cycles/event, insns/event
#   DReg   333     1978, 50.9     the same code: a control
#   Res    205     880, 16.3      the same code: a control
#   FB1    481     2148, 39.9     behave the same
#   FB4    3277    17767, 537.0   behave the same
#   Wisp   --      5862, 123.9    should DROP: its Unary(6) and Bool(3)
#                                 members took 2 to 5 ops a BIT
#   XBits  --      new: two loops, ~750 insns (xsim), so a slow crowd
#
# The EWP image grew 1,088 bytes (178,180) and vm.h's run() has six more
# handlers, so look at 'code cache and stack' too (headroom was 2352 B).
# XBits looks like colored static in clumps: each atom's color is its
# last random word.
# Read runsum 'run' (XULAM built: e5cedd8 or later), 'physics failures',
# 'bytecode microbenchmark', 'physics timing', 'bolts', 'torn bolts'
# (the body checksum wants more clean runs), 'code cache and stack'.
# Expect: `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1;
# every `seeded` line N/N.  The grid nukes (radius 1150) clear it
# between phases.
# IF IT SAYS `physics: no file ...soak6.phys`, STOP IT: the build is
# old, and the run goes on with `default` (OPEN_ISSUES).
# DISK: the feed's local .flv, ~10 GB an hour: ~5 GB.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh with ../XULAM fetched first (e5cedd8 or later:
# an older one does not compile with this MFMx).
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
physics soak6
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
wait 400
zhd
status
echo FB1: clear the grid, then native type 4 vs bytecode BF1
nuke 959 540 1150
wait 30
seed 3 4
seed 3 BF1
wait 20
seed 3 4
seed 3 BF1
wait 270
zhd
echo FB4: clear the grid, then native type 5 vs bytecode BF4
nuke 959 540 1150
wait 30
seed 3 5
seed 3 BF4
wait 20
seed 3 5
seed 3 BF4
wait 270
zhd
echo WISP: clear the grid, then Wisps (bytecode only)
nuke 959 540 1150
wait 30
seed 8 Wp
wait 20
seed 8 Wp
wait 270
zhd
status
echo XBITS: clear the grid, then XBits (bytecode only), the bitwise check
nuke 959 540 1150
wait 30
seed 10 XB
wait 20
seed 10 XB
wait 380
zhd
status
quit close
