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
  (DEFERRED_ISSUES 'Cleanup leftovers').  Clean runs: 20261211-135207
  (1132 bolts, 0 timeouts, no torn bolts), 20261211-225443 (1130, 0,
  none).  THE ORDERED WRITE DID NOT FIX IT: 20261212-011521 (f371dcb;
  Liv's new Flash element, not involved) bolt #923 NEW_LEADER(3,462)
  timed out at 1626 s on bh1 only, 105 lamers (every EWP), all 35
  hubs acked.  All 35 bh1 hubs logged `.sc:1` (the others `.sc:462`):
  they read bolt #922 RUN_EVENTS(461)'s body (461, mute word 1) under
  #923's markers, while their ack echoes show #923 whole, so the body
  landed in L1 AFTER the footer and header despite the host's sfence
  between them.  The EWP slots show bolt #922's markers and body with
  #923's bolt header word.  So host write order is not kept all the
  way to L1 (the PCIe-to-NoC path or the multicast), and only a
  T6-side check of the body can be trusted.  FIX BUILT (Liv
  2026-12-12): a body checksum in the block's padding word 12
  (PhaserBlock::setCheck/isIntact, PHASER.h), set by the host, checked
  by the T6 once per new arrival; while it fails the T6 waits, marking
  BOLTR_BADSUM:SEQ (LOG and HB) and BOLTR_SUMOK:SEQ:FAILS when it
  passes; runsum 'torn bolts' counts both.  The bolt write is plain
  again (writeToWords, then the sfence; Liv 2026-12-12), so the BADSUM
  counts measure how often a plain write tears.  Needs build_all.sh.
  Expect 0 timeouts and, now and then, a few BADSUM waits that
  resolve.  First run: 20261212-164059 (c756503, plain write +
  checksum, Liv's Flash, 27.5 h): 60,066 bolts, 0 timeouts, 0 torn
  markers, 0 BADSUM waits in 560 tile logs, 0 physics failures, 0
  uncorrected FEC.  Then watch a few more
  (bolt timeouts, any `.sc` off by a bolt).  Also open: the entering
  side does not check the leader arg (< 4) as the exiting side does,
  so a bad one hangs silently instead of FAILing.

- MIX BUILD COST: parked 2026-12-11 (Liv: cycle-squeezing waits);
  DEFERRED_ISSUES 'Parked bugs and puzzles'.

## Waiting on a QB run

- XULAM IN THE WHEEL (2026-12-06): `xulam --help` in the venv and an
  out-of-tree build.args work on the QB (03bd9fb).  Still to see:
  `mkdir blinky && cd blinky && xulam --init && make`, then a run with
  `physics PATH/blinky.phys` (MyElement has only been compiled, never
  run: expect sparse blinking; runsum `.bv` LOADED 1); and the
  `mfmxctl` command (srcs/host/python/ctl.py.in; the selftest only
  simulates it): after build_all.sh, `mfmxctl --help` from any
  directory, then a real run started that way.

## Bugs

- HOST CPU BURN + SLOW SUMMARY ('HOST CPU BURN'; 20261212-164059, a ~25 h run, Liv
  2026-12-13): after `quit close` finished (AI clock idle), mfmxctl sat
  in write_run_summary for 30+ min, NO DATA on the feed, no runsum.txt
  yet.  `top -H`: ~140 identical threads, ~368 CPU-min each, ~24% each,
  ~3400% in all, so runsum's one Python thread got ~24% of a core.
  Its runsum finally took 4086 s (tile logs 4027 s).
  CAUSE (ours, not a library): the 140 ZHostDecompressor threads, one
  per hub report stream.  On the host lzmfmx's waitALittle() was
  `return true`, so a decoder with no new car spun flat out, all run,
  every run; and nothing stopped them at shutdown (only their
  destructors, at exit).  FIX BUILT 2026-12-13: waitALittle yields for
  64 tries, then sleeps 1 ms at a time (doneWaiting resets it); each
  Blackhole stops its chip's decompressors with its transport thread
  (ZHostDecompressor::stopChip, logged 'stopped N report decompressor
  threads'); mfmxctl ends the feed (RTMPFeed13.stop) before the
  summary; runsum scans tile logs in parallel processes (identical
  result: 560 tile logs 9.2 s serial, 2.2 s with 8 workers here).
  Needs build_all.sh.  Check on the QB: `top` during a run (mfmxctl
  should no longer sit at thousands of %), the feed's frames and zhd
  health unchanged (a car now waits up to 1 ms), and a quick exit.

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
