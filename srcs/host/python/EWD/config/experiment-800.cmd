# EXPERIMENT: AERre at 800 (idle clock), dave210 seeding, policy ewsnap10, honest, ~46 min
# One of a matched pair: this file at 800 MHz (the cards' idle clock:
# `clock idle`, since 'start' makes it busy by default from 2026-12-06),
# config/experiment.cmd the same at 1350.  Same setup
# and seeding as 20261206-010933 (80 DRegs, 10 on each of 8 hubs of
# chips 0 and 1), `events honest` (AERre), nine 5-minute blocks, no
# nukes.  Compare the final 5-minute AERre of the two runs.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment-800.cmd --script-exit --abort-on-error
# Expect: runsum `AI clock given to the tiles` 800 from sysfs and `hub
# AI clock at init (.ck, MHz): 800 x140`.
# IF IT FREEZES: as before, `quit close` and send the run directory
# with dumps/.
# The first comment line above is the experiment's name in runsum.txt.
tick slowscan off
policy bigsnap
events honest
elide on
grid off
autoseed off
decay DR
dwell 2 4
physics dreg
clock idle
start
feed on
zoom auto
zoom shrink on
zhd
cycle repeat on
cycle start
wait 30
echo 40 DReg (bytecode DR) EACH IN BH0 & 1
seed hub at023 10 DR
seed hub at065 10 DR
seed hub at0c7 10 DR
seed hub at0g9 10 DR
seed hub at129 10 DR
seed hub at167 10 DR
seed hub at1c5 10 DR
seed hub at1g3 10 DR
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
