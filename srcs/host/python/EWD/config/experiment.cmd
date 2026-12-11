# EXPERIMENT: physics mix with Int (its color step signed, cast back), from 20 seeds at 1350, a big nuke at 15 min then autonuke, policy ewsnap10, shortcut (sAER_HD), ~32 min
# Int slices 1 and 2 (2026-12-11): Hue.step is now `Int d = (Int)
# random.between(0, 8) - 4; return (Unsigned(8)) ((Int) v + d);`, the
# same behavior as before (a -4..+4 step clamped to 0..255), but every
# nudge runs the EXT page's ssub and sadd and fit's signed modes.  Needs
# build_all.sh (BytePhys.h: opcodes fit 42 and ext 43).  Compare with
# 20261211-014826 (the same mix without Int): it should look the same,
# cycles/event near 3606, runsum physics failures none (a BF_OPCODE
# there would mean the EXT dispatch).
# The first phys built on xulam references (2026-12-10; Liv: the
# references milestone should be about refs): physics/phys/mix.  A
# Mixer (type 11, symbol Mx) carries a quark Hue (r, g, b).  Each event
# it looks at one of ew[1..8]: for an empty one, half the time (Liv
# 41ec705; was 1 in 4) it makes the child's hue in a LOCAL Hue (slice
# 4: a local quark in a slot, its methods through `refl`), nudged or
# (1 in 10; was 1 in 30) randomized,
# copies itself there, and stores that hue into the copy through a
# checked cast `(Mixer &) ew[n]` (a whole-quark store); a Mixer it
# casts and blends with (`hue.blend(other.hue)`, a quark method with a
# reference parameter, writing both atoms).  getColor is Hue's argb().
# So: colored blobs that grow, meet and blur into each other, with new
# colors appearing as they grow: faster and more varied than
# 20261211-010313 (the same mix at the old odds).
# Expect: `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1 with
# mix's checksum; `seeded 20/20 type 11`; the grid filling with color
# in a few minutes; runsum 'physics timing' with type 11 (Mx Mixer);
# NO `.pf` / `.pw` (a BF_TYPE, BF_REF or BF_LOCAL there is a compiler
# or VM bug:
# send the tgz with the run directory's tiles/ then); census 'Mx'
# growing to all.  Watch also the host getColor line: hues vary far
# more than BF1/BF4 ages did, so expect many more getColor runs
# (cache misses) than in the bfb runs.
# After the nuke at 15 min, survivors regrow into the hole; autonuke
# then keeps punching smaller holes (higher spatial frequencies).
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh (the cross build makes mix.phys).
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
