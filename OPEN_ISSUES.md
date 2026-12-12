# OPEN ISSUES (what needs work now)

Short, punchy, current.  Rules (CLAUDE.md sec 2): fix something -> MOVE
its entry to CLOSED_ISSUES.md (numbers kept, story cut) in the SAME
commit; find something and do not fix it -> add it here before the turn
ends.  Anything parked on purpose, or an idea nobody is working on,
goes to DEFERRED_ISSUES.md instead.  Design detail lives in BYTEPHYS.md,
GEOMETRY.md, HANDOFF.md and ERISC_NOTES.md, not here.  Older code
comments and .cmd headers cite entries that have since moved: find
them in DEFERRED_ISSUES.md or CLOSED_ISSUES.md, or in an old copy
(`git show 954157f:OPEN_ISSUES.md` for the 2026-11-28 file, `git show
83539ab:OPEN_ISSUES.md` for the one before the 2026-12-11 cleanup).

## Current work

- BOLT TIMEOUT 20261211-115313 (4c2c4d0): bolt #947 NEW_LEADER(1,474)
  timed out at 1618 s, bh1 137/140, lamers at1c3, at1a7, at14b; the
  cycle froze.  DIAGNOSED from the tile logs: the lamers logged `.sc:1`
  then an `.xw` SAVE heartbeat to the end, i.e. they took bolt 182's
  command (NEW_LEADER) with bolt 181's args (RUN_EVENTS 473, 1): next
  leader 473, a SAVE that never finishes.  Cause: the T6
  (_boltDetectorNC) accepts a block when header, ankle and footer
  (words 0, 11, 15) match and does not check the body, and the host
  wrote all 16 words in one write-combined burst, fenced only after.
  A TORN BODY UNDER COMPLETE MARKERS.  FIX BUILT d49d4a8 (Liv: host
  order only): the bolt goes through writeToWordsOrdered (body and
  ankle, sfence, footer and header).  It relies on the multicast
  keeping the two batches in order; the body check is the fallback
  (DEFERRED_ISSUES 'Cleanup leftovers').  Run 1: 20261211-135207
  (1132 bolts, 0 timeouts, no torn bolts).  One clean run proves
  little against one timeout in a dozen-plus runs: watch a few more
  (bolt timeouts, any `.sc` off by a bolt).  Also open: the entering
  side does not check the leader arg (< 4) as the exiting side does,
  so a bad one hangs silently instead of FAILing.

- MIX BUILD COST (from XULAM INT, CLOSED_ISSUES 2026-12-11): mix runs
  ~150 cycles/event slower on every build since c6daaff (Int slice 1)
  than on 4c2c4d0, at the same ~82 bytecode insns/event: 3606 on
  4c2c4d0 (20261211-014826, rerun 20261211-115313: 3606 again), ~3760
  after (20261211-031939, -041502, -071015), and the Int step itself
  costs nothing (MixerU 3756 vs Mixer 3760 in one build).  Only
  c6daaff touched the machine (the signed decode in getr/setr/addr,
  fit, ext); the microbenchmark puts the decode at ~30-40 of the 150.
  Liv: L1 is banked, with other contenders (NoC, other harts) on the
  banks, so hot code landing at new addresses may shift cycles
  systematically but opaquely (ERISC_NOTES 9.25: hart B shares L1
  port #2 with NC and T0).  TRIED: T0 off port #2 (f812d64, T0 reads
  the AI clock once a milli): 20261211-135207 Mixer 3791, MixerU 3780,
  a touch slower, so T0's spin load was not it.  Next ideas (Liv's
  go-ahead): read NC's runHTFuncsNC loop; the padding test (the same
  build with the interpreter moved by several sizes, 16 B .. a few KiB,
  to see how far cycles/event swing with layout alone).

## Waiting on a QB run

- THE 2026-12-11 CLEANUP ROUND, first QB run (needs build_all.sh:
  PHASER.h is shared): host only in effect (the T6 images compile the
  same).  Expect a run like 20261211-135207 with no `QB::IHHThread`
  or `HUBVALUE` console lines and the boot banner 'non-blocking
  firePHASER: start() will pre-settle HOLD_AT_BIRTH'.  One behavior
  change: the log cars go back to the tiles through
  writeToWordsOrdered (CLOSED_ISSUES 'OurTLBs cleaned up'); watch that
  tile logs keep arriving (560 in tiles/) and the feed's AER.

- XULAM IN THE WHEEL (2026-12-06): `xulam --help` in the venv and an
  out-of-tree build.args work on the QB (03bd9fb).  Still to see:
  `mkdir blinky && cd blinky && xulam --init && make`, then a run with
  `physics PATH/blinky.phys` (MyElement has only been compiled, never
  run: expect sparse blinking; runsum `.bv` LOADED 1); and the
  `mfmxctl` command (srcs/host/python/ctl.py.in; the selftest only
  simulates it): after build_all.sh, `mfmxctl --help` from any
  directory, then a real run started that way.

## Bugs

- SEAM SMOKE TEST FAILS, bh2 -> bh3 only (20261207-095627 and
  -163934: bh2:eth7 -> bh3:eth7; 20261211-041235: bh2:eth11 ->
  bh3:eth11).  The preflight has every link Up, then `start`'s
  queue-2 smoke packet never arrives (peer rx seq 0x00 -> 0x00 after
  500 ms, tx q2 status 0, ports up, retrain 0/0, heartbeats moving;
  in -041235 fec uncorrected 101 -> 125 at bh2, 0 at bh3).  Handled
  cleanly (T6s not released, links down, clock idled; a TROUBLE
  record); bringUpSeams now retries a link once and says what both
  ends looked like.  Physical, not our code: always bh2 -> bh3, on two
  ports, so suspect bh2's end of those cables or bh2's ports.  Next
  (Liv): reseat bh2:eth11 <-> bh3:eth11; if eth7 or eth11 fails again,
  swap that cable with a good one of the same seam (eth6, eth10): the
  fault following the cable = the cable, staying = bh2's port.  Every
  run logs each link end's FEC counts (LINKFEC, runsum 'eth links'),
  so a sick link shows by name: 20261211-135207 had 0 uncorrected on
  all 32 link ends.

## Next work (needs Liv's go-ahead)

The ideas list is DEFERRED_ISSUES.md, 'Moved from OPEN_ISSUES
2026-12-11' first (cleanup leftovers, stream bitrate, atom symbols,
WOW numbers, loadable physics, cross-element calls, code cache units,
xulam Int's later slices).
