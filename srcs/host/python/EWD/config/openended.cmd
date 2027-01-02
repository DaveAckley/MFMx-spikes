# ANCESTOR211U, OPEN-ENDED (XULAM's BCP version 14): one S, at 1350, policy bigsnap, shortcut (sAER_HD), until `q c`
# Why (Liv 2027-01-01): a unicellular family to grow for as long as it can,
# and to show live.  Try config/experiment.cmd, the same for 75 min, first.
#
# Run as, WITHOUT --script-exit:
#   python mfmxctl.py --layout seam4 --boot -s config/openended.cmd --abort-on-error
# The script ends after the seed and the prompt stays: everything keeps
# running (the cycle, the feed, the prints) until you type `q c`.
#
# DISK: look at `df -h` first.  A FULL DISK STOPS THE CYCLE, and the grid with
# it, with little to show for it (evodevo/OPEN_ISSUES.md 'DISK FULL').  The
# logs were ~1 GB an hour with a nearly empty grid, and may grow with the
# family; the recording is ~0.7 GB an hour more, where it is made.
# The first comment line above is the run's name in runsum.txt.
tick slowscan off
policy bigsnap
events shortcut
elide on
# a small light cross at every hub corner, so you can see who is moving
grid labels off
grid crosses tiny
grid on
autoseed off
physics ancestor211u
decay S
dwell 2 4
clock busy
start
feed on
zoom auto
zoom shrink on
# a small map of the whole grid, top right
zoom inset on
zhd
cycle repeat on
cycle start
# time for the feed to settle
wait 90
# (1027, 486): mid-hub, never cached.  959 540 is the corner of four hubs,
# and an atom the host writes into a cached band can be lost.
echo ONE: a single S near the middle
seed at 1027 486 S
wait 60
status
echo OPEN-ENDED: running until you type q c
