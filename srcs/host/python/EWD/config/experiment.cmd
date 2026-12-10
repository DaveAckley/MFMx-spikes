# EXPERIMENT: physics mix (Mixer, made of references) from 20 seeds at 1350, a big nuke at 15 min, policy ewsnap10, shortcut (sAER_HD), ~32 min
# The first phys built on xulam references (2026-12-10, slices 1-3; Liv:
# the references milestone should be about refs): physics/phys/mix.  A
# Mixer (type 11, symbol Mx) carries a quark Hue (r, g, b).  Each event
# it looks at one of ew[1..8]: an empty one it sometimes copies itself
# into, then reaches into the copy through a checked cast `(Mixer &)
# ew[n]` and nudges or (1 in 30) randomizes its hue; a Mixer it casts
# and blends with (`hue.blend(other.hue)`, a quark method with a
# reference parameter, writing both atoms).  getColor is Hue's argb().
# So: colored blobs that grow, meet and blur into each other, with new
# colors appearing as they grow.
# Expect: `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1 with
# mix's checksum; `seeded 20/20 type 11`; the grid filling with color
# in a few minutes; runsum 'physics timing' with type 11 (Mx Mixer);
# NO `.pf` / `.pw` (a BF_TYPE or BF_REF there is a compiler or VM bug:
# send the tgz with the run directory's tiles/ then); census 'Mx'
# growing to all.  Watch also the host getColor line: hues vary far
# more than BF1/BF4 ages did, so expect many more getColor runs
# (cache misses) than in the bfb runs.
# After the nuke at 15 min, survivors regrow into the hole.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh (the cross build makes mix.phys).
# The first comment line above is the experiment's name in runsum.txt.
tick slowscan off
policy ewsnap10
events shortcut
elide on
grid off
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
echo block 2 of 2 (15 min)
wait 900
zhd
status
quit close
