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
  BADSUM waits.  Also clean: 20261219-124145 (4 h), 20270101-031432
  (31 min), 20270101-081133 (30 min), 20270101-091519 (17 min),
  20270101-100617 (22 min), 20270101-103542 (22 min),
  20270101-121700 (12 min).  Then watch a few more
  (bolt timeouts, any `.sc` off by a bolt).  Also open: the entering
  side does not check the leader arg (< 4) as the exiting side does,
  so a bad one hangs silently instead of FAILing.

## Bugs

- DISK FULL FREEZES THE CYCLE, QUIETLY (20261218-034539, e5dfea0,
  Liv's Flash phys from XULAM-spikes, autonuke, 10.54 h): at 16594 s
  the QB's disk filled.  The `cycle` tick threw OSError ENOSPC three
  times in a row, and shell.py's _run_due disabled it (MAX_TICK_ERRORS),
  so the supercycle stopped at scy 11176 for good.  mfmxctl went on for
  5.9 h more, with no cycling, no hub reports (LIVEAER 139/0), no
  nukes, and an encoded feed of 0 kbit/s.  The EWPs went on running events
  in their last windows: a flat 983 M per 300 s, against ~880 M
  while it cycled.  The only signs were 3 TROUBLE records and the
  console's 'disabled after 3 consecutive errors'.  Want: an ENOSPC
  (or any error) in `cycle` should not quietly freeze the run.  Shut
  down cleanly (`quit close`) or keep cycling with the logs off, and
  say so loudly.  What filled the disk (Liv's du, the run dir in the
  QB's /tmp): tiles/ 13.1 GiB of the 13.2, the 140 hub logs (at*.mfmk)
  ~100 MB each; host/ 52 MB, all else under 10 MB.  In at3c5.mfmk
  (106 MB, 2.08 M lines) 92% is the hn hart's per-packet trace, a
  LOGPTAG on every inter-hub car sent and received: `.ps` 44% and
  `.pr` 38% (EP_InterHub.cpp shipTC/recvTC), `.pcs` 6% and `.pcr` 5%
  (InterHub.cpp, corner cars), ~50 a second each, since 19feefb
  (2026-11-12).  They stop with the cycle, so the logs filled the
  disk while it cycled: ~2.8 GiB per hour for the box.  FIXED
  2026-12-18 (73fa7f0): `ptrace on|off`, default off; the
  HBF_STAG_PTRACE gate now covers only those four (CrossUtils.cpp
  isPacketTraceTag).  First run with it, 20261218-183759 (23 min):
  the console's quietbox log ended at 95M (508M in 27 min before) and
  runsum still found .pt .pf .cp .ck .bc .sw in all tile logs; a du
  of tiles/ after the next long run would confirm the rate.  Still open:
  the freeze itself, and a warning at `start` when /tmp's free space
  covers less than some hours.  Before the
  run was healthy: 0 bolt timeouts, consensus 0.040 s, 0 torn bolts,
  0 uncorrected FEC, physics failures none, sAER_HD ~3.7, Flash
  49821 cycles/event at 1863.6 insns/event (~26.7 per insn), stack
  high water 816 B, code cache 0.01 misses per million events.

- --abort-on-error MISSES A PHYS THAT IS NOT THERE (found 2027-01-01, a
  mock dry run): `physics NAME` with no such file prints `physics: no
  file ...` and the usage as an ordinary answer, so the script goes on
  and the whole experiment runs `default`.  A build that is behind the
  .cmd does this.  `seed N TYPE` and `decay TYPE` with an unknown type are
  the same.  (Ancestor211's first try on the QB ran `default`, empty.)
  Want: both count as failed lines, so --abort-on-error ends the run.

- SEEDS IN CACHED BANDS CAN VANISH, SILENTLY (suspected 2027-01-01): the host
  writes a seed into the owner hub's T6Grid only, so a neighbor that has the
  band cached can SAVE its Empty over it.  `seed at 959 540 S` (the corner of
  four hubs: 7 x 137, 5 x 108) said Seed@959,540 and the grid stayed empty
  for all of 20270101-131551 (Ancestor211's first QB run, ~5 min after the
  seed): 0 events committed, no physics failures, no bolt trouble, so the S
  never ran an event.  20270101-132357 fits: of 13 seeds, 4 on sites in no
  band and 9 in bands, 8 grew.  Not proven to be why.  Only ~28% of sites are in no band
  (HubGeometry.hub_uncached_rect), so `seed N` loses some too.  AGAIN in
  20270101-135555: `seed 12 S`, all 12 in bands, 12/12 ok, none grew.  Wanted: `seed
  at` says when a site is in a band; maybe `seed N` picks only uncached ones.

- TESTS FLAKY UNDER LOAD (found 2026-12-16): in one full
  run_native_tests.sh while two -j8 cross builds ran beside it, two
  tests failed that pass alone, on the same tree and on a clean
  export of 8d27569:
  * ethlinks_test: 10 checks (bringUpSeams not empty, "no longer Up"
    missing, eth7 not UP; 733 log lines instead of 939).  Some mock
    bring-up step races a timeout.  Again 2026-12-18, the same 10
    checks and 733 lines, beside XULAM's ctest; passed alone.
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

- XULAM COST PASSES (XULAM's PLAN: inliner, addr, loop rotation, fit
  elision): on the QB XULAM's code costs 1.29x the cycles/event of the
  old compiler's for BFB1, 1.57x for BFB4, 1.08x for mix; bytecode is
  now 3.95x native for FB1, 4.44x for FB4, 5.84x for DReg, 3.76x for
  Res (CLOSED_ISSUES 2026-12-18).  FB4 (534 insns/event, was 370) has
  the most to win.  Measure again with config/experiment.cmd's
  default-on-XULAM run, which carries its own native yardsticks.
  VM 2's own per-op costs are targets too (20261218-200209,
  CLOSED_ISSUES): a ref access ~20 cycles over VM 1's (getr, addr),
  setr ~12, call + ret ~100 cycles, vcall ~180 over a plain call.
  XULAM PHASE 5 (2026-12-19, XULAM steps a1 and a3) makes every
  function take self as a ref, behave included (Liv: uniform), and
  atomout take a window ref: the in-tree phys run the same, at more
  instructions (XULAM gate3 against the old compiler: dreg and bfb
  1.68x, were 1.51x and 1.45x; mix 1.11x, was 1.05x); EWP image
  174,132 bytes (was 174,004).  MEASURED in 20261219-011843
  (CLOSED_ISSUES): cycles/event +10% DReg, +31% Res, +26% FB1, +25%
  FB4 (bytecode / native now 6.09x, 4.60x, 4.60x, 5.72x).  Targets
  for the passes: the call + ret per event, and atomout's EXT dispatch
  and window checks on every self-copy (FB4: ~40 an event).  XULAM a2
  (2026-12-19) made self-copies `acopy` (2 instructions shorter: gate3
  bfb and default 1.47x/1.48x, were 1.68x; Flash 1.89x, its Atom&
  builds refs) and gave every phys class records; EWP image 177,092
  bytes (was 174,132).  The soak5 soak RAN CLEAN, 20261219-124145
  (CLOSED_ISSUES 2026-12-19): a2 won back 2-13% of the cycles; now
  bytecode / native 5.95x DReg, 4.36x Res, 4.39x FB1, 5.41x FB4.
  20270101-031432 (XULAM e5cedd8, 31 min): 5.85x, 4.54x, 4.26x, 4.96x.
  20270101-081133 (soak7, XULAM 5c7efe7): 6.07x, 4.54x, --, 4.95x; XULAM's
  slices b (virtual calls) and c (transients, arrays) ran clean
  (CLOSED_ISSUES).

- CALL AND RET COST ~4 CYCLES MORE EACH SINCE XULAM'S BCP VERSION 9
  (20270101-100617, bench `call`; 1 to 2% on DReg, Res and XVirt).  The
  likely cause: the arena's bump pointer is kept in bytes and saved in
  words.  Idea: keep it in words in the Machine too (vm.h mArenaTop).

- VM 2 ON MFMx: DONE, the gate passed in 20261218-200209
  (CLOSED_ISSUES; XULAM phase 4).

- ANCESTOR211U (unicellular) has not run on the QB yet: experiment.cmd
  (75 min), then openended.cmd (until `q c`).  In the simulator: 4 tries of
  4, one S makes four diamonds by 10,400 events a site, 0 faults; a diamond
  whose root is killed goes alone.  A bite of radius 7 out of the top heals
  within 50 events a site; one of radius 4 through a loop leaves it broken
  (2 tries of 3; no codon is ever rewritten).

- WHICH CHECK FAILS IN ANCESTOR'S EdgeHG (20270101-135555: 14 in 7.2 h, all
  ZERO)?  Since 1588ae6 a fail's file and line print: read 'prints' in the
  next run.

- A DIAMOND THAT LOSES ITS BODYMODEL NEVER SPLITS (Ancestor211's WE,
  CLOSED_ISSUES 2027-01-01 'THE FIRST MULTICELLULAR RUN'): both cutter
  keys wait at the root.  Why is not known.  ancestor211u may meet it.

- PRINTS FROM THE EWPS (`.em`, 2027-01-01) have not run on the QB yet:
  experiment.cmd's Ancestor211 prints as each S starts and at each
  division (ROOT SPLIT).

- BYTEPHYS.md AFTER SLICE G: the machine's spec and the language now
  belong to XULAM (its docs).  Sections 2-7 (the machine) MOVED to
  XULAM's docs/VM.md on 2026-12-18 (VM 2 slice f), leaving MFMx's
  side.  Left: section 13 still describes the old compiler at length,
  and sections 8 and 11 VM 1; trim to MFMx's record (history,
  measured cost, the EWP's and host's sides).

The ideas list is DEFERRED_ISSUES.md, 'Moved from OPEN_ISSUES
2026-12-11' first (cleanup leftovers, stream bitrate, atom symbols,
WOW numbers, loadable physics, cross-element calls, code cache units,
xulam Int's later slices).
