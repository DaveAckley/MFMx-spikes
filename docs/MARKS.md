# MARKS AND RECORDS: one line format for people and programs

Status: section 1 describes what exists (read from the code
2026-12-06).  Sections 2-5 are the design Liv agreed 2026-12-06; BUILT
the same day, SENSORS first, then every misc/ log runsum reads (sec
5): Records.py
(srcs/host/python/EWD; tests scripts/records/records_test.py, run by
run_native_tests.sh), FileIDs.py from cmake/GenerateFileIDs.cmake, the
run's build/ copy, runsum's `cards` section.  WORKS ON THE QB:
20261206-122213 (03395cf): 16 SENSORS records all `{152:255 ...}`,
152 = machine_clock.py in the run's own build/FileIDs.py and line 255
its Records.record call; build/FileIDs.py came back in the tgz.

## 1. The mark line today

Every mark is one line, braces around it:

    {FID:LINE TIME DEV X,Y HART MESSAGE}

    {23:95 52420 0 2,3 hb .ck:0:320:3c0:320:546.}
    {157:691 1 5 168,158 ht ->} ZHD ... HALLO ...

- FID:LINE  the source file id and line that made the mark.  FID comes
  from the generated FileIDs.h (cmake/GenerateFileIDs.cmake): every
  srcs/**/*.{cpp,h,tcc,S,py}, numbered from 1 (0 = out of bounds):
  since 2026-12-07 the T6 files (srcs/cross, srcs/shared; not .py)
  first, ids 1..FILE_ID_T6_LAST (FileIDs.py T6_LAST), then the rest,
  each part sorted by path.  The build fails past 255 T6 files: their
  ids are the bits of the HB mark mute table (below).
  GET_PATH_FROM_FILE_ID(fid) gives the path back.  IDS BELONG TO A
  BUILD: adding or removing a file renumbers every file after it.
- TIME  on a tile mark, the host's tick base for that log block plus
  the mark's 16-bit tick count (XMark.cpp).  Host marks write `1`
  (makeMark: "time NYI").
- DEV  the chip (0-3) for a tile mark; 5 for a host mark.
- X,Y  the tile's NoC0 coordinates; for a host mark, the thread id's
  low and high bytes.
- HART  `h` + hart letter on a tile (hb, hn, ...); `ht` = host thread.
- MESSAGE  the rest, up to the closing brace.  Tagged tile marks
  (LOGPTAG, HBPTAG, Debug.h) read `.TAG:VALUE`, VALUE usually hex
  fields split by `:` and ended by `.` (`.ck:0:320:3c0:320:546.`).
  A `}` inside a tile message is printed as `_` (XMark.cpp).  Host
  marks from KTEEprintf end the braces with `->}` and put the text
  after them.

MUTING HB MARKS (since 2026-12-07, Liv): `hbmarks off FILE...` /
`hbmarks on FILE...|all` (mfmxctl) picks which T6 source files' HB
marks the tiles drop, before formatting them.  The table, one bit per
T6 file id (set = muted; bit 0 = ditto, keep the loaded table), rides
HOLD_AT_BIRTH and RUN_EVENTS as 8 words after their argument
(PHASER.h HB_MUTE_*, hbmute.py).  `start` writes the whole table with
HOLD_AT_BIRTH before it releases the T6s, and until NC has copied a
table every hart reads it from the PHASER block itself, so init marks
obey it too; later RUN_EVENTS send ditto, or the new table after a
change.  The tile's copy is in L1 (CrossUtils.cpp theHBMute, zeroed
at start = every file on); only NC sees bolts, so per-hart fast-RAM
copies would need every hart to refresh them, for a saving of a few
cycles on marks that are skipped anyway.  LOG marks are not affected
(they have logTagCheck and the HostFlags bits).

HB marks (HBPTAG and friends, the HostBlock ring) are written whole,
`{FID:LINE MILLIS CHIP X,Y hH TAG:VALUE} `, TIME being the tile's
low milliseconds.  At `start` (CodeManager::assertGoodMagic) each
tile's whole ring is appended to its tiles/atCXY.mfmk between
`---HostBlock ring at start: ...---` and `---HostBlock ring end---`
(since 2026-12-07; it was printed to the console, cut at 2000 chars).

Tile messages stay compact: they are packed into small rings on the
tiles, so they keep their terse `.tag:` form.  Section 2 is for host
producers, where bytes are cheap.

## 2. Records: a mark whose message is key=value

A RECORD is a mark line whose MESSAGE is a KIND word and then fields:

    {FID:LINE TIME DEV X,Y HART KIND key=value key=value ...}

    {149:255 1 5 2b,9f hp SENSORS tag="clock busy" t=15s chip=bh0 aiclk=1350MHz temp=41.2C power=71.0W vcore=812mV}
    {149:255 1 5 2b,9f hp SENSORS tag=start+30s t=46s chip=bh0 aiclk=1350MHz temp=44.1C power=59.0W vcore=812mV}
    {149:255 1 5 2b,9f hp SENSORS tag=tick t=346s chip=bh1 note="no sysfs readings"}

So one line serves both: people read it as it stands, programs split
it, and FID:LINE says where in the source it came from.

The rules:

- ONE RECORD = ONE LINE, ending in `}`.  No raw newlines anywhere.  A
  line without its closing `}` (a cut-off log tail) is incomplete and
  readers skip it.
- KIND is all capitals (SENSORS, BOLT, CLOCK, ...).  A line whose
  message does not start with a known KIND is not a record; readers
  skip it, so plain marks and records live in the same file.
- A FIELD is `key=value`, separated by single spaces.  Keys are
  lower case, [a-z0-9_].  Each KIND writes its keys in a fixed order,
  so lines of one kind line up in columns.
- A BARE VALUE runs to the next space.  It may not contain a space,
  `"`, `=`, `\` or `}`.  Examples: `bh0`, `start+30s`, `1350MHz`,
  `0x3edf`.
- A QUOTED VALUE is in double quotes and may contain spaces.  Inside
  it, write `\"` for a quote, `\\` for a backslash, `\n` for a newline
  and `\}` for a closing brace.  Nothing else is escaped.
- UNITS go on the number: `power=59W temp=44.1C vcore=812mV
  aiclk=1350MHz t=46.2s`.  Each key has ONE fixed unit (power is
  always W), so columns compare directly.  The parser knows the unit
  list and fails loudly on a unit it does not know.  A number without
  a unit is a plain count or id.
- COMMENT FIELDS are ordinary keys, by convention `note=` (what this
  line means) and `why=` (what caused it).  Readers ignore them
  unless they ask, so explanation can be added anywhere without
  breaking a reader.
- Adding a key is safe: old readers ignore keys they do not know.
  Removing or renaming one is a format change: grep the readers.
- A reader that NEEDS a key fails loudly when it is missing; it never
  turns a missing value into 0.
- Long lines are fine.  A record with a note may go past 80 columns;
  it is a log line, not source.

The HEADER says who wrote the line (DEV 5 = the host, X,Y = thread,
HART `hp` = host Python, `ht` = host C++); the BODY says what it is
about (`chip=bh0`).  TIME in the header stays as it is for now; a
record carries its own `t=` (seconds since mfmxctl started) when it
needs one.

## 3. File ids for Python

- The FileIDs generator also indexes srcs/**/*.py.  Both outputs list
  ALL source files, every language, with the same ids: FileIDs.h (C++,
  as today) and a new FileIDs.py (a dict of path -> id and its
  reverse), installed beside the module in mfmx/ like the arc tools.
  Paths have the same form in both (`/srcs/host/python/EWD/...`).
- Records.record() finds its caller's file and line (sys._getframe),
  maps the file to its id once per call site, and writes FID:LINE like
  C++ does.  Python has no macros (no __FILE__/__LINE__ at the call
  site), but frames are reflective: `up=N` names the frame N above the
  caller instead, so a helper that writes records for others names
  THEIR line.  Machine.rec(key, kind, ...) does exactly that (up=1):
  call it, and the record's FID:LINE is the line that called it.  A file with no id (not in the build that is running, or
  no FileIDs.py found: --mock) writes 0, the out-of-bounds id.
  Machine loads the table at startup (Records.fileids_beside the MFMx
  module; MFMX_FILEIDS overrides, the selftest uses it).
- Rebuilds (checked 2026-12-06 on a cross build): EDITING a .py
  rebuilds nothing.  ADDING or REMOVING any indexed file renumbers the
  ids and so rebuilds everything that includes FileIDs.h, as it always
  did for C++ files.

## 4. A copy of the id table in every run

Ids belong to a build, so each run keeps the table it was made with:

    MFMX-<date>-<time>/build/FileIDs.py

mfmxctl copies the installed FileIDs.py there at startup; runsum puts
build/ in send-*.tgz (a few KB).  Any later tool decodes FID:LINE
against the run's own copy, never against today's tree.  build/ is
also the place for any other facts about the build a run was made
with.

## 5. Moving over

DONE 2026-12-06: every misc/ log a program reads.  runsum reads the
records and still reads the old `KEY:text` lines of runs made before
(checked: the same sections as HEAD's runsum on 20261130-003637,
20261206-035735 and -122213).  Each KIND and its keys, in order:

    SENSORS   tag t chip aiclk(MHz) temp(C) power(W) vcore(mV) [note]
              (machine_clock.sensors_sample; one per card per sample)
    CLOCK     chip action ok result sent [mhz(MHz)] [fmax(MHz)] [mode]
              [fw] [note]   (machine_clock._arcclk: arcclk's ARCCLK
              result; the people lines above it stay as text)
    BOLT      event=fire  seq cmd [args] timeout(s)
              event=done  seq cmd [args] state secs(s)
              event=lamers seq chip onphase tlbis   (one per chip left
                          out by a timeout; tlbis like 1-3,7)
              event=dump  seq mode tiles dir
              event=slot  seq tile group row
    CYCLE     event=begin step scy [leader]
              event=done  step scy secs(s)
              event=frozen step scy why
              event=skip  step why
    NUKE      event=shoot scy x y r2   (the sequencer, as fired)
    SEED      type ok [x y] [why]    (why: the refusal, e.g. BadSeed@..)
    LIVEAER   t [tag=final] hubs [occupied] name pool avg_60s avg_300s
              start [events]   (figures as on the live line; `--` = no
              data yet; one avg_<tau>s per LiveAER.TAUS entry; events
              = committed events of every hub since boot, exact,
              decimal, since 2026-12-13)
    FEEDSTAT  window real dup maxgap(s) maxwrite(s) drop resync owed
              [kbps kbpsmax] [sendq(B) sendqmax(B)]   (owed in
              frames; kbps the encoded stream's mean over the window
              and kbpsmax its worst second, kbit/s, from the local .flv
              recording's growth sampled about once a second: ffmpeg's
              -progress cannot size a tee output; since 2026-12-09.
              sendq the mean and sendqmax the largest send queue of
              ffmpeg's established TCP sockets (the RTMP leg), bytes
              sent but not yet acknowledged, sampled with the size
              (tcpq.py); absent when no socket was seen: the backlog
              the tee's fifo hides from the pipe writes; same day.
              runsum's feed section adds them and a by-sixths trend)
    NOTCHPOINTS corner edge center   (points per kind, at `notch on`)
    NOTCH     t [scy] kind x y quad side before fill outside px py
              [owner]   (fractions 0..1)
    ELEMENT   type [sym] [name] [start=yes] phys   (machine_boot, at
              `start`: one per type of the phys the EWPs run; runsum
              names `.pt` types from them, since 2026-12-07)
    COLORS    t selector calls hits runs cold collision raced faults
              [perrun(us)] inruns(s)   (Machine.colors_record at
              shutdown: HostColors' getColor counters, QuietBox
              colorStats; none if no atom had a getColor; runsum's
              'host getColor', since 2026-12-08)
    CENSUS    t [tag=final] sites occupied types [scan(ms) scanmax(ms)]
              (census.py: the sites of each type over the host's grid
              copy, QuietBox census; types is TYPE:COUNT,... with Empty
              as 0; scan the last scan's cost, scanmax the worst; one a
              minute and
              a final one at shutdown; runsum's 'census', since
              2026-12-09)
    LINKFEC   tag t chip eth peer port retrain fecc fecu   (machine_seams
              .link_fec_records: one per live eth-seam link end, tag=up
              after bring-up, tag=down just before the seams go down;
              fecc/fecu the FEC corrected/uncorrected counts since the
              link trained; runsum's 'eth links', since 2026-12-11)
    TROUBLE   t what [fields] note   (Machine.trouble; runsum's trouble
              list, since 2026-12-07).  what= and its fields:
              open (the run's first record: this run writes TROUBLE,
                   so none after it means no trouble; not trouble)
              timeout  seq cmd chips   (a bolt timed out; chips left
                   tiles out)
              frozen   step scy        (the cycle froze)
              desync   hubs desynced   (hubs newly desynced; desynced
                   = all now)
              pipe     bytes           (ffmpeg's pipe broke; restarted)
              tick     (a periodic tick raised)
              command  (a command raised; a refused or unknown command
                   line is not trouble)
              link     (an eth-seam link came up only on its one smoke
                   retry; the note has what the first try saw: peer rx
                   seq, tx q2 status, port, retrain, heartbeat, fec)
              A new kind of trouble: a new what= in
              Machine.TROUBLE_WHATS, and a line here.  What no record
              can hold (FATAL, Aborted, a Traceback, a crash of
              another program) runsum still finds in the console
              (runsum.CRASH: `crash lines in the console`).

STAYS TEXT (nothing reads it but people): FFMPEG, KEYK, QB, PHYS,
LINKTIME, ZHD, NUKE QUEUED and the nuke command's answers, FEEDSTAT
pacer errors, arcclk's people lines in CLOCK.  Text and records share
a file freely: readers pick records by KIND.

The ARCCLK line arcclk prints is itself a record BODY (no header):
machine_clock.parse_arcclk reads it with Records.parse_body.

NEXT, if wanted: `status` (only people read it today); C++ host
producers (a writer beside makeMark).  The mock selftest checks
fields, not strings (scenario `records`).

Where records go: the misc/ logs, which send-*.tgz carries.  A misc
log that holds records is `.mfmk` (misc/mfmxctl-SENSORS.mfmk and so
on), so mfmx-log-jumpr-12.el opens it in its mode; its text lines
(`KEY:text`, e.g. CLOCK's arcclk lines) go to the same file.
Machine.MARK_KEYS lists those keys, and Machine.logrec refuses any
other.  Text-only logs stay `.txt`.  Runs before 2026-12-06 (2987e4a
and older) have .txt for everything; runsum and ptrace read either
(docs/COMPAT.md: COMPAT(misc-txt); the old KEY:text lines are
COMPAT(keytext)).
The bundle's tail of all.mfmk is all-tail.mfmk (was all.mfmk.tail).  console.txt in the tgz drops every
line starting with `{` (runsum.write_bundle), so a record that only
went to the console would not come back.


## What a phys prints: `.em` and `.ed` (2027-01-01)

`.em:TYPE:END:I:N:KIND:VALUE[:KIND:VALUE[:KIND:VALUE]].` (hex; LOG only, so
in tiles/ and all.mfmk): emits I.. of the N one event made, TYPE its element,
END 1 for an event that ended well, 0 for one that changed nothing, 2 for one
that failed.  KIND is XULAM's vm.h EmitWhat << 8 | bits.  `.ed:EVENTS.`: so
many events' prints were not logged since (each EWP may log 512 emits at once,
and gains one back every 1,024 events; Physics.cpp 'PRINTS').  Strings are
places in the .phys, so reading them takes that file.

EWD/prints.py reads both: on the console as they come (`[print] at1c6 S: ...`,
at most 6 events a second; `prints off` hides them), and in runsum's 'prints'.
