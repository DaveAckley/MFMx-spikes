# EXPERIMENT: XULAM virtual calls and stored values on the EWP: soak7 (default + XVirt, XStore, XCopy1, XCopy3), DReg with bench atoms 7 min, FB4 5 min, XVirt 5 min, XStore 6 min, XCopy1 and XCopy3 6 min, at 1350, policy bigsnap, shortcut (sAER_HD), ~31 min
# Why (Liv 2027-01-01, before the bulk copy op goes into the VM): XULAM's
# slices b (fat quark refs, virtual calls) and c (transients, arrays; in
# the VM's 16 KB arena, which is in L1) have only run on our simulators.
# No other phys of ours uses them.  Four questions:
#
# 1. ARE THEY RIGHT ON THE EWP?  XVirt (type 23, symbol XV) and XStore
#    (22, XS) work every answer out a second way, and the copy pair looks
#    for a random word in what it copied; one wrong value divides by
#    zero.  So: 'physics failures' must be none.  No failure is put there
#    on purpose.  XStore's deep() takes 15,372 of the arena's 16,384
#    bytes: OUT_OF_ROOM would be news.  On XULAM's xgrid and xsim: no
#    faults, and generated code broken on purpose faulted.
#
# 2. WHAT DOES A COPY COST?  XCopy1 (20, C1, blue) copies 2048 bits once
#    an event, XCopy3 (21, C3, orange) three times, and nothing else
#    differs.  So (XCopy3 - XCopy1) / 2, in cycles/event, is one copy
#    (685 insns now).  This is the 'before' for the bulk copy op.
#
# 3. WHAT DO VIRTUAL CALLS AND THE ARENA COST?  cycles per insn of XVirt
#    and XStore, against DReg's and FB4's.
#
# 4. DOES FB4'S 8% REPEAT?  20270101-031432 had FB4 at 16274
#    cycles/event, 20261219-124145 at 17767, at the same insns/event.
#
#   type    native  cycles/event, insns/event (20270101-031432)
#   DReg    345     2019, 51.5    the same code: a control
#   Res     208     945, 17.1     the same code: a control
#   FB4     3284    16274, 537.0  the same code: question 4
#   XVirt   --      new: ~690 insns (xsim), at most ~830
#   XStore  --      new: ~2940 insns, at most ~5630: the slowest yet
#   XCopy1  --      new: ~790 insns
#   XCopy3  --      new: ~2160 insns
#
# Look at 'code cache and stack' too (headroom was 2352 B; XStore's code is
# the largest yet).
# What it looks like: XVirt clumps of purples, XStore colored static,
# the copy pair blue and orange, all thinned as they crowd.
# Read runsum 'run' (XULAM built: the hash sent with this, or later),
# 'physics failures', 'physics timing', 'bytecode microbenchmark',
# 'bolts', 'torn bolts', 'code cache and stack'.
# Expect: `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1;
# every `seeded` line N/N.  The grid nukes (radius 1150) clear it
# between phases.
# IF IT SAYS `physics: no file ...soak7.phys`, STOP IT: the build is
# old, and the run goes on with `default` (OPEN_ISSUES).
# DISK: the feed's local .flv, ~10 GB an hour: ~5 GB.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh with ../XULAM fetched first: an older XULAM either
# refuses soak7 or has the Int(n) array bug that XStore checks for.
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
physics soak7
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
echo XVIRT: clear the grid, then XVirt (bytecode only), virtual calls
nuke 959 540 1150
wait 30
seed 10 XV
wait 20
seed 10 XV
wait 250
zhd
status
echo XSTORE: clear the grid, then XStore (bytecode only), stored values
nuke 959 540 1150
wait 30
seed 20 XS
wait 20
seed 20 XS
wait 310
zhd
status
echo XCOPY: clear the grid, then XCopy1 and XCopy3, one copy and three
nuke 959 540 1150
wait 30
seed 10 C1
seed 10 C3
wait 20
seed 10 C1
seed 10 C3
wait 310
zhd
status
quit close
