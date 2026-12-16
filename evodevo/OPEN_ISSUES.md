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
  uncorrected FEC.  Second: 20261214-001859 (Flash, 25.1 h): 158,678
  bolts, 0 timeouts, consensus mean 0.045 s, max 0.124, 0 torn, 0
  BADSUM waits.  Then watch a few more
  (bolt timeouts, any `.sc` off by a bolt).  Also open: the entering
  side does not check the leader arg (< 4) as the exiting side does,
  so a bad one hangs silently instead of FAILing.

## Waiting on a QB run

- XULAM IN THE WHEEL (2026-12-06): `xulam --help` in the venv and an
  out-of-tree build.args work on the QB (03bd9fb).  Still to see:
  `mkdir blinky && cd blinky && mfmx-xulam --init && make` (the
  wheel's command is `mfmx-xulam` since 2026-12-16), then a run with
  `physics PATH/blinky.phys` (MyElement has only been compiled, never
  run: expect sparse blinking; runsum `.bv` LOADED 1); and the
  `mfmxctl` command (srcs/host/python/ctl.py.in; the selftest only
  simulates it): after build_all.sh, `mfmxctl --help` from any
  directory, then a real run started that way.

## Bugs

- ARC COUNTER AT L1 0x10 (found 2026-12-16, not hit yet): Tenstorrent's
  L1 doc (tt-isa-documentation TensixTile/L1.md) says that on
  Blackhole, with firmware 19.3.0 or later, ARC firmware writes a
  counter at Tensix L1 0x10..0x13: keep code and data out of it
  (tt-metal reserves 0x10..0x1F).  Our hub and EWP images put NC's
  entry jump there (_BUD.S: `nc_setup: j nc_init`, word 4, "NC
  entrypoint must be addr 16"); 0x14..0x1F is padding.  So once the QB
  runs firmware 19.3+ (it has 18.8; arcclk's fmax cap wants 19.8+), a
  counter write between the image load and NC's release from reset
  sends NC to a garbage address.  The other harts' entries (0x0..0xC)
  are clear.  FIX BUILT 2026-12-16 (Liv's plan): NC's entry moved to
  0x20, 0x10..0x1F left empty (_BUD.S `arc_hole`), the host sets NC's
  reset PC from DefinedConstants.h (T6_ENTRY_*, T6_ARC_HOLE_*) and
  loads images around the hole (CodeManager writeImageAroundARCHole),
  so a load never zeroes ARC's counter; _BUD.ld.in ASSERTs every entry
  (checked: a wrong T6_ENTRY_NC fails the link).  Cross-built here:
  hub and EWP have zeros at 0x10..0x1F and NC's jump at 0x20.  Not
  affected: e1fwd (ERISC L1), the t6pp probes (NC still at 0x10, but
  their runners release only B).  Check on the next QB run: NC's work
  shows up as before (any normal run proves it).
  FIRST QB TRY of addbddc died at deploy (T6Image.h:168, NOT_FOUND: no
  cell block): the image block had moved from 0xb0 to 0xa0.  It used
  to just follow .jumpstart, whose size depends on how the linker
  relaxes .balign, and the hole shrank it by 0x10.  Fixed: _BUD.ld.in
  places .imageblock AT T6_IMAGE_BLOCK_ADDR and ASSERTs it; the new
  ewp.bin now differs from 8d27569's only in 0x10..0x23.

- TESTS FLAKY UNDER LOAD (found 2026-12-16): in one full
  run_native_tests.sh while two -j8 cross builds ran beside it, two
  tests failed that pass alone, on the same tree and on a clean
  export of 8d27569:
  * ethlinks_test: 10 checks (bringUpSeams not empty, "no longer Up"
    missing, eth7 not UP; 733 log lines instead of 939).  Some mock
    bring-up step races a timeout.
  * overlay_dim_test: "the same frame twice" (18/19).
  Find which waits are too short before they hide a real failure.

- CONSOLE HEAD LOST ON LONG RUNS (20261214-001859, 25.1 h): mfmxctl's
  console transcript is a deque of 200,000 lines (shell.py), so a long
  run's console.txt starts mid-run (there: at bolt #26496).  runsum then
  has no build line and no commands, and wrongly says "decay: NOT SET".
  FIX BUILT 2026-12-15 (Liv): shell.Transcript keeps the first 20,000
  lines and the last 200,000, with one line between saying how many
  were dropped (selftest checks it).  Check on the next long run:
  runsum's header has the build and commands again.

- ONE UNCORRECTED FEC ERROR, bh0:eth11 (to bh1), 20261214-001859: 0 ->
  1 in 25.1 h, corrected 20M -> 387M, no retraining, no trouble.  No
  visible consequence: 0 bolt timeouts (consensus max 0.124 s), 0
  physics failures, 0 desynced streams, 0 trouble.  The seams use
  TT-link mode, which resends on timeout or drop notice and drops
  duplicates at the receiver (ERISC_NOTES 8), so the bad frame was most
  likely dropped and resent; LINKFEC counts only at bring-up and
  shutdown, so when it happened is unknown.  Watch whether that end
  repeats (SEAM SMOKE below is bh2 -> bh3).

- SEAM SMOKE TEST FAILS, bh2 -> bh3 only (20261207-095627 and
  -163934: bh2:eth7 -> bh3:eth7; 20261211-041235: bh2:eth11 ->
  bh3:eth11; a 2026-12-15 run, id not sent: bh2:eth10 -> bh3:eth10,
  fec uncorrected 11 at bh2, 0 at bh3, the retry failed too).  Three
  of the seam's ports now, always bh2 sending: bh2's card or its end
  more than any one cable.  Whether the seam routing could carry a
  dead link's traffic on a sibling (making it non-fatal): not looked
  at (Liv 2026-12-15: let it go for now).  The preflight has every link Up, then `start`'s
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

- EVENT STORAGE S1 (the 128-byte arena; VM, .phys format,
  build_all.sh): S0, Atom &, built 2026-12-15 (51aea24); the plan is
  DEFERRED_ISSUES 'EVENT STORAGE, a staged plan'.

The ideas list is DEFERRED_ISSUES.md, 'Moved from OPEN_ISSUES
2026-12-11' first (cleanup leftovers, stream bitrate, atom symbols,
WOW numbers, loadable physics, cross-element calls, code cache units,
xulam Int's later slices).
