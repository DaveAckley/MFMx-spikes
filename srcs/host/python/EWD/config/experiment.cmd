# EXPERIMENT: T0 off L1 port #2: the A/B mix again (10 Mixers, 10 MixerUs) with T0 reading the AI clock once a milli, at 1350, a big nuke at 15 min then autonuke, policy ewsnap10, shortcut (sAER_HD), ~32 min
# Why (OPEN_ISSUES 'XULAM INT', ERISC_NOTES 9.25): hart B, which runs
# the physics, shares L1 port #2 with harts NC and T0, round-robin.
# T0's spin loop (FastT0.cpp stepT0) read hb.mAIClockFrequency from L1
# on every pass; now it keeps the clock in fast local RAM and reads hb
# once a milli.  Everything else is as in 20261211-071015 (Mixer 3760,
# MixerU 3756 cycles/event).  Read runsum 'physics timing', both types:
# - clearly under 3756..3760: T0's spin was stealing B's L1 turns, and
#   NC's loop is the next to look at;
# - within ~1% of them: that one load did not matter.
# (MixerU vs Mixer is the same A/B as before, for free.)
# Expect: `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1;
# `seeded 10/10 type 11` and `seeded 10/10 type 12`; runsum physics
# failures none; 0 bolt timeouts (T0 keeps the tile's millis and ticks,
# so a mistake there could show up as timing trouble).
# Also new in this build (host only): the PHASER bolt is written body
# first, then its markers (OPEN_ISSUES 'BOLT TIMEOUT 20261211-115313');
# 0 bolt timeouts expected.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh (FastT0.cpp, in every T6 image; OurTLBs.cpp).
# The first comment line above is the experiment's name in runsum.txt.
tick slowscan off
policy ewsnap10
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
