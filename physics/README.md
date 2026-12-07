# physics/ -- bcp (Byte Code Physics): the toolchain and the phys

MFMx physics can be written as bytecode and run by the EWPs (the
machine: srcs/shared/include/BytePhys.h; the manual: BYTEPHYS.md here).
Everything that turns source into that bytecode lives in this directory,
apart from the C++ build, so it can grow without spreading through
srcs/.

## Words

- **bcp**: Byte Code Physics.  A **.bcp** file is one compiled physics:
  a pointer-free blob with a header (magic 'BCP1', ISA version, size,
  checksum) and its code and tables (BytePhys.h 'BCP', BYTEPHYS.md
  section 3).
- **phys** (say "fizz"): one complete physics, compiled together with
  its own type numbering, in physics/phys/NAME/.  "Try the dreg phys"
  means physics/phys/dreg/, which builds to dreg.bcp.
- **xulam** ("MFMx's ulam"; ulam-lite until 2026-11-28): the small
  ulam-like language and its compiler, physics/xulam/xulam.py.
  BYTEPHYS.md section 13.
- **bcpasm**: the bcp assembler, physics/bcpasm/bcpasm.py: .bp
  assembly to a .bcp and a C++ header.  BYTEPHYS.md section 7.

## Layout

    physics/
      README.md        this file
      BYTEPHYS.md      the manual (machine, assembly, xulam, results)
      build.py         builds every phys (or the named ones)
      physics.cmake    the cross build's hook (srcs/cross/CMakeLists.txt)
      xulam/xulam.py   .ulam -> .bp
      bcpasm/          bcpasm.py (.bp -> .bcp + header), benchgen.py
                       (writes the bench phys's .bp), hand/ (the old
                       hand-written FB1/FB4, reference only, not built)
      phys/NAME/       phys.cfg + sources, one directory per phys:
        bfb/           BFB1, BFB4 (types 7, 8); compiled into the EWP
        dreg/          DReg, Res (types 9, 10)
        tests/         test-only programs for bytephys_test
        bench/         the per-opcode microbenchmark (type 31)

## The border

- physics/ reads ONE thing from srcs/: BytePhys.h, the machine's spec
  (bcpasm parses the opcode and field numbers out of it; it stays the
  single source of truth).
- srcs/ takes only GENERATED OUTPUTS from physics/, never its sources:
  the C++ headers (BytePrograms.h, ByteBench.h, ...) on the include path
  of the targets that use them, and the .bcp files as runtime data for
  mfmxctl.
- Generated files are NEVER committed.  They live in build directories.
- The machine itself (BytePhys.h, ByteCache.h) stays in
  srcs/shared/include: the EWP and the host tests compile it.

## Building

`physics/build.py OUTDIR [--bcpdir DIR] [NAME...]` builds each phys
into OUTDIR/gen/NAME/*.bp (assembly), OUTDIR/include/HEADER and
BCPDIR/NAME.bcp (when its phys.cfg says bcp = yes; BCPDIR defaults to
OUTDIR/bin).  It rewrites a file only when its contents change.

- The cross build runs it (physics.cmake, target `physics`): outputs in
  build_cross/physics/, .bcp files in build_cross/bin/ beside ewp.bin.
  It reruns when a phys source, a tool or BytePhys.h changes; the EWP
  gets the include directory and depends on it.
- srcs/host/tools/tests/run_native_tests.sh runs it into its temporary
  directory first (test `physics_build`), for bytephys_test.
- `xulam.py --print F.ulam` and `bcpasm.py --list DIR` show one step.

phys.cfg is `key = value` lines (`#` comments): generator (xulam or
benchgen), first_type (xulam: the first element type number), header,
namespace (nested in MFM::BytePhys, or empty), bcp (yes or no).  To add
a phys: a new directory with a phys.cfg and its .ulam files, a
first_type clear of every other phys, and (if the host should draw it)
its types in BytePhys::isBytecodeType and the host renderers.

## Loading a phys at start

    python mfmxctl.py ... --physics dreg       # or, in a .cmd file,
    physics dreg                               # before 'start'

A bare name is NAME.bcp searched in the bindirs (the cross build's bin/;
under --mock, mfmxctl builds them into its temporary bin dir); anything
else is a path.  A loaded phys replaces the compiled-in bfb: types it
lacks are unknown that run (erased at their first event).  The bench
stays compiled in.

- The layout config (config/nu1012.dtoml) says which images take a
  physics: `physics = true` under [image.EWP].
- At 'start', before any code is sent, the host verifies the file with
  BytePhys::verifyBCP (the same check the EWP makes: header, checksum,
  tables, every instruction) and checks that it fits between the end of
  the image and the top of the L1 the images may use (0x120000).  A
  missing, refused or too-big file stops the run there.  The file's
  APPENDIX (names, colors, docs after the blob; BYTEPHYS.md section 3)
  stays on the host: only the blob goes to L1.
- `physics types [NAME|PATH]` (or `type`; any time, also after
  `start`) lists a phys's types from its .bcp file: number, atom symbol
  (xulam `[symbol=DR]`, '-' if none), name, and any color or doc.  No
  NAME: the chosen phys, else the compiled-in bfb (its bfb.bcp from the
  same build).  Bare `physics` shows the choice, its file, whether it
  is loaded yet, and the usage.  The command and its keywords
  abbreviate like every mfmxctl command and subcommand (`phy t dreg` =
  `physics types dreg`, `phy n` = `physics none`); phys names are
  values and never abbreviate (a name that is a keyword prefix goes as
  a path).
- The host writes the blob right after the image in L1, at the end of
  the bin file rounded up to 16.  With no physics chosen it writes four
  zero words there instead, so a blob left from an earlier run is never
  taken.  The bin file and the HostBlock are unchanged.
- The EWP looks at __hostblock_end rounded up to 16 (the same place), at
  its first event that needs bytecode.  A nonzero magic means a loaded
  blob: verify it again, once, and run it; zero means the compiled-in
  physics.  `.bv:TRIED:OPEN:BENCH:TYPES:LOADED:SUM.` reports which
  (LOADED 1 = from the host, SUM = the blob's checksum word); a refused
  blob logs BCPBAD and runs no bytecode.
