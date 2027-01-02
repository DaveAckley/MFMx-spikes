# CLOSED ISSUES (the wins)

What used to be on OPEN_ISSUES.md and is not any more.  Newest first, short.
Move an entry here in the SAME commit that closes it (CLAUDE.md sec 2); keep
the measured numbers, drop the blow-by-blow (git log has that).  Entries
marked PROVISIONAL stay until they have gone a few runs without coming back.

REMOVED FILES (2026-11-28 cleanup, phase 1): older numbered tools and
configs named below (ethfwd1-21, ethprobe/11, ethlinktest-13, e1fwd1/11/13-15
and their hosttests, e1order/13, t6arc1-3, t6arcrun1-3, expts10-15, seam5-20
and seamcycle1to3/23/ns .cmd, nu1010/nu1011/mpmd18) are gone from the tree;
read any with `git show pre-cleanup:PATH`.

## 2027-01-01  THE FIRST MULTICELLULAR RUN: A LITTLEDI GROWS UP ON THE QB

- 20270101-135555 (324238f, XULAM 2132020), 7.20 h at 1350: one S of
  ancestor211, seeded ~20:58 UTC, recorded to the
  end, ~8510 scy (7.2 h; Liv's 2027-01-01+205623UTC.flv).  Liv: a thundering amazing
  success, overall.  Its species is MCLittleDi: a germline of two splits, four
  founders, each to become one body of four joined diamonds.
- NAMES: the way to get there; EW is the west daughter of the east daughter.
- SPLITS, in scy, off the screen (+- 3): the first 552, E 910, W 1898, EE 2348,
  WW 2761, EW 3213; then WWE and EEE, both 5222 to 5319; WWW 5617 to 5715.
- ONE WHOLE BODY, WW's: its four closed into the 2x2 about 7000 scy, and it
  was whole when Liv nuked it at ~8508.  By its plan it splits no more.
- WE, a founder, DIED WITHOUT SPLITTING.  ~2990 scy: its BodyModel vanished,
  the grid around it stuck halfway through a move for 17 s or more (it fits
  BodyModel's init watchdog, 'EM CAN'T INIT DYING').  Then both cutter keys
  came to the root and waited there.  ~5105: an MCKiller (`Mk` on the HUD)
  spread from the root; the root's movement watchdog fits.
- THE EAST DIED AT ONCE, ~6300: MCKiller began in EEE's east daughter, whose
  partner EEW never split to make (likely the missing-edges timeout), took
  EEE's other daughter, EEW, and, where corners touched, the other body, EWE
  and EWW: five diamonds in ~35 s.  Inside a diamond MCKiller takes any grid
  cell it sees, whoever's it is.
- THE ENGINE: 8,511 supercycles, 0 bolt timeouts, 0 torn, 0 uncorrected FEC,
  consensus mean 0.019 s, max 0.079; cards at 44 to 47 C.  530 M events.
  Cycles and insns an event (before the optimizer): Antenna 800,035 and
  16,890; HardCellG 1,537,890 and 28,046; MBase 616,561 and 12,113; EdgeHG
  1,372,074 and 25,573; RootHardCellG 1,751,744 and 33,288.  294 code cache
  misses an event.  Headroom 1472 B.
- PHYSICS FAILURES: 14, all ZERO, all in an EdgeHG: one of Ancestor's own
  `fail(__FILE__,__LINE__)` checks by the look of it (our Fail divides by 0);
  the cell goes and heals.  Which line is not known: that build had no prints.
- TWELVE MORE S, `seed 12 S` at 22 min: none grew: none was on a
  hidden site (the next entry).
- Nothing seen points at the compiler or the engine; that is not proof.
  Hence ancestor211u: one cell, splitting for good, a stuck one dies
  alone.
- NOT KNOWN: why the cutters, both at the root, did not cut once the BodyModel
  was gone.  It could stop a unicellular diamond too.

## 2027-01-01  SEEDS VANISHED OUTSIDE THE HIDDEN SITES (PROVISIONAL)

- The host writes a seed into its own hub's T6Grid only, so a neighbor that
  has the site cached can save its old Empty over it.  HIDDEN SITES (Liv: the
  ones never in cache traffic, 28 or more from a hub's edge, ~28% of all;
  HubGeometry.hub_uncached_rect) are safe.
- SEEN: 20270101-131551, `seed at 959 540 S`, a corner of four hubs: no event
  ever.  20270101-132357: 13 seeds, 4 on hidden sites, 8 grew.
  20270101-135555: `seed 12 S`, none on hidden sites, '12/12', none grew.
  The mechanism itself was never watched.
- NOW: `seed N` picks hidden sites only; `seed at` elsewhere still seeds, but
  warns and names the nearest hidden site.  Autoseeding is not changed.

## 2027-01-01  ANCESTOR211 GROWS ON THE QB, THEN FREEZES: OUR COMPILER'S BUG

- 20270101-132357 (f1e1228, XULAM 39e8002, ancestor211.phys: 263 KB, 197 KB
  of it code), 12 min at 1350, stopped early: one S grew a whole diamond in
  under a minute, 452 of its atoms in the four commonest types, and stood
  still.  Then 12 more S: 8 diamonds at the end.
- FROZEN by a wrong class id (XULAM 5daef0f fixes it; the phys built since is
  ancestor211b): 7 physics failures, all ZERO, all in a DiamondSequencer, as
  in the simulator.
- COST: mean 969,000 cycles (0.72 ms) and 19,500 insns an event, ~50 cycles
  an insn; 4.1 M timed events, by type (the commonest, and the root):

  | type               | cycles    | insns  | events |
  |--------------------|-----------|--------|--------|
  | Antenna            | 788,160   | 16,737 | 2.31 M |
  | HardCellG          | 1,705,817 | 32,089 | 0.80 M |
  | MBase              | 636,541   | 12,501 | 0.57 M |
  | EdgeHG             | 1,390,331 | 26,035 | 0.25 M |
  | MTip               | 369,980   | 9,415  | 0.17 M |
  | RootHardCellG      | 2,451,566 | 50,045 | 2,321  |

- CODE CACHE: 287 misses an event, 83 bytes each.  At 3.2 cycles a byte to
  ~800 a miss (20270101-103542's bench) that is 8% to 24% of the time: most
  of it is instructions run, not code fetched.
- An S event took 36 M cycles (27 ms) for 5,964 insns, 22 events on 22
  tiles: likely each EWP's one openBCP, which checks the whole phys.
- sAER_HD 96 over 3 occupied hubs, 93 over 21.  Consensus max 0.051 s, 0 bolt
  timeouts, 0 torn.  Stack headroom 1472 B (2288 before the VM grew).
  getColor 2.4 us a run, 0 faults.

## 2027-01-01  XULAM'S symmap AND EVENT WINDOW RUN RIGHT (BCP VERSION 11)

- 20270101-121700 (531a2a8, XULAM 827d057), soak8, 12 min at 1350: physics
  failures none, 0 bolt timeouts, 0 torn, 0 BADSUM, 0 uncorrected FEC,
  trouble 0, every seed batch full.  XSym checked 798 M timed events: every
  symmetry, coordinates, swaps, class ids, AtomUtils.read.
- symmap, fast RAM: ~49 cycles; under symmetry 0 ~26, its short cut (bench
  `symmap` 23.8 and `symmap0` 18.0 an insn, less two pushes and a drop).  The
  other patterns are as they were.
- A PHYS THAT CAN CHANGE THE SYMMETRY pays everywhere (DReg and Res never use
  one; before: 20270101-103542):

  | type | cycles now | before | insns now | before |
  |------|------------|--------|-----------|--------|
  | DReg | 2839       | 2170   | 64.6      | 53.6   |
  | Res  | 1439       | 1004   | 24.3      | 17.3   |
  | XSym | 120056     |        | 2382.9    |        |

- NOT EXPLAINED: that is ~60 cycles for each added insn.  By the bench the
  added ones (an alloc and a drop an event, then a push32, a getr of the
  pool and a symmap a site) come to about half: ~320 of DReg's 669 cycles,
  ~210 of Res's 435.  The code lies in as many chunks as before.  A guess:
  handlers the event did not run before, fetched from L1.
- CODE CACHE: 18.7 misses an event over the run (0.55 in
  20270101-103542), ~74 bytes each, nearly all XSym's: its many small
  functions go round more than the 3 KB.  A first look at what bigger physics
  will meet.
- Stack headroom 2288 B, as before.

## 2027-01-01  A CODE CACHE MISS COSTS A QUARTER OF WHAT IT DID

- A miss cost ~13 cycles a byte (20270101-081133 against 20270101-091519):
  chunks started at any byte, so memcpy went by bytes.  Since 6b135ea
  (XULAM's BCP version 10: chunks are whole words, and 256 KB of code may
  be used, was 64) ByteCache.h copies words, four loads at a time.
- 20270101-103542 (6b135ea, XULAM 620644d), soak7, 22 min at 1350: physics
  failures none, 0 bolt timeouts, 0 torn, 0 BADSUM, 0 uncorrected FEC,
  trouble 0, every seed batch full.
- Bench `miss` (800 calls that each miss 248 bytes): (766,813 - 123,958) /
  800 = ~800 cycles a miss, 3.2 a byte; by bytes that was ~3,200.
- Cycles an event (before: 20270101-100617; the same insns):

  | type   | now   | before |
  |--------|-------|--------|
  | XStore | 98014 | 100281 |
  | XVirt  | 29355 | 29455  |
  | XCopy1 | 7012  | 7048   |
  | XCopy3 | 8886  | 8951   |
  | DReg   | 2170  | 2126   |
  | Res    | 1004  | 953    |

- XStore has all the misses (~1.7 an event, ~113 bytes each): 2,267 cycles
  less an event is ~1,300 a miss.  The others' loops fit the cache.
- DReg (+2%) and Res (+5%) are slower, NOT EXPLAINED: their insns are the
  same and no bench pattern got slower; the native pair moved too (344 and
  210, were 341 and 206).  They had half the tiles and events of the run
  before (a slower start), so another neighborhood may be all it is.
- Code cache 0.55 misses an event over all types.  Stack headroom 2288 B.

## 2027-01-01  XULAM'S BCP VERSION 9: A 2048-BIT COPY IS 27x FASTER

- 20270101-100617 (1be1a5b, XULAM 3365dad: `bcopy`, atom values at any bit,
  a 64 KB arena), 22 min at 1350: physics failures none, 0 bolt timeouts, 0
  torn, 0 BADSUM, 0 uncorrected FEC, trouble 0, every seed batch full.
  XVirt, XStore (refs to atoms off a 32-bit word too) and the copy pair
  checked 2.4 G timed events.
- Cycles and insns an event (before: 20270101-091519, the XCopys
  20270101-081133):

  | type   | now            | before          |
  |--------|----------------|-----------------|
  | XCopy1 | 7048, 122.0    | 31352, 795.0    |
  | XCopy3 | 8951, 144.0    | 82956, 2164.0   |
  | XStore | 100281, 2734.6 | 107344, 2933.8  |
  | XVirt  | 29455, 642.6   | 28858, 642.6    |
  | DReg   | 2126, 53.6     | 2095, 53.6      |
  | Res    | 953, 17.3      | 944, 17.3       |

- ONE 2048-BIT COPY: (8951 - 7048) / 2 = 950 cycles, ~15 a 32-bit word (was
  25,800, ~400).  Bench `bcopy` (96 bits, arena to pool): 110 cycles/insn F
  over a pattern of 3.
- THE SAME BYTECODE COSTS 1 TO 2% MORE (DReg, Res, XVirt): bench `call` is
  53.6 F (was 49.8), `enter` 55.8 (53.9); `is` 43.0 (47.9), `as` 41.0 (45.1)
  and `vcall` 73.3 (76.3) are faster.  CALL and RET convert the arena's
  bump pointer to words and back since this version (OPEN_ISSUES).
- Code cache 0.53 misses an event, all XStore's.  Stack headroom 2288 B.

## 2027-01-01  THE CODE CACHE PACKS SMALL FUNCTIONS: XVirt 40% FASTER

- Every chunk took one of 12 slots of 256 bytes, so small functions
  evicted each other (20270101-081133: 6.9 misses an event).  Since 1dc1358
  chunks lie in 64-byte units in the same 3 KB (ByteCache.h).
- 20270101-091519 (1dc1358, XULAM 5c7efe7: only the cache changed), 17 min
  at 1350, against 20270101-081133:

  | type   | cycles/event     | misses an event (modeled) |
  |--------|------------------|---------------------------|
  | XVirt  | 28858 (48158)    | 0 (27.7)                  |
  | XStore | 107344 (114299)  | 2.6 (9.7)                 |
  | DReg   | 2095 (2095)      | 0 (0)                     |
  | Res    | 944 (944)        | 0 (0)                     |

  XVirt is at 44.9 cycles/insn (was 74.9).  The run counted 2.10 G misses;
  the model predicts 2.16 G, all XStore's.
- A hit costs the same: bench `call` 49.8 F, `enter` 53.9, `vcall` 76.3, all
  as before.  0 hint misses.  Stack headroom 2288 B (was 2352).
- A MISS COSTS ~13 CYCLES A BYTE: XVirt saved 19,300 cycles for 1,438 bytes
  an event, XStore 6,955 for 548 (OPEN_ISSUES 'A CODE CACHE MISS').
- Otherwise clean: physics failures none, 636 bolts, 0 timeouts, 0 torn, 0
  BADSUM, 0 uncorrected FEC, trouble 0.  First run with the time since
  launch in the prompts; runsum read them.

## 2027-01-01  VIRTUAL CALLS AND STORED VALUES ARE RIGHT ON THE EWP

- 20270101-081133 (6e963c7, XULAM 5c7efe7, config/experiment.cmd: soak7 =
  default + XVirt, XStore, XCopy1, XCopy3), 30 min at 1350: physics
  failures none, 1,166 bolts, 0 timeouts (consensus max 0.074 s), 0 torn,
  0 BADSUM waits, 0 uncorrected FEC, trouble 0, every seed batch full.
- XVirt (0.74 G timed events) and XStore (0.95 G) check each answer a
  second way, XStore with up to 15,372 of the arena's 16,384 bytes, and
  the copy pair (0.94 G) what it copied: 0 faults.
- Cycles and bytecode insns an event (20270101-031432 in parentheses):

  | type   | cycles         | insns         | cycles/insn |
  |--------|----------------|---------------|-------------|
  | DReg   | 2095 (2019)    | 53.4 (51.5)   | 39.2        |
  | Res    | 944 (945)      | 17.0 (17.1)   | 55.5        |
  | FB4    | 16270 (16274)  | 537.0 (537.0) | 30.3        |
  | XCopy1 | 31352          | 795.0         | 39.4        |
  | XCopy3 | 82956          | 2164.0        | 38.3        |
  | XStore | 114299         | 2933.8        | 39.0        |
  | XVirt  | 48158          | 642.7         | 74.9        |

- ONE 2048-BIT COPY: (82956 - 31352) / 2 = 25,800 cycles (19 us), 685
  insns, ~400 cycles a 32-bit word: the 'before' for XULAM's bulk copy op.
- XVirt's 74.9 cycles/insn: the code cache thrashes (OPEN_ISSUES 'CODE
  CACHE: SMALL FUNCTIONS').
- FB4's 16270 is 20270101-031432's 16274 again, so its 8% against
  20261219-124145 (17767) is real, not noise; still NOT EXPLAINED (it came
  with XULAM c86cc1a..e5cedd8 or MFMx of those days).
- Stack headroom 2352 B, unchanged.

## 2027-01-01  THE BITWISE OPS ARE RIGHT ON THE EWP

- 20270101-031432 (a31f0ee, XULAM e5cedd8, config/experiment.cmd:
  soak6 = soak5 + XBits), 31 min at 1350: physics failures none, 1,194
  bolts, 0 timeouts (consensus mean 0.032 s, max 0.071), 0 torn, 0
  BADSUM waits, 0 uncorrected FEC, trouble 0, every seed batch full.
- XBits checks and, or, xor, shl, shr and popcount against plain
  arithmetic in every event: 1.13 G timed events, 0 faults.  21,921
  cycles/event at 747.0 insns.  It levels off at 73.7% of the grid, as
  on XULAM's xgrid (74.6%): its own balance, not deaths.
- `and` OR `mod` FOR A MASK: KEEP `and`.  Cycles per pattern insn, code
  in L1 and in fast RAM: and 38.4, 27.4; modmask 38.3, 29.6.  Also shl
  41.4, 29.2; popcnt 41.6, 31.8; sadd (EXT too) 46.5, 35.4.
- Against 20261219-124145 (soak5, 4 h; in parentheses), cycles and insns
  an event:

  | type | now           | was             | ratio to native |
  |------|---------------|-----------------|-----------------|
  | DReg | 2019, 51.5    | (1978, 50.9)    | 5.85x (5.95x)   |
  | Res  | 945, 17.1     | (880, 16.3)     | 4.54x (4.36x)   |
  | FB1  | 2066, 39.7    | (2148, 39.9)    | 4.26x (4.39x)   |
  | FB4  | 16274, 537.0  | (17767, 537.0)  | 4.96x (5.41x)   |
  | Wisp | 5675, 118.8   | (5862, 123.9)   | --              |

  DReg and Res are the same code: their 2% and 7% are the noise between
  a 31 min run and a 4 h one (a crowd still growing: the insns/event
  moved too; native DReg rose 4%).  So Wisp's 3% (its Unary and Bool(3)
  members by popcount) is no proof by itself, though its insns fell 4%.
  FB4's 8% at the same insns/event, native FB4 unchanged (3284), is
  more than that noise: NOT EXPLAINED.
- Stack headroom 2352 B (unchanged) with six more handlers in run().

## 2026-12-20  `xulam` COMES WITH THE WHEEL (PROVISIONAL)

- A fresh QB had no `xulam` (Liv, an out-of-tree Flash project:
  `make: xulam: No such file or directory`): slice g (61990dc) took
  the wheel's `mfmx-xulam` away and nothing installed XULAM's.  Now
  the mfmx wheel ships `xulam` (srcs/host/python/xulam.py.in, as
  ctl.py.in for mfmxctl), which execs XULAM_DIR's `python -m xulamc`
  (Liv's choice over build_all.sh pip-installing XULAM: it always
  matches the build's VM).  Checked by selftest installed_command
  (an out-of-tree phys built from elsewhere, --help, a XULAM that is
  gone) and host_build_test.sh (the configured launcher runs).
  PROVISIONAL until a fresh QB `make` gives a working `xulam`; a venv
  with a hand `pip install -e XULAM` should `pip uninstall xulam`
  first.  Docs: physics/README.md, HANDOFF.md, CLAUDE.md.

## 2026-12-19  SOAK5: XULAM PHASE 5 (A2 + WISP), 4 h CLEAN

- 20261219-124145 (7bfcb32, XULAM c86cc1a, config/experiment.cmd:
  soak5 = default + Wisp, 3 rounds of DReg, FB1, FB4, Wisp, 20 min
  each), 4.01 h at 1350: 4,639 bolts, 0 timeouts, consensus mean
  0.038 s (max 0.081), 0 torn, 0 BADSUM waits, physics failures
  none, 0 uncorrected FEC, trouble 0; 38.7 G events, sAER_HD 8.20
  over the run.  Wisp (phase 5's atom and element values, as/is,
  Bool(n), Unary, IMAGE constants) ran 10.6 G events with no fault,
  5862 cycles/event at 123.9 insns.  Stack high water 880 B (headroom
  2352 B); code cache 0.41 misses per million events.
- a2's acopy won back cycles (20261219-011843 in parentheses):
  DReg 1978 (2025), 50.9 insns (52.3), 5.95x native (6.09x); Res 880
  (945), 16.3 (17.8), 4.36x (4.60x); FB1 2148 (2212), 39.9 (43.2),
  4.39x (4.60x); FB4 17767 (18749), 537.0 (617.0), 5.41x (5.72x).

## 2026-12-19  XULAM PHASE 5 A1+A3 ON THE QB: WHAT UNIFORM SELF COSTS

- 20261219-011843 (19fb76a, the 20261218-200209 experiment; built on
  XULAM 702f1df, INFERRED from its insns/event: the run predates the
  `XULAM built:` banner; every function takes self as a ref, behave too, and
  self-copies are atomout from a window ref).  27 min at 1350:
  physics failures none, 0 bolt timeouts, 0 torn, 0 uncorrected FEC,
  every seed batch full, trouble 0.  Stack high water 880 B, headroom
  2352 B (unchanged).
- Cycles/event, insns/event (20261218-200209 in parentheses):

  | type | bytecode           | was            | ratio to native |
  |------|--------------------|----------------|-----------------|
  | DReg | 2025, 52.3         | 1841, 48.3     | 6.09x (5.59x)   |
  | Res  | 945, 17.8          | 720, 13.8      | 4.60x (3.54x)   |
  | FB1  | 2212, 43.2         | 1757, 35.7     | 4.60x (3.71x)   |
  | FB4  | 18749, 617.0       | 15041, 534.0   | 5.72x (4.59x)   |

  So +10% DReg, +31% Res, +26% FB1, +25% FB4: more than the header
  guessed (~5-15%).  The added instructions cost 45-60 cycles each
  (a call and ret ~100 together; FB4's ~40 self-copies per event, 2
  more instructions each, the EXT atomout and its window checks over
  copy).  Native types unchanged (333, 205, 481, 3277); the bench, the
  control, matches 20261218-200209 (base 37.5 / 21.3, call 57.9 /
  50.3, getr1 51.6 / 41.7).  Code cache misses 1.96 per million
  events (1.05): the code grew.
- Liv chose the uniform rule (2026-12-19); the cost goes to the cost
  passes (OPEN_ISSUES), not back to a special case.

## 2026-12-18  XULAM VM 2 GATE PASSED (SLICE F; PHASE 4 DONE)

- 20261218-200209 (61b8f78, XULAM 66e87ae), 27 min at 1350: the
  `default` experiment of 20261218-143809 again, plus bench atoms in
  each phase.  Physics failures none, 0 bolt timeouts (517 cycles,
  consensus 0.032 s), 0 torn, 0 uncorrected FEC, every seed batch
  full, trouble 0.  Stack high water 880 B, headroom 2352 B (min).
  Code cache 1.05 misses per million events (0.60 in 183759; the 48
  bench programs share the cache).
- No slowdown.  Cycles/event (20261218-143809 in parentheses):

  | type | native      | bytecode      | insns | ratio |
  |------|-------------|---------------|-------|-------|
  | DReg | 330 (332)   | 1841 (1831)   | 48.3  | 5.59x |
  | Res  | 204 (201)   | 720 (705)     | 13.8  | 3.54x |
  | FB1  | 474 (462)   | 1757 (1804)   | 35.7  | 3.71x |
  | FB4  | 3279 (3281) | 15041 (14570) | 534.0 | 4.59x |

  All within 3.2%, both ways; FB4's +3.2% is the most and may be the
  bench atoms' share of the code cache.
- MEMORY LEVELS (`.pb`, per pattern of load-ref + getr/setr + drop,
  fast-RAM code): pool (fast RAM) getr 115 cycles, setr 131; arena
  (L1) 122, 140; window 123, 146; IMAGE getr 118.  So an arena access
  costs ~7-9 cycles (~6%) over a pool access, much as a native byte
  load (L1 6.7, fast RAM 5.4).  Not worth moving the arena.
- CLASS OPS (fast-RAM code, net of their loadl/drop): is ~135
  cycles, as ~180, vcall ~180 over a plain call + enter + ret (~160).
- VM 2 against VM 1's last bench (20261211-035900), cycles per insn L
  / F: getr1 51.6 / 41.7 (44.3 / 35.7), setr1 60.4 / 49.4 (56.6 /
  45.2), addr1 91.1 / 79.7 (81.1 / 69.6), base and add unchanged.  A
  ref access costs ~20 cycles more (getr, addr) or ~12 (setr): the
  Word A decode and region dispatch.  call + ret ~100, enter ~62
  (fast RAM): there is no VM 1 figure since 20261127-141156's, too
  old to compare.  Fodder for the cost passes (OPEN_ISSUES).

## 2026-12-18  XULAM VM 2 SLICES C-E ON THE QB: THE vm2 PHYS

- 20261218-183759 (c835607, XULAM ce08baf), 23 min at 1350:
  physics/phys/vm2, hand-written bcpasm that uses the pool, arena,
  IMAGE, is/as and a virtual call on every event.  Physics failures
  none (any failed check divides by zero on purpose), 0 bolt timeouts
  (444 cycles, consensus 0.030 s), 0 torn, 0 uncorrected FEC, every
  seed 5/5, trouble 0.
- The virtual call shows in the census.  Mover.step calls `pick` on
  its self.  V2's override picks sites 1..4, so V2 alone fills 93.7%
  (oneIn 16 death).  W2's override picks sites 5..12 (Manhattan
  distance 2), which never change x+y parity, so W2 alone fills one
  checkerboard color: 46.9%, half of V2's.  Together: W2 62%, V2 31%.
- Cycles/event, insns/event: V2 (16) 3640, 49.6; W2 (17) 2246, 32.6.
  That is about 73 and 69 cycles an insn (DReg 38): the pool copies,
  atomin/atomout and the class lookups cost more than plain insns.
  Hart B stack high water 816 B, headroom 2416 B (min).  Code cache
  0.60 misses per million events.
- PTRACE OFF (73fa7f0, first run with it): the quietbox log was 95M at
  the end (20261218-143809, 27 min with the packet marks: 508M).

## 2026-12-18  XULAM VM 2 SLICES A-D ON THE QB

- 20261218-143809 (c574e62, XULAM 557bc5b): the experiment of
  20261218-011648 (e5dfea0, VM 1) again.  Cycles/event, insns/event:

  | type | native (was) | bytecode now     | was              | ratio (was)  |
  |------|--------------|------------------|------------------|--------------|
  | DReg | 332 (331)    | 1831, 48.2       | 1932, 52.2       | 5.52 (5.84)x |
  | Res  | 201 (200)    | 705, 13.8        | 752, 13.8        | 3.50 (3.76)x |
  | FB1  | 462 (447)    | 1804, 35.8       | 1767, 35.8       | 3.91 (3.95)x |
  | FB4  | 3281 (3279)  | 14570, 534.0     | 14570, 534.0     | 4.44 (4.44)x |

  No slowdown: DReg 5% faster (4 fewer insns: the VM draws
  between/oneIn itself since slice a), Res 6% faster at the same
  insns, FB1 within its native's own drift (+3% both), FB4
  identical.  Hart B stack headroom 2448 B (expected ~2.47 KB, was
  2896), high water 816 B.  Code cache 0.65 misses per million
  events (was 0.42), 2.2x the bytes copied (77.7 MB, was 34.5).
  Physics failures none, 0 bolt timeouts (516 cycles, consensus
  0.035 s), 0 torn, 0 uncorrected FEC, every seed N/N, trouble 0.
  The `.bv` 0:0:0:0:0:0 marks (4020) were there before too (11573).

## 2026-12-18  EVENT STORAGE S1, SUPERSEDED: BUILT AS XULAM VM 2 SLICE C

- The 128-byte arena of DEFERRED 'EVENT STORAGE, a staged plan' became
  XULAM VM 2 slice c (Liv's sizes, 2026-12-18): a 128 B POOL in the
  Machine (hart B fast RAM) and a 16 KB ARENA in L1, the top 16 KB of
  the phys room (Physics.cpp openImages; T6Image::attachPhysics keeps
  phys out of it).  `alloc pool|arena N` (zeroed, released at RET and
  at every event), getr/setr/addr through pool and arena refs, atom
  values (`atomin`, `atomout`), BF_ALLOC (FAIL OUT_OF_ROOM on the
  EWP).  RISC-V Machine 932 B (760 after slice b, 508 in VM 1).
  bytephys_test 'storage'.  The compiler uses none of it yet (XULAM
  phase 5c, transients and Atom values).

## 2026-12-18  TYPES 0..15 ARE INTERNAL; ELEMENTS FROM 16 (Liv)

- Found that morning: Bench (type 31) sat inside the range xulam gives
  a phys's elements, and the EWP's `case PHY_BENCH` came before the
  compiled-type default, so a loaded phys with 25+ elements would have
  run its type 31 as the microbenchmark (latent; none that big).
- Liv: internal types at the bottom.  Types 0..15 are the EWP's
  INTERNAL types (0 Empty, 1 start, 2..6 natives, 7 Bench, 8..15
  free); XULAM numbers every phys from 16 (XULAM d73d199; no
  --first-type since XULAM 42c7719).  Physics.cpp static_asserts the
  internal types <= 15 and BP_FIRST_TYPE > 15.  default: BFB1 16,
  BFB4 17, DReg 18, Res 19; dreg, mix: 16, 17; Bench 7 (`seed 3 7`).
- runsum pairs each native type with its bytecode twin by symbol
  (BF1, BF4, DR, Re: DReg and Res ratios now too), not by number.
  The host's fallback colors, isBytecodeType and the command files
  (experiment.cmd by symbol) follow.  Needs build_all.sh.

## 2026-12-18  RANDOM::CREATE WASTED A BIT ON POWERS OF TWO (Liv)

- Create(maxval) drew `_getLogBase2(maxval)+1` bits (floor log2), one
  too many for maxval = 2^k, and rejected half its tries: OneIn(2),
  OneIn(4), Create(8) ... burned twice the MT bits.  Uniform all along;
  it cost draws.  Now `_getLogBase2(maxval - 1) + 1` (Random.h): the
  bits that hold maxval-1.  New srcs/host/tools/tests/random_test.cpp:
  32/k draws of Create(2^k) use exactly one MT word, its k-bit fields
  in order (fails on the old line, 5 checks), Create(2..41) uniform
  within 5%.  Every seeded sequence changes.  Needs build_all.sh.  The
  same line is still in ../MFM's Random.h (not this repository).

## 2026-12-18  MFMx ON XULAM: bfb and dreg on the QB (closes it)

- 20261218-011648 (e5dfea0, XULAM fd93feb; `physics default`, each
  bytecode type beside its native twin).  Cycles/event, insns/event:

  | type         | native | XULAM bytecode | ratio | old compiler    |
  |--------------|--------|----------------|-------|-----------------|
  | DReg (2, 9)  | 331    | 1932, 52.2     | 5.84x | (no QB timing)  |
  | Res (3, 10)  | 200    | 752, 13.8      | 3.76x | (no QB timing)  |
  | FB1 (4, 7)   | 447    | 1767, 35.8     | 3.95x | 1371, 22.9, 2.90x |
  | FB4 (5, 8)   | 3279   | 14570, 534.0   | 4.44x | 9309, 370.0, 2.84x |

  (old: 20261210-153315).  Against the old compiler: FB1 1.56x the
  instructions but 1.29x the cycles (~49 cycles per insn, was ~60),
  FB4 1.44x and 1.57x (~27, was ~25).  Same behavior: every type
  seeded N/N and spread; natives led on territory (2 vs DR ~3:1, 4 vs
  BF1 ~2:1, 5 vs BF4 62%:37%).  Physics failures none, 0 bolt
  timeouts (524 bolts), 0 torn, 0 uncorrected FEC, stack 816 B.
- Note: `.bv` marks 0:0:0:0:0:0 (11573 of 33082) are EWPs that ran
  only native types: openImages is lazy, on a tile's first bytecode
  event.  Expected when natives run.
- The cost work is OPEN_ISSUES 'XULAM COST PASSES'.

## 2026-12-18  MFMx ON XULAM: mix on the QB

- 20261218-002409 (208d93b, XULAM fd93feb; the mix A/B, the commands
  of 20261211-225443): Mixer 88.0 insns/event, 4111 cycles/event;
  MixerU 88.3, 4109 (were ~82 and 3792/3779): 1.07x the instructions,
  1.08-1.09x the cycles, so ~46.7 cycles per instruction against
  ~46.2 before: the cost is the instruction count.  Behavior as
  before: both types spread, regrew into the nuke, ended 52% Mu 45%
  Mx.  sAER_HD 1.77 since start.  Physics failures none, 0 bolt
  timeouts (599 bolts, consensus mean 0.032 s), 0 torn, 0 uncorrected
  FEC, feed 150/30 s, hart B stack high water 816 B, code cache 0.55
  misses per million events.  bfb and dreg stay on OPEN_ISSUES.
- The `mfmxctl` command (srcs/host/python/ctl.py.in, the wheel's
  entry point) works on the QB: `mfmxctl --help` from /data/ackley,
  and a real run started as `mfmxctl --layout seam4 --boot -s
  config/experiment.cmd ...` booted the chips.  Its usage line says
  mfmxctl.py (argparse's prog), harmless.

## 2026-12-17  MFMx ON XULAM; the wheel's own compiler goes

- XULAM phase 3 slice g: MFMx finds XULAM as a sibling checkout
  (../XULAM); BytePhys.h went for XULAM's xulam/vm.h (xulam::vm, the
  same machine), MFM::P4Atom is xulam::P4Atom, the phys are .xulam
  ports compiled by XULAM's xulam.  The old compiler (physics/xulam,
  bcpasm.py, the wheel's `mfmx-xulam`, --init) is at tag old-xulam.
- So 'XULAM IN THE WHEEL' (waiting on a QB run since 2026-12-06: the
  blinky --init check) is moot: there is no compiler in the wheel.
- bytephys_test passes with the new phys: bfb and dreg identical to
  native FB1/FB4 and DReg window by window, the code cache with a
  2-slot eviction mid-function, the checked cast's faults, HostColors.

## 2026-12-16  ARC COUNTER AT L1 0x10: NC's entry moved to 0x20

- Tenstorrent's L1 doc (TensixTile/L1.md): on Blackhole with ARC
  firmware 19.3.0+, ARC writes a counter at Tensix L1 0x10..0x13
  (tt-metal reserves 0x10..0x1F).  Our images had NC's entry jump at
  0x10, so a counter write before NC's release would send NC astray.
  The QB has 18.8, so it was never hit.
- Fixed (Liv's plan) in addbddc + 748eeb9: 0x10..0x1F left empty
  (_BUD.S `arc_hole`), NC's entry at 0x20, the host takes every reset
  PC from DefinedConstants.h (T6_ENTRY_*, T6_ARC_HOLE_*) and loads
  images around the hole (CodeManager writeImageAroundARCHole);
  _BUD.ld.in ASSERTs every entry and pins .imageblock at
  T6_IMAGE_BLOCK_ADDR (addbddc alone moved it to 0xa0 and the first
  QB try died at deploy, T6Image.h:168 NOT_FOUND).
- Checked on the QB, 20261216-165203 (3.52 h, Flash, 748eeb9): 140/140
  hubs reporting all run, 0 bolt timeouts in 8457 cycles (consensus
  mean 0.041 s), 0 torn bolts, 0 physics failures, 0 trouble.  This
  proves NC runs from 0x20; that the hole survives a real counter
  waits for firmware 19.3+.

## 2026-12-16  WHEEL SAID MIT: now GPL-3.0-or-later

- pyproject.toml declared `license = "MIT"`, left from the pybind11
  example project the repo started from, while MFMx is
  GPL-3.0-or-later (LICENSE, README, SPDX lines).  Fixed (Liv); only
  the wheel's metadata changes.

## 2026-12-14  HOST CPU BURN fixed: the report decompressors spun

- 20261212-164059 (a 27.5 h run) sat 68 min in the run summary after
  `quit close` (runsum 4086 s): ~140 threads at ~24% each (~3400%).
  They were the host's ZHostDecompressor threads, one per hub report
  stream: lzmfmx's host waitALittle() was `return true`, so every idle
  decoder spun flat out, all run, every run, and nothing stopped them
  before exit.  Fixed in 5e2eedf: yield, then sleep 1 ms at a time;
  each chip stops its decompressors with its transport thread; the feed
  ends before the summary; runsum scans tile logs in parallel.
- Checked on the QB, 20261214-000019 (13 min, Flash) against
  20261212-164059: bolt consensus mean 0.036 s (was 0.144), census scan
  12 ms (106), feed repeats 0.0 per 30 s window (9.0) and max write
  0.01 s (0.61), getColor 0.19 us per run (0.46), runsum 0.4 s; quick
  exit, the stream ended cleanly (ffmpeg 0).  Every report stream kept
  flowing (feed all real frames, 0 trouble).  Liv: "mfmxctl exits are
  soooo much faster!"
- The new ewc total (56c1ed9) agrees with the EWPs' `.pt` count:
  1.950G vs 1.969G (the hubs' marks lag about a cycle).

## 2026-12-11  The cleanup round ran clean on the QB

- 20261211-225443 (f371dcb: the whole 2026-12-11 cleanup round and
  the xulam split): 1130 bolts, 0 timeouts, no torn bolts; boot banner
  'non-blocking firePHASER ...', no IHHThread or HUBVALUE lines, 0
  trouble records.  The log cars, now ordered, still delivered: 560
  tile logs, `.cp`/`.ck` from all 140 hubs, live AER on all 140 from
  120 s on (the first LIVEAER record, 60 s, had 23: it is written at
  the first frame any hub has reported in, so it catches the hubs'
  first marks still arriving).  Mixer 3792, MixerU 3779
  cycles/event, as 20261211-135207 (3791, 3780).

## 2026-12-11  xulam.py is now physics/xulam/xulam (Liv)

- Liv: "can we rename xulam.py to just xulam, if it's the top-level
  driver?"  Done: the command is physics/xulam/xulam (executable, the
  same name as the installed command), callers updated (physics.cmake,
  run_native_tests.sh, mfmxctl --mock, the selftest, xulam_test).  A
  file with no .py cannot be imported, so code imports xulamc.driver
  (symbols_test), the wheel's entry point is
  mfmx.xulam.xulamc.driver:main (pyproject.toml), and the wheel no
  longer installs the command file; xulamc/__init__.py now puts
  bcpasm's directory on sys.path itself.  Every in-tree phys still
  builds byte-identical.

## 2026-12-11  xulam.py split into the xulamc package (Liv)

- Liv: "break xulam.py down to smaller units and give it a lick and a
  polish ... Anything that can be systematized; built into tables".
  xulam.py (3523 lines) is now the command only (its language overview,
  the sys.path setup, re-exports for symbols_test and the wheel's entry
  point); the compiler is physics/xulam/xulamc/: common (paths, limits,
  source-level tables: RESERVED names, REF_TAKEN, RANDOM_ARGS, LEVELS),
  xtypes (types, SIZED_TYPES / PLAIN_TYPES, show), lexer, nodes (every
  statement and expression has a kind), parser (type and statement
  keywords by table), stdquarks (ColorUtils), program, check
  (expressions typed by t_KIND), ops (EFFECT, ARITHMETIC, SIGNED, the
  CMP table for all six comparisons, RANDOM), gen (expressions by
  v_KIND, MEMBER_WORDS), files, driver, initfiles.
- PROVEN no change: every in-tree phys (bfb, dreg, mix, tests,
  default) builds byte-identical .phys, headers and .bcpasm (timestamp
  lines aside) before and after.  install.cmake installs xulamc/ into
  the wheel; physics.cmake watches it; xulam_test's simulated wheel
  copies it; --depfile lists every package file.

- OurTLBs (Liv: "clean up OurTLBs, but keep both the write methods"):
  the AHAX_* constants are TLB_WINDOW_SIZE/_MASK, TLBI_FIRST_TILE,
  TLBI_LAST_TILE, TILE_COUNT, TLBI_L1_MULTICAST, TLBI_DEBUG_MULTICAST,
  TLBI_DEBUG_UNICAST (and private TLB_COUNT, MMAP_SIZE); the unused
  QB_UNI_UC window is gone (143 TLBs a chip, was 144); five #if 0
  blocks, the `if (false)` prints, dead fields (mEW*, the duplicate
  getOnPhase, isPHASERReady, applyACacheBlock) went; the file is three
  (OurTLBs.cpp: windows, reads and writes, host RAM, fleet reset;
  OurTLBsTransports.cpp; OurTLBsPhaser.cpp).  The header says which
  write to use when.  BEHAVIOR CHANGE: the log cars now go back
  through writeToWordsOrdered too (shipCarToT6), as the acache cars
  have since 4573687 and the PHASER since d49d4a8: every TC block the
  host writes is now body first, markers last.
- Probes (Liv: "kill the old numbered probes"): ethfwd22,
  ethlinktest14, ethprobe12, e1order14, expts16, t6arcrun4 and t6arc4
  (+ hosttest_arc4), the t6pp ping-pong images t6pp/t6pp2/t6pp3 and
  their hosttests: `git show 83539ab:PATH`.  Kept: t6l1rd/t6l1rdrun
  and t6sjlj/t6sjrun (unnumbered, with mock tests).  Native tests 33
  (were 38: 5 probe tests gone).

## 2026-12-11  Moved here from OPEN_ISSUES (docs cleanup round)

- XULAM INT slices 1-2 (Liv: "we need Int"): Int and Int(n) as ulam has
  them, saturating, unary minus; machine `fit`, `ext` (sadd ssub smul
  sdiv smod slt), Int fields by getr/setr/addr's OFF top bit; value
  casts (Int(n)) x, (Unsigned(n)) x, (Bool) b.  QB 20261211-031939
  (60d4f3f): 5.46G events, no physics failures; the A/B
  20261211-071015: the Int step costs nothing measurable (Mixer 3760,
  MixerU 3756 cycles/event).  The build's +150 cycles/event stays open
  (OPEN_ISSUES 'MIX BUILD COST').  Fixed on the way: ext ops counted as
  no instruction (L_EXT's stray `--used`).
- LOST-ACKS FIX PROVEN (built 2026-12-05): the T6 acts on a PHASER bolt
  only when the block is complete, and the host fences its multicast
  write.  Six watched runs (20261205-141809 .. 20261206-035735, up to
  3.36 h, ~7000+ bolts) and every run since: 0 whole-chip freezes
  (was 4 in 12) and runsum's 'torn bolts' none.  The next freeze
  (20261211-115313) was a different hole, a torn BODY under complete
  markers (OPEN_ISSUES 'BOLT TIMEOUT').
- WHOLE-CHIP EWP ACKS LOST, all four cases (20261128-111403,
  20261130-003637, 20261205-032013, 20261205-122746): one chip's 105
  EWPs never acked while its 35 hubs did.  The fourth case caught it:
  every lamer's host slot held words 0-14 of the new bolt and the OLD
  footer, i.e. the EWPs echoed a block still arriving (one multicast
  per chip, no fence, and the EWP did not check completeness).  Closed
  by the lost-acks fix above.  `cycle retry` never recovered one (Liv):
  a lamer stays a lamer.  Full record: `git show 83539ab:OPEN_ISSUES.md`.
- HOLD_AT_BIRTH LAGGARD, init race fix (built 2026-11-27,
  HartTaskerPrivate::run tests 'already done' before the out-hart
  assert): 18 clean boots by 20261128-145139 and every boot since.
- CENSUS (2026-12-09): the once-a-second scan of the host's grid copy,
  drawn above the logo, CENSUS records, runsum's 'census'; the binding
  releases the GIL and the scan has its own thread (Scanner), so it
  costs the feed nothing measurable (20261209-114634: real ~141 a
  window, as the census-off control); the hub line 'hubs 37/140' above
  LIVE.  The scan itself is ~30-75 ms on the QB (2.3 ms on the dev box);
  not chased.
- XULAM ARRAYS, ARGB, getColor (2026-12-08) and the shared lock-free
  color table (SharedColorTable.h): Grass greens by its own getColor;
  20261208-171730: 1.376G calls, 8192 runs (each mAge once), 99.9994%
  hits, 0.03 s in runs (was 43.7 s); BFB1's getColor (20261209-172149,
  20261210-024308): 99.7% hits, the 262144-entry table full, ~15 s of
  runs an hour.  Gaps: DEFERRED_ISSUES 'getColor gaps'.

## 2026-12-11  One bolt API: firePHASER (Liv: "tear out unused bolt firing logic")

- Every QB bolt already went through firePHASER + onPhases.  Removed:
  the blocking C++ shootPHASER (OurTLBs, QuietBox, its binding) and
  QuietBox's unused mPhaserBlock; Python's legacy and async paths
  (machine_bolts, machine_boot's banners and branches, machine_seams'
  check, sequencer's late check, cmd_bolts' nonce line); the mock's
  MFMX_MOCK_API flavors and legacy_timeout; 3 selftest scenarios and
  the api= arguments.  A module without firePHASER is refused at boot.
  PHASER.h: the ALL_PHASER_COMMANDS_OLD/_OLDER lists (SUSPEND_EWPS,
  LOAD_CACHE, ... lived only there; unused).  COMPAT.md 'Removed'.

## 2026-12-11  The old C++ supercycle is gone (Liv: "Remove old supercycle")

- sequencer.py has driven the cycle for months, but QuietBox::init
  still started the InterHubHack thread (suspended, polling once a
  second); Python's suspendIHH(False) would have set doASuperCycle
  firing bolts beside the sequencer.  Removed: that thread and its
  bindings (suspendIHH), doASuperCycle, the #if 0 doAnIHHHack,
  writeCacheSites (QuietBox, Blackhole, CodeManager) and CodeManager's
  pushGlobalSitesToIH* pair, scanHubGrid (FAIL DEIMPLEMENTED; also
  EWControl's binding), getSimAtomOrDie, HubValue's supercell fields
  and their hardcoded 2x2, the mock's suspendIHH.  QuietBox::init now
  only clears the grid copy; shutdown is a no-op kept for mfmxctl.
  Kept: loadMaps (fills the T6GridInfo map at boot).  What is left is
  in OPEN_ISSUES 'CLEANUP CANDIDATES' 1.

## 2026-12-11  XULAM REFERENCES slice 4 runs on the QB (Liv)

- Local quarks (`Hue h;`, one slot), references to locals (refl, site
  63), reference return types; getColor may write self (63ee837).
  BYTEPHYS.md secs 5.4 'Local refs', 12, 13.
- QB 20261211-010313 (c6609c0, mix making each child's hue in a local
  Hue: refl, a local quark's methods, a whole-quark store through a
  cast): 5.23G Mixer events, 3600 cycles/event (3641 in
  20261210-191139), 1.50 sAER_HD, no physics failures, 0 bolt
  timeouts, 0 trouble, hart B stack high water 816 bytes as before.

## 2026-12-11  The mfmx wheel's version moves again (Liv)

- Every build installed mfmx 226.3327.41370: pyproject.toml took the
  version by regex from srcs/generated_headers/t6-exports.h, which
  formatSymbols.pl wrote until e1aa0af (2026-11-24) removed it, so the
  QB's leftover copy (untracked; `build_all.sh nuke` no longer deletes
  that directory) kept the 2026-11-24 22:50 stamp, and a fresh clone
  had no version at all.  Now build_all.sh writes
  srcs/host/wheel_version.txt (untracked, .gitignore) before pip runs:
  the build time in the same leximited form as the module's MFMx-...
  string, so later builds sort higher.  The old srcs/generated_headers
  directory on the QB can be deleted.

## 2026-12-10  XULAM REFERENCES, slices 1-3, run on the QB (Liv)

- ulam's references in xulam: refs into self (slice 1, aliases);
  runtime refs into other atoms through the checked cast `(T &)
  ew[i]` with the new opcodes bind/getr/setr/addr (slice 2; every
  member access now compiles to them); ref parameters and quark
  methods, ColorUtils a built-in quark (slice 3).  BYTEPHYS.md secs
  5.4, 11, 13.
- QB 20261210-153315 (bench): getr ~79 cycles net vs getm ~128, setr
  ~125 vs setm ~178; FB1 1371 cycles/event (2.90x native, was ~3.7x),
  FB4 9309 (2.84x).
- QB 20261210-191139 (physics mix, Mixer + quark Hue, after the blend
  fix 8c03ccf): 5.2G events, 3641 cycles/event, 1.50 sAER_HD, no
  physics failures, 0 bolt timeouts.  Milestone: 'First use of xulam
  references (physics mix) runs on QB'.  What is left is parked
  (DEFERRED_ISSUES 'xulam references: what is left').

## 2026-12-10  Auto zoom judges occupancy by atom type (Liv)

- In the first mix run the grid was 99% Mixer, yet auto zoom sat
  centered on the grid's west edge: it took a site as occupied when
  its PIXEL was brighter than the empty color, and the Mixers whose
  hue had drained to black (a blend bug, fixed in 8c03ccf) counted as
  empty, so the box shrank to wherever color was left.  Now the
  census's pass over the host's atom grid (QuietBox::census, ~60 ms
  once a second on its own thread) also finds the box of sites whose
  type is neither Empty nor Inaccessible; zoom reads it each frame
  (QuietBox.occupiedBox) and falls back to the pixels only before the
  first pass.  The pass now runs while zoom is auto even with `census
  off` (no CENSUS records then).  `zoom` says `(by type)` or `(by
  pixels)`.  zoom map, specks and region maps still read the pixels.
  The per-frame pixel scan (once ~460 ms, ~28 ms after the 2026-11-23
  fix) is gone from the frame thread.

## 2026-12-07  xulam: `++`/`--` as values, `Self`, `TYPE.instanceof`

- Liv's first xulam: `random.between(0, emptycount++)` failed
  ("expected )"): x++ was a statement only, and there was no ++x.
  Now, as in ulam, `++x --x x++ x--` are values on an Unsigned local
  or member (++x the new value, x++ the old; saturating, clamped to
  x's bits); alone as statements they compile as before.
- `Self` is the element being defined, in `is` and `.instanceof`
  (an element may not be called Self).  A new atom is
  `ew[e] = TYPE.instanceof`, as in ulam; the bare `ew[e] = Empty;` /
  `= ELEMENT;` is refused (Liv: no COMPAT), the message giving the new
  form.  In-tree sources and the `--init` MyElement use the new forms.
- New TEST-ONLY TIncDec (phys/tests/incdec.xulam) run by bytephys_test;
  xulam_test 66/66; native 30/30; selftest 60/60.

## 2026-12-07  `hbmarks`: mute T6 files' HB marks at run time

- Which HBTAGs are live was a source edit and a rebuild, a big part of
  any init debugging (Liv).  Now `hbmarks off FILE...` mutes files'
  HB marks on every tile, init included.  Design (Liv): T6 files get
  ids 1..T6_LAST first (178 today; the build fails past 255); a
  256-bit table rides HOLD_AT_BIRTH and RUN_EVENTS as 8 words after
  their argument; bit 0 = ditto (keep the loaded table); all zero =
  every file on (also what an older host's zero words say); the
  host sends the whole table at start, then ditto until it changes.
- T6: markHostBlock returns before formatting when its file is muted
  (one bit test).  The table is in L1 (zeroed at start), copied by NC
  from each new carrier bolt; before NC's first copy every hart reads
  it from the PHASER block, which holds HOLD_AT_BIRTH from release.
  Not in fAll: only NC sees bolts, so per-hart copies would need every
  hart to refresh them, to save a few cycles per skipped mark.
- Cross build links; hostcheck --all 28/28; selftest hbmarks (names,
  ambiguity, settings, whole table at start, ditto, change).  The T6
  side has not run on the QB.

## 2026-12-07  Physics timing for any type, named from the phys

- The EWP's `.pt` timing had 4 slots fixed to types 4, 5, 7, 8, so
  test10's DR (9) and Re (10) got none (20261207-102449: no physics
  timing section).  Now a slot goes to the first type that needs a
  free one, is freed when it reports (4096 events), and every 32768
  timed events all slots flush and free (Liv), so the timed types
  follow the event mix; Empty and Bench are never timed.  Bytecode
  instructions are zeroed before each event, so any type can use any
  slot.  Same memory (plus 5 words), same mark format.
- `start` writes ELEMENT records (type, sym, name, start, phys) and
  runsum names the types from them; the FB1/FB4 bytecode/native ratio
  shows only when the phys's 7, 8 are BF1, BF4.  Older runs keep the
  old names (COMPAT(pt-fixed-names)).
- Cross build links (stack check passes); selftest runsum and records
  check the names and records.  Not yet run on the QB.

## 2026-12-07  `start` says each step as it happens; no NUL in host lines

- `start` collected its report and printed it when done, while the C++
  host's lines and hub init marks print live: the console showed `the
  fleet is operational` and init marks BEFORE `clock busy` and
  `eth-seams up` (Liv, a 20261207 run), though the real order was
  right.  Now each line is said as it happens
  (machine_boot.SaidAsItGoes), so the console order is the real one
  and a start that hangs shows how far it got.  Selftest
  normal_cycle checks the order.
- A NUL (`^@`) and a run-on line at `ALL HBMAGIC+ IS GOOD`, every
  start: BHLog::vprintf formatted into 1 KB and on overflow sent all
  1024 bytes, the NUL included and no newline.  The init-time
  HostBlock dump `(x,y)HB<...>` (up to ~2000 chars) overflowed.  Now
  4 KB, and a cut line ends ` ...\n` with no NUL.  Syntax-checked
  here; first compiled by the QB build.
- That dump was still cut (Liv, next run: `{82:209 0 >`): it read the
  first 1000 words of a 8192-word ring, so it kept the OLDEST 2000
  chars and dropped the newest marks.  Now the whole ring goes to the
  tile's own log, tiles/atCXY.mfmk, between `---HostBlock ring at
  start ...---` and `---HostBlock ring end---` (Liv: off the console);
  the console keeps one line per chip, `ALL HBMAGIC+ IS GOOD; HostBlock
  rings of N tiles (M chars) in tiles/*.mfmk`.  The single bytes at a
  ring's head are the tile's logging coming up, not junk (Liv).  BHLog
  is back to 1 KB, still with no NUL on a cut.

## 2026-12-07  Trouble as records (TROUBLE in misc/mfmxctl-TROUBLE.mfmk)

- The code that sees trouble says so: Machine.trouble writes a TROUBLE
  record (what= timeout, frozen, desync, pipe, tick, command; MARKS.md
  sec 5), so runsum no longer guesses from console words and a new
  kind of failure is not silently missed.  The run's first record is
  `what=open`, so an empty list means no trouble.
- runsum: `trouble records: N (by kind)`, then `crash lines in the
  console` for what no record can hold (FATAL, Aborted, Traceback ...).
  Runs before it are grepped as before (COMPAT(trouble-grep)):
  20261207-034724 still 0, 20261205-122746 still 11.
- Selftest: `records` (open, timeout, frozen, runsum's list), `runsum`
  (healthy run 0; a command's exception is trouble, a refused line not).

## 2026-12-07  runsum: no false 'trouble lines'

- `timeout` matched in any case, so settings' `bolt timeout CMD SECS`
  and status's `bolt timeouts: ...` counted (runs 20261207-031627: 3,
  -034724: 1); and zhd's summary `0 desynced` counted every time
  (20261206-024143: 10 of 19).  Now TIMEOUT only in capitals (a real
  one is `CMD(args) TIMEOUT`) and `0 desynced` is not trouble
  (runsum.is_trouble).  Healthy runs 3, 1, 19, 13 -> 0; the frozen run
  20261205-122746 keeps its 11 real lines.  selftest runsum checks it.

## 2026-12-07  mfmxctl -c CMD; too many arguments is an error

- Liv: `status MySettings.dat` (meant `settings ...`) ran status and
  said nothing: no command checked for extra arguments.  Now each
  declares its most (Shell.set_maxargs: a MAXARGS table per cmd_*.py;
  None = any, for echo, shoot, dumpl1, zhd, mock) and dispatch refuses
  a line with more: `status: too many arguments ('MySettings.dat' is
  extra); usage: status`, a failure --abort-on-error stops at.  mfmxctl
  refuses to start if a command declares none.
- Liv: "do it all on the command line": `-c CMD`, repeatable, runs CMD
  as if typed; -s FILE and -c CMD run in the order given as one script
  (--script-exit, --abort-on-error).  selftest args_and_c; 59/59.

## 2026-12-07  A phys's start element; no EWP default seeding

- Run 20261207-031627: test10 loaded, decay not set, so autoseed
  dropped the EWP's default (native FB4) and test10 never ran.
- Liv: a build.args way to declare the start element, falling through
  to decay in mfmxctl.  `xulam --start ELEMENT` writes `start N
  name=NAME` into the .phys appendix (bcpfile.start_type); an unknown
  name is an error; a .phys without one gets a warning.  In mfmxctl
  Machine.seeding_type: decay if set, else the chosen phys's start
  element.  'start' prints `seeding type: ...` (runsum shows it;
  COMPAT(no-seeding-line) for older consoles); `physics` shows
  `; start DR`, `elements` marks `(start)`, `decay` and `settings` say
  what will apply, `seed` with no TYPE uses it.  bfb: BFB1, dreg and
  bfbdreg: DReg, --init's template: MyElement.
- Liv: no more EWP default.  With neither decay nor a start element
  nothing autoseeds (the deploy gets an empty autoseed chip list) and
  `seed` needs a TYPE; the grid sits empty until a command seeds it.
- xulam_test 56, native 30/30, selftest 58/58 (new: start_element).

## 2026-12-07  xulam: ew[i].isAccessible(), as in ulam; Empty reserved

- Liv: in ulam it is `is TYPENAME`, and accessibility is the method
  ew[N].isAccessible().  xulam had `ew[i] is Inaccessible`, which made
  Inaccessible a pseudo-type (an element of that name compiled, but
  `is` tested the edge).  Now `ew[i].isAccessible()` (Bool); `is
  Inaccessible` is an error pointing at it, so Inaccessible is an
  ordinary name; `Empty` stays built in (type 0) and declaring an
  element or quark Empty is an error.  dreg.xulam and the --init
  template follow (DReg still checked against native by
  bytephys_test).  xulam_test 51, native 30/30.

## 2026-12-07  xulam --init

- Liv, after ulam's --initialize (`cd NEWDIR && ulam -i && make`):
  `xulam --init` (long form only: -i beside -I would be a trap) makes
  the current directory a phys: build.args, MyElement.xulam (Liv's
  spec: no MyElement in sites 1..8, make one in a random one of them;
  else delete myself; symbol ME), a Makefile (--depfile, plus a
  wildcard so a new source rebuilds; `make clean`) and .gitignore
  (kept if present).  Refused, nothing written, where build.args, a
  Makefile, or .xulam/.bcpasm/.phys files are, or the directory is not
  writable; a failed write removes what it wrote.  The texts live in
  xulam.py (the wheel has nothing else).  Every OSError is now a
  `xulam:` message, not a traceback.  xulam_test 45 (init, make, make
  again, refusals, through the installed entry point).  MyElement not
  yet run (OPEN_ISSUES 'XULAM IN THE WHEEL').

## 2026-12-07  `elements`; `physics` takes only a value

- Liv: "sort of weird that abbreviate-able subtypes compete with
  arbitrary filenames" (`phy ty` listed, but a phys named t, ty, n ...
  could not be chosen by name).  The listing is its own command,
  `elements [NAME|PATH]` (Liv's name); `physics NAME|PATH|none` takes
  a value only, never abbreviated, `none` exact.  `physics types` is
  now a phys named types, whose not-found error points at `elements`.
  Checked every other command: none shares an argument between an
  abbreviating keyword and a free-form value.  selftest physics_cmd.

## 2026-12-07  `settings`; a plain `physics NAME` reply; no CONFIGLEN

- Liv: `phy test10` worked but did not look like it (a CONFIGLEN line,
  "(not configured yet)", the usage).  A choice now answers in one
  line: `physics: test10 (4 types from 7: BF1 BF4 DR Re), loaded at
  'start': PATH` (bcpfile.summary; a file that is no BCP is refused
  then, and a missing one keeps the earlier choice).  Config.load's
  CONFIGLEN print is gone; boot's layout line ends `; config PATH`.
- Liv: one command for all of mfmxctl's settings, pasteable back in.
  `settings [FILE]` (cmd_settings.py; not `config`, a prefix of
  `configure`): start-time settings first, then any-time ones, then
  after-boot ones; command-line-only ones and run state as comments.
  selftest settings: every value changed, saved, `-s FILE` in a fresh
  session, the same listing back.  session.cmd (DEFERRED) is now just
  `settings session.cmd`.

## 2026-12-07  xulam names the phys after the current directory

- Liv: default the phys name to basename($CWD).  A phys is a
  directory (physics/phys/dreg builds dreg.phys), so `cd test10;
  xulam @build.args` makes test10.phys without --name.  Was: the first
  source's name.  In / there is no name: an error asks for --name
  (also for --outputs, which used to sit outside the error handling).
  The in-tree build.args keep their --name (same names).  xulam_test 37.

## 2026-12-07  A phys's file is NAME.phys (was NAME.bcp)

- Liv: .bcp and .bcpasm read alike; the product is the phys itself,
  so `dreg.phys`.  BCP stays the FORMAT's name inside (magic 'BCP1',
  verifyBCP, BP_BCP), as an ELF file's name does not say ELF.  xulam's
  --bcp-dir and --no-bcp are --phys-dir and --no-phys; mfmxctl finds
  NAME.phys in the bindirs; a path loads whatever its name.
  `physics dreg.bcp` (not found) says "try dreg".  Old build
  directories keep their stale .bcp files in bin/, read by nothing.
- Same bytes (the scratch cross build's new .phys = its old .bcp);
  xulam_test 35, native 30/30, selftest 56/56 (new: NAME.bcp hint).

## 2026-12-07  .ulam -> .xulam, .bp -> .bcpasm

- Liv: xulam has diverged from ulam and will keep going, so leave the
  .ulam extension; .xul is taken (XML User interface Language).  Rule:
  the extension names the tool that reads the file, so .xulam and
  .bcpasm (.bp was a leftover of bpasm, the assembler's old name; few
  will write .bcpasm by hand).  One commit: 13 files git mv'd (sources,
  stdlib/aging, hand/*), xulam/bcpasm/benchgen, physics.cmake,
  install.cmake, build.args, tests, docs.
- No silent acceptance: a .ulam or .bp source (named, in a directory,
  or a missing old name) is an error giving the new name.  bcpasm had
  cut program names at [:-3] (the length of ".bp"): now stem().
- benchgen now removes its own stale files (also a dropped pattern's),
  COMPAT(bp-gen) for the old .bp ones.
- Checked: every phys and header byte for byte as before (comments
  aside); xulam_test 35, native 30/30, selftest; the scratch cross
  build upgraded in place from old outputs (stale depfiles, old
  benchsrc), and a second make rebuilt nothing.  Out of tree: test10's
  build.args needs aging.xulam.

## 2026-12-07  config/default10.dtoml: four cards by default

- Liv: a layout mixes the cell layout (2x2 won; it should be stiff)
  and the card layout, and a bare `boot` silently ran the one-card
  ewpandhub.  New default config default10.dtoml: only seam4 (all four
  cards, 2x2 EWP/HUB cells), every unused stanza commented out.
  nu1012.dtoml keeps the other layouts (--config ... --layout NAME).
  `--layout seam4` still works.  The mock scenarios stay on nu1012's
  one card; selftest defaults checks the new default.  56/56.
  Not built: a `layout` command (it could only act before configure,
  so never after --boot).

## 2026-12-07  Bare-session defaults; xulam warns on types below 7

- Liv's first session without experiment.cmd (20261207-002824):
  bolts 5-6 s (0.14 s overnight) and a starved feed, from the slowscan
  tick experiment.cmd always turned off; and `seed` of type 5 ran
  native FB4, since test10 was built --first-type 3 (runsum: `type 5
  (FB4 native)`, `.bv` never TRIED).
- New mfmxctl defaults (Liv): slowscans off (--slowscan brings them
  back; a bolt timeout still turns them on), elide on (--no-elide),
  zoom auto with shrink on, dwell 2 4.  events was already shortcut;
  policy stays fourcorners; cycle repeat stays off (four corners
  only: may the next leader be the same corner).  selftest defaults.
- xulam warns when a phys's types start below 7, and -Werror makes
  warnings errors (nothing written, exit 1).  xulam_test 27, native
  30/30, selftest 56/56.  Deferred (Liv): a session.cmd of usual
  settings.

## 2026-12-07  Types by symbol or name: `decay DR`, `seed 3 Res`

- Liv: `decay DR` failed (int()).  decay, --decay and seed's TYPE now
  take a number, or a symbol or element name of the chosen phys (the
  compiled-in bfb's .bcp if none): bcpfile.type_number, exact and case
  sensitive, symbol first.  An unknown one is refused with the phys's
  list.  `decay` checks it at once and shows `DR = 9 in dreg`; 'start'
  looks it up again in the phys it loads.  selftest type_names (7
  checks), 55/55.

## 2026-12-07  `mfmxctl` is a command too

- Liv, after the QB built 03bd9fb and an out-of-tree `xulam
  @build.args` worked: make mfmxctl accessible like xulam.  The wheel
  installs mfmx/ctl.py (configured from srcs/host/python/ctl.py.in
  with the checkout's path, like the module's SPIKE_DIR) and
  [project.scripts] `mfmxctl = "mfmx.ctl:main"`.  It execs the
  checkout's EWD/mfmxctl.py with the same arguments, from the current
  directory: tree edits apply at once, and --mock's own mfmx package
  still wins (importing mfmxctl from inside the installed mfmx package
  would not).  selftest installed_command (4 checks); the real install
  awaits the QB (OPEN_ISSUES 'XULAM IN THE WHEEL').

## 2026-12-06  xulam is a compiler command, with a stdlib

- Liv: build.py becomes `xulam`, taking sources on the command line
  relative to the cwd, installed from the wheel; physics/ becomes the
  home of a xulam stdlib.  Done in three steps: the driver (build.py
  and phys.cfg gone; build.args per in-tree phys; per-phys CMake
  commands with a depfile, so editing dreg no longer recompiles the
  EWP); the wheel's `xulam` (physics/install.cmake, [project.scripts]);
  physics/stdlib with -I DIR search (aging.ulam moved there) and the
  bfbdreg phys (types 7..10).  Blobs and headers byte for byte as
  before.  xulam_test 24 checks; native 30/30; selftest 53/53; cross
  build links.  The wheel itself awaits the QB (OPEN_ISSUES 'XULAM IN
  THE WHEEL').  Deferred: ulam-style lookup by name.

## 2026-12-06  Atom symbols in L1, metadata in a strippable appendix

- Liv's design: xulam `element DReg [symbol=DR, color=.., doc=".."] {`;
  symbols 1-3 chars, variable-name rules, case sensitive, unique,
  optional (no default from the name).  BCP_VERSION 2 carries a u32
  per type symbol table (verifyBCP checks it); color and doc go to a
  text appendix after the blob that the host strips.  `physics types`
  lists them.  dreg is DR / Re.  Native tests 29/29 (new: testSymbols,
  symbols_test), selftest 52/52, EWP cross build links.  Not yet on
  the QB.  Next uses: OPEN_ISSUES 'ATOM SYMBOLS, NEXT USES'.

## 2026-12-06  AI clock 1350 MHz in MFMx runs (ERISC_NOTES 9.23)

- The QB's firmware 18.8 has no host fmax cap (0x23 is unknown, came in
  v19.8), so the unforced way up is GO_BUSY: every card runs at the
  firmware fmax, 1350, with every firmware limit in charge; never forced.
  mfmxctl `clock busy` (after boot and its link preflight, before
  `start`) runs arcclk --busy on every card; the shutdown always idles
  them (quit, abort, SIGTERM, EOF; atexit backup).  The host writes the
  real clock into every HostBlock (tile milliseconds), and mfmxctl logs
  card clock, temp, power and VCORE every 5 min (runsum `cards`).
- Results, dave210 seeding (80 DRegs, chips 0-1), ewsnap10, no nukes:
  shortcut 20261206-010933 (31 min) AERse 2.45 vs 1.43-1.44 at 800
  (20261205-141809, -203819); honest 20261206-024143 (46 min) AERre
  1.545 vs 0.915 at 800 (20261206-015132): 1.70x and 1.69x for a 1.69x
  clock.  Cycles/h unchanged (dwell is wall time).  Honest AERre flat
  from ~4 min on in both, though DReg filled only part of chips 0-1.
- Cards while running: 56-62 W each at 1350 (234 W total) vs 31-35 W at
  800 (129 W): 1.8x the power for 1.69x the events, so ~75 vs ~70 uJ of
  card energy per event (+7%).  42-44 C at 1350 vs 40-41 C; the clock
  never moved (no throttle).  Oddly both read MORE at the 'clock busy'
  and 'final' samples, outside the run (72 W, 39 W).
- All five runs on the lost-acks fix (2026-12-05/06) clean, no torn
  bolts.

## 2026-12-05  SLOW EXIT after `quietbox shutdown: ok` (runsum speedup)

- Cause: write_run_summary read all 560 tile logs four times; on a
  3.35 h run with 3.0 GB of logs (20261204-233816) it took ~414 s,
  with the feed sending NO DATA meanwhile.
- Fix: runsum.scan_tiles reads each tile log once for all four
  sections, one regex per line; output byte-identical on three old
  runs.  runsum now times itself (`runsum timing` section, 72cb12f).
- QB numbers: 20261205-122746 (log 883M) 69.4 s, tile logs 56.1 s;
  full-length clean 20261205-141809 (3.36 h, log 3.0G) 179.1 s, tile
  logs 178.6 s.  So ~2.3x faster at the same log size (~60 s/GB); the
  remaining three minutes are reading the tile logs.

## 2026-12-05  Occupied-only live AERse and `dwell 2 4` seen on the QB

- Live AERse (dd08484): the `[140/N] AERse:` line works on the QB.  With
  DReg filling the box every hub is occupied, so it reads [140/140]:
  finals 1.43, 1.44, 1.44 (run 20261201-003715), 1.44, 1.43, 1.43 live in
  the 2026-12-05 run.
- `dwell 2 4`: every run since 2026-11-29 (dave18/19/210, six clean runs
  of 3.36 h) used it: ~3500 cycles each, ~1040 cycles/h, 0 timeouts.
  The 2026-11-28 runs at 4 8 were DReg too (111403: physics dreg,
  ~20 min) but short and logged the older all-hub AERse (104-110), so
  there is no like-for-like AER comparison.  Cycle time now 3.44 s
  (12085 s / 3511 cycles) against ~6.3 s expected at 4 8 (mean dwell
  6 s + ~0.3 s of bolts): about 1.8x the cycles.

## 2026-11-28  Repo cleanup (four phases)

Liv asked for the repo's ugliest aspects, then a plan.  Done in four
commits after tag `pre-cleanup` (290f95c; every removed file is
`git show pre-cleanup:PATH`).  653 tracked files / 23 MB -> 435
files / 8.5 MB.
1. 0c61c04: 180 superseded numbered copies deleted (ethfwd1-21,
   seam5-20 .cmd, e1fwd 1-15, t6arc 1-3, ...; fonts down to the two
   used faces + OFL.txt; README boilerplate).
2. 76dab65: srcs/host/tools split into tests/ (the native tests,
   run_native_tests.sh) and probes/ (hardware probes with t6pp/ and
   e1order/); the E1 image source to srcs/cross/images/e1fwd.
3. 23a88c6 (replaced the planned gen/ dirs): physics/ for the bcp
   toolchain and the phys (xulam, bcpasm, phys/NAME + phys.cfg,
   build.py), built by CMake, generated files no longer committed.
4. This commit: docs/ (GEOMETRY, HANDOFF, ERISC_NOTES,
   ERISC_SEAM_DESIGN; BYTEPHYS is in physics/), build_all.sh's venv and
   wheels dirs overridable (MFMX_VENV, MFMX_WHEELS), FontCache demo
   path relative, the dead AutoWash scripts deleted, README 'Where
   things are'.
Each phase: native tests, mock selftest, a cross build here; the QB built
3 clean (2 and 4 wait for its next build_all.sh).

## 2026-11-28  BytePhys physics loaded at start (loadable physics)

Liv's plan, like MFMs loading a .so: steps 1-2 made an image one
pointer-free BCP blob; step 3 (6ddda9d) loads it at start.  The layout
config marks the images (`physics = true`); mfmxctl `--physics NAME` or
the `physics` command picks a .bcp; the host verifies it (verifyBCP),
checks the fit, and writes it at the end of the bin file rounded to 16
(no HostBlock change); the EWP opens it from __hostblock_end, else its
compiled-in one (BYTEPHYS.md section 9, physics/README.md since the
2026-11-28 move).  Run 20261128-083650: host `EWP: physics .../bfb.bcp, 280
bytes, checksum 0x7ed764ec, at 0x23450 (room 1035184)`; every opened
EWP `.bv:1:0:0:2:1:7ed764ec` (none fell back), no BCPBAD; bench `call`
43.3 F / 50.6 L, `enter` 49.5 / 58.7; FB4 9403 cycles/event (2.88x),
FB1 1681 (3.77x); `.bc` 1.31 misses per million events, 0 scans;
stack high-water 896 B.  Clean boot (13th since the HOLD_AT_BIRTH fix).

## 2026-11-28  BytePhys BCP blobs: no bytecode ran (initB never called)

Run 20261128-014339 (91907bb, the first BCP-blob build) ran no
bytecode: the blobs were opened in initB, and nothing calls initB (no
caller since DefaultLives became StandardLife, bb5c983).  f1e7905's
`.bv` showed it.  Fix 8e78c85: the EWP opens its blobs at the first
event that needs one (Physics::openImages, `.bv:TRIED:OPEN:BENCH:
TYPES.`).  Run 20261128-030540 (e00d35e): `.bv:1:0:0:2` on every
mark after the first bytecode event (the rest 0:0:0:0, before it), no
BCPBAD; bench `call` 43.3 F / 50.7 L, `enter` 49.5 / 58.8; FB4 9379
cycles/event (2.87x native), FB1 1644 (3.70x); `.bc` 1.58 misses per
million events, 0 scans.  Clean boot (12th since the HOLD_AT_BIRTH
fix).  initB's dead preloadT2Mailbox() is harmless: the HartTasks PRNG
task does it at HE_BORN1.

## 2026-11-28  BytePhys calls through the chunk cache made cheap

Run 20261127-224448 timed ~117 cycles per transfer through the new
chunk cache (bench `call`, call + ret: 138.8 cycles per insn in fast
RAM vs 52.3 from L1; `enter` 114.3 / 58.5).  Fix 954157f: a hit is a
slot hint (mSlotOf[chunk & 63]) plus a tag compare, writing nothing;
FIFO misses; the refresh moved to one slot per 1024 events; run()
reads the image tables through locals.  Run 20261128-003440: `call`
43.3 F / 50.7 L, `enter` 49.5 F / 59.3 L (fast RAM now beats L1 for
calls; ~20 cycles per transfer above the old whole-program cache);
other patterns unchanged; `.bc` 1.75 misses per million events, 0
scans; FB4 9436 cycles/event (2.88x native, unchanged); FB1 1764
(3.61x; 1695 and 1635 in the two runs before, native 489 / 500 / 464,
so FB1 moves ~5% between runs; not chased).  Stack high-water 880 B,
headroom 3104 B.  Clean boot, 0 timeouts, Liv saw a clean nuke.

## 2026-11-28  Moved from OPEN_ISSUES (finished earlier; own dates)

OPEN_ISSUES.md was trimmed to current work on 2026-11-28; these entries
there were already done.  Short form; the full text is in git
(`git show 954157f:OPEN_ISSUES.md`).

- BytePhys spike, 2026-11-26..28.  Bytecode FB1/FB4 (types 7/8) from
  4.5x / 6.6x native (runs 141643, 163422) to 3.39x / 2.88x (run
  20261127-224448: FB1 1695, FB4 9423 cycles/event), through declared
  layouts, frames, ulam-lite, verify once, computed goto, the dispatch
  table and code in fast RAM, then one image per physics in 256-byte
  chunks with a 12-slot chunk cache.  Numbers per step: BYTEPHYS.md
  sections 10 and 12; Liv's original design notes became BYTEPHYS.md
  sections 1 and 11.
- Turd ghost pixels (2026-11-24, resolved in practice): quiet-pause
  turds fell from 8 of 249 specks to 1 of 281, 0 of 275, 0 of 245
  (turdhunt10-10..13, a big nuke in -13 left a clean hole) after SELF
  unloads report, an elision-aware TURD verdict, the epoch-of-change
  stamp, ACB idle close and pad, and host-directed refresh (which of
  the last three did it is not known).  Never explained: a ring site
  that went empty with no report (lone R4 rows, turdhunt10-10).  Host
  refresh still answers a batch late inside a quiet pause (would need a
  hub heartbeat car).  CLAUDE_ARCHIVE.md has each mechanism.
- Zoom slowed host-observed consensus to 0.4-0.7 s (2026-11-23): the
  box scan (`img.max(axis=2)`) was the cost; a shared per-channel
  occupied mask, polling the bolt between stages and skipping scans
  while a bolt is pending fixed it.  Runs with `zoom auto` now read
  ~0.13 s (224448: NEW_LEADER mean 0.134, max 0.208).
- seamtest consensus stalls (2026-11-22): a host artifact.  mfmxctl's
  one thread ran the periodic slowscan, so finished bolts were seen
  late (1.7-2.0 s).  `tick slowscan off` in the seamcycle scripts:
  seamcycle1to3-11, 26 of 28 bolts at 0.1 s.  Bolt and cycle ticks are
  now 5 ms with 3-decimal times.
- NRI3::blockingL1ReadNoC0 alignment (2026-11-22): the mod-64 return
  rule is ARC-only; T6 L1 reads need mod 16 (t6l1rd: 240 of 240 right,
  ERISC_NOTES 9.21).
- T6 -> ETH writes over NoC1 (2026-11-21): proven (expts16: 0 bad
  payloads, 60 s soak 69.5 M round trips); in MFMx since 40864a7,
  seam21-13 one hour 432,184 cars out = in, txfail/nocfail 0.
- Physics failure recovery and nuke (2026-11-22): a FAIL in physics
  longjmps to the hart's RecoverPoint, commits the pre-event window
  with the center erased and logs `.pf`/`.pw` (boom10 runs 144848 and
  162107; all 140 hubs alive); `nuke` rides NEW_LEADER and works since
  the PHASER arg-count table fix (132ce06).  Xray is in DEFERRED_ISSUES.
- Cache elision (2026-11-21, in daily use): `elide on` in every
  experiment since 2026-11-27; the keep-mask bug (configureCacheLoaders
  zeroed mKeepMask, so kept bands were LOADed anyway) was fixed; since
  2026-11-27 bands are kept only on a repeated corner.  Contents of kept
  bands across seams: DEFERRED_ISSUES 'Atom contents across seams'.
- Permanent array edges (2026-11-19): HubEdges.h, `.pe` masks right on
  all 140 hubs (run 080358); permanent rings 100% empty in an L1 dump
  (run 113217, hub at023).
- Four-corners exchange (2026-11-19, default since): run 022401 clean,
  committed events per hub +26-32%, spread cv 37% vs 58-67%; 3-hour
  soak 024650 clean, live AER flat 1.50-1.61.
- mfmxctl keyword abbreviation, the AERse/AERre label, and the link
  preflight / --abort-on-error / typed `wait` (in every run since).

## 2026-11-27  Corner notches (four-corners corner squares went stale)

Liv saw square holes at hub corners, sharp to their edges and soon
refilled, in FB1 tiles that had been full a long time.  The notch
detector (mfmxctl `notch on`, notchwatch.py, with control squares at hub
edge midpoints and centers) measured them: run 20261127-163420 (06e8b2c,
fourcorners, elide on) had notches per point corner 7.85 / edge 3.16 /
center 1.63, and 54% of corner notches in the PREVIOUS cycle's corner
quadrant (chance 25%; controls 25-27%), rarely when the corner repeated.
Cause (CachingPolicy.h, NgbCacheMgr.h, CacheLoader.cpp): four-corners
edge bands ran the whole side, so they contained the corner squares, and
one owner's corner square had THREE borrowers per cycle (the diagonal,
the only one whose events reach it, plus two neighbors' edge bands).  At
SAVE every holder shipped its whole band back and the last packet won,
often a stale unused copy; elision kept any band whose role was
unchanged, so stale corner copies survived corner changes and histories
forked (scripts/cachepolicy/cornersim.py: the cycle's modifier started
from a stale copy 50% of the time on the diagonal).  Fix ae68d4a:
FourCornersPolicy::trimBand / CachingPolicies::bandRange drop the corner
square at the end of an edge band away from the corner, on both ends of
the link, so no site has two borrowers; keepAcross keeps four-corners
bands only on a repeated corner; cachepolicy_test checks one borrower
per site (192 failures on the old bands) and now runs in
run_native_tests.  PROVEN run 20261127-182009 (same script): corner
2.49 / edge 2.75 / center 1.49 notches per point, previous-corner match
24% (edge 23%, center 23%), quadrants even (NE 72, NW 65, SE 69, SW 85;
the old SE deficit is gone too); consensus unchanged (0.146 s), no
timeouts.  The host's 'stale reports ignored' count rose to 13.1M per
25 min (4.5M before): more SAVEs now that adjacent corners keep nothing,
so more borrower event reports arrive after the owner's newer SAVE
report and are dropped, as the epoch-of-change stamp intends.
REGRESSION, FIXED (2026-11-27, 8f025ad; Liv: the post-FB1 whole-grid nuke
"clean as a whistle" on the rebuilt QB): the trim also dropped the
square at a PERMANENT edge, where no other borrower exists and
withPermanentEdges runs events to the last real site, so borrowers on
the array's outer edges evolved and painted cache squares that were
never loaded or saved (Liv saw turds after the nuke along the bottom of
bh2/bh3 in run bebd68e).  trimBand now keeps the square when the side
toward it is a permanent edge; cachepolicy_test checks coverage with
the hubs' permanent edges (the first trim fails it 24 times).

## 2026-11-26  Log car died after 65.5 s of silence

LogBlockL1Control::writeMark refused a mark whose u16 ms offset from its
car's base would overflow, and readyToClose shipped for time only by the
last WRITTEN offset, so a car with no mark for 65.5 s was stuck and that
tile's log was dead for the rest of the run (HB marks still worked).  Seen
in run 20261126-141643: all 140 hubs' logs stopped when a 10 min host
stall (`scan 140`) silenced them; only 3 EWPs ever delivered (most EWPs
log nothing in their first minute).  Fix a941d4c (EP_LogBlock.cpp): ship
a car holding marks once 30 s old by the clock; an empty car quiet over
30 s restarts its clock.  PROVEN run 20261126-163422: 560 tile files
(140 before), EWP `.pt` marks from up to 375 tiles per type, live AER
line to the end.

## 2026-11-21  Compressed report stream breaks (PROVISIONAL)
Cause: the host's return write of an empty ACB car (header, payload prefix,
footer, through a write-combining PCIe window into the hub's L1) could become
visible at the hub out of order.  The hub saw header == footer, wiped and
reused the car, and the late payload words (flags 0, length 0) landed in the
middle of its next fill, so the car held bytes the compressor never sent: LZ
desync, the hub shows one packet with a bad shadow checksum (.zw/.zn, .zl with
found length 0 mid-fill, recvcurrent 0).  Not the hub's recvTC wipe on the
current car, not a duplicate host return (DUPRET never fired), not transit.
Fix (host only, OurTLBs::writeToWordsOrdered for the ACB return): payload and
ankle words first, a store fence, then footer and header (4573687 had two
readbacks, 243bc0a fences only).  Results on the 140 hubs x 4 chips stress
(config/seam16.cmd and seam17.cmd, `seed 25 4`, ~3 breaks per hour before):
seam16-14 1 h clean, seam17-10 3 h clean (readbacks), seam17-11 3 h clean
(fences only, 10934 s, AER 0.945/0.949/0.949): 7 clean hours, no DESYNC, no
PKTSUM, no .zl/.zw, no ZHD file.  Before: seam16-10 4, seam16-12 2, seam16-13
3 breaks in an hour each; unstressed 4 hubs in 3 h (seam12).
Kept: the restart protocol (recovered every break), the per-packet trailer
(seq + shadow Fletcher-16), the .zl/.zr/.zs/.zn/.zw marks, DUPRET (host
refuses a return for a car that is not out).  PROVISIONAL until a few more
long runs stay clean.  Still unexplained: unstressed at323/at2e9 `zhd break`
no-show (see OPEN_ISSUES if it comes back).

## 2026-11-21  NRIUtils stepsE/stepsW wrap constants
`stepsE` wrapped with 12 (rows) instead of the 17 columns, and `stepsW` wrapped
with `16 - d0.y + s0.y` (y mixed into an x distance).  Only preferNoC() used
them, so a wrong choice cost hops, not correctness.  Now NOC_COLS 17 and
NOC_ROWS 12 constants; checked on the host: for every pair of tiles E+W steps
sum to 17 (N+S to 12) unless same column (row), all in range.  Untested on
hardware (changes which NoC some X-wrapping writes take).

## 2026-11-19  aer.py poisoned by torn counter marks
Run 002202 read 22,110,145,435,224 mAER: a hub log with a truncated hex field
(counter went backwards, delta mod 2**64).  aer.py now repairs those marks
(9 of them in 9 hubs in that run; true figure 107 AER total, 30 AER over the
last minute while the grid was still only 54 percent full).  The live AER
got the same guard.

## 2026-11-19  Live mAER on the stream
Rough live event rate on the video and in `status`, from a host tap on the
hubs' `.ev` marks (no log-file tailing).  Visible on the stream at first
build.  Its accuracy check is still on OPEN_ISSUES.md.

## 2026-11-19  Packet exchange ten times faster (sleep 10M -> 0)
A "DEBUG give hn a chance" busy-wait of 10,000,000 cycles after EVERY packet
moved was the whole cost of the exchange.  Steps, one-hour runs, every one
clean (cars out == in == noc, txfail/nocfail 0, no retrain, FEC uncorrected
0, no BADC, no bolt TIMEOUT):
  - 10M: 64 ms per packet, NEW_LEADER 1.79 s, RUN_EVENTS 2.43 s, duty 74%,
    wall AER 1166 mAER.
  - 1M:  6.4 ms per packet, bolts 0.28 / 0.36 s, duty 94%.
  - 100k: 0.8 ms, duty 97%, wall AER about 1570.
  - 0 (now): 0.2 ms per packet, slowest hub 0.005 s save / 0.011 s load.
    Duty and AER did not move again: the exchange is no longer the
    bottleneck (what is left is the host bolt path and the dwell).
Tools born on the way: `.xb/.xe` marks, scripts/xchg/xchg.py, scripts/aer/.

## 2026-11-19  ZHD counter zero-init
`#N` in the HAR lines is now a sane running count (61cb6de).

## 2026-11-19  aer.py hub-drop bias
aer.py lined cycles up by mark number and dropped every hub whose count of
.es/.ev cycles differed by more than 2: run 022401 kept 37 of 140 hubs, 121915
110, 113217 44, and the 3 h honest run 124337 ONE (the '.es' marks are lost
8% of the time, '.ev' a few).  The busy hubs lose the most marks, so the kept
sample leaned toward sparse, high-AER hubs (aer.py 5 min 36.0 vs live 13.4).
Fixed: cycles are lined up by TIME (hubs of a chip share a clock to ~40 ms, so
each chip's cycles are the clusters of its hubs' '.ev' times); a lost mark is
filled in (time from the chip, cumulative counters interpolated, so totals stay
exact); chips line up by cycle number (warning if they disagree); only a hub
that really stopped logging early is dropped.  Run 124337 now reads all 140
hubs: wall 958.6, running 986.1 mAER (live 0.956-0.958).  Run 121915 987.7 wall
(was 996.5 from 110 hubs).  Figures from earlier runs that used a hub subset
(022401, 113217, and any other with a 'left out' line) are unreliable; rerun
aer.py on the run directory if one matters (run 113217 old mode: 81690 mAER
from 44 hubs, 58230 from all 140).  Tests: scripts/aer/aer_test.py (44).
