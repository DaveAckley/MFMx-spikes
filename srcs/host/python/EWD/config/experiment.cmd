# EXPERIMENT: XULAM phase 5 soak: soak5 (default + Wisp), 3 rounds of DReg, FB1, FB4 and Wisp, 20 min each (native vs bytecode), bench atoms in round 1, at 1350, policy bigsnap, shortcut (sAER_HD), ~4 h
# Why (Liv 2026-12-19, "a good long run to soak"): since 20261219-011843
# XULAM's a2-a5 changed what the EWP runs: self-copies are EXT acopy
# (VM 2's atom operands: getf takes refs too), every blob carries class
# records, Bool(n)/Unary members and constants compile.  The phys is
# soak5 (physics/phys/soak5): default's four types at their numbers
# (16..19) plus Wisp (type 20, symbol Wp), an element that runs the
# rest of phase 5 on every event: Atom and element values, `as` and
# `is` through VM 2, Unary and Bool(3) members, a Bool(3) item by
# ref, a constant array in the IMAGE (in getColor: on the host too).
# On XULAM's xgrid it ran ~7.8 M events with 0 faults.  Four hours
# soak all of it on hardware, and give the first cycles/event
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
# unchanged.  WISP (type 20): fills the grid in a few minutes, then
# shimmers (hues spread from Wisp to Wisp, brightness flips at every
# touch); the few DRegs seeded with it get eaten.  Its row in 'physics
# timing' is new: no native twin, no earlier number.  A fault in it
# shows in 'physics failures' (xgrid: none in ~7.8 M events).
# DISK: the feed stays on (Liv: to watch it).  Its local .flv
# (/data/ackley/AV/MFMX-STREAMS) grew ~10 GB an hour in
# 20261218-200209: ~40 GB for these 4 hours.  The run's own logs are
# ~0.25 GB an hour (ptrace off).
# Read runsum 'run' (XULAM built: should be c86cc1a or later),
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
physics soak5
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
echo ROUND 1 WISP: clear the grid, then Wisps (bytecode only) and a few DRegs
nuke 959 540 1150
wait 30
seed 5 Wp
seed 3 DR
wait 20
seed 5 Wp
wait 1150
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
echo ROUND 2 WISP: clear the grid, then Wisps (bytecode only) and a few DRegs
nuke 959 540 1150
wait 30
seed 5 Wp
seed 3 DR
wait 20
seed 5 Wp
wait 1150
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
echo ROUND 3 WISP: clear the grid, then Wisps (bytecode only) and a few DRegs
nuke 959 540 1150
wait 30
seed 5 Wp
seed 3 DR
wait 20
seed 5 Wp
wait 1150
status
quit close
