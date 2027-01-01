# EXPERIMENT: ANCESTOR211B ON THE QB (its classidof bug fixed): one S for 20 min, then a dozen more for 10 min, at 1350, policy bigsnap, shortcut (sAER_HD), ~32 min
# Why (Liv 2027-01-01): "I have to see how slow/fast this goes!"  Liv's
# Ancestor211, compiled by xulam: 63 elements, 197 KB of bytecode.  In the
# simulator one S grows a diamond that keeps moving and growing, ~1,000 atoms
# by 1,000 events a site, with a second sequencer loop.  (ancestor211.phys,
# the first build, froze: XULAM had a class id wrong.)
#
# THE PHYS IS NOT IN THE REPOSITORY (it is Liv's own physics): put the file
# ancestor211b.phys (beside the bundles) into this EWD directory first.
#
# WHAT ITS EVENTS TAKE (simulator, instructions): half at most 17,500, 99% at
# most 133,750, the longest 467,000; at ~50 cycles each that is 0.6 ms, 5 ms
# and 17 ms.  An event may run 500,000 now (10,000 before), and the VM has
# 252 local slots and 32 calls (64 and 16): hart B has 880 bytes less for its
# stack.
#
# 1. DOES IT GROW?  Watch the feed; census: HG (hard cells), MB (membrane),
#    Aa (antennae).  A whole diamond takes ~250 events a site.
# 2. HOW SLOW?  'physics timing': cycles and insns an event, by type.
# 3. 'physics failures': the simulator has none now, so any is news.
# 4. THE CODE CACHE: misses an event, and bytes.  197 KB through 3 KB.
# 5. THE STACK: headroom was 2288 B; expect ~1400.
# 6. BOLTS: consensus waits for the longest event; it was ~0.03 s.
#
# Read runsum 'run' (XULAM built: the hash sent with this), 'physics timing',
# 'physics failures', 'code cache and hart B stack', 'bolts', 'census'.
# Expect: `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1;
# every `seeded` line N/N.
# DISK: the feed's local .flv, ~10 GB an hour: ~6 GB.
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
physics ancestor211b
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
wait 30
# (1027, 486): mid-hub, never cached.  959 540 is the corner of four hubs,
# and an atom the host writes into a cached band can be lost.
echo ONE: a single S near the middle
seed at 1027 486 S
wait 120
status
wait 180
status
wait 300
status
wait 600
zhd
status
echo MORE: a dozen more, anywhere
seed 12 S
wait 300
status
wait 300
zhd
status
quit close
