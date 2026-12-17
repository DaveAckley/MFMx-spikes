# physics/ -- bcp (Byte Code Physics): the toolchain and the phys

MFMx physics can be written as bytecode and run by the EWPs (the
machine: srcs/shared/include/BytePhys.h; the manual: BYTEPHYS.md here).
Everything that turns source into that bytecode lives in this directory,
apart from the C++ build, so it can grow without spreading through
srcs/.

## Words

- **bcp**: Byte Code Physics, the format: a pointer-free blob with a
  header (magic 'BCP1', ISA version, size, checksum) and its code and
  tables (BytePhys.h 'BCP', BYTEPHYS.md section 3).
- **phys** (say "fizz"): one complete physics, compiled together with
  its own type numbering, in physics/phys/NAME/.  "Try the dreg phys"
  means physics/phys/dreg/, which builds to **dreg.phys**: the phys's
  file, a BCP blob (and its appendix).
- **xulam** ("MFMx's ulam"; ulam-lite until 2026-11-28): the small
  ulam-like language and its compiler, physics/xulam/xulam, which
  takes sources on the command line like any compiler and writes
  NAME.phys (section "Building" below).  BYTEPHYS.md section 13.
- **bcpasm**: the bcp assembler, physics/bcpasm/bcpasm.py: .bcpasm
  assembly to a .phys and a C++ header.  BYTEPHYS.md section 7.
- **The extensions**: a source's names the tool that reads it,
  `.xulam` (xulam source) and `.bcpasm` (bcp assembly, mostly xulam's
  own output); the product is `.phys`, the phys itself.  Until
  2026-12-07 they were `.ulam`, `.bp` and `.bcp`; xulam refuses the old
  source names, and mfmxctl's `physics NAME.bcp` says to type NAME.

## Layout

    physics/
      README.md        this file
      BYTEPHYS.md      the manual (machine, assembly, xulam, results)
      physics.cmake    the cross build's hook (srcs/cross/CMakeLists.txt)
      install.cmake    puts xulam into the mfmx wheel (the `xulam` command)
      xulam/xulam      the compiler's command: .xulam (and .bcpasm) ->
                       NAME.phys, header (xulam.py until 2026-12-11)
      xulam/xulamc/    the compiler (lexer, parser, check, gen, driver
                       ...; its __init__.py lists them; was all in
                       xulam.py until 2026-12-11)
      stdlib/          shared .xulam (aging.xulam), xulam's last search dir
      bcpasm/          bcpasm.py (.bcpasm -> .phys + header; xulam runs
                       it), benchgen.py (writes the bench phys's
                       .bcpasm), hand/
                       (the old hand-written FB1/FB4, reference only)
      phys/NAME/       build.args + sources, one directory per phys:
        bfb/           BFB1, BFB4 (types 7, 8); compiled into the EWP
        dreg/          DReg, Res (types 9, 10)
        mix/           Mixer (type 11) and quark Hue: blobs of color
                       that grow and blend, built on references;
                       MixerU (type 12), its Unsigned-step A/B twin
                       (casts into neighbors, quark methods; 2026-12-10)
        default/       bfb and dreg in one (types 7..10), sources shared;
                       what a run loads unless it chooses another (was
                       bfbdreg until 2026-12-09)
        tests/         test-only programs for bytephys_test
        bench/         the per-opcode microbenchmark (type 31)

## The border

- physics/ reads ONE thing from srcs/: BytePhys.h, the machine's spec
  (bcpasm parses the opcode and field numbers out of it; it stays the
  single source of truth).
- srcs/ takes only GENERATED OUTPUTS from physics/, never its sources:
  the C++ headers (BytePrograms.h, ByteBench.h, ...) on the include path
  of the targets that use them, and the .phys files as runtime data for
  mfmxctl.
- Generated files are NEVER committed.  They live in build directories.
- The machine itself (BytePhys.h, ByteCache.h) stays in
  srcs/shared/include: the EWP and the host tests compile it.

## Building

xulam is a compiler like any other: sources on the command line,
relative to the current directory, outputs into -o DIR (default `.`).
In the tree it is physics/xulam/xulam; `pip install .` (build_all.sh
does it) also installs it as the command `mfmx-xulam`, with its stdlib
and the instruction set it was built for, for xulam code developed
outside the MFMx tree.  (It was `xulam` until 2026-12-16; that name is
left to the compiler in the separate XULAM repository.  A Makefile
made by an older --init says `XULAM ?= xulam`: change it, or run
`make XULAM=mfmx-xulam`.)  The examples below say `xulam` for
either.

A new phys from a standing start (after ulam's --initialize):

    mkdir blinky && cd blinky && mfmx-xulam --init && make  # ./blinky.phys

`--init` writes build.args, MyElement.xulam (an element to edit: alone
it makes another in a random neighboring site, crowded it deletes
itself), a Makefile (`make` rebuilds when a source, build.args or any
file the last build read changes, via --depfile; `make clean`) and a
.gitignore (left alone if there is one).  It refuses, writing nothing,
in a directory that already has build.args, a Makefile, or any .xulam,
.bcpasm or .phys file.  Then `physics PATH/blinky.phys` in mfmxctl
before 'start': its build.args names MyElement the start element, so
autoseed seeds it.  Its --first-type line is commented out (the host
learns a phys's element numbers from the phys itself; Liv 2026-12-08),
unless `xulam --init --first-type N` asked for one.

- **The start element** (`--start ELEMENT`, in build.args): what a run
  of the phys seeds, autoseed and a `seed` with no TYPE, when mfmxctl's
  `decay` is not set.  It rides in the .phys file's appendix (`start
  N name=NAME`); `physics NAME` shows it (`...; start DR`), `elements`
  marks it `(start)`, and 'start' says what it seeds (`seeding type:
  DR = 9, dreg's start element`, or `decay DR`).  With neither decay
  nor a start element nothing autoseeds and `seed` needs a TYPE: the
  grid sits empty until a command seeds it (Liv 2026-12-07; there is
  no EWP default any more, which in run 20261207-031627 filled the grid
  with native FB4 while test10 sat unused).  So xulam warns about a
  phys without --start; `--no-start` says none on purpose (no warning).
  bfb: BFB1, dreg: DReg; default: none (--no-start, Liv 2026-12-09), so
  a run that chooses no phys still seeds nothing until told what.

    cd dreg; xulam --first-type 9 .                    # ./dreg.phys
    xulam -o out --name both ../bfb ../dreg aging.xulam
                                                       # one phys from two

- A SOURCE is a .xulam file (compiled), a .bcpasm file (assembled as
  is) or a directory (its .xulam and .bcpasm files).  The whole set is
  one phys:
  elements are numbered from --first-type (default 7) in order of NAME,
  so bfb + dreg gives BFB1 7, BFB4 8, DReg 9, Res 10.  A file given
  twice, or two sources making one .bcpasm, is an error.  Types below 7
  get a warning: 0..6 are the EWP's native types, which run instead
  (run 20261207-002824 seeded native FB4 that way).  -Werror makes
  warnings errors (nothing written, exit 1).
- The search path: a relative SOURCE not in the current directory is
  looked for in each -I DIR in order, then in the xulam stdlib
  (physics/stdlib in the tree, mfmx/xulam/stdlib installed;
  --no-stdlib drops it).  So `aging.xulam` names the stdlib's quark
  Aging unless an earlier one shadows it.  Sources are still named
  explicitly; nothing is pulled in just because a source mentions it.
- Outputs: NAME.phys (--name; by default the current directory's
  name, since a phys is a directory; --phys-dir DIR puts it elsewhere, --no-phys skips it) and, with
  --header FILE, a C++ header (--namespace NS inside MFM::BytePhys).
  -S DIR keeps the .bcpasm assembly; --depfile FILE writes a make-style
  dependency file (every file read); --outputs lists the output paths;
  --print shows the generated assembly instead.  Options never
  abbreviate.  `xulam --help` has them all.
- @FILE reads more arguments from FILE: shell-like words, `#` comments.
  Each in-tree phys keeps its arguments in phys/NAME/build.args, run
  from that directory: `cd physics/phys/dreg && xulam @build.args -o
  OUT`.  The bench phys's sources are generated: `benchgen.py GENDIR`
  (which also removes its own stale files there), then `xulam
  @build.args -o OUT GENDIR` in phys/bench.
- The cross build runs it per phys (physics.cmake, target `physics`):
  headers in build_cross/physics/include/, .phys files in
  build_cross/bin/ beside ewp.bin, the assembly in build_cross/physics/
  gen/NAME/.  A phys rebuilds when a file in its directory, a tool or
  BytePhys.h changes, or (CMake 3.20+, the depfile) anything else it
  read; only that phys rebuilds.  The EWP gets the include directory and
  depends on the target.
- The installed `mfmx-xulam` (physics/install.cmake; pyproject.toml
  [project.scripts]: mfmx.xulam.xulamc.driver:main) is
  mfmx/xulam/{xulamc/, bcpasm.py, BytePhys.h, stdlib/}: bcpasm reads the opcode numbers from the BytePhys.h beside
  it, so a .phys matches the build it came from; one built by an old
  wheel for a newer EWP is refused at `start` (verifyBCP).
- srcs/host/tools/tests/run_native_tests.sh builds the five in its
  temporary directory first (test `physics_build`), for bytephys_test;
  xulam_test checks the command itself, the search path, and the
  installed layout.  `bcpasm.py --list DIR` lists
  an image's code.

To add an in-tree phys: a new directory with its .xulam files and a
build.args (--name, --first-type clear of every other phys, --header,
--namespace, or --no-phys), a physics_phys(NAME) line in physics.cmake
and a build_phys line in run_native_tests.sh, and (if the host should
draw it) its types in BytePhys::isBytecodeType and the host renderers.

## Loading a phys at start

    python mfmxctl.py ... --physics dreg       # or, in a .cmd file,
    physics dreg                               # before 'start'
    physics default                            # the default: bfb + dreg
    physics none                               # the compiled-in bfb

With no choice a run loads `default` (Liv 2026-12-09: there is always
some physics, and the host draws with the same phys the EWPs run, its
getColor included).  `physics none` (or `--physics none`) still runs
the EWP's compiled-in bfb, drawn by the host's built-in colors.  A
layout with no physics image runs as before; a missing default.phys
stops the run at 'start', saying `physics none` is the way around it.

A bare name is NAME.phys in the current directory first (an
out-of-tree xulam project: `mfmxctl --physics MyProj` from inside it),
else searched in the bindirs (the cross build's bin/; under --mock,
mfmxctl builds them into its temporary bin dir); anything else is a
path (to a BCP blob, whatever its file is called).
A choice answers in one line: `physics: dreg (2 types from 9: DR Re),
loaded at 'start': PATH`.  A loaded phys replaces the compiled-in bfb:
types it lacks are unknown that run (erased at their first event).  The
bench stays compiled in.

- The layout config (config/default10.dtoml) says which images take a
  physics: `physics = true` under [image.EWP].
- At 'start', before any code is sent, the host verifies the file with
  BytePhys::verifyBCP (the same check the EWP makes: header, checksum,
  tables, every instruction) and checks that it fits between the end of
  the image and the top of the L1 the images may use (0x120000).  A
  missing, refused or too-big file stops the run there.  The file's
  APPENDIX (names, colors, docs after the blob; BYTEPHYS.md section 3)
  stays on the host: only the blob goes to L1.
- `elements [NAME|PATH]` (`physics types` until 2026-12-07; any time,
  also after `start`) lists a phys's element types from its .phys file:
  number, atom symbol (xulam `@symbol(DR)`; its number if none, since
  2026-12-17, was '-'), name, and any
  color or doc.  No NAME: the chosen phys (`default` unless chosen;
  with `physics none`, the compiled-in bfb as its bfb.phys from the same
  build).
- Bare `physics` shows the choice, its file, whether it is loaded yet,
  and the usage.  Its argument is only ever a value, a phys's name or
  path, which never abbreviates, so no keyword competes with a name
  (`physics n` chooses a phys named n); `none` is the one reserved
  word, exact.  The commands themselves abbreviate like every mfmxctl
  command (`phy dreg`, `ele dreg`).
- The host writes the blob right after the image in L1, at the end of
  the bin file rounded up to 16.  With `physics none` it writes four
  zero words there instead, so a blob left from an earlier run is never
  taken.  The bin file and the HostBlock are unchanged.
- The EWP looks at __hostblock_end rounded up to 16 (the same place), at
  its first event that needs bytecode.  A nonzero magic means a loaded
  blob: verify it again, once, and run it; zero means the compiled-in
  physics.  `.bv:TRIED:OPEN:BENCH:TYPES:LOADED:SUM.` reports which
  (LOADED 1 = from the host, SUM = the blob's checksum word); a refused
  blob logs BCPBAD and runs no bytecode.
