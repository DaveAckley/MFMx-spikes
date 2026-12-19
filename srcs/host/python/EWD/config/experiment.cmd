# EXPERIMENT: vm2 on the QB: XULAM VM 2's pool, IMAGE, classes and virtual calls on the EWP; V2+W2 10 min, W2 alone 6 min, V2 alone 6 min, at 1350, policy bigsnap, shortcut (sAER_HD), ~24 min
# Why (OPEN_ISSUES 'VM 2 ON MFMx'): no compiled phys uses slices c-e
# yet (phase 5), so physics/phys/vm2 is hand-written bcpasm that does,
# every event: an IMAGE constant and an IMAGE table (slice d), an
# ARENA round trip and an atom value through the POOL (atomin,
# atomout; slice c), is and as through fat and ATOMIC refs, and a
# quark method (Mover.step) whose vcall must reach the element's own
# pick (slice e).  V2 (16) copies itself to a nearest neighbor, W2
# (17) to a site two away; both die one event in 16.  So they grow
# differently ONLY through the virtual call.  A failed check divides
# by zero on purpose.
# Read runsum: 'physics failures' must be none (any .pf is a VM 2
# bug); 'physics timing' gives types 16 and 17 cycles/event and
# insns/event (xsim: V2 56 insns on a copying event, W2 39); 'code
# cache and stack' (`.sw` headroom was 2448 B); the census (V2 and
# W2 both alive in each phase); 0 bolt timeouts.  On the feed: V2
# blue (0x3cb4ff) in compact blobs, W2 orange (0xff8030) in looser
# clouds.
# Expect: the configure line `-- XULAM: .../XULAM (ce08baf)` (or
# later); `physics: vm2 (2 types from 16: V2 W2; start V2)`; `.bv`
# LOADED 1; every `seeded` line N/N.  The grid nukes (radius 1150)
# clear it between phases.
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
dwell 2 4
physics vm2
clock busy
start
feed on
zoom auto
zoom shrink on
zhd
cycle repeat on
cycle start
wait 30
echo VM2 BOTH: V2 and W2 together
seed 5 V2
seed 5 W2
wait 20
seed 5 V2
seed 5 W2
wait 580
status
zhd
echo W2 ALONE: clear the grid, then W2
nuke 959 540 1150
wait 30
seed 5 W2
wait 20
seed 5 W2
wait 310
zhd
echo V2 ALONE: clear the grid, then V2
nuke 959 540 1150
wait 30
seed 5 V2
wait 20
seed 5 V2
wait 310
zhd
status
quit close
