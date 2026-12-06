# MARKS AND RECORDS: one line format for people and programs

Status: section 1 describes what exists (read from the code
2026-12-06).  Sections 2-5 are the design Liv agreed 2026-12-06; BUILT
the same day for the first producer, SENSORS: Records.py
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
  srcs/**/*.{cpp,h,tcc,S}, sorted by path, numbered from 1 (0 = out of
  bounds).  GET_PATH_FROM_FILE_ID(fid) gives the path back.  IDS
  BELONG TO A BUILD: adding or removing a file renumbers every file
  after it in sort order.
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
  C++ does.  A file with no id (not in the build that is running, or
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

One producer at a time; the readable output stays until its readers
use the record.  DONE: SENSORS (machine_clock.sensors_sample, one
record per card per sample; runsum.cards reads them and still reads
the older `SENSORS:<secs>s <tag> bh0 k=v | bh1 ...` lines of runs made
before).  NEXT: the clock results (arcclk's `ARCCLK ...` line), the bolt
timeout summary and `status`.  A shared parser (Python, with tests)
and one writer per language; the mock selftest checks fields, not
strings.

Where records go: the misc/ logs (misc/mfmxctl-SENSORS.txt and so
on), which send-*.tgz carries.  console.txt in the tgz drops every
line starting with `{` (runsum.write_bundle), so a record that only
went to the console would not come back.
