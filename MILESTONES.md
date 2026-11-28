# MILESTONES -- when things started working

One line per achievement, newest first.  A date is when it was first
seen working (on the QuietBox unless it says otherwise), not when the
code was written.  Run ids are MFMX-<date>-<time> directories.  The
detail lives in CLOSED_ISSUES.md, CLAUDE_ARCHIVE.md section 4,
docs/ERISC_NOTES.md section 9 and physics/BYTEPHYS.md.  Before
2026-11-13 the only source is the git log, so that part is thin.

Add a line when something works for the first time (DEFINITION OF DONE
in CLAUDE.md).

## 2026-11

- 2026-11-28  License is GPL-3.0-or-later (LCF holder); SPDX line in 366 files
- 2026-11-28  Live AERse is the occupied-hub mean, `[140/90] AERse:` (run 145139 showed why)
- 2026-11-28  Lost-acks freeze (111403) not reproduced in 4 reruns with ewsnap10 + DReg on chip 0
- 2026-11-28  `seed hub at023 N TYPE` and `seed at X Y`: seeding exact sites / a named hub
- 2026-11-28  Repo cleanup, four phases: 653 files / 23 MB -> 435 / 8.5 MB; physics/ top level
- 2026-11-28  CMake builds every phys; generated files no longer committed
- 2026-11-28  DReg + Res written in xulam, run as the dreg phys, seen spreading on screen
- 2026-11-28  Loadable physics: `physics dreg` loads dreg.bcp at start, verified host and EWP side
- 2026-11-28  Bytecode calls through the chunk cache cheap: 43 cycles/insn, was 139 (run 003440)
- 2026-11-28  OPS_SLOTS full: 32 opcodes, OP_NEW last; add-an-opcode steps in BYTEPHYS.md 4.1
- 2026-11-27  Bytecode FB1/FB4 at 3.39x / 2.88x native, chunk cache 99.9997% hits (run 224448)
- 2026-11-27  Corner notches fixed: four-corners trimmed bands proven (run 182009)
- 2026-11-27  HOLD_AT_BIRTH init race fixed; 18 clean boots and counting
- 2026-11-27  BytePhys v2: frames, calls; experiments default to `events shortcut`
- 2026-11-26  BytePhys spike: first bytecode FB1/FB4 running on EWPs (4.5x / 6.6x native)
- 2026-11-26  EWP log cars no longer die after 65.5 s silence (run 163422): 560 tile logs per run
- 2026-11-26  ewsnap 3-hour soak with autonuke
- 2026-11-25  EW-lattice tilings (rect-snap EW geometry, policy ewsnap) first run
- 2026-11-25  One script, one file back: experiment.cmd + send-MFMX-*.tgz runsum workflow
- 2026-11-24  Turd ghost pixels gone in practice (0 of 275 specks); epoch-of-change stamps
- 2026-11-24  Stream LIVE line shows the supercycle number
- 2026-11-23  Zoom no longer slows consensus (occupied mask 6x faster); `zoom auto` ~0.13 s
- 2026-11-23  `who X Y` / `zoom specks`: name the hub that painted a pixel, with hub L1 truth
- 2026-11-22  Physics FAIL recovery: longjmp to RecoverPoint, all 140 hubs survive (boom10)
- 2026-11-22  setjmp/longjmp works on a T6 hart, 7/7 (t6sjlj)
- 2026-11-22  Hub `.ck` clock mark: 140/140 hubs read AICLK 800 MHz from the ARC
- 2026-11-22  First ARC message (TEST + GET_AICLK); a T6 reads ARC telemetry over the NoC
- 2026-11-22  Seam consensus stalls explained (host slowscan); bolts/cycle ticks 5 ms
- 2026-11-22  `nuke` works (PHASER arg-count fix)
- 2026-11-21  T6 -> ETH writes over NoC1 proven (expts16, 69.5 M round trips in 60 s)
- 2026-11-21  One-hour seam21 soak: 432,184 cars out = in, txfail 0
- 2026-11-21  Report stream breaks fixed by ordered host return: 7 clean stress hours
- 2026-11-21  Runtime honest AER (`events honest`); cache elision (`elide on`)
- 2026-11-21  EWP/hub handshake fix (car endpoint at first RUN_EVENTS) proven, seam21-12
- 2026-11-19  Four-corners exchange: +26-32% committed events; default policy since
- 2026-11-19  Three-hour four-corners soak clean, live AER flat 1.50-1.61 (run 024650)
- 2026-11-19  Live AER on the video stream (host tap on `.ev` marks)
- 2026-11-19  Permanent array edges: `.pe` masks right on all 140 hubs, rings empty in L1
- 2026-11-18  Packet sleep 0 the default: exchange ten times faster, clean hour
- 2026-11-18  First 6-hour unattended run (035205) and first true AER figure
- 2026-11-18  `--abort-on-error`, typed `wait`, link preflight defaults
- 2026-11-17  Link preflight: tt-smi -r retries until all 32 link ends are Up (run 203012)
- 2026-11-17  Autoseed type from the host (PHY_FB1 seeds, `.as:4`)
- 2026-11-17  35-minute seam5 run: 16 links, 412 bolts CONSENSUS, steady 15.7k cars / 5 min
- 2026-11-17  Slowscan off: bolts 5.6 s -> 1.8 s, video 5.1 fps
- 2026-11-17  Slice 3c: center diagonals, one-way channels, center corner caches full (163033)
- 2026-11-17  Slice 3b: the 2x2 array, all four chips, 44 seam hubs, 72 bolts (142417)
- 2026-11-17  Slice 3a: N/S seam, chips 0 and 2 (110545)
- 2026-11-17  Slice 2: diagonal seam crossings; seam hub corner caches full (102406)
- 2026-11-17  Slice 1: cache loaders across a live E/W seam; global supercell parity
- 2026-11-17  mfmxctl brings eth-seams up and down from the layout file
- 2026-11-16  Stage 3a: T6 -> T6 across the eth seam, 17/17 steps first try (out13)
- 2026-11-16  First gcc-built E1 (ERISC) image runs on hardware (e1fwd11, ethfwd13)
- 2026-11-15  Eth-seam stages 0-2: ETH tile probe, TT-link test, E1 car forwarder
- 2026-11-14  ptrace packet-trace analyzer
- 2026-11-13  firePHASER: HOLD_AT_BIRTH pre-settlement; RTMP feed on/off at runtime
- 2026-11-12  mfmxctl: single-thread command-line controller, with a mock MFMx

## Earlier (git log only)

- 2026-10-04  CacheLoaders demonstrated
- 2026-09-30  T6BoltResponder "kind of working"
- 2026-09-10  Repo under git proper (ignores, scripts/ and notes/ moved in)
- 2025-09-28  Repo created: import of bud10, then the bud/mud/umd spikes
