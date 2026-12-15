# COMPAT: what the code still accepts from the past, and why

Every place the code accepts an OLD form (an old file name, an old log
line, an old mark layout, an old build) is a debt.  Each one is listed
here, and each place in the code that pays it carries the tag

    COMPAT(name)

in a comment, so `git grep -n 'COMPAT(name)'` finds every site, and a
reader wondering "why do we accept .txt here?" finds the tag, then the
entry.

Rules:
- ADDING a concession: add an entry below (what, why, since, sites,
  when it can go, what tests it) and tag every site.  An old form read
  without a tag is a bug in this list.
- REMOVING one: delete the code at every tagged site, its tests, and
  move the entry to REMOVED at the bottom with the commit.
- "Old runs" here means run directories and send-*.tgz bundles that
  someone may still feed to runsum, ptrace or the other scripts.  Once
  nobody will, the entries that serve them can go.

## Open

### COMPAT(misc-txt)  misc/ logs named .txt that now are .mfmk
- Accepts: misc/mfmxctl-KEY.txt where today's runs write
  misc/mfmxctl-KEY.mfmk (KEY in Machine.MARK_KEYS: SENSORS CLOCK BOLT
  CYCLE NUKE SEED LIVEAER FEEDSTAT NOTCH).
- Why: logs holding records became .mfmk so mfmx-log-jumpr-12.el opens
  them in its mode (1401a9f, 2026-12-06).  Every run before that has
  .txt.
- Sites: runsum.misc_lines; ptrace.parse_bolt.
- Can go: when no run from before 1401a9f will be summarized again.
  Then misc_lines reads only .mfmk.
- Tests: records_test.py runs runsum.feed on both names.

### COMPAT(keytext)  misc/ logs as KEY:text lines instead of records
- Accepts: the free-text lines programs read before records
  (docs/MARKS.md): `SENSORS:<secs>s <tag> bh0 k=v ... | bh1 ...`,
  `BOLT:DONE #N CMD(args) STATE secs` (with `bhN:P acked, lamers
  1-3,7` on a timeout), `FEEDSTAT:30s: real N dup N maxgap Xs ...`,
  `LIVEAER:...` (the live line itself), `NUKE:SHOOT ...`, `SEED:...`,
  `NOTCHPOINTS ...` and `NOTCH ... (x,y) QUAD SIDExSIDE ...`.
- Why: records replaced them: SENSORS at 03395cf, every other kind at
  2987e4a (both 2026-12-06).  A reader uses the old lines only when the
  file has no records of that kind, so a new run never takes this
  path.
- Sites: runsum.bolts_before_records (and its call in bolts),
  runsum.feed (the regex loop), runsum.aer (the fallback),
  runsum.cards_before_records (and its call in cards),
  runsum.misc_counts, runsum.lamer_tags, runsum.notches;
  ptrace.parse_bolt (the `lamers ` form).
- Can go: when no run from before 2987e4a will be summarized again
  (checked against 20261130-003637 and 20261206-035735: the same
  sections as their own runsum.txt).
- Tests: none automatic (the mock writes only records now); the check
  was by hand on the runs above.

### COMPAT(notch-controls)  notch logs from before the control points
- Accepts: a NOTCH log with no point counts; runsum assumes 117
  corner points and no edge or center rows.
- Why: `notch on` began logging edge and center control points (and
  their counts) after the first notch runs.
- Sites: runsum.notches (`npts = {"corner": 117}`).
- Can go: with COMPAT(keytext), or sooner: the runs it serves are
  older still.

### COMPAT(bc-hits)  EWP code-cache marks with a hit count
- Accepts: tile marks `.bc:HITS:MISSES:SCANS:REFRESHES:BYTES.` (five
  fields; before 2026-11-27 the third was TOOBIG) beside today's
  `.bc:MISSES:SCANS:REFRESHES:BYTES.` (four, since 2026-11-28).
- Why: ByteCache.h dropped the hit count (a hint hit counts nothing).
- Sites: runsum's tile scan (the five-field `bc` sums) and
  cache_and_stack (the "uses ... hits" line).
- Can go: when no tile log from a build before 2026-11-28 will be
  summarized again.  Then the bc/bctiles counters and their report
  line go.

### COMPAT(arcclk-build)  an MFMx module with no arcclk beside it
- Accepts: a module built before arcclk was installed beside it
  (2026-12-06); mfmxctl then compiles arcclk with g++ into the run
  directory.
- Why: so `clock busy` worked on a QB not yet rebuilt.
- Sites: machine_clock._arcclk_path (the g++ fallback, when not
  --mock).
- Can go: now, probably: the QB has rebuilt since (run
  20261206-122213 used the installed arcclk).  The g++ path stays for
  --mock; only the non-mock fallback would go, becoming an error that
  says "rebuild with build_all.sh".

### COMPAT(bp-gen)  stale .bp files in benchgen's directory
- Accepts: bench.bp and bNN_NAME.bp, the names benchgen.py wrote
  before the 2026-12-07 rename (.bp -> .bcpasm), in the directory it
  writes (build_cross/physics/gen/benchsrc): benchgen deletes them, as
  it deletes any stale file of its own, so xulam (which refuses .bp)
  can read that directory.
- Why: an existing cross build directory keeps its old benchsrc; the
  first build after the rename would otherwise fail there.
- Sites: benchgen.GENERATED (the `|bp` alternative).
- Can go: once every build directory has been built after the rename
  (the QB's included); then GENERATED matches .bcpasm only.
- Tests: xulam_test ("benchgen clears stale files").

### COMPAT(no-seeding-line)  consoles without 'start's seeding line
- Accepts: a console.txt whose 'start' did not print `seeding type:
  ...` (every run before 2026-12-07); runsum then infers "decay: NOT
  SET" from the absence of a `decay` command, as it always did.
- Why: 'start' says what it seeds since the phys start element
  (xulam --start) can stand in for decay; older runs never said.
- Sites: runsum.head_info (the `elif` after `seeding`).
- Can go: when no run from before 2026-12-07 will be summarized again.
- Tests: none automatic (the mock always prints the line now).

### COMPAT(trouble-grep)  runs without TROUBLE records
- Accepts: a run whose misc/ has no `TROUBLE what=open` record (every
  run before 2026-12-07); runsum then greps the console for trouble
  words (runsum.is_trouble) as it always did, and prints `trouble
  lines: N` instead of `trouble records: N`.
- Why: the trouble list now comes from TROUBLE records
  (docs/MARKS.md sec 5); older runs wrote none.
- Sites: runsum.console (the fallback after trouble_records),
  runsum.is_trouble and TROUBLE/TROUBLE_CASED/NOT_TROUBLE.
- Can go: when no run from before 2026-12-07 will be summarized again.
- Tests: selftest `runsum` (is_trouble on settings/status/zhd lines).

### COMPAT(pt-fixed-names)  runs without ELEMENT records
- Accepts: a run whose misc/ has no ELEMENT records (every run before
  2026-12-07); runsum then names `.pt` types 7 and 8 "FB1 bytecode"
  and "FB4 bytecode", as the fixed timing slots meant then.
- Why: since 2026-12-07 any type can be timed and the names come from
  the phys the run loaded (ELEMENT records); older runs timed only
  4, 5, 7, 8 and recorded no names.
- Sites: runsum.OLD_PT_NAMES and its use in physics_timing.
- Can go: when no run from before 2026-12-07 will be summarized again.
- Tests: selftest `runsum` (a fake run without ELEMENT records).

### COMPAT(xulam-bracket-meta)  xulam element metadata as [key=value]
- Accepts: `element DReg [symbol=DR, color=0xff8888, doc="TEXT"] {`,
  the element metadata form until 2026-12-10, with the same keys and
  checks as the @ form (`@symbol(DR) @color(..) @doc("..") element
  DReg {`); not both on one element.
- Why: @annotations (Liv 2026-12-10) replaced it, a token of its own
  that cannot collide with array suffixes; .xulam files outside the
  tree may still use the old form.
- Sites: physics/xulam/xulamc/parser.py Parser.element (the `if self.at("[")`) and
  Parser.meta_block.
- Can go: when Liv says no .xulam of theirs uses it any more.
- Tests: symbols_test (old form compiles, keeps its checks, refused
  alongside @).

### COMPAT(ewsnap10)  the cache policy's old name
- Accepts: `policy ewsnap10` and `--policy ewsnap10` (exact name only,
  no prefixes) as `bigsnap`, its name since 2026-12-15.
- Why: Liv renamed it so it abbreviates (`ewsnap` was a prefix of
  `ewsnap10`, which needed `ewsnap1`; now `b` will do); old command
  files and habits still say ewsnap10.  The C++ identifiers
  (CP_EWSNAP10, EWLattice10) keep the old name.
- Sites: srcs/host/python/EWD/machine_util.py (OLD_POLICY_NAMES,
  parse_policy), srcs/host/python/EWD/ewoverlay.py (EW_TILE_RADIUS).
- Can go: when Liv's command files and scripts say bigsnap.
- Tests: selftest 'policy: the old name ewsnap10 is still bigsnap'.

## Not concessions, but decided-against paths still in the code

(none now)

## Removed

- The LEGACY and ASYNC bolt APIs (2026-12-11, Liv: "tear out unused
  bolt firing logic").  Every bolt went through firePHASER + onPhases
  on the QB already; LEGACY was the blocking C++ shootPHASER (and
  Python's _settle_legacy, the `legacy` mock and banner, 3 selftest
  scenarios), taken only by a module without firePHASER; ASYNC
  (shootPHASER returning a nonce, phaserStatus) was a proposed API the
  C++ never had, kept alive only by the mock.  Gone from C++ (OurTLBs,
  QuietBox and the binding), Python (machine_bolts, machine_boot,
  machine_seams, sequencer, cmd_bolts), the mock (MFMX_MOCK_API) and
  the selftest.  A module without firePHASER is now refused at boot.
