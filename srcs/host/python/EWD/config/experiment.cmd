# EXPERIMENT: AERre at 1350 (clock busy), dave210 seeding, policy ewsnap10, honest, ~46 min
# One of a matched pair: this file at 1350 MHz, config/experiment-800.cmd
# the same at 800 (no `clock busy`).  Same setup and seeding as
# 20261206-010933 (80 DRegs, 10 on each of 8 hubs of chips 0 and 1), but
# `events honest` (AERre: every drawn center is shipped to an EWP and
# run, no free empty draws) and nine 5-minute blocks: at 800 the box was
# still filling at 33 min (20261205-141809), and AER comparisons need
# equal length and no nukes.  Compare the final 5-minute AERre of the
# two runs; also with AERse 2.45 / 1.44 (shortcut, same seeding).
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Expect: `bh0..bh3: OK: busy, running 1350 MHz`, runsum `AI clock given
# to the tiles` 1350 from sysfs, `hub AI clock at init (.ck, MHz): 1350
# x140`, a `cards` section, and at the end `AI clock idle: ... released`.
# IF IT FREEZES: as before, `quit close` and send the run directory
# with dumps/.
# The first comment line above is the experiment's name in runsum.txt.
tick slowscan off
policy ewsnap10
events honest
elide on
grid off
autoseed off
decay 9
dwell 2 4
physics dreg
clock busy
start
feed on
zoom auto
zoom shrink on
zhd
cycle repeat on
cycle start
wait 30
echo 40 DReg (bytecode type 9) EACH IN BH0 & 1
seed hub at023 10 9
seed hub at065 10 9
seed hub at0c7 10 9
seed hub at0g9 10 9
seed hub at129 10 9
seed hub at167 10 9
seed hub at1c5 10 9
seed hub at1g3 10 9
echo block 1 of 9 (5 min each)
wait 300
status
zhd
echo block 2 of 9 (5 min each)
wait 300
status
zhd
echo block 3 of 9 (5 min each)
wait 300
status
zhd
echo block 4 of 9 (5 min each)
wait 300
status
zhd
echo block 5 of 9 (5 min each)
wait 300
status
zhd
echo block 6 of 9 (5 min each)
wait 300
status
zhd
echo block 7 of 9 (5 min each)
wait 300
status
zhd
echo block 8 of 9 (5 min each)
wait 300
status
zhd
echo block 9 of 9 (5 min each)
wait 300
zhd
status
quit close
