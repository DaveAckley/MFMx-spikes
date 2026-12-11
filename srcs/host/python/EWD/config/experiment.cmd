# EXPERIMENT: repeat of 20261211-031939 (mix with Int) for run-to-run spread, 20 seeds at 1350, a big nuke at 15 min then autonuke, policy ewsnap10, shortcut (sAER_HD), ~32 min
# Why (OPEN_ISSUES 'XULAM INT'): 20261211-031939 ran mix with its color
# step in Int at 3763 cycles/event, against 3606 for the Unsigned step
# in 20261211-014826 (+157, +4.4%).  The microbenchmark
# (20261211-035900) puts the signed decode at ~2-3 cycles per getr and
# addr, perhaps 30-40 of the 157.  This run repeats 031939 exactly (the
# same commands, the same mix code; the only machine change since is
# that ext ops count as one instruction again, so insns/event may rise
# a hair, cycles not at all).  Read runsum 'physics timing' type 11:
# - near 3763: the slowdown is real and repeatable; next, an A/B in one
#   build (Mixer with the Int step and a twin with the Unsigned step,
#   one after the other) to split the step's code from the build;
# - near 3606, or anywhere between: runs spread more than the ~1% seen
#   so far, and 157 is mostly noise.
# Expect: `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1 with
# mix's checksum; `seeded 20/20 type 11`; runsum physics failures none.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh (13b30cc changed BytePhys.h).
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
echo 20 Mixers (type 11) at random sites
seed 20 11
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
