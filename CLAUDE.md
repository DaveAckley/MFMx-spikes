# START HERE (for Claude sessions on MFMx-spikes)

Read this first.  It is auto-loaded by Claude Code from the repo root.
Everything below is 7-bit ASCII on purpose (the user wants only ASCII in
source, comments, docs and commit messages).  Use AMERICAN spelling in
all new or edited text (center, color, neighbor, behavior; not centre,
colour, neighbour, behaviour).  Old identifiers such as CENTRE_FIRST stay
unless the user asks for a rename.

## 1. CODE FORMATTING (the user cares a lot; applies to all NEW or
##    substantially edited C/C++/Python code)

- About 80 columns, rarely over.

- Use blank lines judiciously to separate 'stanzas' in code and docs;
  avoid "walls" of code or text.

- ONE enum value per line.  ONE data member per line.  One thing per line:
  no packed multi-declarations, no long `&&` chains of writes.

- A trailing one-line `//<` comment on a member or enum value is encouraged
  (try to make it fit in 80 columns).  Longer comments go on the lines
  BEFORE the member.

- NEW or substantially edited MFMx C++ lives in `namespace MFM` and uses the
  itype.h aliases (u8 u16 u32 u64, s8 s16 s32 s64, volatile ones uv32 sv32 ...),
  never `unsigned`/`int`/uint32_t for sized data.  A header that cannot see
  itype.h types is a bug in the header: include "itype.h".  Exceptions:
  extern "C" symbols (declare them INSIDE namespace MFM, the symbol stays
  unmangled) and the bare-metal C images in srcs/host/tools/probes/t6pp.

- Reformat ONLY when asked.  Do not reformat old files on the side.
  Docs and shell scripts are not covered, but keep them readable.

- Do not bend MFMx code to support programs that build without MFMx; pull
  such tools into the tree instead (see srcs/host/tools/tests/run_native_tests.sh).

- HostBlock (srcs/shared/include/HostBlock.h): change it only extremely
  reluctantly.  _BUD.S hard-codes byte offsets 23/24/25 and +4; _BUD.ld.in
  places .hostblock last.  The eth-seam mask lives in the old RSV2/RSV3
  bytes (mEthSeamLo/Hi) and layout/size are static_asserted.

- Never reuse tool or image names: give every new version a new name.

- NAMES KEEP THE CASE THEY WERE GIVEN (Liv 2027-01-01): never fold,
  lower or upper a user's name (a class, an element, a file) in code or
  generated text, and compare names exactly.

## 2. WORKFLOW RULES

- Claude commits on LOCAL branch `develop` (Liv 2026-11-28: the line
  of work until the next big upheaval; it started at d624f5e, the tip
  of `latest`).  `latest` follows it for now so old habits still work;
  `diagonal-tiles` and tag `pre-cleanup` are frozen.  After each
  commit:  git branch -f latest HEAD,  then
  sg claude -c 'git bundle create /data/claude/CLAUDES_PLACE/claude.bundle HEAD develop latest diagonal-tiles pre-cleanup rerun-4c2c4d0 old-xulam'
  and ALWAYS check  git bundle list-heads <bundle>  equals
  `git rev-parse HEAD` (a silent failure once left it stale).  Never
  push: Liv pushes.

- The user runs `git fetch claude`, `git merge --ff-only claude/develop`
  (on their `develop`),
  pushes to GitHub; the QuietBox (QB) builds from GitHub (build_all.sh) and
  the user runs mfmxctl there.  Results reach Claude ONLY if copied into
  /data/claude/CLAUDES_PLACE/ (seamcycle*.out, MFMX-<date>-<time>/ dirs).

- Merged work is effectively published: never rewrite it; fix forward.

- Name a run by its FULL id, YYYYMMDD-HHMMSS (e.g. 20261117-203012),
  in docs, commit messages and chat: never by the time alone ('run
  203012'), which repeats every day (Liv, 2026-12-05).  A full id
  needs no 'run' in front of it.  Older docs use short ids; write new
  text with full ones.

- Stage EXPLICIT paths only; never `git add -A` (build outputs are
  untracked and once got committed).

- Do not start new work (new slices, reformatting) without a go-ahead.

- Command files (.cmd, experiment.cmd above all) say `feed on` by
  default, so Liv can watch the stream.

- DOC HYGIENE: at least once per session (a quiet moment, e.g. while a
  QB run is going) revisit OPEN_ISSUES.md and CLAUDE.md:
  * OPEN_ISSUES.md keeps only current work: done items move to
    CLOSED_ISSUES.md (short, numbers kept), parked items and ideas to
    DEFERRED_ISSUES.md, stale status words get fixed.
  * CLAUDE.md stays short: rules, the map, one paragraph of current
    state.  Feature notes and run records belong in the doc that owns
    them; refresh section 4.
  * Commit it on its own ("Docs: ...").  No go-ahead needed for this.

- The host pybind glue (EthSeamHostPy.h, QuietBox.cpp, CodeManager.cpp) cannot
  be compiled on the Claude machine (no pybind11); the QB build is its first
  compile.  T6/E1 images CAN be cross-built here: rsync the tree to a scratch
  dir and `make` in its build_cross.

- HUB DIAGNOSTIC MARKS: LOGPTAG (and friends) go to the log block, which
  the hn hart delivers, and slowscan does NOT capture them.  Only HBPTAG
  (and friends) go into the HostBlock buffer that slowscan reads, so it still
  works when hn is sick.  That ring keeps the LATEST
  marks (packString drops the oldest words when full; a torn mark at
  the head is OK).  When a mark must survive a hang, emit LOGPTAG and 
  HBPTAG back to back.  `hbmarks off FILE...` mutes a T6 file's HB
  marks at run time, init included, no rebuild (docs/MARKS.md).  LOG CARS DIED after 65.5 s with no mark before a941d4c (CLOSED_ISSUES
  2026-11-26): a tile silent that long (most EWPs; hubs during a long
  host stall) stopped logging for good.  Fixed and proven; EWP LOGPTAG
  marks now reach tiles/ (560 files per run).  Slowscan prints with Eprintf (stderr): capture
  stderr too when a run may hang.

- DEFINITION OF DONE for a commit (docs are part of the change):
  * Fixed a bug or finished an item: MOVE its entry from OPEN_ISSUES.md to
    CLOSED_ISSUES.md (dated, measured numbers kept, story cut), or just
    update it if still open; any note in HANDOFF.md too, in the SAME commit.

  * Something SUBSTANTIAL worked for the first time: SUGGEST adding
    another "one liner" in MILESTONES.md, and propose a "first-based"
    wording for it.  Write it for semicasual observers (Liv
    2026-12-06): what was achieved and its headline number (e.g.
    "First MFMx run at 1350 MHz: N x the events/s of 800"), not the
    mechanism (GO_BUSY, arbiters, file names). 
    Examples of substantial things: "First loadable physics successfully
    run on QB (`physics dreg`)", "First ARC message round-trip from T6",
    "First auto retry for link bringups succeeded", "First successful
    recovery of physics FAIL". Examples of NOT
    substantial things: "Set default packet sleep to 0", "Zoom no
    longer slows consensus", "Slowscan off", "One-hour seam21 soak".

  * Found a bug or idea and did not fix it: add it to OPEN_ISSUES.md before
    the turn ends; chat is not a record.  Parked on purpose (Liv says
    leave it) or an idea nobody is working on: DEFERRED_ISSUES.md.
    OPEN_ISSUES.md stays short and current (trimmed 2026-11-28).

  * Changed behavior, an option or a command: update the doc that owns it
    (BYTEPHYS.md, GEOMETRY.md, HANDOFF.md, ERISC_NOTES.md ...), the
    one-line entry in the CLAUDE.md map if there is one, and any .cmd
    header that mentions it.  Keep CLAUDE.md short (it is loaded into
    every session): no run records or feature essays here.

  * Before committing, grep the docs for the touched symbols/options, and
    say in the commit message which docs changed (or "no doc impact").

## 3. DOCUMENT AND TOOL MAP

Details of every feature below (how it works, marks, run records) are
in evodevo/CLAUDE_ARCHIVE.md under the CAPITALIZED name given in
brackets.

Top level (kept short on purpose, 2026-12-15): README, LICENSE,
MILESTONES.md, this file, the Makefile (`make` = scripts/build_all.sh;
`make nuke`, `make test`, `make help`), CMakeLists.txt, pyproject.toml;
directories cmake/ docs/ evodevo/ physics/ scripts/ srcs/.  Nothing
else belongs up there.  evodevo/ (Liv's name: how the work evolves and
develops) holds the issue lists, the archive and evodevo/notes/, the
old dated working notes.

Issue lists (evodevo/ since 2026-12-15, the top level before; a bare
OPEN_ISSUES.md etc. anywhere means these):
- evodevo/OPEN_ISSUES.md  what needs work NOW (open bugs, runs
  awaited, next work awaiting a go-ahead).  Short on purpose.
- evodevo/DEFERRED_ISSUES.md  parked bugs, design explorations, ideas.
- evodevo/CLOSED_ISSUES.md  what got done, newest first.
- MILESTONES.md (top level)  one line per thing that first WORKED, dated, newest
  first; add a line when something works for the first time.

Reference docs:
- physics/BYTEPHYS.md  bcp, the physics bytecode on MFMx: the EWP's
  and host's sides, code cache, measured cost (the `.pb` bench),
  change log; the machine's spec is XULAM's docs/VM.md (since
  2026-12-18).  physics/README.md: the phys words, layout and border.
- docs/GEOMETRY.md  how the grid is tiled onto the box: cells, rings, bands,
  T6Grid map, caching policies and event bounds, dead bands, permanent
  edges, EW lattice tilings (sec 10), what a geometry change touches.
- docs/HANDOFF.md  mfmxctl usage, command files,
  selftest, ptrace, eth-seam operation.
- docs/ERISC_SEAM_DESIGN.md  eth-seam design (secs 1-18).
- docs/ERISC_NOTES.md  hardware facts, ordering lessons,
  running hardware record (9.x).  Cabling: ring 0-1-3-2; E/W links
  x=6,7,10,11; N/S links x=3,4,12,13.
- docs/COMPAT.md  every place the code still accepts an OLD form (old
  file names, old log lines, old mark layouts, old builds): why, where
  (`git grep 'COMPAT(name)'`), and when it can go.  Adding one: an
  entry there and a COMPAT(name) tag at every site.
- docs/MARKS.md  the mark line format ({FID:LINE ...}, file ids) and
  records (marks with a key=value body, for host output that programs
  read; Records.py, Machine.rec; since 2026-12-06 every misc/ log a
  program reads: SENSORS CLOCK BOLT CYCLE NUKE SEED LIVEAER FEEDSTAT
  NOTCH TROUBLE ELEMENT COLORS CENSUS, keys in MARKS.md sec 5; new trouble goes through
  Machine.trouble, which runsum lists).  Every run
  keeps the build's file ids in build/FileIDs.py (sent in the tgz).
- evodevo/CLAUDE_ARCHIVE.md  the old long CLAUDE.md sections 3 and 4.

Running experiments [ONE SCRIPT, ONE FILE BACK; RUN SUMMARIES]:
- Every experiment, from srcs/host/python/EWD:
  python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
  Claude rewrites config/experiment.cmd per experiment (first comment
  line = its name) and ships it in the bundle.  Liv sends back ONE file,
  send-MFMX-<date>-<time>.tgz (runsum.txt + console + misc/*.txt and
  *.mfmk (logs with records, docs/MARKS.md) + all-tail.mfmk, the tail of
  all.mfmk); it lands in /data/claude/CLAUDES_PLACE/.
  WHICH XULAM (Liv 2026-12-19): the host build writes BuildInfo.py
  (cmake/WriteBuildInfo.cmake: XULAM's and MFMx's `git log -1` at build
  time) beside the module; mfmxctl's banner says `XULAM built: HASH
  SUBJECT` under `mfmxctl HEAD:`, plus `XULAM checkout now:` when
  ../XULAM moved since the build; runsum's 'run' section repeats them
  ('not recorded' for older runs).
  runsum.txt sections: bolts, torn bolts (T6 BOLTR_TORN marks; BOLTR_BADSUM
  body checksum waits, PHASER.h), feed,
  AER, cards (clock, temp, power, VCORE every 5 min), eth links
  (LINKFEC: each link end's FEC counts at bring-up and before the
  shutdown; a sick link by name), nukes/seeds, hub marks (.cp .ct .ck, with the hubs' AI clock), physics
  timing, physics failures (`.pf`/`.pw`, decoded; "none" when clean,
  so the tile logs need sending only if it lists some), host getColor
  (COLORS record), census (CENSUS records),
  code cache and stack,
  microbenchmark, corner notches, lamers
  (on a bolt timeout), trouble records and console crash lines,
  runsum's own start time and
  duration (srcs/host/python/EWD/runsum.py).
- AER NAMES (Liv 2026-12-06): AER_<grid>, the subscript is the grid
  (AER_is indefinitely scalable, AER_16K, AER_HD = 1920x1080, the QB),
  the prefix the counting method: plain AER_HD = honest (`events
  honest`; was AERre), sAER_HD = shortcut (empties free; was AERse).
  Typeset as a real subscript where possible; `_` in plain text.
- Experiments use `events shortcut` (sAER) unless studying AER itself
  [NO AER CHEATING mode]; AER comparisons need no nukes and equal length.
- The host loads raw .bin images (L1 from address 0), never ELF.
- Never kill a run with -9 (a hung mfmxctl blocks tt-smi and can leave
  a link untrained): `quit close`, or SIGTERM.

Builds and tests:
- QB builds from GitHub with `make` at the top (scripts/build_all.sh,
  hub + EWP + host; was ./build_all.sh at the top until 2026-12-15).
  Shared header or hub/EWP change => build_all.sh.
- T6/E1 images cross-build here: rsync the tree to a scratch dir and
  `make` in its build_cross (or, 2026-12-09, cmake -S TREE -B SCRATCH
  -DPRIMARY_CMAKE_RUNNING=1 -DCMAKE_TOOLCHAIN_FILE=TREE/srcs/cross/
  toolchain-cross.cmake; the toolchain is /opt/tenstorrent/sfpi; its
  POST_BUILD appends image sizes to TREE/../CROSS_BUILD_HISTORICAL
  unless -DCROSS_BUILD_HISTORY=OFF: only genuine builds go there, Liv
  2026-12-09; run_native_tests.sh's cross_build is such a test build,
  and checks the history did not change).  The HOST
  MODULE BUILDS FOR REAL here too (2026-12-09: it links only pybind11's
  headers): run_native_tests.sh's host_build (host_build_test.sh) with
  MFMX_PYTHON a Python that has pybind11 (Claude: claude-venv) builds
  MFMx and the arc tools and imports the module.  Quick checks:
  syntax-check host C++ with scripts/hostcheck/hostcheck.sh FILE...
  (or --all; --pybind DIR; --tree DIR checks another checkout; makes
  its own FileIDs.h, no cross build; independent of the current
  directory; takes only srcs/host/src/*.cpp, so it can be allowed as a
  whole).
- ARC / AI clock tools, srcs/host/arc (since 2026-12-06; were in
  tools/probes): ArcHost.h (kmd ABI, Port, queues, telemetry, MockArc)
  + arcpeek (read only), arcmsg (TEST, GET_AICLK), arcclk (host fmax
  cap + GO_BUSY, needs firmware 19.8+; `--busy` = GO_BUSY alone, for
  the QB's 18.8; acts only on firmware versions it knows; NEVER
  FORCE_AICLK, Liv: forcing turns off every firmware limit).  CMake
  builds all three with the module and installs them beside it
  (mfmx/); machine_clock.py runs that arcclk (g++ into the run dir
  only under --mock or for an older install).  arcclk's last line
  `ARCCLK action= result= sent= mhz= fmax= mode= fw=` is what Python
  decides on; the lines above are for people.  No other ARC message
  traffic meanwhile (queue 3; mfmxctl itself sends none otherwise).
  ERISC_NOTES 9.17-9.24.  In a run: busy at `start` by default; the
  shutdown always idles (machine_clock.py).
- srcs/host/tools/tests/run_native_tests.sh  all native tests (ASAN=1, name
  filter; MFMX_PYTHON for host_build, which says SKIP without
  pybind11).  mock selftest: srcs/host/python/EWD/mock/selftest.py.
  The feed's overlay into a PNG: scripts/overlay/render_overlay.py
  (needs OpenCV, Pillow; --dim N, --hubs TEXT).  The logo block's text
  sits on a dimmed L (RTMPFeed13 dimBehind: a bar under the bottom
  lines, a column under the census), `overlay dim N`, default 60
  (2026-12-14; 50 from 2026-12-09).  Between the AER line and LIVE (2026-12-14; it was the
  census column's bottom line) is the hub line '37/140hubs[, N quiet,]
  271Gewc' (LiveAER.hub_line: occupied / the layout's hubs, N quiet =
  hubs not reporting, then ewc = event windows committed, the running
  total from the hubs' `.ev` marks; units after the data, attached,
  Liv 2026-12-18), then the supercycle, '29scy', in the overlay only
  (2027-01-01; it was on the LIVE line); the overlay's
  AER line drops the [140/37] bracket.
  Status, the console's 'live AER final' and /state match it
  (LiveAER.status_text: '37/140hubs 271Gewc  sAER_HD: ...'); only the LIVEAER
  records (hubs=, occupied=) and runsum's AER section, which prints
  them, still say [reporting/occupied].
- HUB GEOMETRY has ONE source, DemoGlobal.h (Python mirror
  HubGeometry.py); never write 137/108/... as literals;
  scripts/hubgeom/hubgeom_check.sh (build_all.sh runs it).  Guarded
  exception: the T6GRID size literal in BlockCode.h.

Physics on the EWP (physics/README.md, physics/BYTEPHYS.md):
- XULAM (the xulam VM and compiler) is a SIBLING CHECKOUT, ../XULAM
  ($XULAM_DIR / -DXULAM_DIR; SharedDefinitions.cmake XULAM_DIR,
  XULAM_INCLUDE_DIR; Liv 2026-12-17, revisit if and when), on the QB
  too: MFMx does not build without it.  Since that day (XULAM slice g)
  the machine is XULAM's xulam/vm.h, namespace xulam::vm (was
  srcs/shared/include/BytePhys.h, the same but for names), MFM::P4Atom
  IS xulam::P4Atom, and the compiler is XULAM's `xulam` (python -m
  xulamc).  The old compiler and dialect (physics/xulam, bcpasm.py,
  `mfmx-xulam`) are gone: tag old-xulam (7ed810d).  The wheel's
  `xulam` command (xulam.py.in, 2026-12-20) runs XULAM_DIR's compiler,
  for out-of-tree phys.
- A phys = one complete compiled physics, physics/phys/NAME/ (bfb:
  types 16, 17 = FB1, FB4, native twins 4, 5 in NativeFB.h, compiled
  into the EWP; dreg: 16, 17 = DReg, Res; mix: 16, 17 = Mixer,
  MixerU; elements numbered from 16 by name, always; 0..15 are the
  EWP's internal types (natives, 7 Bench; Liv 2026-12-18);
  tests (bytephys_test only); bench; ancestor211, Liv's, in ulam 5;
  ancestor211u, the same but unicellular).
  .xulam -> XULAM's xulam ->
  NAME.phys (a BCP blob) + a C++ header (bfb: BytePrograms.h, BP_BCP,
  namespace xulam::vm).  Each in-tree phys keeps its arguments in
  phys/NAME/build.args; shared classes (Aging) in physics/stdlib, by
  `-I ../../stdlib`.  default = bfb + dreg in one phys (types 16..19, no
  start element).  The cross build runs it (physics.cmake;
  build_cross/physics/, .phys in build_cross/bin/) and so do the native
  tests.  Generated files are NEVER committed.  `physics NAME` loads a
  phys; with no choice a run loads `default` (Liv 2026-12-09), so the
  host always draws with the phys the EWPs run; `physics none` (exact)
  runs the compiled-in bfb.
- Machine: XULAM's xulam/vm.h (verify once at compile time, computed
  goto); chunk cache ByteCache.h (Physics::mCodeCache, 3 KB in
  hart B fast RAM; namespace xulam::vm, as ByteColor.h); EWP glue
  srcs/cross/images/ewp/src/Physics.cpp.
  Hart B budget (Liv): ~2 KB stack reserve + ~3 KB cache + ~1 KB other;
  _BUD.ld.in fails the link under 2 KB of stack.  P4Atom (12 B) is locked.
- Marks: `.pt` physics time per type, `.pb` microbenchmark, `.bc` code
  cache, `.sw` hart B stack, `.em` what the phys prints (MARKS.md;
  live on the console, `prints on|off`), `.pf`/`.pw` recovered physics failures
  [PHYSICS FAILURE MARKS].  Bench atoms: type 7 (`seed 3 7`).

Grid, caching and display:
- srcs/shared/include/CachingPolicy.h  caching policies: fourcorners
  (default) [FOUR-CORNERS TRIMMED BANDS], supercell, ewsnap/bigsnap
  (bigsnap was ewsnap10 until 2026-12-15)
  (branch work) [POLICY EWSNAP]; `policy ...` before `start`.
  `elide on` keeps bands on a repeated corner [CACHE ELISION].
  scripts/cachepolicy/cachepolicy_test.cpp checks the invariants.
- srcs/shared/include/HubEdges.h  PERMANENT array edges (INACCESSIBLE
  rings, `.pe` mask).  srcs/shared/include/EWLattice.h  EW-lattice
  tilings.  srcs/shared/include/EthSeam.h  seam routing (single source).
- Display: picture = hub T6Grids minus N/W rings, hub origins at
  multiples of 137 x 108 [DISPLAY CROP].  Reports carry epoch-of-change
  stamps; host keeps per-pixel newest stamps [EPOCH-OF-CHANGE STAMP,
  REPORT EPOCHS]; stream health and restarts: `zhd` [Report stream
  health].
- Bolt timeout: prints the lamers' host-RAM PHASER slots (`host
  slots`, BOLT event=slot records in BOLT.txt); `bolt dump off|lamers|chip`
  (default chip) dumpl1s the lamer chips (HANDOFF.md, command files).
- Ghost-pixel tools: `who X Y`, `zoom specks [refresh]`, `dumpl1`,
  scripts/l1dump/l1grid.py [WHO, SPECKS OWNER LOOKUP, PIXEL HISTORY,
  TURD VERDICT, HOST-DIRECTED REFRESH].
- `notch on` corner-notch detector, notchwatch.py [NOTCH DETECTOR].

mfmxctl commands worth knowing (HANDOFF.md, `help NAME`):
`nuke [big] [X Y R]`, `autonuke` [NUKE]; `seed N TYPE` (random
hidden sites, the ones never in cache traffic),
`seed at X Y TYPE`, `seed hub at023 N TYPE` (uncached sites of a HUB
tile), `decay TYPE`;
`events shortcut|honest`; `policy`; `elide`; `ptrace on|off` (the
per-packet marks for scripts/ptrace, default off: ~2.8 GiB an hour
when on); `cycle start|stop|hold|
step|repeat|holdat|waitpause` [CYCLE HOLDAT / WAITPAUSE]; `zoom
auto|off|SCALE|region|specks|map`, `zoom shrink on`, `zoom inset on` (a small map
of the whole grid) [ZOOM]; `grid on|off|edges`, `grid labels on|off`, `grid crosses full|tiny|dot|none` (the hub-origin
crosses drawn into the picture); `feed on`; `zhd [all|restart|break]`; `notch ...`;
`status`; `clock [busy|idle]`; `hbmarks [on|off all|FILE...]`;
`colors [N]` (getColor's selector; HostColors.h);
`census [on|off|show|hide|sort KEY [ORDER]|max N]` (on|off: the
once-a-second scan and its CENSUS records; show|hide: only drawing it;
off draws nothing whatever show says, and `census on` brings the
remembered show|hide back; the shutdown's final census runs either way);
`physics NAME|PATH|none` (a value
only: never abbreviated), `elements [NAME]` (atom numbers, symbols,
names; was `physics types`); `settings [FILE]` (every setting as the
commands that set it, for `source`/-s; a NEW setting goes into
cmd_settings.settings_lines, and selftest `settings` round-trips them
all); `quit close`.  From the command line: `-c CMD` (repeatable, in
order with -s FILE).  Any command line splits at `;` outside quotes
(stopping at a failure); quoting as shlex (HANDOFF.md 'COMMAND LINES').  A NEW command declares its most arguments (the
MAXARGS table of its cmd_*.py, or sh.command(..., maxargs=N); None =
any): a line with more is refused, and mfmxctl will not start while a
command has none.  Commands live in srcs/host/python/EWD/cmd_*.py
[PYTHON CLEANUP].

Hub diagnostics and analysis scripts:
- scripts/aer/aer.py (AER from `.es`/`.ev`), live AER on the stream
  [LIVE AER] (LiveAER.py: `[hubs/occupied] sAER_HD: a, b, c`, the
  occupied figures, Liv 2026-11-28.  Since 2026-12-06 all are POOLED
  over occupied intervals (a hub's interval between two marks counts if
  it committed), so a nuke's emptied hubs stop counting at once; a, b
  are EXPONENTIAL averages, time constants 1 and 5 min like top's load
  averages (LiveAER.TAUS; add 900, 3600 for 15 min, 1 h), c since
  `cycle start`.  Not comparable with older runs' figures, which were
  boxcar windows over per-hub means; overlay, status and logs alike); scripts/xchg/xchg.py (exchange timing, `--dirs`);
  scripts/cachecensus/cachecensus.py; scripts/ptrace/README.txt;
  scripts/celllab/celllab.py and scripts/geomlab/geomlab.py (geometry
  labs, GEOMETRY.md); scripts/runsum/runsum.py (runsum by hand on the QB).
- Marks seen most: `.cp` policy, `.pe` permanent edges, `.ck` ARC clocks
  [CLOCK MARK], `.sc` scy, `.ev`/`.es` event counters, `.eo` EW books
  [STALE EWTs + EW BOOKS], `.dl`/`.nl` report backlog [DL BACKLOG
  MARKS], `.nk` nuke.
- Claude's own memory notes live outside the repo
  (~/.claude/projects/.../memory/); the repo docs are the durable record.

## 4. WHERE THINGS STAND (2027-01-01)

The work is xulam physics on the EWPs: every run loads a phys
(`default` unless `physics NAME`).  MFMx builds with XULAM (../XULAM,
since 2026-12-17): its VM 2 (phase 4, gate passed 20261218-200209)
and its compiler, now in phase 5, the language (XULAM MASTERPLAN):
every function takes self as a ref, element and Atom values live in
the arena, atoms move by acopy.  The in-tree phys behave the same at
1.10x (mix) to 1.89x (flash) the old compiler's instructions (XULAM
gate3); 20261219-011843 measured uniform self at +10% (DReg) to +31%
(Res) cycles/event; a2's acopy won some back (20261219-124145).
Every run's banner says which XULAM its build compiled
(`XULAM built:`).  The Place refactor and the bitwise EXT ops ran clean
in 20270101-031432, XULAM's slices b (fat quark refs, virtual calls) and
c (transients, arrays) in 20270101-081133 (soak7).  The code cache
packs small functions since 20270101-091519.  XULAM's BCP version 9
(bcopy, atoms at any bit, a 64 KB arena) ran clean in 20270101-100617;
version 10 (chunks in words, a cache miss ~4x cheaper) in
20270101-103542, version 11 (`symmap`; soak8) in 20270101-121700.  Liv's
Ancestor211 (physics/phys/ancestor211) grew its first
diamonds in 20270101-132357, ~0.72 ms an event.  Runs go
at 1350 MHz by default (`start` does `clock busy`; the shutdown
idles).  Open now (OPEN_ISSUES): the bolt body checksum (PHASER.h) for
20261211-115313's torn bolt has two clean day-long runs and wants a
few more.  Parked: mix's ~150 cycles/event since c6daaff.  The
2026-12-11 cleanup round removed the old C++ supercycle, every bolt
API but firePHASER, and the old numbered probes, and split OurTLBs
into three files.  Every experiment: config/experiment.cmd, `events
shortcut` unless AER is the subject, `policy bigsnap`, `elide on`,
`dwell 2 4`.  Health: 20261212-164059 ran 27.5 h with 0 bolt
timeouts and 0 torn bolts; since the decompressor fix (5e2eedf,
20261214-000019) consensus ~0.04 s (was ~0.13), feed 150 real frames
per 30 s with no repeats, 0 uncorrected FEC errors.  What first worked when:
MILESTONES.md.  Proven history in detail: CLAUDE_ARCHIVE.md section 4.
