# EXPERIMENT: mix on XULAM: the A/B mix (10 Mixers, 10 MixerUs) with XULAM's VM and compiler, at 1350, a big nuke at 15 min then autonuke, policy bigsnap, shortcut (sAER_HD), ~32 min
# Why (OPEN_ISSUES 'MFMx ON XULAM'): the first QB run since MFMx builds
# with XULAM (61990dc): the VM is XULAM's xulam/vm.h and every phys is
# compiled by XULAM's xulam.  The commands are those of 20261211-225443
# (Mixer 3792, MixerU 3779 cycles/event, ~82 bytecode insns/event),
# the last mix run, so only the build differs.
# Read runsum 'physics timing', both types:
# - behavior: XULAM's gate3 says mix computes the same as before, at
#   ~1.05x the instructions, so expect ~86 insns/event;
# - cost: ~1.05x the cycles would be ~3970/3970.  Code layout alone has
#   swung mix by ~150 cycles/event (DEFERRED 'MIX BUILD COST'), so
#   anything within ~3800..4150 says the cost is the instruction count;
#   well above that, the new code is costlier per instruction.
# The picture should look as it did: both types spread and regrow into
# the nuked hole.
# Expect: the configure line `-- XULAM: .../XULAM (fd93feb)` (or later)
# in the build log; `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED
# 1; `seeded 10/10 type 11` and `seeded 10/10 type 12`; runsum physics
# failures none; 0 bolt timeouts.
# Also try once, after build_all.sh: `mfmxctl --help` from any
# directory (OPEN_ISSUES 'MFMx ON XULAM'; only the selftest has run it).
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh with XULAM cloned beside MFMx as ../XULAM.
# The first comment line above is the experiment's name in runsum.txt.
tick slowscan off
policy bigsnap
events shortcut
elide on
grid off
grid crosses tiny
autoseed off
decay 11
dwell 2 4
physics mix
clock busy
start
feed on
zoom auto
zoom shrink on
zhd
cycle repeat on
cycle start
wait 30
echo 10 Mixers (type 11, Int step) and 10 MixerUs (type 12, Unsigned step)
seed 10 11
seed 10 12
echo block 1 of 2 (15 min)
wait 900
status
zhd
echo a big nuke: survivors should regrow into the hole
nuke 959 540 400
wait 10
echo also start autonuking for ongoing higher-spatial-freqs
autonuke on
echo block 2 of 2 (15 min)
wait 900
zhd
status
quit close
