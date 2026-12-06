# EXPERIMENT: FB1 (bytecode type 7) from ONE seed at 1350 (clock busy), autonuke after 30 min, policy ewsnap10, shortcut (sAER_HD), ~3 h
# Overnight soak (Liv 2026-12-06): one bytecode FB1 (`physics bfb`,
# type 7) placed on chip 0's hub at023, left to spread over the box for
# six 30-minute blocks at 1350 MHz.  `autonuke on` (defaults: a nuke of
# radius 40-400 every 5-300 s) starts after block 1, so an early nuke
# cannot wipe out the single seed.  Nukes make the sAER not comparable
# with other runs.  Also a sixth+ long run on the lost-acks fix.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Expect: `bh0..bh3: OK: busy, running 1350 MHz`; `seeded 1/1 type 7`;
# the live line labeled sAER_HD; in runsum.txt `.bv` with
# LOADED 1 for bfb, `hub AI clock at init (.ck, MHz): 1350 x140`, a
# `cards` section with the clock never moving, and at the end `AI
# clock idle: ... released`.
# IF IT FREEZES: as before, `quit close` and send the run directory
# with dumps/.
# The first comment line above is the experiment's name in runsum.txt.
tick slowscan off
policy ewsnap10
events shortcut
elide on
grid off
autoseed off
decay 7
dwell 2 4
physics bfb
clock busy
start
feed on
zoom auto
zoom shrink on
zhd
cycle repeat on
cycle start
wait 30
echo ONE FB1 (bytecode type 7) on chip 0 hub at023
seed hub at023 1 7
echo block 1 of 6 (30 min each)
wait 1800
status
zhd
echo FB1 has spread: autonuke on from here
autonuke on
echo block 2 of 6 (30 min each)
wait 1800
status
zhd
echo block 3 of 6 (30 min each)
wait 1800
status
zhd
echo block 4 of 6 (30 min each)
wait 1800
status
zhd
echo block 5 of 6 (30 min each)
wait 1800
status
zhd
echo block 6 of 6 (30 min each)
wait 1800
zhd
status
quit close
