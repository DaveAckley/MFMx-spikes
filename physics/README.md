# physics/ -- bcp (Byte Code Physics): the phys MFMx runs

MFMx physics can be written in xulam, compiled to bytecode and run by
the EWPs.  Since 2026-12-17 (XULAM phase 3 slice g) the machine and the
compiler are XULAM's, a SIBLING CHECKOUT beside this tree, ../XULAM
($XULAM_DIR or -DXULAM_DIR=PATH to point elsewhere; Liv: revisited if
and when): the machine is XULAM's src/vm/include/xulam/vm.h (namespace
xulam::vm; it was MFMx's BytePhys.h, the same file but for names), the
compiler XULAM's `xulam` (python -m xulamc from XULAM's src/).  The
language and the machine are documented there (XULAM's README and
docs/); BYTEPHYS.md here is MFMx's record of the machine's history, its
measured cost and the EWP's side.  The configure output names the XULAM
a build uses, `-- XULAM: PATH (COMMIT)` (`-dirty` with uncommitted
changes; the commit at configure time).  The first configure caches
XULAM_DIR, so a later $XULAM_DIR changes nothing until `make nuke` or
-DXULAM_DIR.  The last MFMx with its own compiler
(the old xulam dialect, physics/xulam, physics/bcpasm/bcpasm.py) is
the tag old-xulam (7ed810d).

## Words

- **bcp**: Byte Code Physics, the format: a pointer-free blob with a
  header (magic 'BCP1', ISA version, size, checksum) and its code and
  tables (xulam/vm.h 'BCP'; XULAM docs/VM.md section 8).
- **phys** (say "fizz"): one complete physics, compiled together with
  its own type numbering, in physics/phys/NAME/.  "Try the dreg phys"
  means physics/phys/dreg/, which builds to **dreg.phys**: the phys's
  file, a BCP blob (and its appendix).
- **xulam**: the language (ulam 5 and a little more, a moving target)
  and its compiler, XULAM's.  Sources are `.xulam`; `.bcpasm` is bcp
  assembly; the product is `.phys`.

## Layout

    physics/
      README.md        this file
      BYTEPHYS.md      the machine's history and cost on MFMx, the EWP side
      physics.cmake    the cross build's hook (srcs/cross/CMakeLists.txt):
                       runs XULAM's xulam on each phys's build.args
      stdlib/          shared .xulam (Aging.xulam), found by class name
                       through `-I ../../stdlib` in a build.args
      bcpasm/          benchgen.py (writes the bench phys's .bcpasm),
                       hand/ (the old hand-written FB1/FB4, reference)
      phys/NAME/       build.args + sources, one directory per phys:
        bfb/           BFB1, BFB4 (types 16, 17); compiled into the EWP
        dreg/          DReg, Res (types 16, 17; 18, 19 in default)
        mix/           Mixer (type 16) and quark Hue: blobs of color
                       that grow and blend, built on references;
                       MixerU (type 17), its Unsigned-step A/B twin
        default/       bfb and dreg in one (types 16..19), sources shared;
                       what a run loads unless it chooses another
        tests/         test-only programs for bytephys_test (since slice
                       g only what MFMx's machinery needs: the language
                       is XULAM's to test)
        bench/         the per-opcode microbenchmark (Bench, type 7: an EWP internal type)
        soak5/         default's four (16..19) plus Wisp (20), the element
                       that runs XULAM phase 5's new things (Atom and
                       element values, as/is, Bool(n), Unary, IMAGE
                       constants; Wisp.xulam lists them), for the long
                       soak (config/experiment.cmd, 2026-12-19)
        soak6/         soak5's (16..20) plus XBits (21), which checks
                       XULAM's bitwise ops against arithmetic on every
                       event and faults on a wrong bit (2027-01-01)
        soak7/         default's (16..19) plus XVirt (23) and XStore (22),
                       which check XULAM's virtual calls and its
                       transients and arrays the same way, and XCopy1
                       and XCopy3 (20, 21), which time copying 2048 bits
                       (2027-01-01)
        soak8/         default's (16..19) plus XSym (20), which checks
                       XULAM's event window (coordinates, swap,
                       symmetries) and ClassUtils the same way; the whole
                       phys goes through a symmetry (2027-01-01)
        ancestor211/   Liv's Ancestor211 in ulam 5, its sources as they
                       were but for SPDX lines and a print
                       as a root splits: 63 elements (16..78), 197 KB of bytecode;
                       one S grows a diamond.  Uses stdlib/ulam5, the few
                       classes of ulam's library XULAM's own lacks
                       (2027-01-01)
        ancestor211u/  Ancestor211 as a unicellular creature: every
                       diamond grows, copies its loop and splits, for
                       good; a stuck one dies alone.  Three files of its
                       own, the rest found in ancestor211 (2027-01-01)
        vm2/           V2, W2 (types 16, 17), hand-written bcpasm that
                       runs XULAM VM 2's pool, atom values, IMAGE
                       constants, classes, vcall, is and as on the EWP
                       before the compiler emits them; spreaders that
                       grow differently only through a virtual call
                       (2026-12-18)

## The border

- srcs/ takes only GENERATED OUTPUTS from physics/, never its sources:
  the C++ headers (BytePrograms.h, ByteBench.h, ...; namespace
  xulam::vm) on the include path of the targets that use them, and the
  .phys files as runtime data for mfmxctl.
- Generated files are NEVER committed.  They live in build directories.
- The machine (xulam/vm.h, xulam/P4Atom.h) is XULAM's, on the include
  path of every MFMx target (srcs/shared/SharedDefinitions.cmake
  XULAM_INCLUDE_DIR); MFM::P4Atom IS xulam::P4Atom.  MFMx's own parts
  of it, the EWP's code cache (srcs/shared/include/ByteCache.h) and the
  host's getColor runner (srcs/host/include/ByteColor.h), are in
  namespace xulam::vm too.

## Building

The cross build runs XULAM's xulam per phys (physics.cmake, target
`physics`): `cd physics/phys/NAME && xulam @build.args -o OUT` (xulam
is `PYTHONPATH=XULAM/src python -m xulamc`).  Headers go to
build_cross/physics/include/, .phys files to build_cross/bin/ beside
ewp.bin, the assembly to build_cross/physics/gen/NAME/.  A phys
rebuilds when a file in its directory, the compiler, its library or
xulam/vm.h changes, or (CMake 3.20+, the depfile) anything else it
read; only that phys rebuilds.  The bench phys's sources are
generated: `benchgen.py GENDIR`, then `xulam @build.args -o OUT
GENDIR` in phys/bench.  The command's options (XULAM's driver.py,
`--help`): sources (.xulam, .bcpasm, directories), -I (classes found by
name), -o, --name, --start / --no-start, --header,
--namespace, --phys-dir, --no-phys, -S, --depfile, --outputs, -Werror,
@FILE.

- **The start element** (`--start ELEMENT`, in build.args): what a run
  of the phys seeds, autoseed and a `seed` with no TYPE, when mfmxctl's
  `decay` is not set.  It rides in the .phys file's appendix (`start
  N name=NAME`); `physics NAME` shows it, `elements` marks it
  `(start)`.  With neither decay nor a start element nothing autoseeds
  (Liv 2026-12-07), so xulam warns about a phys without --start;
  `--no-start` says none on purpose.  bfb: BFB1, dreg: DReg; default:
  none (Liv 2026-12-09).
- Elements are numbered from 16 in order of NAME, always (Liv
  2026-12-18: no --first-type; types 0..15 are the EWP's INTERNAL
  types, 0 Empty, 1 start, 2..6 natives, 7 Bench, 8..15 free, and
  one phys runs at a time): bfb gives BFB1 16, BFB4 17; dreg DReg
  16, Res 17; mix Mixer 16, MixerU 17; default (bfb + dreg) BFB1
  16, BFB4 17, DReg 18, Res 19.  Go by name or symbol
  (`seed 10 DR`, `elements`); a .bcpasm element below 7 gets a
  warning.  The host's fallback colors (no getColor) still assume
  default's numbers.
- srcs/host/tools/tests/run_native_tests.sh builds the phys in its
  temporary directory first (test `physics_build`), for bytephys_test.
- Out-of-tree phys: a directory with .xulam sources and a build.args,
  built there with `xulam @build.args`; `physics PATH/NAME.phys` in
  mfmxctl.  The `xulam` command comes with the mfmx wheel (`make`,
  i.e. build_all.sh, installs it in the venv beside `mfmxctl`; since
  2026-12-20): a launcher (srcs/host/python/xulam.py.in) that runs
  the compiler of the XULAM the build used (XULAM_DIR), so the phys
  matches the EWP image's VM.  Nothing else to install; do NOT also
  `pip install` XULAM into that venv (its own `xulam` script would
  fight the wheel's over venv/bin/xulam).  (The old `mfmx-xulam
  --init` scaffold went with the old compiler.)

To add an in-tree phys: a new directory with its .xulam files and a
build.args (--name, --start or --no-start, --header,
--namespace, or --no-phys), a physics_phys(NAME) line in physics.cmake
and a build_phys line in run_native_tests.sh, and (if the host should
draw it) its types in xulam::vm::isBytecodeType and the host renderers.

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
  xulam::vm::verifyBCP (the same check the EWP makes: header, checksum,
  tables, every instruction) and checks that it fits between the end of
  the image and the top of the L1 the images may use (0x120000).  A
  missing, refused or too-big file stops the run there.  The file's
  APPENDIX (names, colors, docs after the blob; XULAM docs/VM.md sec 8)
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
