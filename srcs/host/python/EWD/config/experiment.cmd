# EXPERIMENT: ANCESTOR211 OPTIMIZED, AND PRINTING (XULAM's BCP version 14): one S for 90 min, at 1350, policy bigsnap, shortcut (sAER_HD), ~93 min
# Why (Liv 2027-01-01): Ancestor211 reproduced on the QB, grandchildren too.
# How much sooner now?  The compiler inlines small functions and works nothing
# out twice (`mD&&pR(..)` with mD false was ~12% of all it ran), and the VM has
# `sitenum` (a coordinate's site: 33 instructions, 29 times an event).
#
# In the simulator, an event (the same grid, bit for bit):
#     instructions 19,491 -> 10,808; code cache misses 290 -> 121
# 20270101-132357 had: Antenna 788,160 cycles, 16,737 insns; HardCellG
# 1,705,817 and 32,089; MBase 636,541 and 12,501; all, 0.72 ms an event.
#
# PRINTS, new: what the phys prints comes to the console as `[print] ...`.
#   At once, for the S:          [print] atCXY S: [[S STARTUP: Max Class Id: 685]]
#   At each division, once:      [print] atCXY DiamondCutter: ROOT SPLIT ...
#   (the rest of that line, and some after it, is Ancestor211's own debug
#   output, which it turns on for the cut).  `prints off` hides them all.
#
# 1. 'physics timing': cycles and insns an event, by type, against the above.
# 2. WHEN does the first ROOT SPLIT come, and the next ones (the grandchildren)?
# 3. 'prints': every kind of thing printed; 'more not logged' should be 0 or
#    small.
# 4. 'code cache and hart B stack': misses; headroom (it was 1472 B).
# 5. 'physics failures': none expected.
#
# LONGER: type `source FILE` during a wait, FILE holding a line `wait 7200`:
# it runs before the rest of this script.
# DISK: ~1 GB an hour while the grid is mostly empty.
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
physics ancestor211
decay S
dwell 2 4
clock busy
start
feed on
zoom auto
zoom shrink on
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
wait 1200
zhd
status
wait 1200
zhd
status
quit close
