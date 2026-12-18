# DEFERRED ISSUES (parked bugs, ideas, design explorations)

What is not being worked on now but must not be lost: bugs and puzzles
parked on purpose, half-explored designs, and ideas.  Moved out of
OPEN_ISSUES.md on 2026-11-28 so that file can stay short and current;
the text below is as it stood then (dates and run names inside each
entry).  To pick one up, move it back to OPEN_ISSUES.md (and when it is
done, to CLOSED_ISSUES.md), in the same commit as the work.

REMOVED FILES (2026-11-28 cleanup, phase 1): older numbered tools and
configs named below (ethfwd1-21, ethprobe/11, ethlinktest-13, e1fwd1/11/13-15
and their hosttests, e1order/13, t6arc1-3, t6arcrun1-3, expts10-15, seam5-20
and seamcycle1to3/23/ns .cmd, nu1010/nu1011/mpmd18) are gone from the tree;
read any with `git show pre-cleanup:PATH`.  Phase 2 (2026-12-11):
ethfwd22, ethlinktest14, ethprobe12, e1order14, expts16, t6arcrun4 /
t6arc4, the t6pp ping-pong images 1-3 and their hosttests: `git show
83539ab:PATH`.

## Moved from OPEN_ISSUES 2026-12-11 (cleanup round; text as it stood)

### Cleanup leftovers (Liv's 2026-12-11 round)

- Deploy (CodeManager::deployRISCVCodeFromImage) forces three host
  flags on, each still marked 'XXX TRY': HBF_ASSERT_STOP_LOG,
  HBF_NO_UTAG, HBF_STAG_PTRACE.  Live (they set T6 logging), so
  making them settings or dropping them is a behavior change.
- The EWP's LiveB.cpp initB has had no caller since bb5c983
  (StandardLife sets LIVING, the PRNG task preloads T2's mailbox, the
  bytecode state relies on zeroed fast RAM; CLOSED_ISSUES 2026-11-28).
  Beside it a demo T0 task (demoT0: an `ewpdemo` mark every ~33 s per
  EWP, called once a milli) and an empty TaskEpochFunction_EWPT.  All
  three could go (an EWP image change).
- OurTLBs is still one class (split into three files 2026-12-11:
  windows, transports, PHASER).  A class split (the PHASER and its ack
  counting as their own type) would change Blackhole's and QuietBox's
  calls; not worth it alone.
- PHASER body check: BUILT 2026-12-12 after 20261212-011521 (OPEN_ISSUES
  'BOLT TIMEOUT').  Still parked: the entering side's leader-arg check
  (< 4), so a bad bolt FAILs instead of hanging; and a checksum for other
  packets (Liv 2026-12-12: today only bolts carry host-to-T6 data; T6 to
  T6 shows no tearing; a general TCBase option if that changes).  One
  exception found: a returned acache car is not just empty.  The hub's
  latchHostFeedback reads its payload (mFlagsAndLen's restart and
  epoch flags, refresh slots, feedback) BEFORE wiping it, and the L1
  under a torn return still holds the car's outbound data, so a tear
  could fake a restart request or refresh slots.  No sign yet (0
  restarts requested in recent runs); a candidate for the same check.
  Log cars are safe: the T6 wipes their payload and trusts only the
  markers.

### BUSY CARDS DRAW MORE IDLE THAN RUNNING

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

### Small open puzzles

- FLAKY native test ethlinks_test (2026-12-05, Claude's machine): one
  full run_native_tests.sh failed it (lines 381 'no longer Up', 386
  and 429 bringUpSeams not empty, 430 releaseIdlePorts), the next run
  passed with no change; nothing it tests had changed (aed3cd1 touched
  only BytePhys.h and xulam.py).  Probably timing in its mock links
  under load; not investigated.  Not seen again through 2026-12-11.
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
- runsum says `decay: NOT SET (the default autoseed type applies, not
  4)` for a run with no `seeding type:` line (20261207-095627: `start`
  failed before it printed one).  Since 7a0b1fa there is no default
  autoseed type; the fallback (COMPAT(no-seeding-line)) should say
  only that the run printed no seeding line.

### STREAM BITRATE (steps 1 and 2 built; no cap needed so far)

- STREAM BITRATE (Liv 2026-12-09: the viewer fell a few frames further
  behind late in a big Grass run; 'a generous but real cap on frame
  size could help').  BUILT: FEEDSTAT kbps / kbpsmax (the local .flv's
  growth) and sendq / sendqmax (the RTMP socket's send queue, tcpq.py),
  runsum's by-sixths trend of owed, maxwrite, kbit/s and sendq
  (feed_bitrate_test, feed_sendq_test).  FOUND: ffmpeg 6.1+ refuses the
  feed's '-vsync 2' with '-r' ('contradictory'; the output will not
  open), so an ffmpeg upgrade on the QB would stop the stream at its
  start.  RUNS 2026-12-08..10: the host never fell behind (real ~140 a
  window, owed mean ~0.25..0.8); the stream grew to 6..27 Mbit/s with
  the grid; the send queue stayed ~0 with short bursts of 0.3..2.8 MB
  (~0.3..1.7 s of stream), each gone by the next window, and they
  follow the network's moods more than the bitrate (20261209-150216:
  21 Mbit/s, largest 1180 KB).  So far no reason to cap
  (-maxrate/-bufsize, commented out in RTMPFeed13's ffmpeg arguments).
  The late lag Liv saw (20261208-203204) is past the host: the tee's
  RTMP leg (use_fifo=1, drop_pkts_on_overflow, ~12 s queue) or the
  player's buffer.  Full history: `git show 83539ab:OPEN_ISSUES.md`.

### Ideas waiting for a go-ahead

- ATOM SYMBOLS, NEXT USES (built 2026-12-06, BYTEPHYS.md sec 3 and
  13): `seed ... DR` by symbol DONE 2026-12-07 (also `decay`, --decay,
  element names); still ideas: a PHYSTYPES record at `start` (runsum
  could then name types), EWP code looking types up by symbol
  (typeOfSymbol), color from the appendix for the host's drawing,
  symbols for the native types 0-6 (only useful if commands take them).
- getColor gaps: the repaint paints from the host's last-known atoms
  (QuietBox mFullSimGrid); getColor faults are counted but not a
  TROUBLE record.  Casts: Liv 2026-12-07 'keep it loose for now' (a
  Bool counts as 0 or 1 outside == != and ++ +=; an Unsigned goes into
  an array).  If a phys ever makes the color runs cost, a bigger table
  or a key of only what getColor reads (xulam knows which members) are
  the levers.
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
- xulam Int, later slices: arrays of Int (a sign-extending getel),
  casts to typedef'd types.

## Parked bugs and puzzles

- MIX BUILD COST (parked 2026-12-11, Liv: "let further
  cycle-squeezing wait for now"; was OPEN_ISSUES, from XULAM INT):
  mix runs ~150 cycles/event slower on every build since c6daaff (Int
  slice 1) than on 4c2c4d0, at the same ~82 bytecode insns/event: 3606
  on 4c2c4d0 (20261211-014826, rerun 20261211-115313), ~3760 after
  (20261211-031939, -041502, -071015); the Int step itself costs
  nothing.  Only c6daaff touched the machine (signed decode in
  getr/setr/addr, fit, ext; ~30-40 of the 150 by microbenchmark).
  Liv: banked L1 with other contenders may shift cycles with code
  layout (ERISC_NOTES 9.25).  TRIED: T0 off L1 port #2 (f812d64):
  20261211-135207 3791/3780, 20261211-225443 3792/3779, no gain.
  Next ideas: read NC's runHTFuncsNC loop; the padding test (the
  interpreter moved by 16 B .. a few KiB, to see how far cycles/event
  swing with layout alone).

### AER 0.04-0.05 below the 11-19 soak (PARKED by Liv)

- AER 0.04-0.05 below the 11-19 soak (2026-11-25, PARKED by the user).  Honest
  FB1 AERre reads 0.94 flat now (dwell 4 8, no seeds; run 20261125-165051)
  against 0.987 at 180 s and 0.977 at 900 s in soak 124337 (same metric).
  Ruled out: BOGOMS, dwell (+0.03), seeding/fill, host cycle timing.  The hubs
  do ~5% fewer events per dwell second: something hub-side in the last week.
  Not bisected.  How, if it matters: CLAUDE_ARCHIVE.md "AER GAP, PARKED".

### EWP/hub car handshake lost at boot: fix proven, mechanism not established

- EWP/hub car handshake lost at boot (2026-11-21, seam21 at OW=20; fix
  PROVEN, MECHANISM NOT ESTABLISHED).  68 of 140 hubs ran ZERO events (AER
  0.50 vs 0.96) and one hub died at init (at14b, getAnkleOrDie).  Evidence from
  the dumps: idle hub at023 has its EwpBlock cars in their initial state (nonce
  2, state 4), its EWP neighbours' cars show nonce 4 INBOUND_DEPARTED (they
  shipped their first cars and then waited); the at14b core showed EWP-style
  returned cars sitting in a hub whose init had not finished.  Fix (5afdae3):
  ewp/EwpBlock.cpp no longer activates its endpoint in HTOC_INIT; it activates
  in LIVE at the first RUN_EVENTS.  PROVEN by seam21-12 (MFMX-20261121-161919,
  one hour): all 140 hubs ran events (min 51.27M, max 51.87M, spread 0.2%),
  AER 0.970, no gAOD lines, clean boot.
  Roles: the hub is the "in" end (isIn=true) and the EWP the "out" end, fixed
  by role, NOT by TLBI (unlike InterHub.cpp:271), so the fix does not depend on
  where the hub sits in the 2x2 cell.  InterHub endpoints are not exposed to
  this: HTOC_LIVE (and so updateOps) cannot run on a tile until it leaves the
  HOLD_AT_BIRTH block in stepNC, and NEW_LEADER is fired only after every tile
  acked that, i.e. after every tile's INIT and OPEN.
  OLD THEORY (not established, do not rely on it): the EWP shipped its cars
  into the hub's storage before the hub's `theEwpL1Data.reset()` (hub
  EwpBlock.cpp HTOC_INIT) and the reset wiped them.  This does not fit a boot
  where every tile acked HOLD_AT_BIRTH, since the hold keeps LIVE from running
  until all INITs are done; seam21-11 was such a boot and still had idle hubs.
  What is known: EWP activity before RUN_EVENTS loses the handshake (hub cars
  untouched, EWP cars shipped); activating at RUN_EVENTS does not.  Not yet
  traced: what happens to hub-side car storage during the NEW_LEADER phase
  (hub updateOps runs only in RUN_EVENTS).  To pin down: old activation plus a
  hub `dumpl1` right after the first NEW_LEADER.
  Note: dumps of a run need the matching hub.map; b1716a0 moved data by 0x340
  vs d3da41d (find theT6Grid by scanning for 100% atom parity and empty
  permanent rings).

### Video stream lockup at bring-up (hls.js after a NO DATA gap)

- Video stream lockup at bring-up: REOPENED 2026-11-19.  Firefox (mediamtx HLS
  page on vidsrv:8888) froze again at "NO NEW DATA 46s" during bring-up of a
  seam6 run on c18fc98; no ffplay was connected that time.  Earlier: freeze at
  27 s, fixed-looking after 3516d21 (keepalive pacing, idle dup 133 -> 150 per
  30 s) and about three clean viewings (Firefox + ffplay) that then looked
  like a fix.  So the pacing was at best a contributing factor.  A page
  refresh recovers it, so frames are still being produced.  FEEDSTAT of that
  run (005507): the feed was HEALTHY through bring-up (idle dup 150-151 per
  30 s, maxgap 0.00 s, maxwrite 0.02-0.06 s), then real 153 per 30 s: the
  freeze is NOT the feed pacing; suspect the player (hls.js) or mediamtx.
  MORE DATA 2026-11-19 (width137 builds): three more freezes, all at the NO
  DATA banner with the seconds counter stuck at 13, 13 and 14 s, two of them
  during bring-up (runs 113217 pre-start, honest11, seam12) and one right after
  fullscreening the video (the fullscreen and the closed JS console were
  probably coincidence); Esc did nothing, a page refresh fixed each.  All
  five known freezes (13, 13, 14, 27, 46 s) are in the NO DATA gap at
  bring-up, so the player (hls.js) seems not to resume after a gap in frames.
  Not yet checked: whether a long gap is created host-side at bring-up.
  Next: the mediamtx log around
  the freeze (`journalctl -u mediamtx --since .. --until ..`, mask pass=),
  and run ffplay AND Firefox together from the start: if only Firefox stalls
  it is the player (hls.js) or its buffer, not the feed.

### HANG at cycle 250, run 125641 (seen once)

- HANG (seen once, run 125641 at PACKET_SLEEP_CYCLES=100,000; 1 hang in 4
  later and earlier long runs): cycle 250, bolt #500 RUN_EVENTS TIMEOUT.  10
  of 140 hubs on bh1 never acked: a cross of column x=12 and row y=9 around
  at1c9 (TLBI 23,51,79,99,101,103,105,107,109,135).  NEW_LEADER #499 had
  passed in 0.1 s; cars out==in==noc, no link trouble.  Lead (not proof, the
  mark streams are lossy): at1c9 has no `.xb:1` and its neighbours stop right
  at LOAD start, so a stall at at1c9 spreading outward.  Suspect a latent
  packet-exchange race that the old long busy-waits hid.  Not diagnosed.
  Clean since: 100k hour (165950) and sleep 0 hour (211051, now the default).
  In place for the next occurrence (all unproven on a real hang):
    * `.xw` heartbeat (LOGPTAG and HBPTAG, about 1 s while an exchange phase
      is not ready: need mask, leader mask, car ring lengths); xchg.py prints
      it as STALLS (reads tiles/*.mfmk only; HB marks land in all.mfmk).
    * a bolt TIMEOUT turns the slowscan tick on (sweep of every tile, about
      13 min per chip pass; output via Eprintf goes to all.mfmk, not .out).
    * HostBlock::packString drops the OLDEST words when the HB ring is full,
      so the latest marks survive (racy against slowscan's read, accepted).
  On a recurrence: find which hub waits on whom from the `.xw` marks, then
  read the slowscan sweep in all.mfmk.

### mfmxctl segfault at exit after quit without close

- mfmxctl segfault at exit after `quit` WITHOUT close (2026-11-20, seam14-14 stopped
  at 3684 s by typing `q c`; before b71c52d `q c` did not mean `quit close`, so
  chips were left HAS_T6_CODE_RUNNING).  Shutdown printed "quietbox shutdown: ok"
  then "Segmentation fault (core dumped)".  No core file was found (apport
  pipes cores and usually skips unpackaged executables; ulimit -c may be 0).
  Unconfirmed guess: the no-close exit path, with code still deployed while the
  process tears down; not from the new hub instrumentation (host unchanged since
  5794297).  Not investigated: `quit close` exits clean.  To chase it: run
  mfmxctl with `python3 -X faulthandler` (or PYTHONFAULTHANDLER=1) and quit with
  plain `q`; compare with `q c`.  Low priority.

### Live AER vs aer.py

- Live AER vs aer.py: run 012507 (14f6dfd) live final 4.65, 33.7, 84.9 vs
  aer.py last 60 s 14.9, last 300 s 50.1, total 97.7 (104 hubs): the live
  figure was trimmed (read low while hubs differ); now a plain mean.  Compare
  again with misc/mfmxctl-LIVEAER.txt on the next run (aer.py's total starts
  at the autoseed; the live line's t counts from mfmxctl start).

### Atom contents across seams (content-hash slice)

- Atom CONTENTS match across seams (content-hash slice; user: pass on it
  indefinitely while things look good).

## Design explorations and ideas

### Click a pixel to run `who` on it (Liv, 2026-12-18, IDEA)

- Liv, watching two greens (native Res 3 vs XULAM Res 10) in
  20261218's default run: "if i could click a pixel with the mouse to
  run who x y on it, I would".  The picture reaches Liv only as the
  RTMP video, which carries no clicks back.  A way: a small viewer
  page (or the stream page) that maps a click through the current zoom
  and crop to grid X Y and sends `who X Y` over mfmxctl's --listen
  port, showing the answer beside the picture.  Needs the zoom state
  per frame (it changes under `zoom auto`) and a --listen-allow for
  `who`.
- Liv: others working in stochastic CAs run browser JS with a
  websocket that sends clicks back from the public.  So the same page
  could serve viewers, not only Liv.  Then: a separate front end
  between the public and --listen (never the raw port: token kept
  server side, a fixed list of click actions, rate limits per viewer
  and overall); clicks stamped with the frame they were made on, since
  HLS runs seconds behind; and a choice of what a public click may do
  (read-only `who`, or small acts like a seed or a little nuke).

### Site occupancy % beside sAER, in a bigger logo block (2026-12-07, IDEA)

- Liv: the site occupancy rate (%) was a figure "i looked at a lot in
  mfms"; "have to look towards expanding the logo block for such
  things at some point".  Why now: blinky (MyElement from `xulam
  --init`) pins sAER_HD because a hub with 1 or 2 MEs counts as
  occupied and its empty picks, free in shortcut mode, all count; a
  sparse run reads like a dense one.  Occupancy % (non-empty sites /
  sites, whole grid or per occupied hub) next to sAER would show it.
  Needs a count of non-empty sites (hubs know theirs; the host's
  report stream or a hub mark could carry it) and room on the video's
  logo block, which LIVE line and overlays share today.

### Rename mfmxctl to mfmx (2026-12-07, IDEA, Liv: "at some point")

- The command `mfmx` (the prompt is already `mfmx> `).  What it
  touches: the wheel's [project.scripts] entry and ctl.py.in's
  launcher; EWD/mfmxctl.py itself (and its --log-prefix default, the
  misc/mfmxctl-KEY.mfmk log names runsum and ptrace read: old runs
  would need a COMPAT entry, or keep the log prefix); the docs
  (HANDOFF, CLAUDE.md, README, experiment.cmd's comments).  No clash
  with the Python package `mfmx` (a console script is a file in bin/,
  the package a directory in site-packages).  Keep `mfmxctl` as a
  second entry for a while only if Liv wants it (a COMPAT entry).

### mfmxctl: a session.cmd of usual settings (2026-12-07, DEFERRED by Liv)

- Liv: "a good idea for eventually".  A short config/session.cmd with
  the settings a session usually wants (as experiment.cmd's opening
  lines), loaded with -s or `source`.  The commonest ones became
  defaults instead (CLOSED_ISSUES 2026-12-07 'Bare-session defaults').
  Since `settings FILE` (2026-12-07) making one is a single command;
  what is left is choosing what goes in it and committing it.

### xulam: ulam-style lookup by name (2026-12-06, IDEA)

- Today (Liv chose this to start) shared sources are named on the
  command line and found along -I DIR then the stdlib.  Later option:
  as in ulam, a source that mentions quark Aging gets aging.xulam found
  on the same search path by itself.  Adds on without breaking the
  explicit form.  physics/README.md "Building".

### Full-grid AERre pair (2026-12-06, IDEA)

The 2026-12-06 AERre pair (0.915 at 800, 1.545 at 1350) ran with DReg on
only part of chips 0-1: honest AER was flat anyway.  For an AERre with
DReg everywhere: the same pair with `seed N 9` scattered over all four
chips (a few hundred at the start) so the grid fills in minutes.

### Design idea: tile QBs by recabling the 800G links (2026-12-06, IDEA)

Liv: recable the QBs' 800G Ethernet links between boxes instead of only
within one (a photo of four QBs cabled together exists), which might
make the QB indefinitely scalable (space, power, cooling, tiles).  Today
each chip runs 4 E/W links (x=6,7,10,11) and 4 N/S (x=3,4,12,13) to its
in-box neighbor; in a 2x2 box a chip's other side on each axis is the
box edge.  Split per axis: 2 links in-box, 2 out to the next QB (likely
one QSFP-DD cage each way, to check against the cabling), giving every
chip all four directions at half today's intra-QB seam bandwidth.
Software: an eth-seam whose far end is another box's chip (EthSeam.h
routing, layout ethseams).  DEEPER ISSUE: each QB has its own host, and
the supercycle's bolts wait for consensus of every tile in the box (a
global synchronization, the paper's principle 1).  Tiling needs a
cycle that coordinates only with neighbors (host to neighbor host, or
hub to hub across the seams).  AND it must cut its losses (Liv): a
neighbor box that never answers must not stall this one.  After a
deadline, treat that side of the seam like a permanent edge (HubEdges.h
INACCESSIBLE rings: events there blocked, not waited for), carry on,
and reopen it if the neighbor comes back.  Today a lamer freezes the
whole box (OPEN_ISSUES: `cycle retry` never recovers a freeze).

### Design idea: diamond-shaped hub regions (2026-11-25, EXPLORING, host lab only)

liv: diamond windows bouncing against orthogonal hub lines is inelegant
where it is not necessary (only the HD edges need it); also EW close
packing.  Lab built: scripts/geomlab/geomlab.py, results and reading in
GEOMETRY.md sec 10 (diamonds cut the dead area 11.7% -> 9-10%, rings
0.69 -> 0.5-0.56; no diamond packs EWs exactly, only EW-lattice blocks;
brick rows / EW blocks do not fit the physical hub array, clumps of
small diamonds do).  CHOSEN (liv, 2026-11-25): rect-snap, random
centers, cache shift = two EW layers (SHIFT 18); work on branch
diagonal-tiles.  Step 1 DONE: srcs/shared/include/EWLattice.h + native
ewlattice_test (all checks, 3 mutations caught).  Step 2 DONE: geomlab
`ewlattice` layout + `--crosscheck` (header == lab model, 0 sites
differ; GEOMETRY.md sec 10).  Step 3 BUILT, NOT RUN: `policy ewsnap`
(CP_EWSNAP = 2): ring 22 for all policies on the branch, center tables
(.ct mark), CacheLoader band walks with ordinal check, ownership by EW
center, elision only on a repeated corner.  Step 4 RUN (2026-11-26,
GEOMETRY.md sec 10): ewsnap clean (0 timeouts, 0 turds), AERre 0.919 vs
fourcorners 0.922 on the same build; 0.936 on the older ring-20 build
(so the build, not ewsnap, costs most of that).  OPEN: ewsnap drops
~1.6x as many stale reports (1.70M vs 1.06M in 900 s), harmless so far
(3 h autonuke soak 005008: clean, 0 timeouts, 0 desynced, 0 turds, FB1
extinct at ~65 min; stale 1.65% of reports, even over hubs, sd 0.23%);
BIG TILES (2026-11-26, RUN 093329): `policy ewsnap10` = radius-10
tiles (EWLattice10), ring 28 for all policies on the build.  Run
093329 (1 h, shortcut, seed 25 4, later FB4 seeds, cycle repeat off,
6 nukes by hand): 0 timeouts, 0 desynced, 0 turds, `.cp:3` and `.ct`
on all 140 hubs, packed-grid AERse ~1.38 FB1, ~0.66 after FB4 took
over.  OPEN: live AER fell from [140] to [135] hubs right after the
30 min quiet pause (LIVEAER 1943 s -> 2004 s) and stayed there, while
bolts kept full consensus: 5 hubs stopped delivering `.ev` marks (hn
log path?).  Not seen in the ewsnap runs.  Needs the tiles: on the QB,
count `.ev:` per tiles/*.mfmk and look at the last lines of the low
ones;
why AER fell ~1.5% between builds 0d56df5 and 48f3a20 (ring 22?) is not
chased (cf. the parked AER gap).  (Old plan text:) step 3, hub code behind a compile
flag (CacheLoader walks, center tables, bigger T6Grid); step 4, QB.
Earlier plan: liv picks candidates; then a hub-side
sibling of T6Grid (packed rows, orthogonal coords) behind a compile flag.

### Host-side atom type census (Liv, 2026-11-26; BUILT 2026-12-09)

- Built 2026-12-09 (census.py, `census` command, CENSUS records,
  runsum's 'census'; OPEN_ISSUES.md "CENSUS BUILT").  Its next step
  below.

### getColor cache key masked to the bits getColor can read (Liv, 2026-12-10, IDEA)

- Liv: complex atoms are packed with moving parts, but only some of
  their bits affect the color; analyze getColor for a mask of the bits
  that MIGHT matter and mask every atom of that type before the cache
  lookup.  Today the SharedColorTable key is the whole 12-byte atom,
  so any change anywhere is a miss (20261209-172149: BFB1 6.19M runs,
  ~0.4% of a core, because age and fuse both churn).
- Why it is tractable: getColor sees only the atom itself (no event
  window), so its answer depends only on some of the atom's bits and
  the selector.  xulam knows every member's bit offset and width and
  the whole call graph (no inheritance; since references' slice 3 it
  includes quark methods, Program.calls, and ColorUtils is one).
- Sketch (Claude): xulam collects every member read reachable from
  getColor and emits a per-type mask (type bits always in); anything
  it cannot see through (self used whole, a quark passed wholesale)
  means all bits, so it is safe by construction.  The .phys carries
  the masks (BYTEPHYS.md format change); HostColors loads them and
  SharedColorTable keys on atom & mask[type].  Tests: xulam_test for
  the masks, colortable_test for atoms differing only in masked-off
  bits sharing an entry.  E.g. BFB1's getColor reads only a.age, so
  fuse drops out of its key.
- Finer, later: bit-level value analysis (age / 2 never needs age's
  low bit); member granularity likely gets most of the win.
- When: once a phys with complex atoms makes getColor show in a run's
  COLORS record; so far it costs under ~0.4% of a core.
- Mix (20261210-191139) is the other kind of miss, which masks cannot
  help: a Mixer's hue is its whole state and nearly every one
  differs, so ~2M distinct atoms meet the 256K-atom table (94.4% hits,
  67.2M collision runs, 58 s in runs, ~3% of a core).  Remedy if that
  ever matters: a bigger table (HostColors::TABLE_SETS; 2M atoms =
  64 MB).

### xulam references: what is left (2026-12-10, after the milestone)

- Parked when slices 1-3 closed (CLOSED_ISSUES 2026-12-10): `as`
  (with `is`, on top of the checked cast), refs to locals, ref data
  members and ref return types, calling another element's methods
  through a reference (bcpasm already calls across files).
  Design: physics/BYTEPHYS.md sec 11 'References'.
- Liv 2026-12-10: ref return types YES; ref data members NEVER; refs
  to locals: SLICE 4, BUILT 2026-12-10 (OPEN_ISSUES, BYTEPHYS.md
  sec 12): local quarks, refs to locals (refl, site 63), ref return
  types.
- Left from slice 4: quark-valued parameters and returns (a reference
  does it).  (getColor may write self since 2026-12-11, Liv, so a
  quark method writing a local's self there is fine now.)
- The ref's bit budget (u32): type 0..8 (all 512 used), invalid 9,
  site 10..15 (63 = a local slot since slice 4; 41..62 free: 22
  codes), first bit 16..31 (decoded whole, but >= 80 faults BF_REF
  for a window ref, so bits 23..31 are spare in practice; a local
  ref uses slot * 32 + bit, up to 1023).  getr/setr/addr's off has a
  spare top bit (for Int(n)).
  Refs are never stored (operand stack and locals, one event), so the
  layout can change at any time at no compatibility cost; the
  language side is what is hard to change.

Design notes (Liv and Claude, 2026-12-10; nothing decided):

- SCRATCH ATOMS / ARENA.  Not by growing EventWindow::ATOM_COUNT (EW
  goes into PT_Ewp and more; Liv).  The Machine owns the scratch;
  site numbers above 40 name it LOGICALLY: where the VM turns a site
  into an atom (BP_REF_AT, copies, `is`) 0..40 go to the window and
  41+ to the scratch.  Commits never touch it; cleared (Empty) at the
  start of every event and every getColor call, so the host's
  getColor Machine has it too and getColor stays pure.  Better as ONE
  ARENA, stored in bytes and addressed in BITS (ulam data is bit
  packed; the 16-bit first field reaches 8 KB), with xulam assigning
  regions: Atom locals (96 bits), event globals, transients.  Budget:
  hart B has ~1 KB for 'other' (Liv: ~2 KB stack, ~3 KB code cache),
  so the EWP arena is small (~128-256 B) unless it takes cache slots;
  the host has no such limit.
- ATOM LOCALS, three ways onto the arena: (1) compiler-assigned
  regions, overlaid between functions never live together (overlay
  linker style, from xulam's call graph); recursion with an Atom
  local is a compile error; no run-time cost.  (2) An atom stack:
  `enter` also bumps an atom-frame pointer, `ret` pops it, BF_FRAME
  on overflow; recursion allowed, a few cycles a call.  Refs look
  the same either way, so (1) can become (2) later.  (3) EVENT
  GLOBALS (Liv): `element Foo { global Atom bar; }` (or in a quark),
  read anywhere as Foo.bar; Empty at every event's start.  Easiest
  (fixed regions, no lifetime analysis), so the natural first user of
  the arena.  Not ulam (mark it so in BYTEPHYS.md); clear only those
  the event's element can reach; a keyword like `event` may read
  better than `global` (per event, not across events); getColor sees
  them cleared.
- TRANSIENTS (ulam): quark-like classes that can be members only of
  other transients, much bigger than atoms (ulam: up to ~1 KB).  On
  the arena they are just bigger regions; the EWP budget above is
  the limit.  Whether xulam wants them at all: Liv undecided.
- CLASS IDS (Liv: bite the bullet sooner rather than later).  ulam:
  an element has an element id and a class id; quarks and primitives
  only a class id; refs depend mainly on the class id, so refs to
  quarks and primitives work.  A ref to bits not in an atom (a local,
  the arena) can only know their type dynamically from its class id
  (Liv).  Sketch: 10 bits, a tag bit + 9: tag 0 = an element, its id
  IS its element type (grid-wide, --first-type); tag 1 = a quark or
  primitive, numbered per phys (never stored in atoms, so free).
  Step one needs no VM change: xulam numbers every class and the .phys
  carries a class table (id, name, kind, bits, later bases): helps
  `elements`, census names, the getColor key mask, inheritance.
- THE REF IS THEN SHORT OF BITS: element type 9 + storage 6 + bit
  offset 16 + class id 10 = 41 (invalid becomes a sentinel offset,
  e.g. 127: any access then fails the existing pos + w > 80 check,
  BF_REF instead of BF_TYPE, free).  (a) A layout per storage kind,
  still 32 bits: window refs [type 9][site 6][off 7][class 10];
  scratch refs (one site code) [class 10][site 6][arena off 16], no
  element type, so a ref into an Atom local's members loses the
  staleness check (forbid assigning the local while a ref into it
  lives, or accept ulam's rule); BP_REF_AT already branches on the
  site.  (b) Two-word refs: all fits, but every getr/setr/addr pops
  two (FB1 is at 2.9x native; the bench would show it).  Claude leans
  (a).  First read ulam's own runtime (UlamRef: effective self, pos,
  storage; does it check staleness?) and follow ulam's form.
- ORDER (Claude): slice 4; class ids in xulam and the .phys; the arena
  with event globals; Atom locals and transients; inheritance and
  virtual methods (class ids at run time).  The arena steps decide
  the ref layout.

EVENT STORAGE, a staged plan (Liv 2026-12-15: "say 128 bytes of 'event
physics storage', and allow them to be allocated not just to scratch
atoms but primitive values as well"; S0 built 2026-12-15; S1 built
another way as XULAM VM 2 slice c, 2026-12-18: a 128 B pool and a
16 KB L1 arena, CLOSED_ISSUES; the rest is XULAM's phase 5):
- S0 (BUILT 2026-12-15; BYTEPHYS.md 'Atom &', tests/atomref.xulam),
  `Atom &` (xulam only, no storage): `Atom & a = ew[i];` is a
  local slot holding the SITE NUMBER, fixed at the binding as in ulam;
  `a is T`, `(T &) a`, `ew[j] = a`, `a = ew[k]` / `a = self` / `a =
  T.instanceof` (writes a's site) compile to the existing whole-site
  ops (is, cast, copy, new, empty), which already take a site number.
  No VM change.  `Atom` (a value) is what needs storage.
- S1, the arena (VM: BytePhys.h, shared by EWP and host getColor;
  build_all.sh): ARENA_BYTES = 128 in the Machine (hart B fast RAM on
  the EWP; the host's getColor Machine has its own).  The .phys says
  how many bytes it uses (N <= 128; a format change, phys rebuilt);
  the VM zeroes those N bytes at every event's start and every getColor
  call (<= 32 word stores: noise beside 3,800-48,000 cycles/event), so
  getColor stays pure.  Bit refs reach it through one free site code
  (e.g. 62, beside 63 = a local slot): ref offset = bit in the arena,
  bounds pos + w <= 8N else BF_REF.  GETR/SETR/ADDR then work on arena
  bits unchanged in kind (one more storage branch in BP_REF_AT).
  S1 DECISIONS FOR LIV (Claude 2026-12-15; nothing built; Claude's
  lean after each):
  1. Where: a `u32 mArena[32]` in the Machine (beside mLocals, itself
     32 words = 128 B), so the EWP's lives in hart B fast RAM with the
     rest and the host's getColor Machine gets its own for free.  The
     Machine doubles its local storage; hart B's ~1 KB 'other' budget
     takes it (CLAUDE.md), but measure _BUD's stack margin after.
     Lean: yes, in the Machine.
  2. How the .phys says N: the header's reserved word (BCPH_RESERVED,
     offset 60, 'must be 0') becomes BCPH_ARENA (u16 bytes, rounded up
     to words) and BCP_VERSION 3 -> 4.  An old phys has 0 there: no
     arena, nothing zeroed.  Lean: this, and verify refuses N > 128.
  3. Zeroing: N bytes (<= 32 word stores) at each event's start and
     each getColor call, in run() before the first opcode.  Lean: yes;
     the alternative (zero on commit) leaves getColor impure.
  4. Ref site code for the arena: 62 (beside 63 = a local slot), first
     bit = the arena bit 0..1023; BP_REF_AT's `site >= SITES` branch
     gains one compare.  Lean: 62.
  5. The ref layout while BP_REF_AT is open (the top-site idea, S3
     note): local refs already need first bit up to 1023 (slot x 32)
     and the arena too, i.e. 10 bits, 16..25.  So the site can only go
     to bits 26..31 (site = ref >> 26, no mask), not 24..29 as first
     written.  It saves one AND per getr/setr/addr and changes the
     format again (every phys rebuilt).  Lean: do it in S1 only if a
     measured win shows up in the `.pb` microbenchmark; else leave.
  6. Tests: bytephys_test runs a hand-written .bcpasm arena program
     (S1 has no xulam syntax yet: S2 brings `event`); the native
     getColor purity check (same atom, same color, twice) covers the
     zeroing.  Lean: as said.
  7. S2's keyword (decide before S2, not S1): `event Unsigned(8) n;`
     or `global ...`.  Lean: `event` (says when it lives).
- S2, event primitives (xulam): `event Unsigned(8) count;` (or
  `global`; Liv to pick) in an element or quark: zero at each event's
  start, read and written from any of the element's methods, packed
  into the arena by xulam.  One copy per declaring class per event
  (every FOO method the event runs sees the same FOO.count).  NOT
  overlaid per element: other elements' code runs in an event too
  (Liv: `FOO & f = (FOO &) ew[3]; f.otherClassesMethod();`), so FOO's
  variables can be live beside the center's.  First cut: every class
  gets its own region, the arena is the SUM over the phys (<= 128 B,
  xulam refuses more).  Later, if 128 B gets tight: xulam sees every
  (T &) cast and call, so it can work out which classes one event can
  reach from each element's behave and overlay only classes no event
  can reach together.  Not ulam: mark it so in BYTEPHYS.md.
- S3, scratch atoms (VM + xulam): `event Atom a;` (then Atom locals):
  12-byte atom slots in the arena, named by site codes 41.. (a 128 B
  arena holds at most 10, fewer if primitives share it); the whole-site
  ops and BP_REF_AT accept those sites; commits never touch them.
  `(T &) a` into an arena atom needs the ref layout decision above
  (staleness check, class ids).  Ref layout tidy-up to weigh while
  BP_REF_AT is open (Liv 2026-12-15): the site at the top (bits
  26..31; first bit 16..25, as local refs and the arena need 0..1023;
  type 0..8): site = ref >> 26 with no mask, self's ref still its type
  number (S1 decision 5).  S0's Atom & slot holds the
  bare site number, needing no shift either way.
- S4, Atom locals by call-graph overlay or an atom stack (above).
- Conflicts checked 2026-12-15: none blocking.  Ref layout: 22 free site
  codes (41..62).  P4Atom (12 B) and PT_Ewp: untouched, the arena never
  ships.  Code cache: untouched.  Hart B: 128 B fits the ~1 KB 'other'
  budget.  Locals stay word slots in frames (they die with their
  call; event storage lives for the event).  getColor purity: kept by
  the per-call zeroing.

### EW spacing in the hub, STVL-like (Liv 2026-12-15, IDEA; not measured)

- Liv: could srcs/host/include/STVL.h (the old host EW lock table:
  refuse a center within Manhattan 2R = 8 of a live lock, 2R buckets,
  mutex, 1 s timeout) spread the hub's EWs and raise the commit ratio?
- Now (GridManager::applyEWT): optimistic; a returned EWT commits if
  matchesEW(old), else OBSOLETED; then seekRandomNonEmptySite ships a
  new one.  Measured obsolete fraction in past runs: 0.0 to 0.8%
  (CLAUDE_ARCHIVE, aer.py), with up to 6 EWs in flight per hub (3
  EWPs x 2 cars, TCStorage<EwpBlock,2> in EP_Ewp.h; the hub has room
  for 8 links) over ~137 x 108 sites; low too because a window is lost
  only if a near one changed its sites, and many events change nothing.  So today's ceiling is ~1% of AER.  Measure a
  bigsnap run first (aer.py on its hub `.ev`/`.eo` marks): its center
  tables may concentrate EWs.
- Worth it when EWs in flight per hub grow (more EWPs per hub, EWTs
  queued per EWP, clumpy physics): optimistic conflicts grow about as
  the square of that.
- SPARSE PHYSICS (Liv 2026-12-15: more sophisticated physics means far
  fewer non-empty atoms per hub): seekRandomNonEmptySite draws only
  occupied sites, so all 6 cars' centers come from the same few
  atoms, and overlap goes by how clustered they are, not by the hub's
  size.  Worst case, one atom in a hub: up to 6 windows on it, the
  first to commit a change obsoletes the other 5 (5/6 of the EWPs'
  work wasted).  There a refused draw (a few compares on the hub)
  beats a doomed event (3,800-48,000 cycles on an EWP plus the round
  trip).  PARKED (Liv 2026-12-15): keep it in mind; it needs room for
  only a handful of deployed EW centers; come back when a sparse,
  structured phys exists to measure it with (DReg is no test: it does
  not stay isolated for long).  Then: that phys, `events honest`,
  aer.py's obsolete fraction against the dense runs' 0.0-0.8%.
- A hub version is far simpler than STVL: one outstanding center per
  car (ngbidx x 2), set when shipped, cleared on return (the books
  say each returns once) and at an epoch change; seekRandomNonEmptySite
  redraws a center within 8 of one.  No buckets, mutex or clock (one
  hart).  Liv to decide: does a refused draw count as an event in
  honest AER?  Within one hub only (cross-hub stays with the caching
  policies).  Hub change: `make` on the QB; compare obsolete % and AER.

### Element-chosen census stats, a getStats-like hook (Liv, 2026-12-10, IDEA)

- Liv, after 20261209-235110: "some kind of hook like getColor -
  getStats or something - that would allow elements to specify some
  kind of type-specific data gathering they'd like the host to do
  during census"; no design yet, nor a conviction it is a good move.
  What prompted it: BFB4 with age++ after its 40 copies grows the
  population's age far slower (40 age+0 per age+1), and nothing in a
  run says what the ages were.
- Sketch (Claude), simplest first:
  * DECLARATIVE: a mark on a data member, e.g.
    `@census(mean, max) Unsigned(32) age;` (xulam's @annotations,
    2026-12-10: the grammar already takes one there and refuses it
    until it means something).  xulam knows every member's
    bits, so the phys carries a small table (type, bit offset, width,
    what to keep) and the census's once-a-second scan (already 21..150
    ms over the grid) adds them up with no bytecode run.  CENSUS
    records grow keys like BF4.age.mean= BF4.age.max=; runsum and
    maybe the overlay show them.  Covers 'how is this field
    distributed', most of what we would ask.
  * A METHOD, only if a derived figure is needed: e.g. `Unsigned
    getStat(Unsigned s)`, summed per type.  A bytecode run per atom
    (~2.4 us uncached, seconds per scan over 2M sites) needs a cache
    keyed by the whole atom like getColor's SharedColorTable, which
    should hit for the same reasons (unchanged atoms, clones).
- Costs nothing to a phys that asks for nothing.  Touches: xulam
  (member attribute, phys table), the .phys format (BYTEPHYS.md),
  HostColors' loader or a sibling, census.py, the CENSUS record keys
  (MARKS.md sec 5), runsum.

### Design idea: raise the AI clock (2026-11-22, steps 1 and 2 DONE: arcpeek and arcmsg RUN)

The chip runs at 800 MHz AICLK (NoCs share it), honest AER 0.97 on FB1; if stable near 1.3 GHz the event path could scale toward AER 1.6 at best.
Step 1 DONE: `srcs/host/tools/arcpeek` (read-only) on all four cards: AICLK 800 (= sysfs tt_aiclk), AICLK_LIMIT_MAX 1350, ARC alive, no errors
(ERISC_NOTES 9.17).  Step 2 DONE (card 0): `srcs/host/tools/arcmsg` sends only TEST (0x90) and GET_AICLK (0x34) through the message queue (SCRATCH 11 info block,
doorbell ARC_MSI_FIFO), idle card only (ERISC_NOTES 9.18).  Result: TRANSPORT OK, GET_AICLK 800 MHz, mode 3 = PPM unforced (DVFS on, clock not forced).
Next (superseded by step 5): a tool for GO_BUSY / FORCE_AICLK, stepping 1000/1200/1300 MHz.
Step 3 DONE on NIU0 and NIU1: t6arc4/t6arcrun4 read the ARC telemetry from a Tensix tile (AICLK 800, same as arcpeek); the first runs found the mod-64 return rule.  `t6pp/t6arc.c` + `t6arcrun` read the ARC telemetry from a Tensix tile over NIU0/NIU1 (ERISC_NOTES 9.19), the base for logging AICLK from inside
MFMx later (a hub `.ck:` mark built on NRI3::blockingL1ReadNoC0).
Step 4 DONE (run 121809: all 140 hubs `.ck:0:320:3c0:320:546.`): hub `.ck` mark (every hub logs the ARC clocks once at init; ERISC_NOTES 9.20, CLAUDE_ARCHIVE.md).
Step 5 WRITTEN 2026-12-05 (Liv go-ahead), not yet run: `arcclk` (host fmax cap + GO_BUSY, release; readback and guards;
NEVER FORCE_AICLK (Liv: a forced clock turns off every firmware limit); ERISC_NOTES 9.23 has the firmware facts and the
step-by-step); now on OPEN_ISSUES 'Waiting on a QB run'.
Later, if the clock work settles (Liv 2026-12-05): fold arcclk into mfmxctl (e.g. a `clock MHZ` option applied after its own
`tt-smi -r` and before the T6s are released, read back into runsum), so there is no second process on the card and no
--no-chip-reset.  What `tt-smi -r` does (read in the sources, ERISC_NOTES 9.24): per card a vendor config-space "interface
timer" write (kernel CONFIG_WRITE), a wait for the config space to reset, a state restore that re-sends the ARC handshake,
then pyluwen re-detects the chips; very likely a whole-ASIC restart (ARC and Ethernet firmware included), so arcclk's cap
and busy state are expected to be lost.
Open: does the chip idle below 800 until GO_BUSY (unverified); what the other 800-valued tags (17..20) are; reading the ARC from a T6.  Memory note
project-aiclk-ideas has the web findings.  Never write soft-reset on an ARC/DRAM/PCIe tile.

### Design idea: liv's sawtooth idea (2026-11-22, NOT started, analysed: does not shrink the dead zone)

The dead stripes in the video are the gap between two hubs' event bounds (CachingPolicy.h FourCornersPolicy::boundsImpl).
For a SE-corner supercycle: a hub's x range is [2*OW+R, TW-R) (R = WINDOW_RADIUS = 4); the west neighbour reaches
x < 2*OW-R in the hub's coordinates (neighbour offset = BASE).  Gap = [2*OW-R, 2*OW+R): 2R = 8 sites wide, centred
OW from the base-area origin, so its position scales with OW and its width does not.  It moves between the four
corner positions as the leader corner changes (seen in seam21 video).  Per hub the dead cross is about
8/137 + 8/108 = 13% of the area.  This is NOT an AER loss (events/s per hub is fixed by the hub's speed): it is
UNEVEN density, dead sites get nothing and live sites about 13% more.

The idea: ship OW+R wide strips so B's cache holds R extra sites technically still owned by A; give A and B
a deterministic split of the shared sites for one RUN_EVENTS, e.g. a zig-zag boundary whose segments have
slope +-1 (the Manhattan boundary of an event window), known to every tile; each side rejects any random EW
center whose window would cross the zig-zag.  Hoped result: events from the two sides can sit closer together
(one in a zig, one in a zag), a much softer dead zone.

Analysis (scripts/deadzone/deadzone_model.py, a lattice model with the real 41-site diamond):
- Dead centres per row: straight 8, 45 degree zig-zag (amplitude 2, 4, 8) 8, slope 1/2 zig-zag 8,
  alternating 16-row blocks 10.4.  It is 2R for every connected boundary, and it is a LOWER BOUND for any fixed
  partition: each row must cross from A's sites to B's sites somewhere, and the window row through the crossing
  alone makes 2R centres dead.  So a static zig-zag cannot reduce the dead area; it only reshapes the band
  (wavy instead of straight).  It does let the two sides' centers sit at Manhattan distance exactly 2R+1 (the
  tightest two disjoint diamonds can be) along the slopes, but the straight boundary has the same dead count.
- Costs: about +20% cache traffic at OW=20 (24/20 on the strip); the return of a borrowed strip must send only the
  sites the borrower OWNS, or it overwrites the other side's changes with stale values; a little arithmetic per
  center (reject if the window crosses the boundary).
- Possible visual value only: the stripe becomes wavy.  Not tried.

Variant ideas (all recorded, none started):
1. Moving boundary: each RUN_EVENTS both ends compute a boundary position b inside the shared band from a seeded
   hash of the supercycle number (no messages); the borrower owns band sites below b and returns only those; the
   lender owns the rest.  The dead stripe then wanders over the band (thicker OW = more room) instead of sitting
   at the fixed position.  Needs the owned-only return.  Value is LOW: the stripes already move as the corner
   changes, so the time-averaged density is already spread (user, 2026-11-22).
2. Dynamic claims: hubs tell each other which strips are in use during RUN_EVENTS (tokens or locks), so no strip is
   dead for a whole supercycle.  Can beat the 2R bound (which assumes a fixed agreed partition) but needs
   real-time protocol traffic and locking that does not exist.
3. Rotate partitions within a supercycle (split RUN_EVENTS into sub-phases with different boundaries): the same
   dead area at any moment, more even over time; costs extra barrier bolts.

### Xray (from the 2026-11-20 failure-recovery plan, not started)

Flip bits in the hub grid store with low probability, to exercise
physics-failure recovery (which is now built and proven, CLOSED_ISSUES).

### Design idea: use the Tensix SIMD / FPU / packers (2026-11-20, NOT started)

MFMx uses none of the per-tile custom h/w (32 lane SFPU, matrix unit,
unpackers/packers).  Parked: ideas only, no code.

Key point (user): real physics span 3 to 5+ orders of magnitude in instruction
count, so today's AER (DReg/FB1 are nearly free) mostly measures the FLOOR, as
if physics cost nothing.  Heavier EWTs often do "find the closest atom in the
EW matching this filter, ties broken uniformly at random".  That is the
workload to accelerate, and to benchmark against.

Per event, the general SFPU path is probably a loss: unpack -> queue
instructions through a TRISC -> pack has a fixed latency comparable to a cheap
scalar event, and 41 atoms do not fill 32 lanes.  It can win when the EW stays
resident across MANY queries, i.e. a query library, not accelerated user code.

Proposal: an EW query API in the physics code with a scalar reference and an
accelerated kernel behind the same signature, e.g. `ew.nearest(filter, tie)`,
`ew.count(filter)`, `ew.randomMatch(filter)`, `ew.fill(region, atom)`.
- nearest-match: lanes = EW sites in distance order (a static key per site);
  compare (atom & mask) == value gives a match mask; the min key over matches
  is the nearest distance class; a matmul of the mask with a site x distance
  class indicator matrix gives the tie count per class in one shot; then ONE
  RNG draw r < count and select the r-th set bit (scalar bit trick, or a
  prefix count in lanes).  Scalar reservoir sampling needs a draw per match.
- Cross-lane min/count may be awkward on the SFPU: lay the EW out transposed
  so the reduction runs across rows (elementwise min), or hand the bitmask to
  the scalar side after the compare.
- Test like the LZ stress harness: random EWs and filters, scalar vs
  accelerated, any mismatch fails.

Other fits (all unmeasured): bulk grid ops on hubs (nuke = masked clear, xray =
per lane RNG + masked XOR, strided cache edge copies by the packers); observables
(census / density maps, 5x5 neighborhood counts as banded matmul; fits observation,
not asynchronous events; also the spread metric for the dwell experiment); the
report stream (32 wide LZ match scan, or better, dirty bit filtering before the
compressor, which needs no special h/w).

Which hart drives it (user idea): the hub's compression hart (T1) is a hart the
image "owns"; the EWP image could likewise use a free T hart as a Tensix driver.
Harts per image (user): T2 is the PRNG server (Mersenne twister) on ALL images,
T0 does timing/timestamping (could be repurposed per image, not yet), T1 is the
hub's compressor and so FREE in the EWP image (ImageHartTasks.inc lists only
`b`).  So T1 is the Tensix driver candidate; the tie-break draw comes from the
T2 mailbox (one draw per query), while per-lane RNG for xray could use the SFPU's
own random instruction (weaker than MT; check quality before trusting it).  The TRISCs are also the harts wired to the Tensix front end
(thread 0 unpack, 1 math, 2 pack), so a T hart is the native driver.  Shape: B
runs the scalar physics and hands the EW (in L1, no copy) to T1 through a
mailbox (cf. MAILBOX_BASE_T2, preloadT2Mailbox); T1 runs the kernel and posts the
result.  The hand-off (write + poll, tens of cycles) argues for offloading only
heavy queries or whole batches, not cheap ones.  One hart driving all three
stages loses the unpack/math/pack overlap; acceptable at first.

Unknowns: how a single TRISC best sequences all three Tensix stages; no tt-metal LLK here, so kernels
would be hand written from the public ISA documentation; precision of the
matrix unit formats (counts are fine, full 32 bit atom bits go on the SFPU).

First steps: (1) cycle counters (rdcycle) around doTransition and the EWP wait,
and on the hub compress/ship path, to find the real bottleneck; (2) a synthetic
heavy element (the nearest-match query with a tunable filter and EW density) so
AER can see physics cost; (3) the scalar query library with a differential
test; only then (4) an SFPU kernel behind it, xray/nuke as the first bulk user.

- Shrink AtomReport from 20 to 16 bytes (2026-11-23, idea, NOT started, user:
  can wait, do not lose the thread).  Today: P4Atom 12 + U16C coord 4 + two
  u16 spins (mSpin1 == mSpin2 == expected, the record-level desync check) = 20,
  4-byte aligned, so dropping ONE spin saves nothing.  PREFERRED (user,
  2026-11-23): U8C coord (the 177x148 T6Grid including caches fits u8) + ONE
  u16 spin = 16.  RULE: the transport layer must not look at the atom layer
  (AtomReport::isValid already says so), so NO atom parity or coord range
  checks for desync.  The check is just spin == expected: after a lost byte a
  garbled record matches by chance 1 in 65536; the second spin only bought
  the skipped-vs-garbage diagnostic (give that up: one combined bad-record
  count).  Restart resync made deterministic: the hub resets its spin counter
  to 0 at each stream start and the host resets its expected value to 0 at
  the same point (restartDecoder), so mSpinSync (adopting the hub's spin
  from a record) goes away.  Epoch marker = coord (0xff,0xff) (no site has
  255) with the 16-bit epoch in the spin; the hub counts it in the sequence
  (next record = previous + 1), the host advances its expected value without
  checking the marker's own spin, so a lost marker reads as a skipped record.
  A garbled record passing as a marker (1 in 65536) would give a bogus epoch
  until the next real marker, about half a second.  The atom's own parity
  (atomvalid, mBadAtoms) stays where it is, after the transport accepts a
  record.  Other 16-byte layouts: U8C + two u8 spins (wraps every 256
  records); U16C and no spins.  FIRST measure what the 4 bytes cost: the
  spins compress poorly (incrementing counters), so compare compressed bytes
  per report (zhd counters) with and without.  Touches hub, host decoder,
  mock/selftest.

### mfmxctl exit-on-extinction (Liv, 2026-12-11, DEFERRED: "not now")

- Liv: MFMS had an exit-on-extinction SYMBOL CLI option; the grid need
  not be empty, just have no SYMBOL.  Came up when the bench run
  20261211-035900 sat at an empty grid after its Bench atoms finished.
- Claude's sketch: `--exit-on-extinction SYMBOL` and a command
  `extinction SYMBOL|off` (a script arms it after its seed); SYMBOL a
  symbol, an element name or a type number (Bench atoms: 31).  Once
  the type has been seen in a census pass (once a second, already
  counting every type), the first pass with none of it ends the run
  as `quit close` would, interrupting a `wait`; a record says which
  type died out and when, for runsum.

### Per-phys opcode maps, profile-guided (Liv, 2026-12-11, IDEA)

- Liv: why fix every bytecode ahead of time?  xulam could assign the
  bytes per phys: it knows which handlers a phys needs, so those get
  primary slots; a profiling option could gather handler counts and a
  later build map the hot ones primary, the cold ones to EXT.  What
  must be fixed is the HANDLER API (a stable handler id, its immediate
  format and stack effect) and a standard set of handlers.
- Claude: nearly free at run time.  run() already dispatches through
  mOps, a fast-RAM copy; the phys would carry a byte -> handler id
  table, and opening it builds mOps from that (L_BADOP elsewhere): the
  same mask, load and jump per instruction.  bcpasm and verify work in
  handler ids through the map (verify checks the map too: real
  handlers, per-handler immediate sizes).  64 becomes a limit per phys,
  not on the ISA; EXT is then for overflow.  Costs: a BCP version,
  listings need the map, mOps rebuilt if a tile switches blobs.
  A profile could also find sequences worth fusing into
  superinstructions (push N; getr PATH is everywhere), which need new
  handlers in the EWP build.
- Liv (same day): primary vs EXT is code SIZE as well as a dispatch:
  every EXT op is a byte longer, and the code cache works in 256-byte
  chunks, so bigger code means more chunks, chunk crossings and misses.
  And profile on the EWP, not on host sample windows: ulam physics
  unfolds structures over time that depend on a vanishingly small part
  of the possible event-window space, which sample windows would not
  find.  So: a profiling EWP build option (slower is fine), e.g. a
  per-handler counter at each dispatch on hart B, reported as marks
  the way .pt and .pb are, summed by runsum.
- Liv (same day), further: let the xulam programmer define FUSED ops,
  given bytes in their phys's map, and a pass that TRANSPILES bytecode
  to C++ rather than only interpreting it.  Claude: safe if xulam writes
  the C++ from verified bytecode (an annotation marks a sequence or a
  method; the generated handler keeps the interpreter's run-time checks
  and BF faults), never hand-written C++.  Transpiling a hot method
  whole is the same machinery (ahead-of-time; the native FB1/FB4 twins
  are ~2.9x faster than their bytecode).  bytephys_test's native-vs-
  bytecode comparison generalizes to transpiled-vs-interpreted on the
  host.  The cost: a phys with native handlers needs its OWN EWP image
  (cross build at phys build time; the host loads EWP .bins at boot
  anyway), so `physics NAME` would pick an image too, while a phys
  without them keeps today's runtime loading; and native code grows the
  EWP's instruction space, not the 3 KB bytecode cache.  The profiling
  build closes the loop: profile, fuse or transpile the hot parts,
  rebuild, measure.
- Liv (same day), no per-phys image: preallocate an L1 section for
  native ops (the EWP runs from L1 already); link the transpiled code
  into it; the .phys carries that bin and a map of which handler is
  where; the host writes it into every EWP at load.  One EWP image then
  serves every phys whose extensions fit.  Claude, what it needs: (1) a
  calling convention, not goto targets: one primary opcode `native k`
  calls nativeTable[k] with the machine state and takes back sp (a call
  per native op, fine for fused or whole methods); (2) a small
  versioned SERVICE table at a fixed address (atoms, get/setBits, PRNG,
  the fault path into the RecoverPoint), like HostBlock for the host,
  so a .phys is tied to the table's version, not to one EWP build; the
  host checks size and version at load; (3) trust: the EWP cannot
  verify native code, so it is xulam's output from verified bytecode
  only.  The section is reserved in _BUD.ld.in (the link fails if the
  EWP grows into it); runsum could report how full a phys keeps it.
- When: a phys nearing 64 handlers, or an EXT op hot in a profile.
  Today's enum numbers can simply be the handler ids.

### Speed / measurement ideas (not started)

(The exchange itself is done, see CLOSED_ISSUES.md: duty 97%.  What is left
is the host bolt path, about 0.13 s per bolt, plus the dwell.)

- Bolt poll tick 0.05 s instead of 0.2 s (about 2 percent).
- `dwell` is the only knob for event time per cycle (duty about 97
  percent).  Liv went SHORTER on 2026-11-28 (`dwell 2 4`, more turns per
  unit time); a longer dwell buys a little duty at that cost.
- `loadPacket` ships every site including EMPTY atoms (full cars regardless
  of occupancy): bandwidth/latency opportunity in the RUN_EVENTS cache load.
- Live AER vs aer.py's wall AER: not compared since the live line
  became the occupied-hub mean (2026-11-28); aer.py averages every hub.
  Known limit: .ev marks are LOGPTAG kind and lossy, so the live figure
  is rough.
- FEEDSTAT per-tick timing.
- ACB ship rate (BOGOMS_PER_FRAME, EP_ACacheBlock.cpp) is a low-priority
  knob.  To check ACB is not crowding IH, add a dotted `.ab` mark at the
  ship point in `ACacheBlockPrivateControl::updateCars` (undotted tags such
  as SHIPFRM/WAITSENT/DGLLen are suppressed by HBF_NO_UTAG).  The DL backlog
  itself is by design (lossy DLGridList), not a bug.

### Seam lines in the video (cosmetic, 2026-11-21, leave)
- With four corners every hub boundary has a strip about 2R (8) sites wide, at
  the boundary +/- OW, where sites are reached by centers of one side only
  (lower event rate, so FB1 ages lag).  It moves between two positions per axis
  (2*OW apart) when the corner's component on that axis flips; `cycle repeat on`
  keeps it in place longer (same component 50% vs 33% for random-different).
  Seen as thin lines near a hub's S/E/W (N hidden by the text).  Not a bug.
- Considered and rejected: sawtooth lend/borrow edges.  A window must fit
  entirely on one side, so teeth under 2R+1 reach nothing, the longer seam
  excludes more centers, and every band range, bound and iterator assumes
  rectangles.  Possible blur: more than two seam positions (variable-depth
  lent bands), not done.
- Also considered, withdrawn: double painting of cache bands by two hubs.  The
  lender reports nothing for lent sites until SAVE, and SAVE returns the
  borrower's values, so there is no stale writer.

## Cleanup / nice to have

- Census names for native types (Liv 2026-12-10: later; the truly
  native C++ types may not last).  The census names types only from
  the loaded phys's ELEMENT list, so native types (0..6, compiled into
  the EWP: 4 FB1, 5 FB4 ...) show as their number ('4', 'type 4';
  census.py symbol() / name() fallback; seen in the slice 2 bench
  run).  Fix if they stay: a host table of their names and symbols
  from ewp Physics.cpp's PHY_* list (one source), under the phys's
  names; `elements` and runsum too.

- Mock only (2026-11-25, seen on latest and diagonal-tiles): under
  `--mock`, `zoom auto` turns itself off at the first frame with
  `zoom disabled: IndexError: index 108 is out of bounds for axis 0 with
  size 108` (the mock frame is probably smaller than the 1920 x 1080 the
  zoom code assumes).  QB runs are not affected as far as known.

- Link preflight needed 3 extra chip resets (43.8 s) in run 012507:
  eth7 bh0/bh1, eth4 bh1/bh3, eth13 not Up after 12 s each time.  It
  recovered by itself; watch whether it is getting worse.

- First-NEW_LEADER `once` hack in `workOnEnteringNewLeaderB` is probably
  removable (zero-initialized loaders make the first save a no-op).
- `.pw` waypoint marks on the T6 side are not emitted (analyzer parses them).
- Inter-T6 destinations are not in PKTS.txt (analyzer learns them from marks).
- Possible `sleep SECS` mfmxctl command (offered, not requested).
- FB4's renderer colours by hidden counter mStg[1]; a seed mix (DReg/FB1)
  would add variety.
