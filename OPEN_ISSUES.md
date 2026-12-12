# OPEN ISSUES (what needs work now)

Short, punchy, current.  Rules (CLAUDE.md sec 2): fix something -> MOVE
its entry to CLOSED_ISSUES.md (numbers kept, story cut) in the SAME
commit; find something and do not fix it -> add it here before the turn
ends.  Anything parked on purpose, or an idea nobody is working on,
goes to DEFERRED_ISSUES.md instead (most of this file's old contents
moved there on 2026-11-28).  Design detail lives in BYTEPHYS.md,
GEOMETRY.md, HANDOFF.md and ERISC_NOTES.md, not here.  Older code
comments and .cmd headers cite sections of the old, long file ("OPEN_ISSUES
'physics as bytecode'", "'CORNER NOTCHES'", ...): find them in
DEFERRED_ISSUES.md, CLOSED_ISSUES.md (2026-11-28 block) or
`git show 954157f:OPEN_ISSUES.md`.

## Current work

- CLEANUP CANDIDATES (Liv 2026-12-11 asked for the top three ugliest
  parts; 1 picked first):
  1. The fossil host supercycle.  REMOVED 2026-12-11 (CLOSED_ISSUES):
     the C++ thread, doASuperCycle and the cache writes; then the
     blocking shootPHASER, the async and legacy bolt APIs, and
     PHASER.h's dead _OLD/_OLDER command lists (SUSPEND_EWPS lived only
     there: nothing has sent or handled it for months).  Left: deploy's
     three 'XXX TRY' host flags (live: they set T6 logging, so a
     behavior change), the unused QB_UNI_UC TLB window (goes with 3).
     Also seen (Liv asked 2026-12-11): the EWP's LiveB.cpp initB has
     had no caller since bb5c983 (StandardLife sets LIVING, the PRNG
     task preloads T2's mailbox, the bytecode state relies on zeroed
     fast RAM; CLOSED_ISSUES 2026-11-28), and beside it a demo T0 task
     (demoT0, `ewpdemo` mark every ~33 s per EWP) and an empty
     TaskEpochFunction_EWPT.  All three could go (EWP image change).
     2x2: the CELL LAB (GEOMETRY.md sec 9) found the 2x2 CELL the only
     cell that fits HD with an obvious tile map; GEOMETRY sec 8 lists
     where it is hard-wired, beside a little unused generality (a 3X3
     hub-count pair, CellBlock's stride).  The SUPERCELL (2x2 hubs) is
     a different thing, now used only by the supercell caching policy
     and the parity code.
  2. The PHASER bolt has no integrity check.  The T6 takes a block on
     its markers (words 0, 11, 15) and trusts the body; correctness
     rests on the host's write order and the multicast keeping it
     (d49d4a8).  Two freezes came from this protocol (lost acks, then
     20261211-115313's torn body).  A body checksum (or the nonce in
     the ankle covering the args) plus the entering side's leader-arg
     check would make a bad bolt FAIL loudly, not hang.
  3. OurTLBs is a grab bag: TLB windows, pinned host RAM, the log and
     acache transports, the PHASER and fleet reset in one 1166-line
     class, with 'AHAX_' names (109 uses) for its basic constants and
     5 #if 0 blocks.  Its two writers, writeToWords and
     writeToWordsOrdered, leave the caller to pick; the bolt bug was a
     caller picking the plain one.  Split it, and make a marker-bearing
     block's ordered write the type's job.

- BOLT TIMEOUT 20261211-115313 (4c2c4d0; T6 code as on develop but
  for the EWP's BytePhys.h): bolt #947 NEW_LEADER(1,474) timed out at
  1618 s, bh1 137/140, lamers tlbi 23, 77, 129 (at1c3, at1a7, at14b);
  the cycle froze, the rest of the run was dead air.  The lamers' host
  PHASER slots still held their complete ack for 181 (seen 181 want
  182): they never acked 182, whether they missed the bolt or stalled.
  The first timeout since the lost-acks fix (2026-12-05; a dozen-plus
  clean runs since).  DIAGNOSED from the tile logs (Liv sent the run
  dir): all 137 other hubs logged `.sc:474`; the three lamers logged
  `.sc:1`, then `.xb:0` and an `.xw` SAVE heartbeat every second to the
  end.  Bolt 181 was RUN_EVENTS with args (473, 1) (the lamers' own ack
  slots echo them).  So the lamers took 182's command, NEW_LEADER, with
  181's ARGS: scy 1, next leader 473, and a SAVE for corner 473 never
  finishes.  Cause: _boltDetectorNC (T6PhaseLockedLoop.cpp) accepts a
  block when header, ankle and footer (words 0, 11, 15) match, but the
  args between are not checked, and shootPHASER writes all 16 words in
  one write-combined burst with the sfence only after it, so they land
  in any order.  A TORN BODY UNDER COMPLETE MARKERS.  FIX BUILT
  2026-12-11 (Liv: host order only): shootPHASER and firePHASER write
  through OurTLBs::writePhaserBlock, i.e. writeToWordsOrdered (payload
  and ankle, sfence, then footer and header, as the cache cars have
  done since 4573687) and flushPhaserWrite.  It relies on the
  multicast keeping the two batches in order; a T6 body checksum stays
  the fallback if a torn body shows up again.  Watch: bolt timeouts,
  and any `.sc` off by a bolt in the tile logs.  FIRST RUN
  20261211-135207 (d49d4a8): 1132 bolts, 0 timeouts, no torn bolts;
  one clean run proves little against one timeout in a dozen-plus
  runs, so it stays open for a few more.  Also: the
  entering side does not check the leader arg (< 4) as the exiting side
  does, so a bad one hangs silently instead of FAILing.
- XULAM INT, slice 1 (Liv 2026-12-11: "we need Int", go): Int and
  Int(n) as ulam has them, saturating; signed wins; unary minus.
  Machine: `fit` and `ext` (the EXT page, with sadd ssub smul sdiv smod
  slt), Int fields by getr/setr/addr's OFF top bit.  BUILT 2026-12-11
  (BYTEPHYS.md secs 4, 5.4 'Int fields', 12, 13 'Int'); host-tested
  (bytephys_test testInts, TInts; xulam_test 191).  RAN ON THE QB:
  20261211-031939 (60d4f3f, mix's Hue.step in Int: ssub, sadd, fit's
  signed modes): 5.46G events, no physics failures, 0 bolt timeouts.
  OPEN: 3763 cycles/event vs 3606 in 20261211-014826 (+4.4%) at the
  same 82 insns/event.  The microbenchmark (20261211-035900, BYTEPHYS.md
  sec 10 'Int timed'): the signed decode costs ~2-3 cycles per getr and
  addr, none on setr, so perhaps 30-40 of the 157; EXT ops cost ~23-31
  cycles over primary but are rare in mix.  The rest is unexplained.
  The repeat (20261211-041502, 7b3e8ab, same code and script): 3764
  cycles/event, 82.1 insns/event, 5.49G events: the +157 is real, not
  run-to-run spread.  A/B BUILT 2026-12-11 (Liv: go): mix's MixerU
  (type 12) is Mixer with the Unsigned step, run beside it in one
  build (experiment.cmd: 10 seeds of each); runsum's type 11 vs type
  12 splits the step's own cost from the build's.  RAN 20261211-071015
  (750d40a): Mixer 3760 cycles/event (1.67G events), MixerU 3756
  (3.69G), both ~82 insns/event: the Int step costs nothing
  measurable.  The +150 over 3606 is the build's (the Int machine
  changes, image layout) or 3606 was a low run; the 3606 build
  (4c2c4d0) was never repeated.  Next (Liv: go): branch
  rerun-4c2c4d0 (in the bundle) reruns 20261211-014826 on its own
  build; near 3606 = the build costs, near 3760 = 3606 was low.
  Liv 2026-12-11: L1 is banked, with different contenders (NOC traffic,
  other harts) on different banks, so hot code or data landing at new
  addresses may shift cycles systematically but opaquely.  If the
  build costs, layout is a live suspect beside the signed decode; one
  test: the same build with padding that moves the interpreter, to see
  how far cycles/event swing with layout alone.  The L1 facts known
  (ERISC_NOTES 9.25): 16 banks on Wormhole, the interleave unstated,
  so pad by several sizes (16 B .. a few KiB).  The port map (9.25):
  hart B shares port #2 with NC and T0, whose spin loops take turns
  from it.  Seen in passing, not changed: FastT0.cpp stepT0 reads
  hb.mAIClockFrequency (L1) at the top of every spin, before its
  "don't hit L1 til new milli" test (not volatile, but with calls in
  the loop probably one load a spin; the disassembly is not checked);
  NC's runHTFuncsNC not yet read.
  THE BUILD COSTS: the rerun on 4c2c4d0 (20261211-115313) ran at 3606
  again (4.45G events, 82.4 insns/event), so 3606 vs ~3760 is the
  build, repeatably: of the EWP changes since, only c6daaff (Int slice
  1: the signed decode in getr/setr/addr, fit, ext) touches the
  machine.  Suspects: the decode itself (bench: ~30-40), and code
  layout (banks, icache).  BUILT 2026-12-11 (Liv: try it):
  T0 keeps the clock in fast local RAM (fT0.mAIFreq) and reads hb once
  a milli; experiment.cmd reruns the A/B mix to compare with
  20261211-071015 (3760 / 3756).  RAN 20261211-135207 (d49d4a8):
  Mixer 3791, MixerU 3780 cycles/event (2.64G, 2.78G events, ~82
  insns/event): +0.8% and +0.6%, a touch slower, not faster.  T0's
  per-spin L1 load was not what B was waiting on (the change also
  moved T0 code, so a small layout shift is possible).  Left: NC's
  runHTFuncsNC, and the padding layout test.
  Fixed on the way: ext ops counted as no instruction (L_EXT's stray
  `--used`), which made that run's sadd and slt rows wrong.
  SLICE 2 BUILT 2026-12-11: value casts `(Int(n)) x`, `(Unsigned(n))
  x`, `(Bool) b`, saturating, compiler only (BYTEPHYS.md sec 13 'Int');
  TInts and xulam_test 194.  Later: arrays of Int (a sign-extending
  getel), casts to typedef'd types.

## Waiting on a QB run

- XULAM IN THE WHEEL (2026-12-06): xulam half DONE 2026-12-07 on the
  QB (03bd9fb): `xulam --help` in the venv, and an out-of-tree
  build.args (test10: -I .../physics/phys, bfb dreg aging.ulam) made
  test10.bcp; after the 2026-12-07 renames (aging.xulam) it made
  test10 again, and now makes test10.phys.  New (2026-12-07): `mkdir
  blinky && cd blinky && xulam --init && make`, then a run with
  `physics PATH/blinky.phys` (its start element MyElement autoseeds;
  'start' says `seeding type: ME = 7, blinky's start element`; runsum
  `.bv` LOADED 1): MyElement has only been
  compiled and read, never run (expect sparse blinking).  Still to see: a run with the default phys (BFB1, BFB4,
  DReg, Res together; bfbdreg until 2026-12-09, now loaded by every
  run that chooses no phys), and the new `mfmxctl` command (2026-12-07,
  srcs/host/python/ctl.py.in; selftest installed_command only
  simulates it): after build_all.sh, `mfmxctl --help` from any
  directory, then a real run started that way.

- Lost-acks fix (2026-12-05, Bugs: FOURTH CASE): T6 acts on a PHASER
  bolt only when the block is complete, and the host fences its
  multicast write of the bolt.  Both first compiled by the QB build.
  Watch: no whole-chip EWP freezes over several multi-hour runs (it
  was 4 in 12), and grep the tile logs for BOLTR_TORN to see whether
  torn blocks still arrive (now harmlessly waited out).  Run 1 of
  several: 20261205-141809 (ea87e38, 3.36 h, 3488 cycles, 0 timeouts,
  RUN_EVENTS max 0.252 s).  Its BOLTR_TORN count is unknown (an EWP
  LOGPTAG lands in tiles/*.mfmk, not in the tgz's all.mfmk tail), so
  runsum now counts them: its `torn bolts` section, which says `none`
  when there were none.  Run 2: 20261205-203819 (74a3273, 3.36 h,
  3510 cycles, 0 timeouts, RUN_EVENTS max 0.264 s), torn bolts: none
  in 560 tile logs.  So with the sfence no T6 saw a partial block in
  ~7000 bolts.  runsum took 214.6 s (tile logs 213.8 s) on 3.0G.
  Run 3: 20261206-010933 (64e26e9, at 1350, 31 min, 1071 bolts):
  0 timeouts, torn bolts none.  Runs 4-5: 20261206-015132 (800) and
  -024143 (1350), 46 min each, honest: 0 timeouts, torn none.
  Run 6: 20261206-035735 (52d8163, 1350, 3.02 h, 3169 cycles, FB1
  with 73 nukes): 0 timeouts, RUN_EVENTS max 0.261 s, torn none.
  runsum took 345.7 s (the feed shows NO DATA meanwhile; Liv: keep it).
- HOLD_AT_BIRTH laggard, init race fix (built 2026-11-27).  Cause: in
  HartTaskerPrivate::run a hart still walking an epoch's rows with its
  local copy hit the out-hart assert on a row naming a hart that had
  already gone out, before checking 'already done' (HartTasks.cpp:114 in that build,
  run 20261127-122216, hub at023, h0/h1 died, 139/140 acks, no events).
  Fix: test 'already done' first, assert only for an out hart that never
  did the task, EACH there on hb only.  Clean boots since: 18 (141156,
  151122, 154951, 163420, 182009, 200923, 204054, 224448,
  20261128-003440, -014339, -022755, -030540, -083650, -111403,
  -120208, -123157, -140320, -145139).  Move to
  CLOSED_ISSUES after a few dozen.  May also have been the 2026-11-21
  seam21 laggards.

## Bugs

- SEAM SMOKE TEST FAILED ON ONE LINK (20261207-095627, 93cee52): the
  preflight had all 32 link ends Up in 5.0 s, then `start`'s bring-up
  failed: `bh2:eth7: smoke packet never arrived (RX sequence did not
  advance) toward bh3:eth7`.  First time seen in any console we have;
  every earlier bring-up passed the queue-2 smoke test.  Handled
  cleanly (T6s not released, no link left up, clock idled; runsum's
  first real TROUBLE record).  Watch: rerun; if bh2:eth7 <-> bh3:eth7
  fails again, suspect that port or cable.  Idea if it recurs only
  now and then: retry the bring-up once on a smoke failure, as the
  preflight already retries link training.  Next run 20261207-102449
  (6bc474a): the preflight needed 3 extra resets (a different pair
  not Up each round: bh1/bh3 eth13, bh0/bh1 eth10, bh0/bh1 eth7;
  earlier runs took 1-3 rounds), then every smoke test passed and the
  run went 2082 s with 0 trouble records.
  AGAIN 20261207-163934 (5502d90): the SAME link and direction, bh2:eth7
  -> bh3:eth7 (2 of today's 5 bring-ups; the bh2<->bh3 eth6 link just
  before it passed both ways), preflight all Up with no extra resets.
  Since then (see git log): a smoke failure says what both ends looked
  like (peer rx seq before/after, polls, tx q2 status, port, retrain,
  heartbeat, fec uncorrected), and bringUpSeams retries that link once;
  one up on the retry is said under `eth-seams up:` and is a TROUBLE
  what=link record.  Next: read the numbers of the next failure or
  retry (rx seq moved late = slow; never moved, retrain up = the link
  retraining under us; never moved, all quiet = TX side or cable);
  Liv can reseat or swap the bh2<->bh3 eth7 cable to see if it moves.
  THIRD 20261211-041235 (7b3e8ab), a different port, the same seam and
  direction: bh2:eth11 -> bh3:eth11, both tries: peer rx seq 0x00 ->
  0x00 after 500 ms, tx q2 status 0 (bh2 thinks it sent), ports up,
  retrain 0/0, heartbeats moving, fec uncorrected 101 -> 125 at bh2 and
  0 at bh3.  So the link trained but is sick: bh2's receiver takes
  uncorrectable FEC errors from bh3, and bh2's frames never reach bh3
  (nothing at all, not even damaged ones).  Physical, not our code: all
  three failures are bh2 -> bh3, on two ports (eth7 twice, eth11), so
  suspect bh2's end of the bh2<->bh3 cables or bh2's ports.  Next (Liv):
  reseat bh2:eth11 <-> bh3:eth11; if eth7 or eth11 fails again, swap
  that cable with a good one of the same seam (eth6, eth10): the fault
  following the cable = the cable, staying = bh2's port.  Liv does not
  yet know which cables join which cards: pulling one end of any cable
  and booting (`--boot -c 'quit close'`) makes the preflight name both
  ends of the link it carries.  Meanwhile, since 2026-12-11 every run
  logs each link end's FEC counts at bring-up and before the shutdown
  (LINKFEC records, runsum's 'eth links'), so a sick link shows by name
  across runs without pulling anything.
- runsum says `decay: NOT SET (the default autoseed type applies, not
  4)` for a run with no `seeding type:` line (20261207-095627: `start`
  failed before it printed one).  Since 7a0b1fa there is no default
  autoseed type; the fallback (COMPAT(no-seeding-line)) should say
  only that the run printed no seeding line.

- WHOLE-CHIP EWP ACKS LOST, FOURTH CASE: THE LAST WORD (20261205-122746,
  ce938b7; snapshot copied while the run was still going).  Bolt #2008
  RUN_EVENTS(1004) timed out: chips 1-3 140/140, chip 0 35/140, all 35
  hubs acked and all 105 EWPs did not (chip 0 again).  This time the
  host-slot printout ran (its first QB compile was fine).  Every one of
  the 105 lamer slots in host RAM reads TORN, all torn the same way:
  words 0-14 hold the new bolt (header 0202db2c, nonce 0xdb = 219,
  ankle at word 11 too), but word 15, the footer, still holds the
  previous ack's 0202da2c (nonce 218).  The two ackers shown (at023,
  at043, both hubs) hold 0202db2c there.  The L1 dumps (dumps/10, all
  140 chip-0 tiles; runs-2026-12/tools/phaserl1.py) show the PHASER
  block at L1 0x40 complete on every tile, word 15 = 0202db2c.  So the
  EWPs sent a 64-byte block whose last word was still the old one, and
  the L1 copy was fixed afterward.  The ack never came in late: onPhases
  still 35/140/140/140 2440 s after the freeze, at `q c` (the EWP sends
  its ack once; host RAM kept the torn copy).
  Leading explanation: the host writes the bolt to every tile of a chip
  with ONE multicast `writeToWords` (firePHASER and shootPHASER, TLB
  AHAX_TLBI_L1_MULTI) with NO sfence.  The car path's
  writeToWordsOrdered has one, because the TLB mapping is
  write-combining.  If the last store (word 15) is left in a
  write-combining buffer, chip 0 gets words 0-14 first and word 15
  later.  The EWP does not wait for it: _boltDetectorNC accepts a bolt
  as soon as `pay.isValid()` (the seq bytes in the payload) and never
  checks the block's header/ankle/footer (isComplete).  EWPs ack in
  tens of ms (RUN_EVENTS consensus is 50-160 ms), so they echoed the
  block from L1 before word 15 landed; the hubs evidently sent theirs
  later, after it did.  One multicast per chip explains the
  all-or-nothing, whole-chip pattern of all four cases, and the
  untouched PLL bytes (the software did send).  Not proven: no direct
  measurement of how long word 15 was late, and it needs it to be late
  by tens of ms.
  Fix (Liv, 2026-12-05): T6 _boltDetectorNC (EWPs and hubs alike) now
  acts on a bolt only when `pay.isValid()` AND `pb.isComplete()`
  (header = ankle = footer), so a block still arriving is never acted
  on or echoed; a torn block it sees logs BOLTR_TORN:<seq> once per
  bolt in the tile log, so a QB run shows whether (and how often) the
  late word happens.  Host, too (Liv): shootPHASER and firePHASER keep
  the bolt as ONE multicast `writeToWords` but follow it with an
  sfence (flushPhaserWrite in OurTLBs.cpp), so no tail of the block
  can sit in a write-combining buffer.  That does not order the words
  within the block; the T6 completeness check covers that.  See the
  waiting list.
- WHOLE-CHIP EWP ACKS LOST, THIRD CASE (20261205-032013, a1d4bcf,
  dave210: ewsnap10, `physics dreg`, ONE DReg on chip 0 hub at023, 80
  seeds, 0 nukes; preflight needed 1 extra reset).  At scy 1908 (~1.8 h
  in) NEW_LEADER(1,1908) timed out: chips 1-3 140/140, chip 0 35/140 --
  all 35 hubs acked, all 105 EWPs did not, frozen for the 5246 s left.
  The same picture as 003637 below, now with `bolt dump chip` L1s
  (dumps/10): all 105 chip-0 EWPs read Arrived/Acked/Returned/
  NewestRcvd/NewestRetd = e9 e9 e9 02 02 at 0x1ee8c (hubs the same at
  0xf652c; 0xe9 = 233 = bolt #3815's seq, 662 bolts after 003637's 83),
  and all.mfmk slowscans show NEWACK:233 and BOLTR_2ACK:233 on all 105
  EWPs of every chip (runs-2026-12/tools/pllfixed.py, ackscan.py).  So
  the software issued every ack again and the writes never landed.
  Slowscan PC samples (680 EWP + 224 hub scans per chip, all after the
  freeze; tools/pcsamples.py) put chip 0's EWP and hub harts in the
  same functions at the same rates as chips 1-3: alive, idle, waiting
  for the next bolt -- nothing about the lost writes themselves.
  Clock times of the three lost bursts: ~05:14 (this), ~02:08
  (003637), ~11:20 (111403): no nightly pattern.  Host side (OurTLBs::
  updateOnPhase): it re-reads every unmatched slot from host RAM on
  each pass and latches nothing that fails, the host never writes
  those slots, and each tile has its own 16 KB slab (tlbi * 16 KB;
  hub slabs 15, 17, ... sit between EWP slabs), so a slot that ever
  held the complete new block would have been counted and a page-level
  host fault would have hit hubs too.  Not yet seen: what the lamers'
  host-RAM PHASER slots actually held (old nonce intact = never
  arrived; torn = arrived partly).  A bolt timeout now prints exactly
  that (`host slots bhN ...` on the console, a SLOT line per lamer
  plus two ackers with all 16 words in BOLT.txt; Blackhole::
  describePhaserSlots, first compiled by the QB build).  QB kernel
  log (Liv): nothing at all but tailscale from 05:02:49 to 05:17:01,
  so the lost burst raised no PCIe AER / DPC / IOMMU report.  The only
  PCIe errors were at 03:20:14 and 03:20:21, exactly the start-up
  `tt-smi -r` and the preflight's one extra reset: SDES (surprise
  down) + DPC containment on all four root ports, "no error_detected
  callback", "recovery failed" -- how a full-ASIC restart looks from
  the host (ERISC_NOTES 9.24); presumably every run (check a clean
  run's start once).
  Leader 1 = C4_SW: the "both in NE cycles" coincidence is gone (now
  NE, NE, SW).  Tally since the lost-acks watch began: 3 freezes (chip
  0, 3, 0) vs 8 clean multi-hour runs.
- WHOLE-CHIP EWP ACKS LOST, SECOND CASE (run 20261130-003637, c8d811a
  dirty, config/dave210.cmd: ewsnap10, `physics dreg`, 80 DReg seeds
  on chips 0-1, interactive nukes then autonuke from scy ~1241).  At
  scy 1577 (1.5 h in, 49 cycles after the last nuke) NEW_LEADER(3,
  1577) timed out: chips 0-2 140/140, chip 3 35/140 -- all 35 hubs
  acked, all 105 EWPs did not, 563 s later still 35.  What the run
  rules out (Claude 2026-12-04, scripts in local:/data/claude/
  CLAUDES_PLACE/runs-2026-12/tools/):
  * EWP side did its part: slowscan shows every sampled EWP on all
    four chips logged NEWACK:83 and BOLTR_2ACK:83.NEW_LEADER 3,1577
    identically; HostBlocks of all 140 chip-3 tiles intact (same
    host base, right TLBI, mFails 0); the L1 PhaserBlock of all 140
    chip-3 tiles is identical and complete (TC nonce 84 = the host's
    nonce for bolt 3153, seq 83, header = ankle = footer).
  * The ack WAS issued by software on every lamer: in all 105 chip-3
    EWP L1s the T6PhaseLockedLoop bytes Arrived/Acked/Returned/
    NewestRcvd/NewestRetd read 53 53 53 02 02 (L1 0x1ee8c; hubs the
    same at 0xf652c), and mLastSeqnoReturned is set only after
    _returnBoltToHostNC -> initiateWriteToHost has programmed and
    fired NRI cmd buffer 3 (it always returns 1; all NRI3 use is on
    hn, so no cross-hart interleave).  NEWACK also needs every hart's
    vote, so no EWP hart was stuck.  This argues against Liv's idea
    of a hub/EWP IH-car atom-count mismatch stopping the EWP from
    sending (it would show as a missing vote or a Returned of 82);
    such a mismatch could still matter only if it upsets the NIU or
    NoC itself.  The host never clears the slots (resetOnPhase only
    resets its own counters), so no host overwrite race either.
    Next time: read the lamers' NIU status counters (posted/non-
    posted writes sent and acked), or make the ack a tracked write
    that waits for its completion with a timeout and logs a miss.
  * Host side kept looking: the chip-3 transport thread stayed alive
    (tile logs kept arriving) and updateOnPhase re-reads every
    unmatched slot every 256 transport passes, so the 105 EWP host-RAM
    PHASER slots never held a complete block with nonce 84.
  * The EWP -> host path still worked afterwards: chip-3 EWP log cars
    reached the host up to 23 s after the bolt (at3c6, host 5506.0;
    bolt at ~5482.7).
  So one burst of 105 posted 64-byte NoC writes to the PCIe tile
  (initiateWriteToHost: no completion check) went missing on one chip
  while the hubs' identical writes a little later landed.  Not
  separated by link-preflight resets (clean runs needed 1-2 too).
  Under ewsnap10 the NEW_LEADER argument is a Corner4 (MDist.h: 3 =
  C4_NE), not a chip.  This and 111403 came in NE cycles; the third
  case (032013, above) came in an SW cycle, so the corner is no clue.
  `cycle retry`
  was not tried here, but Liv has tried it on
  other freezes and it has never helped (see 'cycle retry' below).
  Liv thinks at least one more failed run exists; not yet looked
  at.  20261204-233816 (dave210 on 27fcfe4 dirty, the first with
  `bolt dump chip` armed) was clean too: 3508 cycles, 0 timeouts,
  corners SE 855 SW 877 NW 909 NE 867.  Six other dave18/19/210 runs
  (3.36 h each, ~3500 cycles, 0-1 nukes) were clean.
- CHIP-0 EWP ACKS LOST (run 20261128-111403, ffa15bf: bytecode DReg +
  Res, `physics dreg`, policy ewsnap10, ONE seed on chip 0, autoseed
  off).  At scy 50 bolt RUN_EVENTS(50) timed out: chip 0's 35 hubs
  acked, all 105 of its EWPs did not; chips 1-3 all acked.  The EWPs
  were alive: each logged NEWACK:102 and BOLTR_2ACK:102.RUN_EVENTS 50
  (so _returnBoltToHostNC ran), then kept running events (`.bv` on all
  810 marks, no BCPBAD / `.pf`), yet the host never saw the returns
  (onPhases 35/140/140/140 for 400 s): the EWP -> host-RAM bolt write
  was lost, misplaced or overwritten for every chip-0 EWP at once.
  initiateWriteToHost has no drop path in software.  The EWP -> host
  path still worked afterwards (Claude 2026-12-04, from the run dir):
  the 30 chip-0 EWPs that log delivered a log car (host LOGBLK line,
  read from host RAM, which the tile wrote) every 30 s from before the
  bolt (366 s, 396 s; RUN_EVENTS(50) fired at ~385 s) until the end
  (876 s), so the lost writes were one burst, as in 003637.  Scy 50
  was an NE cycle (NEW_LEADER(3,50), corner 3 = C4_NE).  No L1
  dumps in that run dir.  NOT REPRODUCED in four reruns, all
  clean with 0 timeouts: 120208 (fourcorners, seed on chip 1), 123157,
  140320 and 145139 (ewsnap10, DReg placed on chip 0 by `seed hub at023
  1 9`; 285-293 cycles each).  One difference: 111403's link preflight
  needed 5 extra chip resets; the reruns needed none.  Leave open as a
  rare event; on a repeat, note the preflight (`cycle retry` does not
  help: see below).  A timeout now dumps the lamer chips' L1s by
  itself (`bolt dump`, default chip; HANDOFF.md): copy the run dir
  with dumps/, not just the send-*.tgz.
- `cycle retry` NEVER RECOVERS A FREEZE (Liv, 2026-12-04, several
  tries over several runs): once a tile is a lamer it stays one -- the
  T6 state machines do not come back from a re-sent bolt.  So a freeze
  ends the run today; a fix has to keep the ack from being lost (or
  have the tile itself re-send it) rather than rely on the host
  re-bolting.

- BUSY CARDS DRAW MORE IDLE THAN RUNNING (2026-12-06, ERISC_NOTES
  9.23 POWER PUZZLE): at 1350 with no code loaded each card reads
  68-72 W (steady over arcclk's 2 s settle), but 57-62 W at start+30s
  with the grid running, and 68-73 W again once shutdown stops the
  code (20261206-122213).  Telemetry and hwmon agree; no firmware
  release through 19.15 fixes power reporting, so it looks like real
  draw.  Suspect: idle Tensix clock gating (19.15 fixes an inverted
  clock-gate enable; unknown whether 18.8 has it).  Not urgent (no
  limit is near).  To settle it: a wall meter reading idle-busy vs
  running (Liv's call), or a firmware upgrade someday.  Until then the
  ~75 uJ/event figure is card telemetry, unverified at the wall.

- FLAKY native test ethlinks_test (2026-12-05, Claude's machine): one
  full run_native_tests.sh failed it (lines 381 'no longer Up', 386
  and 429 bringUpSeams not empty, 430 releaseIdlePorts), the next run
  passed with no change; nothing it tests had changed (aed3cd1 touched
  only BytePhys.h and xulam.py).  Probably timing in its mock links
  under load; not investigated.
- Single unexplained hang, fastframe10-12 (2026-11-25): at scy 3621,
  3.1 h in, the leader (bh2) went mostly silent; not investigated.  The
  `.sc` mark (scy at NEW_LEADER entry) is now in every run for next time.
- LOST SEED BATCHES (run 20261126-183231, not explained): in 3 rounds a
  whole `seed 3 N` batch never grew though the host said `seeded 3/3`
  (12 of 54 seeds, always a whole batch: a timing race, not a bad site).
  doSeed (EWControl.cpp) writes the atom straight into a hub's T6 grid
  in L1 at any moment of the cycle, so a SAVE/LOAD may overwrite it.
  The four-corners multi-borrower SAVE race (CLOSED 2026-11-27, corner
  notches) could have eaten seeds in corner squares; not rechecked since
  that fix.  To test: read seeded sites back a cycle or two later and
  note the cycle phase at the write.
- A FROZEN cycle is not an error to --abort-on-error: run 122216 kept
  waiting 30 min after the first NEW_LEADER timed out.  Ideas: end the
  run when the cycle freezes; a hub should ack a repeat of the command
  it already occupies; the stuck report printed no fail file/line for
  that wedge.

## Next work (needs Liv's go-ahead)

- STREAM BITRATE (Liv 2026-12-09: the viewer fell a few frames further
  behind late in a big Grass run; 'a generous but real cap on frame
  size could help').  STEP 1 BUILT 2026-12-09: FEEDSTAT kbps / kbpsmax
  (the local .flv's growth; MARKS.md sec 5) and runsum's by-sixths
  trend of owed, maxwrite and kbit/s, so one Grass run sizes the cap
  (e.g. -maxrate/-bufsize, commented out in RTMPFeed13's ffmpeg
  arguments).  Tested with a real ffmpeg on the dev box
  (feed_bitrate_test: noise ~50 Mbit/s, flat ~0).  FOUND: ffmpeg 6.1+
  refuses the feed's '-vsync 2' with '-r' ('contradictory'; the output
  will not open), so an ffmpeg upgrade on the QB would stop the stream
  at its start; the QB's ffmpeg takes it today.
  RUN 20261208-203204 (the Grass run Liv watched; 6.96 h, before the
  kbps logging): THE HOST DID NOT FALL BEHIND.  FEEDSTAT by sixths of
  the run (mean/max per 30 s window): real 139.8 / 140.7 / 140.3 /
  140.3 / 141.1 (5 fps = 150), drop 9.2..10.2 a window, owed mean
  0.24..0.25 (max 1.6), maxwrite mean 0.15..0.17 s (max 0.40), maxgap
  max 0.70 s, no gap over 1 s; flat from an empty grid to 140/140
  hubs of Grass.  Bolt consensus flat too (0.141 -> 0.150 s mean).
  The last sixth's dup 43.7 is 34 all-dup windows after the shutdown
  (the feed's idle frames while runsum ran, 17 min), not strain.  So
  the late lag is past the host's pipe write: the ffmpeg tee runs the
  RTMP leg through use_fifo=1 with drop_pkts_on_overflow, a queue
  (the fifo muxer's default 60 packets, ~12 s at 5 fps) that lets the
  network leg fall behind without any back-pressure the host could
  see.  Most likely: a full-grid Grass frame encodes bigger
  (ultrafast, no rate cap), the RTMP upload carries it slower than
  real time, and the fifo (or the player's buffer) absorbs the
  difference as delay.  The next run's kbps says how big the stream
  got; the RTMP socket's send queue (ss -tn / /proc/net/tcp tx_queue)
  would show the backlog itself, a possible FEEDSTAT field.
  STEP 2 BUILT 2026-12-09 (Liv: 'yes, add it'): FEEDSTAT sendq /
  sendqmax, the send queue of ffmpeg's established TCP sockets (the
  RTMP leg) in bytes, read from /proc about once a second (tcpq.py);
  runsum's feed section gives the mean, the largest in seconds of
  stream at that window's kbps, windows with no RTMP socket, and a
  sendq by-sixths line.  Tested on a loopback socket that is never
  read (feed_sendq_test).  Reading it: a queue that climbs with the
  run while kbps rises means the upload is too slow for the stream
  (cap it); one that stays small while the viewer still lags puts the
  delay in the far end or the player.  The fifo's own queue inside
  ffmpeg stays invisible, but it fills only once the socket's is full.
  FIRST QB RUN 20261209-065120 (1000 Grass seeds, to 18.7% occupied):
  the stream ran 6.0 -> 8.7 Mbit/s by sixths (window means), worst
  second 16.7 Mbit/s (418 KB a frame); the RTMP send queue stayed
  ~0 (largest 29 KB, ~0.0 s of stream): the upload kept up.  A
  fuller grid will tell whether that lasts.  The feed's worse owed
  this run is the census scan (CENSUS above), not the network.
  RUN 20261209-075318 (2000 seeds, to 25.3%): 8.8..13.6 Mbit/s by
  sixths, worst second 23.1 Mbit/s (576 KB a frame); the send queue
  never left 0 KB.  The upload still keeps up.
  RUN 20261209-103505: the first send backlog seen, 308 KB (~0.3 s of
  stream) in window #5, during the seeding burst when the stream ran
  11.2 Mbit/s; 0 again from the second sixth on.  A real but small
  sign of the upload's edge.
  RUN 20261209-114634 (the same seeds, 1 h, to 34.1%): the stream grew
  10.5 -> 14.0 Mbit/s by sixths (worst second 27.3 Mbit/s), and the
  send queue showed SHORT BURSTS: six windows of 0.4..2.8 MB (largest
  2818 KB, window #106, ~1.7 s of stream), each back to 0 by the next
  window; 0 in most windows.  So the upload stalls for a second or two
  now and then and catches up; far from the tee's ~12 s fifo, and the
  host's own feed did not notice (owed did not track them).  Not yet a
  reason to cap the bitrate; watch whether the bursts grow as the
  stream does.
  RUN 20261209-150216 (bfb BFB1, ~68% occupied, 1 h): a bigger stream,
  21 Mbit/s mean (26.5 in the first sixth, worst second 30.7), yet a
  smaller backlog: largest 1180 KB (~0.4 s), window means 0..42 KB.  So
  the bursts follow the network's moods more than the bitrate.

- CENSUS BUILT 2026-12-09 (Liv's MFMs-style spec): QuietBox census
  scans the host's grid copy once a second (a 1918 x 1080 scan took
  2.3 ms on the dev box), drawn stacked above the logo block in its
  pink, '999 CCCC EEE' per element, Empty as ___ (xulam reserves the
  symbol), 'all' in place of '100' when one line is every site (Liv); `census` command: on|off (the scan and its records; until
  2026-12-09 off only hid it), show|hide (only the drawing, for a clean
  screen that still logs; Liv), sort occupancy|name|type
  [down|up] (default occupancy down), max N (1..44, the last line the
  rest '+N'); CENSUS records (a minute, and final) and runsum's
  'census'.  Census.py has the logic (census_test), selftest covers
  the command, records and runsum.  The grid copy was first fixed: it
  was missing the E 26 columns and S 28 rows (docs/GEOMETRY.md sec 3).
  The overlay SEEN 2026-12-09 on the dev box (scripts/overlay/
  render_overlay.py, the real renderOverlay into a PNG): 6 lines and
  the full 44 both fit above LIVE.  Not yet run on the QB (the CENSUS
  records carry the scan's real cost: scan, scanmax).
  FIRST QB RUN 20261209-065120 (1000 Grass seeds, 17 min): the census
  works (0% -> 18.7% occupied, Empty and Gr only, final record
  logged), but THE SCAN COSTS ~60 ms ON THE QB (40..76 ms a minute's
  sample, worst 115 ms), 25x the dev box's 2.3 ms and the same with
  an empty grid, so not data-dependent.  And pybind's `census` has no
  gil_scoped_release (QuietBox.h; most bindings have one), so each
  scan holds the GIL and stalls the feed's pacer thread once a
  second.  The feed shows it: owed mean 0.75..1.54 per sixth (the
  6.96 h run before the census: 0.24), real ~131 a window (was ~140),
  dup ~19 (was ~10), maxgap mean ~0.55 s (was 0.47).  Fix: release the
  GIL (the grid copy is written by C++ threads either way, so nothing
  new races); then why 60 ms (QB build flags, or memory contention
  with ffmpeg and the IO threads), or scan less often.
  GIL FIXED 2026-12-09 (Liv: 'yes, fix it'): the binding has
  call_guard<gil_scoped_release>.  host_module_check now scans back to
  back in a worker thread while the main thread spins: with the fix
  its longest stall was 0.11 ms against an 18 ms scan; with the old
  binding put back, 21 ms against 10 ms, and the check failed.  Still
  open: the 60 ms itself.  The scan still takes a core for it; the
  next QB run's FEEDSTAT owed should be back near the 0.24 of the run
  before the census.
  RUN 20261209-075318 (023c941, GIL released; 2000 Grass seeds, 17
  min, to 25.3% occupied): owed mean 0.58..0.84 by sixths (was
  0.75..1.54 with the GIL held; 0.24 in the 6.96 h run before the
  census), real ~133 a window (was ~131; ~140 before), maxgap mean
  ~0.5 s.  Better, not back.  The scan still costs 56 ms (worst 101)
  of a core a second, and this run was busier than the 6.96 h one
  (twice the seeds, 9..14 Mbit/s vs a mostly sparse grid), so the
  rest is not yet pinned on the census: a short run with `census off`
  and the same seeds would be the control.
  CONTROL RUN 20261209-092506 (2ab41e4, `census off`, the same 2000
  seeds; one CENSUS record, the final, so off did stop the scan): real
  frames 137.8 / 136.3 / 144.8 / 143.3 / 141.6 a window by sixths
  (075318 with the census: 132.4 / 133.2 / 136.0 / 132.8 / 133.2), dup
  ~6..15 (was ~14..18), owed mean 0.42..1.08 (0.58..0.84), maxgap
  mean ~0.48 s.  So the census costs ~8 real frames a 30 s window, and
  that is what a scan on the frame's own thread predicts: 56 ms a
  second is 28% of one 200 ms frame slot, x 30 s = 8.4 frames.  The
  GIL is no longer the cost; the shell thread's time is.  Owed barely
  moved: it is not mainly the census.  (Not a perfect control: this
  run's grid filled less, 19.7% vs 25.3%, and its stream was smaller,
  6.6 vs 9.2 Mbit/s mean.)
  SCAN THREAD BUILT 2026-12-09 (Liv: 'yes, build it'): census.Scanner
  scans on a thread of its own (started by the first frame with the
  census on; paused while off), and the frame takes the newest result
  and does the rest (counts, CENSUS records) on its own thread.
  Shutdown stops it first, waiting out a scan in progress, before the
  final census and the QuietBox's shutdown ('census scan: stopped
  after N scans').  census_test covers the thread, selftest the order.
  The next QB run with the census on should make ~141 real frames a
  window, as the control did; not yet run.
  RUN 20261209-103505 (76e94a6, census on, scan thread; the same 2000
  seeds, to 23.1%): real 137.2 / 138.5 / 141.2 / 138.2 / 140.2 a window
  by sixths (mean ~139; census on the frame thread ~133.5, census off
  ~140.8), dup ~9..13, owed mean 0.53..0.85 (max 1.2, the lowest of
  the three runs), maxgap mean ~0.5 s.  So the thread took back ~5.5
  of the ~7 frames; the last ~2 are within run-to-run noise or the
  scan still competing for the host (56 ms of a core, worst 135 ms).
  Good enough for now.  Owed stays ~0.6 in all three seeded runs, so
  it belongs to the busy seeded grid, not the census.
  RUN 20261209-114634 (76e94a6, census on, the same 2000 seeds, 1 h,
  to 34.1%): real 139.6 / 141.2 / 141.2 / 141.7 / 140.9 a window by
  sixths (the sixth sixth holds the shutdown's idle windows), the
  census-off control's level; dup ~9..11, owed mean 0.52..0.82 (max
  3.2), maxgap mean ~0.48 s, 0 bolts over 0.3 s in 1084.  The scan:
  last 29.6 ms, worst 140 ms, 3427 scans.  The census on its thread
  now costs the feed nothing measurable.
  HUB LINE BUILT 2026-12-09 (Liv: drop the overlay's '140/', put the
  hubs at the bottom of the stack, just above LIVE, not necessarily in
  the census's layout): 'hubs 37/140' = occupied / the layout's hubs
  (its chips x 35), ', 2 quiet' added when hubs stop reporting; drawn
  even with `census off`, and with `census max 44` the census's top
  line gives way to it.  The overlay's AER line is 'sAER_HD: ...'
  (10 cells shorter at [140/140]).  Status, the console's 'live AER
  final' and /state then switched to match (Liv, same day): 'hubs
  37/140  sAER_HD: ...'; runsum's AER section still prints the LIVEAER
  records as [reporting/occupied] (the records carry no layout total).
  Seen on the dev box (render_overlay.py); not yet on the QB.

- XULAM: ARRAYS, ARGB, getColor BUILT 2026-12-08 (BYTEPHYS.md sec 3
  'Colors', 13, 12; restructure steps 1-3 done 2026-12-07).  Awaiting
  the first QB run: a phys with getColor (e.g. Grass: `ARGB
  getColor(Unsigned s)`), `colors 1` mid-run should repaint at once;
  check no 'getColor faults' in `colors`.  FIRST RUN 2026-12-08: Grass
  greens by its own getColor on the QB (Liv).  * / % added the same day.
  Liv to reevaluate the path.  HOST COST: run 20261208-040641 (133
  hubs of Grass) showed feed 'owed max 20' and 0.50 s writes (were ~1
  and 0.34).  The per-thread getColor caches (c502c33) measured on a
  seeded Grass run 20261208-161922 (88a2cac: 1000 seeds, all 140 hubs
  busy from 163 s, ~2x the events/s of 040641): feed FINE, owed max
  1.0, maxwrite 0.32 s, so the per-thread cache already cured the
  040641 strain (uncached getColor, ~60x the runs).  `colors`: 672M calls,
  95.8% hits, 28.3M runs = 43.7 s, of them cold 1.08M (~140 x 8192:
  only mAge varies) and collision 27.2M.  So ONE shared lock-free
  table now (SharedColorTable.h, BYTEPHYS.md sec 12).  PROVEN on its
  first QB run 20261208-171730 (8e5773d, same 1000-seed Grass,
  0.57 h): 1.376G calls, runs 8192 = cold 8192 (each mAge exactly
  once), collision 0, raced 0 (only 8192 writes, so races were
  unlikely), hit rate 99.9994%, 0.03 s in runs (was 43.7 s); feed
  owed max 1.3, maxwrite 0.33 s, events/300 s ~935M as before.
  Host getColor cost is DONE.  *= /= %= and ulam's ColorUtils (built
  in) added 2026-12-08, host-tested only.  Known gaps: the repaint paints from the host's last-known atoms (QuietBox
  mFullSimGrid), getColor faults are counted but not a TROUBLE record.
  Casts: Liv 2026-12-07 'keep it loose for now' (a Bool counts as 0 or
  1 outside == != and ++ +=; an Unsigned goes into an array).
  RUN 20261209-150216 (1dac5ac, the built-in bfb, `decay BFB1`, 2000
  seeds, 1 h, ~68% occupied): 'getColor: no getColor calls' and so no
  COLORS record, as designed: the built-in bfb (LOADED 0) has no
  getColor, so the host paints BF1 with its own built-in color code
  (ZHostDecompressor.cpp renderPhysicsHACK, types 4/5/7/8: a color from
  the atom's hidden counter, mStg[1]; very colorful on screen, Liv), and
  the cache sits idle, so the run says nothing about it; a busy grid of
  a getColor element (Grass, 20261209-114634: 2.58G calls, 100% hits,
  runs 8192 = cold only, collision 0, raced 0) is what tests it.  The
  feed was fine with a 21 Mbit/s stream: real ~140 a window, owed mean
  0.5..0.8.  Liv means to rewrite that as a getColor method
  of BFB1; that run will be the cache's test with many colors per
  element (Grass's varies only with mAge).  DEFAULT PHYS 2026-12-09
  (Liv): bfbdreg renamed `default` and loaded unless a run chooses
  another, so a plain `decay BFB1` run now draws with that getColor
  (runsum's .bv should say LOADED 1); `physics none` keeps the old
  compiled-in bfb and its built-in colors.  First on the QB in
  20261209-205004 (b317bf2 dirty, no -c physics, 1 h): default.phys
  loaded (632 bytes, SUM 1a9b37c1, .bv LOADED 1 on all 420 EWPs); no
  autoseed, as meant; a bare `seed` was refused with the 'give one'
  hint, then one BFB4 at (536,1040) filled the grid by ~650 s (census
  '100 2.0M BF4': built before 'all').  BF4 has no getColor, so no
  getColor calls (renderPhysicsHACK drew it).  sAER_HD 1.10, 9442
  cycles/event, 0 bolt timeouts, consensus 0.15 s, real ~134 a window,
  owed max 2.4, 22 Mbit/s.
  RUN 20261209-235110 (Liv's getColor on BFB1 and BFB4, BFB4's age++
  after its copies; .bv SUM 82eb0f7b; seeds DR, BF1 x2, BF4; 19 nukes;
  1 h): BF4 owned the grid from ~1000 s.  getColor 2.20G calls, 100.0%
  hits, but only 157422 runs (cold 144136: the table never filled;
  collision 13286; raced 0), 0.47 s in runs, vs BFB1's 6.19M runs in
  20261209-172149.  Likely why: BF4 copies itself over all 40
  neighbors every event, so the grid holds a few nearby ages at a time
  and they climb only ~4000 in the hour (8.28G events / 2.07M sites).
  BF4 ran 851M events a 300 s window vs 717M in 20261209-205004 at the
  same 9447 cycles/event (sAER_HD 1.32 vs 1.10): the age++ placement,
  as 20261210-011751 showed (below), not the nukes.  Bolts 0 timeouts, one consensus
  over 0.3 s; feed real ~133 a window, owed max 3.0.
  RUN 20261210-011751 (age++ back before the copies, Liv, not yet
  pushed: 1fe0dfd dirty, .bv SUM d8a343d7; `decay BF4`, no nukes, 1
  h): BF4 back to 717M events a window and sAER_HD 1.10 flat, as
  20261209-205004, at 9442 cycles/event.  So the +19% of
  20261209-235110 went with age++ AFTER the copies, not the nukes.
  Why ages barely climb with age++ after (Liv): an age-10 event makes
  40 age 10s and one age 11, and the next event in that window is
  almost surely one of the age 10s, which overwrites the lone 11 with
  another 10; an increment seldom sticks.  That also fits an untested
  guess for the speed: most copies then rewrite a neighbor with the
  bytes it already holds, so fewer sites change and fewer atom
  reports go to the host.  Not the interhub exchange: it sends every
  site every time (Liv), so the saving, if this is it, is the hubs'
  time sending reports and the NoC traffic they make, which
  everything else on the NoCs (cache exchange, EWP windows, bolts and
  replies) no longer contends with (Liv).  getColor 2.59G
  calls, 180367 runs (cold 164615, collision 15752): low again, so the
  few runs come from an all-BF4 grid either way (40 copies an event
  keep the ages few), not from where age++ sits.  Census 'all 2.0M
  BF4' (e28bb10's form).  0 bolt timeouts; feed real ~134 a window,
  owed max 2.3, 27.6 Mbit/s.
  RUN 20261210-024308 (a3f46be clean, the default phys with Liv's age
  undo, .bv SUM d8a343d7; `decay BF1`, no nukes, 1 h): BFB1's getColor
  under the default phys, as 20261209-172149 had it under `physics
  bfb`, and the same load: 1.89G calls, 99.7% hits, 5.80M runs (cold
  262169, the table full; collision 5.54M; raced 5), 14.85 s in runs.
  BF1 ~64-70% occupied, 936M events a 300 s window at 1811
  cycles/event, sAER_HD 2.25.  0 bolt timeouts.  Feed real ~132 a
  window, but ONE hiccup near 930-960 s: maxwrite 0.56 s, owed 11.1
  then 15.0 (~3 s of frames), made up with dups (26 in a window) and
  gone the window after; send queue 0, so not the network; the console
  says nothing.  Seen once; watch for it.
  RUN 20261209-172149 (Liv's BFB1 getColor, `physics bfb`, .bv
  LOADED 1 SUM 786f76e7; 1 h, ~68% occupied): the cache's first real
  load.  1.89G calls, 99.7% hits; runs 6.19M = cold 262159 (the table's
  whole 65536 x 4 = 262144 entries, filled) + collision 5.93M + raced 7;
  2.39 us a run, 14.8 s in runs in the hour (~0.4% of a core; Grass:
  8192 runs, 0.01 s).  The key is the whole atom and BFB1's age
  changes at every event, so nearly every event is a new key, and the
  full table evicts.  It still hits 99.7% for two reasons: an atom
  that has not changed since the last frame, and (Liv) many atoms of
  about the same age: BFB1 copies itself (ew[...] = self), so a
  clone is the very same 12 bytes as its parent until one of them
  moves on, and one run colors them all.  The feed
  never felt it: real ~140 a window by sixths, owed mean 0.5..0.9 (max
  2.6), as 20261209-150216 with the built-in colors; 23 Mbit/s mean,
  send queue largest 570 KB.  Fine as it is; if a phys ever makes the
  runs cost, a bigger table or a key of only what getColor reads
  (xulam knows which members) are the levers.

- ATOM SYMBOLS, NEXT USES (built 2026-12-06, BYTEPHYS.md sec 3 and
  13; first QB run with a v2 .bcp still to come): `seed ... DR` by
  symbol DONE 2026-12-07 (also `decay`, --decay, element names;
  CLOSED_ISSUES), a PHYSTYPES record at `start` (runsum could then name
  types), EWP code looking types up by symbol (typeOfSymbol), color
  from the appendix for the host's drawing.  Open: symbols for the
  native types 0-6 (only useful if commands take them).

- WOW NUMBERS (Liv 2026-12-06): a runsum 'totals' section for
  semicasual observers: total EWs committed (sum of each hub's last
  `.es`/`.ev`), EW books (`.eo`), sites reported (`.dl` POPPED),
  exchange packets (`.xe`), eth-seam traffic (seam counters), and NoC
  bytes: first ESTIMATED (counts x message sizes, labeled so), later
  MEASURED from the NIU hardware counters read by the host at the end
  of a run (register map to look up).  LOCALITY (Liv): split bytes and
  byte-hops (bytes x NoC hops, the standard measure) by class: local
  (hub <-> its EWPs), on-chip long (hub <-> hub exchanges), chip to
  chip (eth seams), host (PCIe); headline 'N% of bytes moved at most K
  hops'.  Hops from both ends' NoC coords (dimension-order routing;
  check whether the BH NoC wraps).  TABLE 1 of 'Bespoke physics for
  living technology' (Ackley 2013; PCD instr/s/g, PPE PCD/W, PCV
  pitch/hosted-bit latency, AER).  STRICT tile = the whole QB (Liv: a
  p150c cannot tile space alone), 36 kg, 4 chips x 140 x 5 harts:
  PCD ~62 millistross at 800, ~105 at 1350 (IXM 4.4); PPE needs wall
  power (cards alone ~280 W: eta_s <= ~3.8e5); PCV = 0 today (no
  QB-to-QB link, like the paper's HP65).  Per-card numbers may be
  quoted too, labeled as cheating (card mass unknown).  AER is tile-
  free: AERse 1.44 for DReg at 800 is past the paper's hoped-for
  'alpha_s = 1 for DReg' (AERre to compare).  FRAMING (Liv): indefinite
  scalability is an admissibility test (grow arbitrarily large with
  no significant reengineering, given only space, power, cooling and
  tiles); Table 1 numbers are 'ilities' of an admissible machine.  One
  QB is not yet admissible (no QB-to-QB link: PCV 0), so quote its
  numbers as what a QB tiling would score; wall power for PPE then
  includes the cooling (fans, PSU) that card telemetry misses.

- Loadable physics: choosing among several physics at start (Liv
  wants the option kept; one loads today, CLOSED_ISSUES 2026-11-28).
- Cross-element calls in xulam (the whole-physics image is built,
  1b19246; bcpasm calls across files since references' slice 3,
  2026-12-10, which xulam uses for quark methods; calling another
  element's methods through a reference is not built).
- Code cache: packed 64-byte units if small functions waste whole
  256-byte slots (allocator only: chunks stay up to 256 bytes, one
  takes as many contiguous units as it needs, so no extra cross-chunk
  jumps; the cost is fragmentation in the allocator).  Likely after
  references' slice 3 (quark methods, many small functions), when
  `.bc` misses climb; Liv 2026-12-10: it can wait.  If deep call
  chains ever show `.bc` scans, have CALL save the caller's slot for
  RET.
