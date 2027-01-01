# EXPERIMENT: XULAM's BCP version 10 (bcopy, atoms at any bit, a 64 KB arena): soak7 again, DReg with bench atoms 5 min, XVirt, XStore, XCopy1 and XCopy3 5 min each, at 1350, policy bigsnap, shortcut (sAER_HD), ~23 min
# Why (Liv 2027-01-01): `bcopy` copies bits in bulk; an atom value may
# start at any bit; the arena is 64 KB, so a phys has 48 KB less room (of
# ~962).  XCopy1 and XCopy3 show bcopy; XStore and XVirt check that every
# answer is still right, now with refs to atoms off a 32-bit word too.
#
#   type    before: cycles, insns   run              now: insns (xsim)
#   DReg    2095, 53.6              20270101-091519  the same
#   Res     944, 17.3               20270101-091519  the same
#   XVirt   28858, 642.6            20270101-091519  the same
#   XStore  107344, 2933.8          20270101-091519  ~2740
#   XCopy1  31352, 795.0            20270101-081133  ~120
#   XCopy3  82956, 2164.0           20270101-081133  ~142
#
# 1. WHAT DOES A 2048-BIT COPY COST?  (XCopy3 - XCopy1) / 2 in cycles/event;
#    it was 25,800.  (An `insn` is now also 256 bits of a bcopy.)
# 2. DID ANYTHING GET SLOWER?  The same bytecode (DReg, Res, XVirt) should
#    cost the same.  Bench `is` was 58.3 L,
#    47.9 F, `as` 55.2, 45.1, `vcall` 87.8, 76.3.  `bcopy` is a new pattern.
# 3. WHAT DOES A CODE CACHE MISS COST NOW?  Chunks are whole
#    words (BCP version 10) and the cache copies words.  The new pattern `miss` is 800
#    calls that each miss 248 bytes: (F cyc - L cyc) / 800.  It was ~3,200
#    cycles by bytes (~13 a byte).
#
# 'physics failures' must be none.  Cache misses: XStore's, ~1.7 an event.
# Stack headroom was 2288 B.
# Read runsum 'run' (XULAM built: the hash sent with this), 'physics failures',
# 'physics timing', 'code cache and hart B stack', 'bytecode
# microbenchmark', 'bolts'.
# Expect: `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1;
# every `seeded` line N/N.  The grid nukes (radius 1150) clear it
# between phases.
# DISK: the feed's local .flv, ~10 GB an hour: ~4 GB.
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh with BOTH repos fetched: MFMx does not compile with
# a XULAM of the other arena size.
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
echo XCOPY: clear the grid, then XCopy1 and XCopy3, one copy and three
nuke 959 540 1150
wait 30
seed 10 C1
seed 10 C3
wait 20
seed 10 C1
seed 10 C3
wait 280
zhd
status
quit close
