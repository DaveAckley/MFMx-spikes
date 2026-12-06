# EXPERIMENT: AI clock 1350 (clock busy), dave210 seeding, policy ewsnap10, shortcut (AERse), ~31 min
# First run with the cards busy at the firmware fmax, 1350 MHz instead
# of 800 (ERISC_NOTES 9.23).  Same setup and seeding as dave210 (80
# DRegs, 10 on each of 8 hubs of chips 0 and 1), but six 5-minute
# blocks instead of six 2000 s ones.
# `clock busy` (below, after boot and its link preflight, before
# `start`) sends GO_BUSY to every card with arcclk (built on first use);
# the shutdown always puts them back to idle.  No --no-chip-reset.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Expect: `bh0: OK: busy, running 1350 MHz (the firmware fmax)` for
# bh0..bh3, then four `chip N AI clock 1350 MHz from /sys/...` lines at
# start; at the end `AI clock idle: bh0: released: idle ...`; in
# runsum.txt `hub AI clock at init (.ck, MHz): 1350 x140`.  Compare
# cycles/h and AERse with the 800 MHz dave210 runs (20261205-141809,
# -203819: about 1040 cycles/h, AERse 1.44 once the box has filled).
# IF IT FREEZES: as before, `quit close` and send the run directory
# with dumps/.
# The first comment line above is the experiment's name in runsum.txt.
tick slowscan off
policy ewsnap10
events shortcut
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
echo block 1 of 6 (5 min each)
wait 300
status
zhd
echo block 2 of 6 (5 min each)
wait 300
status
zhd
echo block 3 of 6 (5 min each)
wait 300
status
zhd
echo block 4 of 6 (5 min each)
wait 300
status
zhd
echo block 5 of 6 (5 min each)
wait 300
status
zhd
echo block 6 of 6 (5 min each)
wait 300
zhd
status
quit close
