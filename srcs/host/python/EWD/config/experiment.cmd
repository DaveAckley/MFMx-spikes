# EXPERIMENT: the packed code cache: soak7 again, DReg with bench atoms 5 min, XVirt 5 min, XStore 6 min, at 1350, policy bigsnap, shortcut (sAER_HD), ~18 min
# Why (Liv 2027-01-01): 20270101-081133 missed the code cache ~7 times an
# event, because every function, however small, took one of its 12 slots
# of 256 bytes.  Chunks are now packed in 64-byte units in the same 3 KB
# (ByteCache.h).  The EWP image changed; the phys and the VM did not.
#
# 1. HOW MUCH FASTER IS XVirt (type 23, XV)?  Its misses should go from
#    27.7 an event to 0, and XStore's (22, XS) from 9.7 to ~2.6 (its code
#    is bigger than the cache).  In 20270101-081133:
#
#   type    cycles/event  insns/event  cycles/insn
#   XVirt   48158         642.7        74.9
#   XStore  114299        2933.8       39.0
#   DReg    2095          53.4         39.2   a control: fitted before
#   Res     944           17.0         55.5   a control
#
# 2. DOES A HIT COST THE SAME?  Bench `call` was 57.9 L, 49.8 F, `enter`
#    62.6, 53.9, `vcall` 87.7, 76.3.
#
# Expect runsum's 'code cache and hart B stack' misses far under last
# time's 6.9 an event (XStore's are what is left), and its stack headroom
# ~70 bytes under 2352.  'physics failures' must be none: XVirt and XStore
# check every answer, so they check the new cache too.
# Read runsum 'run' (mfmxctl HEAD: the hash sent with this, or later),
# 'physics failures', 'physics timing', 'code cache and hart B stack',
# 'bytecode microbenchmark', 'bolts'.
# The prompts show the time since launch now: '12:34 mfmx> '.
# Expect: `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1;
# every `seeded` line N/N.  The grid nukes (radius 1150) clear it
# between phases.
# DISK: the feed's local .flv, ~10 GB an hour: ~3 GB.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh (the EWP image changed).
# The first comment line above is the experiment's name in runsum.txt.
tick slowscan off
policy bigsnap
events shortcut
elide on
grid off
grid crosses tiny
autoseed off
decay DR
dwell 2 4
physics soak7
clock busy
start
feed on
zoom auto
zoom shrink on
zhd
cycle repeat on
cycle start
wait 30
echo DREG: native type 2 vs bytecode DR, and bench atoms
seed 5 2
seed 5 DR
seed 10 7
wait 20
seed 5 2
seed 5 DR
wait 280
zhd
status
echo XVIRT: clear the grid, then XVirt (bytecode only), virtual calls
nuke 959 540 1150
wait 30
seed 10 XV
wait 20
seed 10 XV
wait 250
zhd
status
echo XSTORE: clear the grid, then XStore (bytecode only), stored values
nuke 959 540 1150
wait 30
seed 20 XS
wait 20
seed 20 XS
wait 280
zhd
status
quit close
