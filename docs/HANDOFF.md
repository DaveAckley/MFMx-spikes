# mfmxctl Handoff Notes

See also: /CLAUDE.md (start here, formatting rules, doc map), ERISC_SEAM_DESIGN.md, ERISC_NOTES.md, ../scripts/ptrace/README.txt, ../scripts/cachecensus/cachecensus.py.  mfmxctl itself: srcs/host/python/EWD/ (this file lived there until 2026-11-28).

REMOVED FILES (2026-11-28 cleanup, phase 1): older numbered tools and
configs named below (ethfwd1-21, ethprobe/11, ethlinktest-13, e1fwd1/11/13-15
and their hosttests, e1order/13, t6arc1-3, t6arcrun1-3, expts10-15, seam5-20
and seamcycle1to3/23/ns .cmd, nu1010/nu1011/mpmd18) are gone from the tree;
read any with `git show pre-cleanup:PATH`.

## Project
Minimal CLI controller (`mfmxctl.py`) for the Tenstorrent Blackhole "QuietBox" --
replaces the old Textual-based apps (nu1010-nu1012, removed; see git history).  One Python thread: a `select()`
loop reads commands from stdin and runs periodic ticks in between.

Starting it: `python mfmxctl.py ARGS` in srcs/host/python/EWD, or, once
`make` (scripts/build_all.sh) has installed the wheel, just `mfmxctl ARGS` from any
directory in the venv.  The command (srcs/host/python/ctl.py.in) runs
the EWD/mfmxctl.py of the checkout the wheel was built from, so edits
there take effect at once, as before; --config, -s files and other paths
are relative to the current directory (--config also next to the
script).  Moving or deleting that checkout means rebuilding the wheel.
The wheel also installs `xulam` (srcs/host/python/xulam.py.in), the
compiler of the XULAM the build used, for out-of-tree phys
(physics/README.md).

COMMAND LINES (typed, in command files, `-c`, `source`, remote): a line
is split at each `;` into commands, run in order, stopping at the
first that fails (since 2026-12-15); then each command is split into
words as a POSIX shell would (Python shlex): whitespace separates,
'...' quotes literally, "..." quotes with backslash escapes, a
backslash escapes one character (`\;` is a plain `;`); an unbalanced
quote is a parse error.  `#` starts a comment only as the first word
of a command (a whole line, or a piece after `;`): `echo a # b` prints
`a # b`.  Command names and keyword arguments (subcommands, options)
take any unique prefix, case ignored; values (numbers, names, files)
never abbreviate.

Commands can come from the command line too: `-c CMD` (repeatable)
runs CMD as if typed (several in one: `-c 'start; wait 45; cycle
start'`), and `-s FILE` a command file; together they are
one script in the order given (then stdin, or quit with
--script-exit; --abort-on-error stops at a failing line):

    mfmxctl --boot -c 'physics dreg' -c start -c 'cycle start'

A line with more arguments than its command takes is refused with the
command's usage (it used to run and ignore them); every command
declares its most (Shell.set_maxargs; mfmxctl will not start if one
does not).

The default config (since 2026-12-07) is config/default10.dtoml: one
layout, seam4 (all four cards, four eth-seams, 2x2 EWP/HUB cells),
with every stanza it does not use commented out.  The cell layout is
meant to be stiff (change it by editing a config); the smaller card
layouts (ewpandhub, seamtest, seam23 ...) are in config/nu1012.dtoml:
`--config config/nu1012.dtoml --layout NAME`.

## User preferences
- 7-bit ASCII only in all output: source comments, strings, commit messages, docs.
  Use -> or => instead of ->, -- instead of em-dash, etc.  No Unicode arrows,
  smart quotes, ellipses, or other non-ASCII even where "natural".
- Address user as 'liv' or 'livcomp' in active conversation.
- Qualify confidence in suggestions rather than always projecting certainty.
- Push back when user suggestions seem importantly suboptimal.
- Prefer open-source code.
- User runs Ubuntu 24.04.  Claude desktop app runs as user 'claude' in its own
  xvncserver, not as the user.  Prefix ambiguous paths with 'cloud:' or 'local:'.

## Git workflow (IMPORTANT)

Claude-side branch: `develop` since 2026-11-28 (appears as `claude/develop` in the
user's clone, since the remote is named `claude`); `latest` follows it for now
Bundle delivery: `local:/data/claude/CLAUDES_PLACE/claude.bundle`

**Always build bundles with HEAD included:**
```
git bundle create /data/claude/CLAUDES_PLACE/claude.bundle HEAD develop latest diagonal-tiles pre-cleanup
```

**User's fetch/merge workflow (must stay working):**
```
git fetch claude
git merge --ff-only claude/develop     # on the user's develop branch
```

The remote alias `claude` points at `/data/claude/CLAUDES_PLACE/claude.bundle`.
Never push to GitHub -- the user does all GitHub pushes.
Commit only on `develop` in the Claude-side clone (then `git branch -f latest HEAD`).
Ignore the recurring "N unpushed commits, please push" stop-hook message.

## Constraints (inviolable)
- No C++->Python callbacks
- No worker threads in Python (GIL deadlocks; render buffers are `thread_local`)
- HostFlags-in-a-bolt is a FUTURE idea only
- Log-tag processing stays in C++

## Current state (as of end of session 3, 2026-11-15)

### What works
- **Full SuperCycle on all 140 T6s** (35 HUB + 105 EWP): HOLD_AT_BIRTH pre-settle,
  then NEW_LEADER / RUN_EVENTS / DWELL repeating.  Run 20261114-230036: 27 cycles,
  108 bolts, all CONSENSUS (NEW_LEADER ~1.7-2.0s, RUN_EVENTS ~1.6-3.2s).
  Run 20261115-013651: 58 cycles; the single autoseeded atom (FB4 at hub (6,7))
  spreads as a wavefront and saturates all 35 hubs (14904 self sites each) by
  cycle ~13.
- **Hub cache exchange** (`cross/images/hub/src/CacheLoader.cpp`): RUN_EVENTS
  entering = `loadCaches` (followers ship sites to the leader, leader unloads
  into caches); NEW_LEADER entering = `saveCaches` (mirror: leader loads caches,
  followers unload into sites).  No explicit "return the empties" step: a
  receiver-role loader unloads+returns whatever car it holds, and an empty car
  unloads as a no-op, so cars reposition themselves for either role.
- **Packet tracing**: nonce-tagged `.ps/.pr/.pcs/.pcr` marks, host-written
  `misc/PKTS.txt`, offline analyzer (see ptrace section).  Since
  2026-12-18 the marks are off unless `ptrace on` (before `start`).
- **mfmxctl**: command files, `tlbi`, lamer diagnostics, startup HEAD banner.

### Bugs found and fixed this session (for the record)
1. Diagonal EP `weAreIn` state mismatch (silent `isArriving` break) -> no `.pr`
   on odd IHUB storages.  Fixed (user, 22536bc).
2. RUN_EVENTS timeouts: per-car `sleepCycles(100'000'000)` DEBUG waits made a
   leader take ~0.6s/car x ~26 cars > 10s bolt timeout.  Waits reduced.
3. `closeTC` size omitted the 8-byte `IHPHeader` (loadPacket/unloadPacket used
   `patoms.getCurrentPayloadSize()`): zero-atom cars closed at size code 0 so the
   footer overlaid `mAtomCount` (= nonce), tripping `HBASSERT_EQ(itr.at,
   weShouldBeAt)` in saveCaches; also could clip the last atom of a partial car.
   Now `pay.getCurrentPayloadSize()` (3ec6c8c).
4. `saveCaches` only unloaded (never loaded) -> NEW_LEADER never acked.  Mirrored
   (2da1251).
5. `CacheLoader::unloadPacket` wrote `T6Grid::setAtom` directly, so changes never
   reached the DLGridList / host display.  Now `GridManager::setAtom` (user,
   07c43b7).
6. `Config.py` rejected absolute `--config` paths (`.//abs`).  Fixed (06a9c5a).
7. **Blank tiles on the host display** = host-side ACB spinner desync, NOT missing
   atoms and NOT (mainly) DL lag.  `ZHostDecompressor::sinkByte` drops any atom
   report whose spinner != the host's running count (`ar.isValid(spin)`).  On
   6-11 of 35 tiles per run the host count started offset (constant
   expected-spin1 offset, repeated-byte values like 0x1212/0x1818: probably stale
   or uninitialized ACB cars decoded before the T6 starts), so every report was
   rejected forever though ACB packets kept flowing.  Found with ptrace's
   "host ACB stream" section; blank tile sets matched the user's observations
   exactly.  Fixed by a host-side resync (user, 4e1e154); run 20261115-034854:
   each affected tile shows one bad sample, then good.  Root cause of the initial
   bogus count is still unexplained (clearing ACB cars at deploy would be the
   alternative fix).

### Open items / next steps
Moved to evodevo/OPEN_ISSUES.md.  Keep it there, not here.
Note: undotted hub tags (`LOGPTAG(BADC,...)` etc.) are suppressed by
HBF_NO_UTAG; use dotted tags (`.x`).  Only `.ps .pr .pcs .pcr` are
PTRACE-gated (CrossUtils.cpp isPacketTraceTag); other `.p` tags are
always logged.

### C++ / host changes requiring rebuild (all in `latest` history)
- `OurTLBs::getNonPhaseTLBIList()`, `Blackhole::getNonPhaseTLBIs/getTLBITag/
  getTLBIImageName` (bindings)
- `T6Image::getPacketBlocks()` + `getCarInfoForBlockCode()` (PKTS.txt; add a case
  when another blockcode carries packets)
- `formatT6SendBuf32/formatT6RecvBuf32` nonce arguments (cross)
- Hub: `CacheLoader.cpp` (size fix, saveCaches), `PhaseSteppers.cpp` (census marks
  `.ae/.an/.at/.ak`), `Grid.cpp` (`.as` autoseed mark; user's GridManager::setAtom)

## eth-seam / ERISC spike (session 4, 2026-11-15)
Separate workstream: moving MFMx cars between cards through the Ethernet tiles' E1
core, no PCIe in the data path.  Everything learned (hardware facts, TT-link queue
registers, L0 cache/ordering results, measured latency/throughput, open items) is in
`docs/ERISC_NOTES.md`.  Tools: `srcs/host/tools/ethfwd12.cpp` with E1 image
source `srcs/host/tools/e1fwd/e1fwd11.c` (only the sfpi gcc cross toolchain is needed, no clang:
`sh e1fwd/build.sh e1fwd11`).  Versions of these tools are never
reused (ethfwd13 = ethfwd12 + --image/--boot-only for gcc-built E1 images; ethfwd14 = host tool for the 8-channel e1fwd13/e1fwd14 images, mock-tested only).  Branch `eth-seam` == `latest`.  Status: stages 0,
1a, 1b, 2a, 2b pass on hardware; 2c throughput is issue-rate only; T6->E1 direction
and ETH-tile destination in shipTCTo are the next steps.

## Key file map
| File | Role |
|------|------|
| `mfmxctl.py` | CLI entry point, command definitions, Shell setup |
| `machine.py` | Machine abstraction: boot, start, fire bolts, poll acks |
| `sequencer.py` | SuperCycle state machine (NEW_LEADER -> RUN_EVENTS loop) |
| `shell.py` | Readline shell, tick loop |
| `mock/selftest.py` | Mock scenario tests: `python3 mock/selftest.py` runs every scenario in its own process, 8 at a time (~2 min; `-j N`, `--serial` for the old ~10 min in-order run, or name scenarios) |
| `../src/OurTLBs.cpp` | TLB windows, word reads/writes, host RAM, fleet reset |
| `../src/OurTLBsTransports.cpp` | log and acache cars in, empties back (ordered) |
| `../src/OurTLBsPhaser.cpp` | firePHASER and PHASER ack tracking |
| `../include/Blackhole.h` | Blackhole class + all Python bindings |
| `../include/BHTag.h` | Tag format (chip + NoC0 coords); BHTag Python bindings |

## PHASER / HOLD_AT_BIRTH summary
- **HOLD_AT_BIRTH**: ONE-TIME birth event per T6 image start.  T6s check PHASER
  once during birth, ack, and block until ANY next bolt.  NOT part of supercycle.
- **Supercycle**: NEW_LEADER -> RUN_EVENTS -> NEW_LEADER -> RUN_EVENTS -> ...
- **firePHASER**: non-blocking -- writes bolt to L1, calls `resetOnPhase`, returns;
  Python polls `onPhases` for the acks (machine_bolts.py).  The ONLY bolt API
  (2026-12-11: the blocking shootPHASER and the never-built async
  phaserStatus are gone).  HOLD_AT_BIRTH goes this way before T6 release, then
  every supercycle bolt (NEW_LEADER, RUN_EVENTS).

## BH init steps (Blackhole::Step order)
`UNINITTED` -> `HAS_CHIP_NUM` -> `HAS_OPEN_DEVICE` -> `HAS_ALLOCATED_TLBS` ->
`HAS_CONFIGURED_TLBS` <- mMapAllT6 set here (required for PHASER L1 writes) ->
`HAS_ALLOCATED_HOST_RAM` -> `HAS_T6_TILES_RESET` -> `HAS_T6_CODE_DEPLOYED` ->
`HAS_TRANSPORT_THREAD` -> `HAS_T6_CODE_RUNNING` <- T6s released here ->
`HAS_T6_EVENT_WINDOWS`

`setStep()` Python binding allows up to `HAS_T6_CODE_RUNNING`.
`startEWProcessing()` advances to `HAS_T6_EVENT_WINDOWS`.

## ptrace (packet-trace analyzer, session 3)
Offline log analyzer, separate from mfmxctl: `scripts/ptrace/ptrace.py RUNDIR`
(RUNDIR has tiles/*.mfmk, misc/PKTS.txt, misc/mfmxctl-BOLT.mfmk (.txt before 2026-12-06); avoid all.mfmk, it is big).
`scripts/ptrace/README.txt` documents usage, mark formats, matching and findings.
- The marks it reads are OFF by default since 2026-12-18 (they were ~90%
  of the hub logs, ~2.8 GiB an hour for the box): run with `ptrace on`
  before `start` (a command file, or `-c 'ptrace on'`) to get them.
- Tile clocks differ by up to ~25 ticks on one chip; `--eps` defaults to 40.  At
  that setting run 20261114-230036 matched 99.2% of sends with 100% nonce agreement.
- `misc/PKTS.txt` (written by `Machine.start()` -> `write_pkts()`) gives slot
  geometry and block addresses; without it the analyzer falls back to defaults
  and auto-fits a uniform shift.  Verified on a real run (hub bases 0x37240 /
  0x26d80; `mBlockAddr` equals the logged address).
- ACB health: the "host ACB stream" section reports per-tile spinner desync (see bug 7 in HANDOFF).
- Atom census section: `.ae/.an/.at/.as/.ak` marks (see README) show per-tile
  occupancy by region, SAVE effect, DL backlog and liveness checksums.
- Reading a run: BOLT.txt/CYCLE.txt first (bolt results, lamers; since
  2026-12-06 key=value records, docs/MARKS.md sec 5), then the
  analyzer summary, then per-tile detail.  Log ticks ~1ms; tiles log the whole
  run without overflow at current flag settings.

## Command files (session 3)
`mfmxctl.py -s FILE` (repeatable) runs FILE's lines as if typed, after `--boot`,
then continues with stdin; `--script-exit` quits when the files are used up.
`source FILE` does the same from the prompt (nested, depth-limited); `echo TEXT`
annotates; `dumpl1 TAG[,TAG..]` / `dumpl1 TAGLO-TAGHI` writes the whole 1.5MB L1 of each named
Tensix tile to `<run>/dumps/N/TAG.l1` (TAG as in the logs, prefix required: `at023` = a, Tensix, chip 0, NoC0
x=2, y=3, x and y base 36; a range runs chip, x and y each from LO to HI, and
non-Tensix coordinates are skipped and counted; N is a leximited counter, one
directory per command: 10..19, 210..299, 3100..; reads only, safe while the tiles
run; needs the code deployed); `bolt dump off|lamers|chip` (default `chip`)
does a `dumpl1` by itself when a bolt times out, before the diagnosis slowscan:
`chip` = all 140 tiles of each chip that has lamers (to compare lamers with
tiles that acked; ~210 MB a chip), `lamers` = just the non-acking tiles; the
console says where, and BOLT.txt gets a BOLT `event=dump` record; the dumps stay in
the run directory, not in the send-*.tgz (the run directory is /tmp/<spike>-MFMX-<date>-<time>/, wiped at boot:
copy it after a freeze before anything that may hang the box; or start mfmxctl with MFMX_RUN_BASE=DIR in the
environment to put the run directory under DIR instead, e.g. a disk dir for a run that may need a reboot; unset or
empty = /tmp as always); a timed-out bolt also prints, first and always,
`host slots bhN (want S): lamers: nonce A complete xK; acked: ...`: what host RAM
holds in each lamer's PHASER slot right now, plus two tiles that acked (nonce
A = S-1 complete: the ack never arrived; TORN: it arrived partly), and BOLT.txt
gets one BOLT `event=slot seq= tile=TAG group=lamers|acked row="seen.. want..
nonce.. words ..."` record per slot with all 16 words; `zhd [all | restart on|off | break TAG,..]` shows the
health of each hub's compressed report stream (a desynced hub's tile freezes on
screen while the hub runs; a desynced hub is asked to restart its stream unless
`zhd restart off`; `zhd break` drops one byte on purpose, a test; see OPEN_ISSUES); `waitbolt [SECS]` runs ticks until the pending bolt settles (a new
`shoot` supersedes a pending one, so scripts want it between shots);
`hbmarks off FILE...` / `hbmarks on FILE...|all` mutes or restores T6
source files' HB marks on every tile (a 256-bit table riding
HOLD_AT_BIRTH, so it holds through init, and RUN_EVENTS; FILE is a
name, a path ending or a file id; docs/MARKS.md);
`colors [N]` shows how the phys colors its types (getColor, appendix
color=; getColor calls, cache hit rate, interpreter runs split into
cold, collision and raced, ns per run) and
sets getColor's selector, repainting the picture at once
(before boot: kept for the boot; physics/BYTEPHYS.md sections 2-7,
'COLORS, THE HOST'S SIDE').  Script
lines are echoed after the prompt, which starts with the time since
mfmxctl was launched (`12:34 mfmx> `, `1d 12:34:56 mfmx-waiting 1:14> `;
2027-01-01) as of when it was drawn, so console.txt says when each
command ran; ticks run between lines; errors do not stop
the script.  Test: `python3 mock/selftest.py command_file` (7 older selftests
already fail at baseline: legacy/guards/slowscan-gate/phase -- stale, not touched).

## Eth-seam E1 management from python (2026-11-16, NOT run on hardware)
Module MFMx now has `EthSeamHost` (srcs/host/include/EthSeamHostPy.h; library in EthLinks.h/.cpp, owner in EthSeamHost.h/.cpp).  Intended order in mfmxctl for the
x/y seam stage (3c): chips opened and T6 images DEPLOYED -> `h = MFMx.EthSeamHost.get(); err = h.bringUpLink(chipA, chipB, ethx, "<bindir>/e1fwd16.bin", channelsA=[(ch, legs,
t6x, t6y, t6base), ...], channelsB=[...])` for each live link ("" = success) -> THEN startMachine.  `h.status()`, `h.health(chip, ethx)`, `h.channelStat(chip, ethx, ch, word)`,
`h.tearDownLink(a, b, ethx)`, `h.tearDownAll()`.  Closing a chip (Blackhole.close / step retreat) tears its links down automatically.  Build the image with
`sh srcs/cross/images/e1fwd/build.sh e1fwd16` (sfpi gcc only).  Channel numbers and link/ETH-tile choice come from shared/include/EthSeam.h (balanced dealing); until the
T6-side wiring exists the t6x/t6y/t6base values must be supplied by the caller.  First thing to do with the new build: `python -c "from mfmx import MFMx; print(MFMx.EthSeamHost.get().status())"`
(compile/import check of the glue, which was written without pybind11 available).

Declaring seams (T6 side, Dir4 crossings only): before deploying images,
`h.declareSeam(chipA, dir4, chipB, [6, 7, 10, 11])` (dir4 N=0 W=1 S=2 E=3,
chipB lies that way from chipA; the x values must come from the cabling
lists in shared/include/EthSeam.h -- E/W 6,7,10,11 and N/S 3,4,12,13 --
and a cabling change means editing those and a full MFMx rebuild).  The hubs on the facing edges then aim
their Dir4 InterHub EPs at the E1 channel from EthSeam.h instead of
skipping the off-card neighbor.  See ERISC_SEAM_DESIGN.md section 15.

Bringing the seams up: after the T6 images are deployed (so each hub's
InterHub address is known) and before the T6s are released,
`err = h.bringUpSeams("<bindir>/e1fwd16.bin")` plans every channel and
brings up every live link of every declared seam ("" on success; links it
brought up are torn down again on failure).  Use at least two live links
per seam: one link needs more channels than the E1 image has (NCH_MAX 8).

Eth-seams from mfmxctl: a layout may list its seams and the E1 image:

    [layout.seamtest]
      bhchips = [0,1]
      ethseams = [ "0:E:1:6,7,10,11" ]     # chipA:DIR:chipB:x,x,..
      e1image  = "e1fwd16.bin"                  # optional; this is the default

DIR is N, W, S or E (chipB lies that way from chipA).  `start` then declares
the seams before any chip deploys, brings the links up after every chip is
deployed and before any T6 is released, and `stop` tears them down; `seams`
prints the declarations, link status and health counters (retrain / FEC).
This needs the firePHASER start path (the real QuietBox has it).  If the
bring-up fails the T6s are not released and no link is left up.  Select the
layout with `activeLayout=seamtest`.  The E1 image is built by the normal
cross build (srcs/cross/codes/e1fwd.cmake runs cross/images/e1fwd/build.sh) and
lands in build_cross/bin next to hub.bin and ewp.bin; `e1image` is searched in
the same bindirs as the T6 images (a path with a slash is used as given).  To
add an image, put <name>.c in cross/images/e1fwd and list it in e1fwd.cmake.
Test without hardware: the mock plus
`python3 mock/selftest.py ethseams ethseams_parse`.  The T6s are idle across
the seam for now (cache loaders and supercell parity are still per card).

Running the seam test on the QuietBox (two cards, T6s idle across the seam):

    cd srcs/host/python/EWD
    python mfmxctl.py --layout seamtest --boot -s config/seamtest.cmd --script-exit

`--layout NAME` overrides the config's activeLayout.  config/seamtest.cmd does
`start`, then `seams` / `status` and a 60 s soak with `seams` twice more (watch
retrain and FEC uncorrected stay at 0), then `stop` and `quit close`.  `boot`
runs `tt-smi -r` unless `--no-chip-reset`, then (for layouts with ethseams)
a link preflight: wait `--link-wait` secs (12) for every declared link end to
read Up, else `tt-smi -r` again up to `--link-resets` (5) times, else fail
naming the links.  Only the E/W link at x=6 has been
exercised on hardware before; links 7, 10 and 11 are validated at bring-up
(link Up, queue 2 pristine) and a failure names the tile.  If one of them
fails, edit the layout's list down (two links are the minimum for this E1
image), e.g. ethseams = [ "0:E:1:6,7" ].

Cross-card traffic (slice 1, Dir4 only): `config/seamcycle.cmd` runs the
seamtest layout with SuperCycles:

    python mfmxctl.py --layout seamtest --boot -s config/seamcycle.cmd --script-exit

`seams` now also prints the per-channel E1 counters (out = sent to the link,
in = seen from the link, noc = written into the local T6, plus failure
counts).  Corner caches across the seam are stale until the diagonal
crossings are wired (ERISC_SEAM_DESIGN.md section 16).

Native tests (no hardware, no pybind): `srcs/host/tools/tests/run_native_tests.sh`
builds and runs all of them (seam layout / routing, hub parity, the EthLinks
mock fabric, and the E1 and T6 ping-pong harnesses) and prints one PASS/FAIL
line each; `ASAN=1` runs the C++ ones under ASan/UBSan, and a name argument
(`run_native_tests.sh ethlinks`) runs the matching ones.


## Eth-seam command files (session 4, late 2026-11-17)
All run as `python mfmxctl.py --layout NAME --boot --rtmp -s config/FILE --script-exit`.
- `seamtest.cmd` (layout seamtest): idle bring-up and 60 s soak, no cycle.
- `seamcycle.cmd` (seamtest): ~90 s with SuperCycles; counters via `seams`.
- `seamlong.cmd` (seamtest): ~5 min so atoms reach the seam; then
  `scripts/cachecensus/cachecensus.py RUNDIR` (the `.ac` marks).
- `seamns.cmd` (layout seamns, chips 0 and 2, N/S links x=3,4,12,13): slice 3a;
  check with `cachecensus.py RUNDIR --seam 0:S:2`.
- `seam4.cmd` (layout seam4, all four chips, ~10 min): slice 3b; layout key
  `seedchips = [0]` limits autoseeding to those chips (CodeManager reads
  MFMX_AUTOSEED_CHIPS, which machine.py sets from the layout).  mfmxctl
  `autoseed off|on|layout` (before `start`) overrides it for the run:
  off = no chip autoseeds, for experiments that seed everything
  themselves.  An autoseed hub (T6 5..6, 5..6) runs no events for its
  first 0.5-1M attempts, then drops one `decay` atom at its center
  whatever is there.
- `--listen PORT` (netctl.py, 2026-11-27): commands over HTTP for Stream
  Deck buttons etc.  `curl -s -d 'nuke 959 540 200'
  http://127.0.0.1:PORT/cmd` runs a line as if typed (output in the
  reply, `[net] LINE` on the console, works during a script's `wait`);
  `GET /state` is JSON (cycle, leader, AER, modes).  Loopback only
  unless --listen-host + --listen-token; only netctl.ALLOW_DEFAULT
  commands (no boot/stop/quit/wait/source) unless --listen-allow.  With
  stdin at EOF it keeps serving until a signal.  Selftests: listen*.
- `notch on|off|status|list|hold on|off` (notchwatch.py, 2026-11-27):
  watches every frame for CORNER NOTCHES (CLOSED_ISSUES): a hub-corner
  square, up to the cache ring size, that empties while the other three
  squares at that corner stay full.  Each is logged once as `[notch]
  NOTCH scy N corner (X,Y) QUAD SxS fill A -> B, outside band C; who PX
  PY owner atTAG` (misc/mfmxctl-NOTCH.txt; runsum 'corner notches').
  `hold on` pauses the cycle at the first one (holdat RUN_EVENTS, hubs
  out of events), then `who`/`dumpl1`.  Grid must be off.  Controls:
  the same test at hub edge midpoints and centers (kinds edge/center,
  logged only), and runsum compares notches per point by kind.  About
  6 ms per frame (513 points).  Tests: tools/notch_test.py, selftest
  notch.
Start with /CLAUDE.md for the formatting rules and the document map.
