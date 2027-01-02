# EXPERIMENT: ANCESTOR211U, UNICELLULAR (XULAM's BCP version 14): one S for 75 min, at 1350, policy bigsnap, shortcut (sAER_HD), ~78 min
# Why (Liv 2027-01-01): the first multicellular family ran for hours and
# finished one whole LittleDi, but its plan then stops splitting, and a stuck
# diamond took its neighbors with it.  ancestor211u is the same Ancestor with
# a body plan of one: each diamond grows, copies its loop, splits in two, and
# so do both daughters.  A stuck one dies alone.  A couple of splits here,
# then config/openended.cmd for the long run.
# It is also the QB's first run of all of XULAM's work since 20270101-132357:
#     instructions an Ancestor211 event 19,491 -> 10,807 (simulator)
#     code cache misses an event        290 -> 121
# 20270101-132357 had: Antenna 788,160 cycles, 16,737 insns; HardCellG
# 1,705,817 and 32,089; MBase 636,541 and 12,501; all, 0.72 ms an event.
#
# 1. WHEN does the first `ROOT SPLIT` come, and the next ones?  The
#    multicellular family's: 552 scy (28 min), 910 (46 min).  In the simulator
#    (4 tries) the first came at 2000 to 2800 events a site, and both
#    daughters had split by 6200 to 10,400: 3 to 4 times as long.
# 2. 'physics timing': cycles and insns an event, by type, against the above.
# 3. 'prints' (new: what the phys prints, as `[print] ...`): every kind of
#    thing printed; 'more not logged' should be 0 or small.  `prints off`
#    hides them on the console.
# 4. 'code cache and hart B stack': misses; headroom (it was 1472 B).
# 5. 'physics failures': none expected.
#
# LONGER: type `source FILE` during a wait, FILE holding a line `wait 7200`:
# it runs before the rest of this script.  Seen enough?  `q c`.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh with BOTH repos fetched: a phys runs only on the VM
# version it was made for.
# The first comment line above is the experiment's name in runsum.txt.
tick slowscan off
policy bigsnap
events shortcut
elide on
grid off
grid crosses tiny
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
wait 120
status
wait 480
status
wait 1200
zhd
status
wait 1200
zhd
status
wait 1500
zhd
status
quit close
