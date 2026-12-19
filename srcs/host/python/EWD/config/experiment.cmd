# EXPERIMENT: XULAM phase 5 soak: default, 3 rounds of DReg 20 min, FB1 20 min, FB4 20 min (native vs bytecode), bench atoms in round 1, at 1350, policy bigsnap, shortcut (sAER_HD), ~3 h
# Why (Liv 2026-12-19, "a good long run to soak"): since 20261219-011843
# XULAM's a2-a5 changed what the EWP runs: self-copies are EXT acopy
# (VM 2's atom operands: getf takes refs too), every blob carries class
# records, Bool(n)/Unary members and constants compile.  Three hours
# of default soak those on hardware, and give the first cycles/event
# since a2 to set beside 20261219-011843's (+10% DReg, +31% Res, +26%
# FB1, +25% FB4 over 20261218-200209):
#
#   type   native  bytecode cycles/event, insns/event  (20261219-011843)
#   DReg   333     2025, 52.3
#   Res    205     945, 17.8
#   FB1    481     2212, 43.2
#   FB4    3277    18749, 617.0
#
# Expected: FB4 and FB1 fewer insns/event (each self-copy 2 fewer:
# gate3 bfb went 1.68x -> 1.47x of the old compiler), DReg/Res about
# the same; physics failures none; 0 bolt timeouts; 0 torn bolts (the
# bolt body checksum, OPEN_ISSUES, wants clean long runs); stack
# headroom ~2.3 KB.  The bench (round 1 only; bench atoms erase
# themselves after 4 rounds of programs) is a control: hand-written,
# unchanged.
# DISK: the feed's local .flv (/data/ackley/AV/MFMX-STREAMS) grew at
# ~22 Mbit/s in 20261218-200209, about 10 GB an hour: ~30 GB for this
# run.  The run's own logs are ~0.25 GB an hour (ptrace off).  To save
# the 30 GB, delete the `feed on` line (and leave `-c feed on` off the
# command line); everything measured here is in the logs.
# Read runsum 'run' (XULAM built: should be c45685d or later),
# 'physics timing' (its per-window table shows the rounds), 'physics
# failures', 'bolts', 'torn bolts', 'code cache and stack', 'cards'.
# Expect: `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1;
# every `seeded` line N/N.  The grid nukes (radius 1150) clear it
# between phases.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh with ../XULAM fetched to c86cc1a (or c45685d: the
# same code; later commits there are docs).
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
echo ROUND 1 DREG: native type 2 vs bytecode DR, and bench atoms
seed 5 2
seed 5 DR
seed 10 7
wait 20
seed 5 2
seed 5 DR
wait 1150
status
zhd
echo ROUND 1 FB1: clear the grid, then native type 4 vs bytecode BF1
nuke 959 540 1150
wait 30
seed 3 4
seed 3 BF1
wait 20
seed 3 4
seed 3 BF1
wait 1150
zhd
echo ROUND 1 FB4: clear the grid, then native type 5 vs bytecode BF4
nuke 959 540 1150
wait 30
seed 3 5
seed 3 BF4
wait 20
seed 3 5
seed 3 BF4
wait 1150
status
zhd
echo ROUND 2 DREG
nuke 959 540 1150
wait 30
seed 5 2
seed 5 DR
wait 20
seed 5 2
seed 5 DR
wait 1150
zhd
echo ROUND 2 FB1
nuke 959 540 1150
wait 30
seed 3 4
seed 3 BF1
wait 20
seed 3 4
seed 3 BF1
wait 1150
zhd
echo ROUND 2 FB4
nuke 959 540 1150
wait 30
seed 3 5
seed 3 BF4
wait 20
seed 3 5
seed 3 BF4
wait 1150
status
zhd
echo ROUND 3 DREG
nuke 959 540 1150
wait 30
seed 5 2
seed 5 DR
wait 20
seed 5 2
seed 5 DR
wait 1150
zhd
echo ROUND 3 FB1
nuke 959 540 1150
wait 30
seed 3 4
seed 3 BF1
wait 20
seed 3 4
seed 3 BF1
wait 1150
zhd
echo ROUND 3 FB4
nuke 959 540 1150
wait 30
seed 3 5
seed 3 BF4
wait 20
seed 3 5
seed 3 BF4
wait 1150
zhd
status
quit close
