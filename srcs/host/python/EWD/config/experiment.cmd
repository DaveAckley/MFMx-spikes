# EXPERIMENT: Int vs Unsigned step A/B in one build: 10 Mixers (Int step) and 10 MixerUs (Unsigned step) at 1350, a big nuke at 15 min then autonuke, policy ewsnap10, shortcut (sAER_HD), ~32 min
# Why (OPEN_ISSUES 'XULAM INT'): mix with its color step in Int ran at
# 3763 and 3764 cycles/event (20261211-031939, 20261211-041502), against
# 3606 for the Unsigned step in 20261211-014826 (+157, +4.4%); the
# microbenchmark (20261211-035900) explains perhaps 30-40 of that.  Now
# mix has two elements: Mixer (type 11, the Int step) and MixerU (type
# 12, the step as it was before Int, all Unsigned), the same otherwise,
# blending only with their own kind.  Both run side by side in one
# build, so they share the EWP, the clock and the conditions.  Read
# runsum 'physics timing', type 11 against type 12:
# - 12 near 3606 and 11 near 3763: the Int step's own code costs it
#   (look at its listing next);
# - both near 3763: the cost is in the build (the signed decode, code
#   size or layout), not the step;
# - anything else: think again.
# Also: the census shows both Mx and Mu; neither should die out (if one
# does, its timing covers less of the run: compare event counts).
# Expect: `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1 with
# mix's new checksum; `seeded 10/10 type 11` and `seeded 10/10 type
# 12`; runsum physics failures none; runsum 'eth links' (new in d11ff00).
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh (mix.xulam changed; and 13b30cc changed BytePhys.h).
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
