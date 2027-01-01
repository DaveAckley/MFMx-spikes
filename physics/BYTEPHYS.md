# BYTEPHYS -- reference manual for bcp, the physics bytecode (version 2 + xulam, SPIKE)

**SINCE 2026-12-17 (XULAM phase 3 slice g) THE MACHINE AND THE COMPILER
ARE XULAM'S**, a sibling checkout, ../XULAM (physics/README.md): the
machine is XULAM's src/vm/include/xulam/vm.h (namespace xulam::vm; it
was srcs/shared/include/BytePhys.h, the same file but for names), the
compiler XULAM's `xulam` (python -m xulamc; ulam 5 and more, sources
.xulam), whose language and docs are XULAM's (its README, docs/PLAN.md,
docs/MASTERPLAN.md).  This manual is MFMx's record: the machine's
design history, its measured cost on the EWPs, the EWP's and host's
sides.  Below, BytePhys.h means xulam/vm.h, and section 13 (the old
xulam dialect, its compiler physics/xulam and assembler
physics/bcpasm/bcpasm.py) is history: that compiler is at the tag
old-xulam (7ed810d).  SINCE 2026-12-18 (VM 2 slice f) THE MACHINE'S
SPEC IS XULAM'S docs/VM.md: sections 2-7 here moved there (what stays
is MFMx's side); trimming the rest is open (evodevo/OPEN_ISSUES.md).

A small, growing reference for BytePhys, the bytecode that MFMx physics
can be written in and run on the EWPs.  Version 0 is a spike ("pretend
bytecode"): just enough machine to run FB1 and FB4 and measure what
interpreting costs on a T6 baby core.  Version 1 adds declared element
and quark layouts, ulam-style (section 5), and saturating arithmetic;
version 2 adds local variables and calls with arguments (section 2).
FB1 and FB4 are now written in xulam ("MFMx's ulam", called ulam-lite
until 2026-11-28), a small ulam-like language that compiles to bcp
assembly (section 13).  The toolchain and every phys (one complete
compiled physics) live in physics/ (README.md there: words, layout,
the border with srcs/, building, loading).
This manual is meant to be fleshed out as the design grows; section
11 collects what is not decided yet.

Where things live:

| What | Where |
|------|-------|
| The machine (opcodes, fields, layouts, faults, interpreter) | XULAM src/vm/include/xulam/vm.h (was srcs/shared/include/BytePhys.h); its spec XULAM docs/VM.md |
| How to add an opcode | XULAM docs/VM.md section 9; MFMx's part, section 2-7 here |
| The phys: sources + build.args, one dir each (bfb, dreg, tests, bench) | physics/phys/NAME/ |
| xulam compiler (sources -> NAME.phys + C++ header; README.md "Building") | XULAM's (python -m xulamc; was physics/xulam/, tag old-xulam) |
| bcpasm assembler (.bcpasm -> .phys + C++ header) | XULAM src/xulamc/bcpasm.py (was physics/bcpasm/bcpasm.py) |
| benchgen (the bench phys's .bcpasm) | physics/bcpasm/benchgen.py |
| The hand-written version 1 programs (reference, not built) | physics/bcpasm/hand/*.bcpasm |
| Builds the in-tree phys with xulam (CMake; the native tests likewise) | physics/physics.cmake |
| Generated .bcpasm, headers (BytePrograms.h, ...) and .phys (NEVER committed) | build_cross/physics/, build_cross/bin/ |
| Native twins of the programs | srcs/shared/include/NativeFB.h |
| EWP glue (types 7, 8; timing marks) | srcs/cross/images/ewp/src/Physics.cpp |
| Host test (bytecode == native, faults) | srcs/host/tools/tests/bytephys_test.cpp |
| Results per step | sections 10 and 12 here; evodevo/CLOSED_ISSUES.md 'BytePhys spike' |
| Open items, next work | evodevo/OPEN_ISSUES.md |

BytePhys.h is the single source of truth: the assembler reads the opcode
and field numbers out of it, so this manual describes it and must follow
it, never the other way around.


## 1. Why bytecode

The tight limit for heavy physics is hart B's 8 KB fast RAM: the event
window (mFastEW) and the native stack both live there, and the stack
must stay there (moving it to L1 kills performance).  Compiled native
physics that recurses or uses big locals can overflow it with no warning.
A bytecode machine keeps its own stacks as fixed arrays, so physics
cannot grow the native stack, every stack access is checked, and a
program that misbehaves FAILs cleanly into the physics RecoverPoint
instead of corrupting the tile.  Bytecode is also small (FB1 is 129
bytes) and could someday be loaded per type from the host.  The main
hope for winning back speed is RICH primitives (section 11): one
instruction doing the work of a native loop.


## 2-7. The machine, its encoding, instructions, refs, faults, bcpasm

MOVED TO XULAM (2026-12-18, VM 2 slice f): the machine's spec is
XULAM's docs/VM.md (the machine and its limits, the engine interface,
code and chunks, every instruction and EXT op, refs and the POOL,
ARENA and IMAGE, classes and virtual calls, faults, the BCP blob,
changing the VM), and bcpasm's syntax is in XULAM's
src/xulamc/bcpasm.py.  These sections described VM 1 (16 operands, 8
calls, 32 locals, one-word refs with the type lowest); read them as
they were with `git show a831445:physics/BYTEPHYS.md`.  What stays
here is MFMx's side:

- THE EWP'S MACHINE: `Physics::mVM`, 1812 bytes in hart B fast RAM
  (932 before XULAM's BCP version 12: 252 local slots and 32 calls, were
  64 and 16)
  beside the event window (360 in VM 1), and the code cache
  `Physics::mCodeCache` (ByteCache.h: 3 KB, chunks packed
  in 64-byte units since 2027-01-01, before that one to each of 12
  slots of 256 B).  Hart B budget
  (Liv): ~2 KB stack reserve + ~3 KB cache + ~1 KB other; _BUD.ld.in
  fails the link under 2 KB of stack.  The ARENA is the top 64 KB (16
  until 2027-01-01) of
  the L1 phys room (Physics.cpp openImages; the host's T6Image keeps a
  phys out of it).  Each event gets BP_FUEL = 500,000 (10,000 until
  2027-01-01).
- THE EWP'S ENV (Physics.cpp EwpPhysEnv): random32 = createByMail,
  live = not INACCESSIBLE, emit kept until the event ends and then
  logged, `.em` marks, within a limit (Physics.cpp 'PRINTS'; the host's
  EWD/prints.py reads them; 1 KB of L1), fault FAILs into the physics RecoverPoint: the event is
  undone, the center erased, and the tile logs `.pf` (what failed)
  and `.pw` (file and line; each fault has its own FAIL line).
  Physics.cpp maps the VM's faults to MFM's failure codes (BF_CLASS
  and BF_AMBIGUOUS to BAD_VIRTUAL_CALL, BF_PURE to
  PURE_VIRTUAL_CALLED).
- COLORS, THE HOST'S SIDE (since 2026-12-08).  The host runs a
  type's getColor to draw each atom of it (srcs/host/include/
  ByteColor.h runColor, with a thread_local arena; HostColors.h).  Its
  order: getColor, else the appendix color, else its own colors (a
  bytecode type darkened, tintBytecode).  `colors N` sets the selector
  and repaints from the host's copy of the grid.  The EWP ignores the
  table.  getColor's color depends only on the atom and the selector
  (it runs on a copy of the atom, with no draws), so whole atom ->
  color is cached in ONE lock-free table every decoder thread shares,
  64K sets of 4 (8 MB; SharedColorTable.h, a sequence number per
  entry, chess-engine style; HostColors.h 'THE CACHE'): an atom runs
  once for the whole grid.  `colors` shows the calls, the hit rate,
  the runs split into cold, collision and raced, and ns per run; the
  shutdown writes them as a COLORS record (docs/MARKS.md sec 5),
  runsum's 'host getColor'.
- THE APPENDIX: a .phys file's text lines after the blob (VM.md
  section 8), host tools only; T6Image::attachPhysics and the mock
  send just the blob.  `elements [NAME|PATH]` (EWD/bcpfile.py) prints
  it with the symbol table: number, symbol (the number again for a
  type without one), name, color, doc.
- ADDING AN OPCODE, MFMx's part (after XULAM's, VM.md section 9):
  rebuild the phys (the cross build does; the native tests'
  physics_build too), a test in srcs/host/tools/tests/bytephys_test.cpp
  for each run-time check and each verify check, a timing pattern in
  physics/bcpasm/benchgen.py if one can loop without wrecking the
  window, and a run of run_native_tests.sh and a cross build
  (`__fastram_b_end` must leave 2 KB of hart B stack).  On the QB:
  `make` (scripts/build_all.sh), with ../XULAM fetched first.


## 8. An example: FB4

FB4 bumps a counter in the center atom, then copies the center onto all
40 neighbors.  Native (NativeFB.h):

```
ca.mStg[1]++;
for (sn = 1; sn <= 40; ++sn) atom(sn) = ca;
return true;
```

Hand-written bytecode (physics/bcpasm/hand/fb4.bcpasm, the version 1
program; section 13 shows what the compiler makes of the same FB4),
with its listing (member 2 is
`Aging.age`):

```
element BFB4 8
  Aging a

   0: 02 00     push 0         ; ( 0 )         site 0, for setm
   2: 02 00     push 0         ; ( 0 0 )       site 0, for getm
   4: 17 02 00  getm Aging.age ; ( 0 age )
   7: 02 01     push 1         ; ( 0 age 1 )
   9: 08        add            ; ( 0 age+1 )   saturating
  10: 18 02 00  setm Aging.age ; ( )           ca.age++
  13: 02 01     push 1         ; ( sn )        sn = 1
  15: 02 00 loop: push 0       ; ( sn 0 )
  17: 07        over           ; ( sn 0 sn )
  18: 13        copy           ; ( sn )        atom sn = atom 0
  19: 02 01     push 1
  21: 08        add            ; ( sn+1 )
  22: 04        dup
  23: 02 29     push 41
  25: 0b        lt             ; ( sn+1 flag )
  26: 0e 0f 00  jnz loop       ; ( sn+1 )      while sn+1 < 41
  29: 05        drop           ; ( )
  30: 01        halt1          ;               commit
```

31 bytes; 369 instructions per event (9 per neighbor).  FB1 (hand/fb1.bcpasm,
139 bytes) shows branches, random draws, the kabam loop, and members
named through the element (`BFB1.a.fuse`).

Native wraps `ca.mStg[1]++` at 2^32; bytecode saturates there.  The host
test checks the two are identical away from that limit and checks the
saturation on its own.


## 9. On the EWP

- **Bytecode physics types:** type 7 runs BFB1, type 8 runs BFB4, both
  compiled from physics/phys/bfb (section 13) and found through the
  BCP's type table (`entryFor(mBCP, type)`)
  (`PHY_BFB1`, `PHY_BFB4` in Physics.cpp; static_asserts tie them to the
  types the .bcpasm files declare).  They behave like native types 4 and 5
  (except that counters saturate).  Seed them with e.g. `seed 25 7`.
- **Loadable physics (2026-11-28):** the physics blob may come from the
  host instead of the image.  Images whose layout config says `physics
  = true` ([image.EWP] in config/default10.dtoml) get, at 'start', the
  chosen .phys file (mfmxctl `--physics NAME`, or `physics NAME` in a
  .cmd before `start`; NAME.phys in the bindirs, where the cross build
  puts every phys, or a path; `default` unless chosen, since 2026-12-09)
  or, with `physics none`, four zero words.
  The host verifies the
  file with verifyBCP and checks it fits (T6Image::attachPhysics; a bad
  file stops the run before any code is sent), then writes it at the
  end of the bin file rounded up to 16; the bin file and HostBlock are
  unchanged.  The EWP looks at `__hostblock_end` rounded up to 16 (room
  up to `__l1_image_limit`, 0x120000, less the top 64 KB, the VM's
  arena since XULAM VM 2 slice c): a nonzero magic is a loaded blob,
  opened (verified again) once; zero means the compiled-in BP_BCP.
  `.bv` LOADED = 1 and SUM = the blob's checksum say which ran.  The
  bench stays compiled in.  The bfb phys's bfb.phys is the same bytes
  as BP_BCP.  Details: physics/README.md.
- **On screen:** the host draws a bytecode type as a darker copy (5/8
  brightness) of its native twin's color.  `BytePhys::isBytecodeType`
  lists the bytecode types.
- **Timing:** every EWP logs `.pt:TYPE:EVENTS:TICKS:INSNS.` (hex): AI
  clock cycles spent in physics and bytecode instructions executed (0
  for native types).  Any type but Empty and Bench can be timed
  (since 2026-12-07; before, types 4, 5, 7, 8 only): 4 slots per EWP,
  each owned by the first type that needs a free one; a slot reports
  and is freed after 4096 events of its type, and every 32768 timed
  events all slots report what they have and are freed, so which
  types are timed follows the event mix.  With more than 4 types the
  event counts are a sample (cycles per event stay means).  `start`
  writes one ELEMENT record per type of the phys it runs, and
  runsum.txt's "physics timing" section names the types from them:
  cycles per event, and bytecode/native ratios when the phys's 7, 8
  are bfb's BF1, BF4.
- **The Env interface** (a template parameter, so the EWP and the host
  test run the same interpreter):
  - `P4Atom & atom(u32 sn)`: window site sn.
  - `u32 between(u32 lo, u32 hi)`.
  - `bool oneIn(u32 n)`.
  - `[[noreturn]] void fault(u32 f)`.


## 10. Measured cost (QB, 2026-11-26)

Runs 20261126-141643, -163422 and -165929, honest events, AI clock 800
MHz, means over all EWPs:

| Physics | Native cycles/event | Bytecode cycles/event | Ratio | Insns/event |
|---------|---------------------|-----------------------|-------|-------------|
| FB1 (4 / 7) | ~500 | ~2260 | 4.5x | ~30 |
| FB4 (5 / 8) | 3320 | 21886 | 6.6x | 369 |

That is about 50 cycles per bytecode instruction: slow for a switch
dispatch.  The likely cost is that the program bytes and the switch's
jump table sit in L1, not fast RAM (unmeasured).  No faults in any run.
These are version 0 numbers (getf/setf).  Version 1 (getm/setm, hand
written, run 20261127-011502, same mix): FB1 2955 cycles/event (native
529, 5.59x, 29.9 insns), FB4 23514 (native 3311, 7.10x, 369 insns).
So version 1 cost FB1 +31% and FB4 +7% for the same instruction
counts; this run cannot say how much is the getm/setm accesses (table
scan, 64-bit shifts) and how much a general slowdown of the bigger
interpreter loop.  No faults.

Compiled code + one-word fast path (run 20261127-015533, 35f19e5,
events shortcut): FB1 3167 cycles/event (native 480, 6.60x, 30.7
insns), FB4 33853 (native 3314, 10.22x, 494 insns).  Bytecode minus
native, per bytecode instruction, FB4: v0 50, v1 55, now 62 cycles; FB1:
v0 59, v1 83, now 88.  So the fast path bought nothing measurable: the
cost is not the u64 work but the interpreter itself, and it grows as the
interpreter grows (more opcodes, frames), even for instructions that
did not change.  The compiled code's 34% more instructions is the rest.
Not yet known where ~60 cycles per instruction go (instruction fetch
for a bigger loop? the switch? Machine state in memory instead of
registers?); a per-opcode microbenchmark on the QB would say.

Loop optimization (run 20261127-094705, 7e10820, events shortcut): FB4
24788 cycles/event (native 3266, 7.59x, 374 insns), FB1 3013 (native
473, 6.37x, 30.0 insns).  Per instruction FB4 58, FB1 85 cycles.

**Microbenchmark (2026-11-27, run 20261127-110936).**  `seed N 7` puts down
Bench atoms (type 7, PHY_BENCH, one of the EWP's internal types 0..15;
type 31 until 2026-12-18).  Each event on one runs the next of
38 programs (26 until 2026-12-10, when getr1, getr2, setr1, addr1 and
bind came; 31 until 2026-12-11, when Int slice 1's sadd, slt, fit,
fitss, getrs, setrs and addrs came, the last three on Bench.s, an
Int(8) in what was padding) written by physics/bcpasm/benchgen.py (the bench phys ->
ByteBench.h, BytePhys::Bench): open a frame, push
two dummies, then 50 passes of a body of 8 copies of one opcode
pattern, counter on the operand stack.  `base` has an empty body, so
(cycles - base) / (insns - base insns) is the cost of one pattern
instruction.  Each program runs twice per event: from its array in L1
(as real physics runs) and copied into a stack buffer (HB fast RAM).
The base event also times 64 native byte loads from each place.  After
4 rounds the atom erases itself.  Marks `.pb:NAME:V:TICKS:INSNS.` (V =
L, F, or N for a probe); runsum.py's 'bytecode microbenchmark' section
tabulates them.  bytephys_test checks every bench program commits,
touches only the center's state, and runs base + whole pattern copies.
SINCE 2026-12-18 (XULAM VM 2 slice f): 48 programs.  The frame is
`enter 0 6` and puts four refs in locals 2..5 (a 12-byte POOL value,
a 12-byte ARENA value, self's WINDOW ref, its Word B), so getrw,
getrp, getra (and setrw, setrp, setra) read (write) the same member
through a WINDOW, POOL and ARENA ref, the ref from a local each time:
the MEMORY LEVELS comparison (XULAM PLAN.md; fast RAM vs L1).  getri
reads an IMAGE constant; is, as and vcall time slice e's ops (vcall's
callee is `enter 2 2; ret`: compare enter).  The frame's extra setup
runs once per program, outside the loop, so base still cancels it.
First timed in 20261218-200209 (CLOSED_ISSUES 2026-12-18, the VM 2
gate): an ARENA (L1) access costs ~7-9 cycles over a POOL (fast RAM)
one, ~6%; VM 2's getr costs ~20 cycles more than VM 1's.

RESULT (about 62 runs per program and place; cycles per instruction,
code in L1 / in fast RAM): the cheapest ops cost 42-48 / 36-40 (swap,
over, dup, push8), jumps and pushes ~55 / ~45, so DISPATCH is ~40 of
them, and fetching code from L1 instead of fast RAM adds ~4 per code
byte (~10 per instruction).  The expensive ops, net of their pushes
and drops: getm ~175, setm ~215 (~275 straddling), copy ~150, between
and onein ~100, enter ~85, getf ~70.  Native byte loads: L1 6.6,
fast RAM 5.3 cycles (loop included).  Why dispatch is slow (Physics.cpp
built -Os, rv32 riscv32-tt-elf-g++): run() spills the fuel counter,
its limit and both jump-table addresses to the stack, so each dispatch
does 4 stack loads + 1 store, the pc < len and fuel checks, a table
load and `jr`; every handler then takes two more jumps (to a shared
`mv s1,s11`, then to the loop head): ~28 RV instructions, 4 of them
taken jumps, for a DUP.  For FB4 (374 insns): 40 copies ~6,000 cycles,
the other ~334 instructions ~17,000.

**New dispatch timed (run 20261127-141156, 6b7842d, events
shortcut; section 12 'Dispatch rework').**  About 50 runs per bench
program.  Cycles per instruction, code in L1 / in fast RAM (old run
110936 in parentheses, L1):

    swap 27.2 / 21.9 (41.9)    over 26.3 / 21.0 (45.5)
    dup 25.3 / 20.0 (47.0)     push8 27.3 / 19.9 (48.7)
    jmp 35.6 / 23.5 (55.2)     jz 31.6 / 23.9 (61.1)
    jnz 36.2 / 25.4 (60.4)     push32 32.8 / 24.4 (56.6)
    add 33.5 / 25.9 (54.1)     loadl 30.3 / 21.9 (53.3)
    storel 34.0 / 25.5 (57.7)  call 35.5 / 27.4 (58.6)
    enter 49.2 / 40.0 (67.8)   getf 33.2 / 25.4 (55.1)
    setf 41.0 / 30.9 (58.8)    getm1 57.1 / 47.0 (90.9)
    getm2 58.1 / 48.1 (106.0)  setm1 69.4 / 57.5 (105.5)
    setm2 73.7 / 61.8 (125.8)  copy 41.3 / 32.0 (84.5)
    between 46.7 / 39.2 (63.1) onein 41.7 / 35.1 (64.0)

So the cheapest instruction is ~25 cycles in L1 (was 42-48), ~20 in
fast RAM: the rework took ~20 cycles off every dispatch.  Net of their
pushes and drops: getm ~120 (was ~175), setm ~155-165 (~215-275),
copy ~70 (~150), between ~105, onein ~75.  Taken jumps cost ~10 more
in L1 than in fast RAM (the fetch restarts at the target).  Native
byte loads unchanged (L1 6.8, fast 5.3).  Real physics: FB1 bytecode
1975 cycles/event vs native 459 (4.30x; was 3013, 6.37x), FB4 14388 vs
3270 (4.40x; was 24788, 7.59x), i.e. 38.5 cycles per FB4 instruction
(was 66), and FB4 is now faster than the hand-written v0 (21886).
No `.pf`, all 8 seed batches grew, FB4 share 0.35 (native ahead, as
expected at 4.4x).  What is left of a dispatch: the opcode byte load
from L1 (~7), the kOps table load from L1 (~7) and the indirect jump;
putting the table (or a pre-translated program) in fast RAM would
attack the second.

**References timed (run 20261210-153315, 17694c7, 1350 MHz, events
shortcut; section 5.4).**  About 37 runs per bench program.  Cycles
per pattern instruction, code in L1 / in fast RAM, with the same run's
getm/setm beside them:

    getr1 41.6 / 33.1   getm1 58.0 / 49.0    (push 31, getr, drop)
    getr2 44.3 / 35.4   getm2 61.1 / 52.3    (straddles two words)
    setr1 56.9 / 46.5   setm1 74.6 / 64.4    (push, push 9, setr)
    addr1 78.1 / 67.6                        (push 31, addr: x++)
    bind  42.2 / 32.8                        (push 0, bind, drop)

Net of the push and drop (~23 each in L1): getr ~79 cycles (getm
~128), straddling ~87 (~137), setr ~125 (setm ~178), so a ref access
saves ~50 cycles.  A whole `x++` on self is push + addr, ~156 cycles,
where getm/setm took six instructions (~380).  bind, ~81 net with a
one-entry Layout, costs what getr does: getm's extra ~50 was not the
Layout scan but the rest of its path.  getr is still ~36 over getf
(~43 net): the type compare and the bit extraction.  Real physics,
bfb recompiled: FB1 1371 cycles/event, 22.9 insns (2.90x native 472;
about 1650-1760, 3.6-3.8x before), FB4 9309, 370.0 insns (2.84x
native 3280; 9442, 374 before).  FB1 gains most: few copies, many
member accesses, its `age++` and `fuse--` one addr each.  0 trouble
records, 0 bolt timeouts, no `.pf` in the log tail.  Stack high-water
880 bytes (headroom 2832).

**Int timed (run 20261211-035900, db27079, 1350 MHz; Int slice 1).**
About 50 runs per program, 38 programs.  L / F cycles per instruction:

```
    getr1 44.3 / 35.7   (41.6 / 33.1 in 20261210-153315)
    getr2 47.0 / 37.7   (44.3 / 35.4)
    setr1 56.6 / 45.2   (56.9 / 46.5)
    addr1 81.1 / 69.6   (78.1 / 67.6)
    getrs 48.3 / 39.7   setrs 59.6 / 51.2   addrs 90.9 / 79.7  (Int(8))
    fit   54.8 / 43.1   fitss 44.7 / 32.1
    base 32.5 / 19.7 (32.2 / 19.7), add 29.3 / 20.8 (28.9 / 20.6)
```

- The signed decode Int slice 1 put in getr/setr/addr (an AND, a
  branch) costs ~2-3 cycles per getr and addr, nothing on setr; the
  other ops moved under half a cycle.
- An Int field costs over its unsigned twin: getr +4, setr +3 / +6,
  addr +10 (the sign extension, the signed clamp).
- EXT: in that build ext ops counted as NO instruction (a stray
  `--used`, fixed after), so runsum's sadd and slt rows were wrong; per
  pattern copy instead, `push 0; sadd` took 89.5 / 66.4 cycles against
  `push 0; add`'s 58.5 / 41.6, and `dup dup slt drop` 128.2 / 95.8
  against lt's 105.6 / 79.5: an EXT op costs ~23-31 cycles in L1 and
  ~16-25 in fast RAM over its primary twin (the second dispatch, its
  table in L1).
- fit is one instruction of ~45-55 cycles where the clamp was six
  (~150).
- So the decode explains only part of mix's +157 cycles/event
  (20261211-031939 vs 20261211-014826): a Mixer event does perhaps a
  dozen getr/addr, ~30-40 cycles; EXT ops are rare there.  Not spread:
  the repeat, 20261211-041502, ran at 3764.  So mix now carries an A/B
  twin (2026-12-11): MixerU (type 12, Mu, with quark HueU) is Mixer
  with the Unsigned color step it had before Int, run beside Mixer in
  one build; testMixU checks they agree.


## 11. Open questions and wish list (to be fleshed out)

- **Rich primitives**, where the real win is: one instruction doing a
  native loop's work.  First candidate (Liv): "find a closest atom of
  type X, breaking ties uniformly at random", pushing its site number.
  Others: count atoms of a type in a radius, pick a random empty site,
  swap two sites, apply a symmetry (rotate or flip site numbers).
- **References** (Liv 2026-12-10; CLOSED_ISSUES 'XULAM REFERENCES',
  what is left and the design notes for later in DEFERRED_ISSUES
  'xulam references: what is left').  ulam's `Aging & rage =
  self.a;`, and through refs other atoms' members.  Slices 1 (aliases
  into self), 2 (bind/getr/setr/addr, the checked cast, runtime ref
  locals), 3 (ref parameters, quark methods) and 4 (local quarks,
  refs to locals, refl, ref return types) are BUILT: the machine in
  section 5.4, the language in section 13.  The design as it stands:
  - A ref is ONE u32, so it lives on the operand stack, in locals and
    in arguments like any value.  Its layout is in section
    5.4.  It was first sketched with the first bit lowest (so a sub-ref
    is `push OFF; add`); the type went lowest instead so self's ref is
    a push8.  Site 63 marks a ref to a local slot (slice 4, section
    5.4 'Local refs'); 41..62 are still free in the site field.
  - The per-access type check keeps getm's promise: after `ew[sn] =
    Empty.instanceof;` a ref into sn faults instead of reading the new
    atom's bits.  It costs a halfword load and a compare; the Layout
    scan (most of getm's ~120 cycles net) is paid once, at bind.
  - addr makes `x++`, `x--`, `x += k` one dispatch instead of four.
    Its off's top bit (off <= 79) marks a signed Int(n) field since
    Int slice 1 (section 5.4 'Int fields').
  - Self is no special case (Liv): its ref is a constant, `push TYPE`,
    then getr/setr/addr.  A spare width bit could later mean 'self, no
    ref on the stack' (the stack effect still fixed by the immediate),
    only if the microbenchmark says the push matters.
  - The checked cast `(BFB4 &) ew[sn]` is bind that faults (BF_TYPE)
    instead of making an invalid ref.  `as` can be written with `is`
    and the cast (two lookups the compiler could fuse later).
- **Types and fields** (version 1 started this, section 5): signed
  `int N` members (saturating needs signed arithmetic ops); ulam's
  voting multi-bit Bool; making atoms of a declared type (`new BFB1`,
  with parity); an `is` test that pushes a flag instead of faulting;
  element -> program dispatch from the declarations (Physics.cpp
  still switches on 7 and 8 by hand); the host reading members through
  the same Layout (census, colors).
- **Speed:** copy the running program into fast RAM; threaded dispatch;
  superinstructions (e.g. `getf` on site 0); measure where the 50
  cycles go.
- **Where programs come from:** one whole physics, compiled in or loaded
  at start (section 9); several to choose among at start, or one per
  type, later.
- **A verifier** at load time, for early error reports only (the run-time
  checks stay).
- **Host-side bytecode** to pick display colors per type: DONE
  2026-12-08 (getColor, section 3 'Colors').
- **Stack sizes:** 16 operands, 8 calls and 32 locals are guesses; real
  programs (and a compiler) will tell.
- **Versioning:** a program header with a version and the type it is
  for.


## 12. Change log

- **The wheel's command is `mfmx-xulam` (2026-12-16, Liv):** was
  `xulam`, a name now left to the compiler in the separate XULAM
  repository, so both can live in one environment.  The tree's
  physics/xulam/xulam, the language, the package (mfmx.xulam.xulamc)
  and the output are unchanged; `--init` Makefiles now say `XULAM ?=
  mfmx-xulam`, and --help names the command it was run as.

- **Atom & with a constant site takes no slot (2026-12-15):** `Atom &
  g = ew[8];` (a number or a named constant) is resolved in Check's
  reference pass: every use compiles as `ew[8]`, no storel or loadl;
  a site past 40 is refused.  In-tree phys byte-identical;
  tests/atomref.xulam's frame drops from 9 slots to 4.

- **Atom & (2026-12-15, S0 of the event storage plan):** `Atom & a =
  ew[i];` as in ulam, a site fixed at the binding: Check's reference
  pass lowers it to `Unsigned a = i;` and every use to `ew[a]`, so `a
  is T`, `(T &) a`, `ew[j] = a`, `a = ew[k] / self / T.instanceof` and
  `a.isAccessible()` use the existing whole-site ops (no bytecode or VM
  change).  `Atom` as a value is refused (it needs the arena, S1+).
  Every in-tree phys builds byte-identical (the tests phys shifts its
  type numbers: TAtomRef).  tests/atomref.xulam, bytephys_test,
  xulam_test.

- **Assignments as values (2026-12-15, Liv: "I wanted to do 'if
  (random.oddsOf(weight, sum += weight))'"):** `=` and `op=` are
  expressions, as in ulam (Parser.expr; AssignExpr, Check.t_assignx,
  Gen.v_assignx): the store, then the target read back, so the value
  is what it now holds; chains run right to left.  A statement keeps
  its old path, so every in-tree phys builds byte-identical (the tests
  phys shifts its type numbers: TAssignX sorts first).  Refused as a
  value: a site (`ew[i] = ...`), a whole quark or array, an array
  element with a computed index.  tests/assignx.xulam, bytephys_test.

- **Mix's color step in Int (2026-12-11, Liv: an Int experiment):**
  `Hue.step` is `Int d = (Int) random.between(0, 8) - 4; return
  (Unsigned(8)) ((Int) v + d);` (was Unsigned arithmetic with a test for
  going below 0), the same behavior, so a QB run exercises ssub, sadd
  and fit's signed modes on every nudge.  564 bytes (was 572).
- **Int, slice 2: value casts (2026-12-11, Liv):** `(Int) x`,
  `(Int(n)) x`, `(Unsigned(n)) x` of an Int, Unsigned or Bool,
  saturating as ulam's casts do, each at most one `fit`; `(Bool)` only
  of a Bool (ulam refuses numbers).  Slice 1's "needs a cast" refusals
  now have their cast.  Stores into locals, arguments and returns skip
  the clamp when the value's type already fits.  Compiler only: no
  machine change, no new opcode.  Tests: TInts' casts (bytephys_test),
  xulam_test 194.
- **Int, slice 1 (2026-12-11, Liv: "we need Int"):** xulam's `Int` and
  `Int(n)` (section 13 'Int'), with ulam's rules.  Machine: two primary
  opcodes, `fit` (42) and `ext` (43); `ext` opens the EXT page (section
  4; Liv: save the primary slots for specialized ops like window
  scans), where the signed, saturating `sadd ssub smul sdiv smod slt`
  live; the top bit of getr/setr/addr's OFF marks an Int field
  (section 5.4 'Int fields'), so Int members cost no opcode.  20
  primary slots stay free.  `fit` also replaces xulam's six-instruction
  clamp on every narrow Unsigned store into a local, argument or
  return (mix has none: 572 bytes, unchanged).  bcpasm: `int NAME BITS`, `fit W
  [MODE]`, the ext mnemonics, `sOFF`.  Tests: bytephys_test testInts
  (every op's edges, fit's modes, signed fields in atoms and slots,
  verify) and TInts (tests/ints.xulam); xulam_test 191.  Not yet run on
  the QB.
- **Mix uses a local Hue (2026-12-11, Liv: for the QB run):** a
  growing Mixer makes its child's hue in a local Hue (`Hue h = hue;`,
  then `h.nudge()` or `h.randomize()` through `refl`), copies itself,
  and stores the hue into the copy through the cast (`kid.hue = h;`,
  one setr of 24 bits) instead of calling the methods on the copy.
  Same behavior; 572 bytes (was 556).  testMix's growth case checks it.
- **getColor may write self (2026-12-11, Liv: "ulam hasn't got
  that"):** xulam no longer refuses a getColor that changes self's
  members (directly, through a reference, or in a quark method it
  calls).  On the host it always ran on a copy (ByteColor.h
  ColorEnv::mSelf), so the writes vanish and the color still depends
  only on (atom, selector), as the color cache needs.  `ew[...]` and
  random draws stay compile errors where xulam sees them; elsewhere
  the run stops (BF_SITE) and the atom gets its fallback color (Liv:
  fine).  Compiler only, no machine change.  Tests: TLocalRefs'
  getColor writes self and gives the same color twice (bytephys_test);
  xulam_test 178.
- **xulam references, slice 4 (2026-12-10, Liv):** local quarks (`Hue
  h;`, up to 32 bits, one slot, zeroed; `Hue h = self.hue;` copies the
  whole quark), whole-quark assignment (`self.hue = h;`, through a
  reference too), references to locals (`Hue & r = h;` and `Unsigned &
  r = x;` resolve at compile time like slice 1's; a local passed to a
  reference parameter, or as a local quark's method self, is a `refl`
  ref), and reference return types (`Hue & pick(...)`, `Unsigned(4) &
  count()`; never a ref to the method's own local; read through as a
  value, `m().member`, or held in `TYPE & r = m(...);`).  References
  as data members are refused for good (Liv).  One opcode, `refl`
  (41, section 5.4 'Local refs'); getr/setr/addr reach a local slot
  through site 63 at no cost to the window path.  A write to a local
  quark is no longer 'changes self's members' for getColor (and since
  2026-12-11 no write is: getColor runs on a copy, section 13).  Fixed
  on the way: `addr` through an `Unsigned(n) &` parameter put its D
  after the path's comment (no phys did it).  Tests: bytephys_test
  testLocalRefs (refl and its faults), TLocalRefs (refs.xulam);
  xulam_test 182.  Not yet run on the QB.
- **The mix phys (2026-12-10, Liv: the references milestone should be
  about refs):** physics/phys/mix, Mixer (type 11, Mx) and quark Hue,
  the first phys built on references: it grows by copying itself into
  an empty neighbor and changing the copy's hue through `(Mixer &)
  ew[n]`, and blends hues with a Mixer neighbor through
  `hue.blend(other.hue)` (a quark method whose reference parameter
  writes the neighbor); getColor is Hue's argb() (ColorUtils).  540
  bytes.  `physics mix`.  Tests: bytephys_test testMix (both branches,
  getColor, 3000 random events without a fault).  First QB run
  (2026-12-10, Liv): pretty colonies, but their centers went black:
  blend gave both atoms the rounded-down mean, losing 1 on every odd
  sum, and colony interiors blend nearly every event.  Now self gets
  the half rounded up and the neighbor the half rounded down, so a
  pair's total never changes (testMix checks odd sums).  With the fix
  (20261210-191139, 12fd5c8, 32 min at 1350 MHz, 20 seeds, a radius
  400 nuke at 15 min; Liv: no black centers, colors slowly fuzzier,
  fresh ones after the nuke): 5.2G Mixer events on 420 tiles, 3641
  cycles and 82.3 bytecode insns per event, 1.50 sAER_HD; the grid
  100% Mixer by 710 s and again by ~1376 s after the nuke; no physics
  failures (runsum `.pf`), 0 bolt timeouts, 0 trouble; hart B stack
  high water 816 bytes; code cache 0.41 misses per million events.
  Host getColor: 1.21G calls, 94.4% hits, 67.4M runs (67.2M of them
  collisions), 0.86 us a run, 58 s in all (~3% of a core): nearly
  every Mixer's hue differs, so ~2M distinct atoms meet a 256K-atom
  table (Grass, a few distinct atoms: < 0.001% misses).  Milestone:
  'First use of xulam references (physics mix) runs on QB'.
- **xulam references, slice 3 (2026-12-10, Liv):** reference
  parameters (`Aging & a`, `Unsigned(4) & n`, `ARGB & c`, `Self &
  s`) and quark methods, whose self is a reference (the hidden first
  argument, slot 0): `q.m(args)` on a quark member of self or of a
  reference, or a reference, into self or another atom.  Methods may
  share a name with different numbers of parameters (labels m_NAME_N).
  A quark's methods compile once, into its own .bcpasm, and only those
  something reaches; bcpasm calls across files (`call FILE.LABEL`),
  and a quark's file is no program.  ColorUtils is now a real built-in
  quark of no bits (replacing the rewrite into element copies).  No
  new opcode; the blob format is unchanged.  getColor's purity check
  follows calls into quark methods; writes through a reference count
  as changing self's members.  Tests: TQuarks; xulam_test (165).
  Section 13 'Reference parameters and quark methods'.
- **xulam references, slice 2 (2026-12-10, Liv):** four opcodes,
  bind (25, `cast` its checked form), getr, setr and addr (26..28),
  and a fault, BF_REF (16) (sections 4, 5.4, 6).  xulam reaches every
  member through them: self's members by `push TYPE; getr/setr PATH`
  (self's ref is its type number), `x++`, `x--`, `x += k` and `x -= k`
  (k up to 127, 128) by one addr, so compiled phys use no getm/setm and
  their Layout is empty.  New in the language: the checked cast `(TYPE
  &) ew[i]` (TYPE an element, Self or a quark), only as a reference's
  initializer, and runtime reference locals, `TYPE & r = (TYPE &)
  ew[i];` (plus `.member...` to a quark inside), through which `r.m`
  reads and writes another atom's members; a reference may name a
  member of one (an alias, as in slice 1).  bcpasm: bind/cast PATH
  (a bare element or quark names the whole), getr/setr PATH or OFF W,
  addr PATH D or OFF W D.  The microbenchmark gets getr1, getr2,
  setr1, addr1 and bind (31 programs).  Tests: bytephys_test testRefs
  (each opcode, saturation, every fault, verify) and TCasts,
  TCastFail; xulam_test (157).  On the QB in 20261210-153315
  (section 10 'References timed'): getr ~79 cycles net vs getm ~128,
  FB1 1371 cycles/event (2.90x native, was ~3.7x), FB4 9309 (2.84x).
  No casts ran there: no in-tree phys uses one yet.
- **xulam references, slice 1 (2026-12-10, Liv):** `TYPE & NAME =
  MEMBER;` names a member of self (a quark, an Unsigned(n), a Bool, an
  array; through another reference too) and compiles exactly as the
  member written out: no opcode, no cost (xulam_test compares the
  code).  `self.MEMBER` now means MEMBER everywhere, as in ulam.
  Runtime references (ew[i], the checked cast) and reference
  parameters are slices 2 and 3 (section 11).  Tests: TRefs,
  xulam_test's refusals.  Section 13 'References'.
- **xulam @annotations (2026-12-10, Liv):** `@name` is a token, with
  an optional `(VALUE, ...)`, before any declaration; element metadata
  is now `@symbol(DR) @color(N) @doc("T") element DReg {`, and the
  in-tree phys and `--init` use it.  The old `[key=value]` block still
  compiles (COMPAT(xulam-bracket-meta)).  Annotations elsewhere parse
  and are refused until they mean something.  The blob, the .bcpasm
  and the .phys are unchanged.  Tests: xulam_test, symbols_test.
  Section 13 'Annotations'.
- **xulam `*= /= %=` and ulam's ColorUtils (2026-12-08, Liv: do the
  xulam work):** x op= v is x = x op v on locals, members, array
  elements and for steps (a constant /= 0 or %= 0 is an error).
  ColorUtils is built in and used as in ulam (`ColorUtils cu;` as a
  member or local, no bits; cu.color(hex), cu.color(r, g, b),
  between, modify, brighter, dimmer): xulam has no quark methods yet,
  so each call compiles to a call of a method written in xulam
  (xulam.py COLORUTILS_SRC), added to the element only if used.
  Matches ColorUtils.ulam: between and modify truncate, brighter's
  100/70 saturates at 255 (ulam's narrowing Unsigned casts do),
  color(r, g, b) keeps the low 8 bits (ulam's Bits(8)).  Tests:
  TCompound and TColorUtils (every method, by behave and runColor,
  values worked by hand), xulam_test's refusals.

- **runsum shows the host's getColor (2026-12-08, Liv):** the
  shutdown writes a COLORS record from QuietBox colorStats (calls,
  hits, runs: cold, collision, raced; faults, us per run, s in runs);
  runsum's 'host getColor' section.  Selftest: the mock's fixed
  figures (MFMX_MOCK_COLORS=1) through the record and runsum.

- **ONE shared getColor table (2026-12-08, Liv: chess-engine style,
  if the fragile part is isolated and tested):** on a seeded all-hubs
  Grass run the per-thread caches made 28.3M runs, 27.2M collisions
  (direct-mapped, about 12% of ages share a slot) and 1.08M cold (each
  hub once per age).  Now SharedColorTable.h: 64K sets x 4 ways, 32-
  byte entries of four atomics, a per-entry sequence number (odd while
  written, reread after the payload), no locks, no fences; an atom
  runs once for the grid.  `colors` adds 'raced'.  Tests:
  colortable_test (single-threaded; 16 threads hammering 8 entries
  with 24 atoms and generation bumps, every color a fixed function of
  atom and generation: 0 wrong of 9.4M hits, 5.9M races caught; the
  same hammer with the reader's recheck removed got 33 wrong, so it
  can see a torn read) and colortable_tsan (ThreadSanitizer, under
  setarch -R).  HostColors' singleton is never destroyed now, and
  keeps every Phys it loaded (ASan's leak report on bytephys_test).

- **`colors` splits getColor's misses (2026-12-08, Liv: is it grass
  reaching new tiles?):** runs (cold N, collision M); a collision is a
  miss whose slot held another current atom.

- **--init leaves --first-type commented out (2026-12-08, Liv: why
  would a xulam programmer care?):** the host learns a phys's element
  numbers from the phys, so a new phys's build.args has `# --first-type
  7`; `xulam --init --first-type N` still writes it live.

- **The host caches getColor (2026-12-08, Liv: 'RAM to burn', Grass's
  getColor growing):** per decoder thread, a direct-mapped cache of
  64K whole atoms -> colors (about 1.3 MB a thread, 140 threads), emptied
  by a generation bump on any load, clear or selector change; counters
  (calls, hits, runs, run ns) in `colors`.  Test: bytephys_test runs
  HostColors itself (run, hit, new selector, appendix color, clear).

- **random.oddsOf(a, b) (2026-12-08, Liv):** ulam's/MFM's oddsOf, a
  Bool: between(0, b-1) < a, the same single draw as create(b) < a; no
  new opcode.  Arguments left to right (every call's, now said in
  section 13).  Test: tests/odds.xulam (TOdds) under lowest and highest
  draws.

- **\* / % (2026-12-08, Liv: 'we need * and /'):** opcodes mul (0x22,
  saturating), div (0x23), mod (0x24), unsigned, fault BF_DIVZERO
  (15; the EWP FAILs ZERO); OP_COUNT 37, so every .phys is rebuilt.
  xulam: `* / %` above `+ -`, a constant 0 divisor an error.  Tests:
  bytephys_test (ops, saturation, faults; TArrays getColor(4) blends
  with them), xulam_test 95.

- **super.getColor(s) (2026-12-08, Liv):** UrSelf's getColor, the
  declared color= (white without one), so a getColor can fall back to
  it; the inheritance road will keep the meaning (section 13).

- **Arrays, ARGB and getColor (2026-12-08, Liv's go-ahead):** opcodes
  getel/setel (0x20, 0x21; OP_COUNT 34) and fault BF_INDEX; BCP_VERSION
  3 (a type -> color function table at header word 56); Machine::run
  takes preloaded operands (nargs) and leaves mDepth.  xulam: 1-D
  arrays up to 32 bits, typedef, built-in ARGB, getColor with its
  purity check (section 13); bcpasm: `colorfunc`.  Host: ByteColor.h
  runs getColor, HostColors loads a phys's colors at attachPhysics, the
  renderer draws by getColor, else the appendix color, else its own;
  mfmxctl `colors N`.  Every .phys must be rebuilt (the version and
  OP_COUNT changed).  Tests: bytephys_test testArrays and TArrays
  (tests/arrays.xulam), xulam_test 89 checks.  Not yet on the QB.

- **Gen trusts Check (2026-12-07, restructure step 3):** every error
  in an element's code is now Check's (the behave() and method-name
  checks moved too); Gen makes only INTERNAL checks and reads the
  types Check stored (.typ) for calls, ++/-- and Bool stores.  Same
  output byte for byte, same messages.
- **xulam's type-check pass, roughed in (2026-12-07):** class Check
  runs on each element after parsing and before Gen: it resolves every
  name, stores each expression's type on its node (.typ) and reports
  the type errors (section 13 "Type rules"; new: Bool == Unsigned,
  ++/+= on a Bool, a Bool site number).  Gen still makes its own
  checks with the same messages and does not read .typ yet (step 3).
  Every in-tree phys compiles byte for byte as before.
- **xulam's syntax tree has named nodes (2026-12-07, Liv's go-ahead):**
  the parser builds dataclasses (Block, If, Assign, Bin, Call, Dot,
  Index, ...; xulam.py "AST") instead of positional tuples, and the
  code generator reads fields by name.  Step 1 of the restructure
  (step 2: a type-check pass).  No change in output: every in-tree
  phys, the --init template and 56 error cases compile byte for byte
  as before.
- **xulam is a compiler command (2026-12-06, Liv):** physics/build.py
  and the phys.cfg files are gone.  xulam.py takes .ulam, .bp and
  directory sources on the command line (relative to the current
  directory), -o DIR, --name, --first-type, --header, --namespace,
  --no-bcp, --bcp-dir, -S, --depfile, --outputs, @FILE; each in-tree
  phys keeps its arguments in phys/NAME/build.args.  physics.cmake
  builds each phys on its own (a depfile on CMake 3.20+).  The blobs
  and headers are byte for byte what build.py made (only the header's
  comment line changed).  Test: xulam_test.py.  Then the same day:
  the mfmx wheel installs it as the command `xulam` (physics/
  install.cmake: mfmx/xulam/ with bcpasm, a copy of BytePhys.h and the
  stdlib), and physics/stdlib/ holds shared sources, found through -I
  DIR and then the stdlib (aging.ulam moved there from bfb).  First
  user: the bfbdreg phys (bfb's and dreg's sources, not copies; types
  7..10, `physics bfbdreg`; renamed `default` 2026-12-09 and loaded
  unless a run chooses another).
- **Atom symbols and the appendix (2026-12-06, Liv's design):**
  BCP_VERSION 2: header word 52 (a reserved word before) points at a
  u32-per-type symbol table, checked by verifyBCP (BCP_BAD_SYMBOL);
  xulam's `[symbol=.., color=.., doc=".."]` block; the .bcp file gains
  a text appendix after the blob that the host strips; `physics types`.
  Section 3 'Atom symbols', section 13 'Element metadata'.  Tests:
  bytephys_test testSymbols, symbols_test.py.  A v1 .bcp is refused
  (rebuild: the cross build makes every .bcp).  Not yet run on the QB.

- **64 dispatch slots (2026-12-05, Liv, aed3cd1):** `OPS_SLOTS` 32 ->
  64: the opcode byte is masked to 6 bits, slots 32..63 fault
  BF_OPCODE, room for 32 more opcodes; mOps grows by 128 bytes of hart
  B fast RAM (the _BUD.ld.in stack check still guards the budget).
  bytephys_test's mask checks now cover both sizes.  xulam's generated
  header line now carries a UTC timestamp (3916d60).  Not yet run on
  the QB.

- **Dispatch rework (2026-11-27):** verify() checks a program once
  (opcodes, immediates, jump targets on instruction starts, fields,
  member ids, enter sizes, no running off the end; a call needs a next
  instruction); bcpasm's headers static_assert it for every program, so
  run() trusts its program and drops those per-instruction checks.
  Fuel is still counted per instruction but compared only at backward
  jumps and calls.  Dispatch is computed goto, each handler jumping to
  the next; run() is built optimize("O2") because the EWP's -Os merges
  all the dispatches into one shared jump (stateWord/putStateWord are
  always_inline for the same reason).  A SWAP went from ~28 RISC-V
  instructions with 4 taken jumps and 5 stack spills to 14 with one
  jump.  Timed on the QB in run 20261127-141156: cheapest ops 25
  cycles (was 42-48), FB4 14388 cycles/event (was 24788), section 10.
- **Dispatch table in fast RAM (2026-11-27, run 20261127-151122):**
  each dispatch is a dependent chain (opcode byte, then table entry,
  then jump), so L1's latency is paid in full, unlike the independent
  loads of the native probe (L1 6.8 vs fast 5.3).  Every MFMx image
  runs with the L0 data cache OFF (_BUD.S sets DisLowCash, CSR 0x7c0
  bit 3), so each L1 load is >= 8 cycles (ERISC_NOTES section 8)
  against 2 for fast RAM: both the opcode fetch and the table load
  paid that before this change.  run() now copies its
  kOps table (static, in L1) into the Machine (`mOps`, HB fast RAM)
  once, remembered by `mOpsFrom`, and indexes that; every dispatch in
  the EWP build is `sh2add; lw` off the Machine.  initB clears
  mOpsFrom (fast RAM is not zeroed at boot); host Machines are
  value-initialized.  Machine 228 -> 344 B; HB fast-RAM data ends at
  0x3e0, so ~7.2 KB stays for the stack.  The opcode bytes still come
  from L1 (a fast-RAM code cache is the next idea, OPEN_ISSUES).
  MEASURED (run 151122, de5a0a3, ~70 runs per bench program): about 6
  cycles off every instruction, as predicted from the latency (8+ vs 2).
  Cheapest ops in L1 20-22 cycles (dup 19.9, over 20.9, swap 21.8,
  push8 22.0; were 25-27), with code in fast RAM 13.5-15.6 (were 20-22);
  getm1 51.8 (57.1), setm1 63.7 (69.4), jmp 30.2 / 17.0.  FB1 bytecode
  1815 cycles/event, 3.98x native (was 1975, 4.30x); FB4 12199, 3.74x
  (was 14388, 4.40x), 32.6 cycles per FB4 instruction.  The opcode fetch
  is now the one L1 load left in every dispatch: code in fast RAM is
  worth another ~6-13 per instruction (the L/F columns).  FB4 share
  0.13-0.16 (native ahead).
- **Code cache in fast RAM (2026-11-27, run 20261127-200923):**
  ByteCache.h's CodeCache keeps the programs in use in fixed fast-RAM
  slots (EWP: Physics::mCodeCache, 4 x 256 bytes): use(p) returns p
  with mCode pointing at a copy, copied into the least recently used
  slot on a miss, or p itself if it is bigger than a slot (tooBig, runs
  from L1).  Keyed by the code pointer (the generated programs are
  static); a copy of a verified program needs no re-verification.  For
  flaky memory: each slot is re-copied from L1 every 4096 uses, and
  run() now masks each opcode byte to its 32-entry table (entries past
  OP_COUNT fault BF_OPCODE), one AND per instruction, so even a corrupt
  opcode cannot jump wild (a flip that stays below OP_COUNT runs
  another opcode: safety, not detection).  Bench programs run uncached
  (their L and F columns stay comparable).  Marks every 100,000 events
  per EWP: `.bc:HITS:MISSES:TOOBIG:REFRESHES:BYTES.` and the hart B
  stack `.sw:USED:HEADROOM.` (hex); runsum 'code cache and hart B
  stack'.  HB fast-RAM data now ends at 0x840 (~6 KB of stack).
  bytephys_test: cached runs identical to uncached, LRU, tooBig, the
  refresh repairing a corrupted copy, and the mask.  Next (OPEN_ISSUES):
  function-granular caching and calls across elements.
  MEASURED (run 200923, bebd68e): FB4 bytecode 9468 cycles/event, 2.89x
  native (was 12199, 3.74x; 25.3 cycles per instruction), FB1 1633,
  3.49x (was 1815, 3.98x).  Cache: 560.7M uses on 420 EWPs, 99.9999%
  hits (607 misses, ~1.4 per EWP: the first loads), 0 too big, 136,585
  refreshes (one per 4096 uses, as designed).  The mask costs ~1 cycle
  per instruction (bench L column: dup 19.9 -> 20.8, over 20.9 -> 21.8,
  push8 22.0 -> 23.0; F the same).  Hart B stack high-water max 1008
  bytes (median 816) of ~6 KB, headroom min 5072 bytes: room for a
  cache several times this size.  BUDGET (Liv, 2026-11-27): the stack
  will grow as more powerful bytecodes arrive, so plan hart B's 8 KB as
  ~2 KB stack reserve + ~3 KB code cache + ~1 KB other data, not
  around today's 1 KB high-water.
- **Images, function chunks, chunk cache (2026-11-27, run
  20261127-224448; Liv's 'hybrid'):** see section 3.  A whole
  physics is one image of functions cut into <= 256-byte chunks;
  jmp/jz/jnz take a u8 in-chunk offset, xjmp/xjz/xjnz (new, 1c-1e) a
  chunk and offset, call a function index; fuel is compared at backward
  jumps, every cross-chunk jump and calls.  verify(Image) checks the
  tables and every chunk (static_assert in each generated header).  The
  cache (ByteCache.h) now holds CHUNKS: 12 slots of 256 bytes (~3 KB),
  fully associative, most recently used slot tried first, LRU, refresh
  every 4096 hits; run() asks it only at entry, taken cross-chunk jumps,
  calls and returns.  `.bc:HITS:MISSES:SCANS:REFRESHES:BYTES.` (SCANS =
  hits outside the MRU slot; the third field was TOOBIG before).  The
  bench F column now runs through the cache (an untimed warm run first),
  so a `call` pattern includes a cache lookup each way.  The FB1+FB4
  image is 170 bytes in 3 chunks (FB1's kabam is its own function); the
  test physics has a function cut in two.  _BUD.ld.in now fails the link
  if hart B's fast-RAM data leaves under 2 KB for the stack (data ends at
  0x10b0 with the cache, ~3.8 KB of stack).  Next: if small functions
  waste slots, packed 64-byte units (allocator only); cross-element
  calls in ulam-lite.
  MEASURED (run 224448, 1b19246): FB4 9423 cycles/event, 2.88x native
  (was 9454); FB1 1695, 3.39x.  Cache 99.9997% hits (2118 misses on 420
  EWPs: first loads), 0.4% of hits outside the MRU slot, refreshes one
  per 4096 hits.  Stack high-water 880 bytes, headroom min 3040.  But a
  transfer costs: bench `call` (call + ret) ~278 cycles in fast RAM (was
  ~44 when whole programs were cached) and ~105 from L1 (was ~62), so
  ~117 cycles per transfer through the cache (call and ret alternate
  chunks: MRU miss, tag scan) and ~21 in place (the Image's tables are
  L1 loads); `enter` the same plus its own cost.  Open (OPEN_ISSUES):
  table pointers in locals, a second MRU try or a caller slot saved for
  RET.
- **physics/ gets its own top-level home (2026-11-28, Liv):** the
  toolchain and every phys moved out of scripts/ and srcs/ into
  physics/ (README.md there: words, layout, the border with srcs/).
  Renames: ulam-lite -> xulam (xulam/xulam.py), bpasm -> bcpasm
  (bcpasm/bcpasm.py), "set" -> phys (physics/phys/NAME/ + phys.cfg:
  generator, first_type, header, namespace, bcp).  physics/build.py
  builds every phys into a build directory; the cross build runs it
  (physics/physics.cmake: build_cross/physics/include for the EWP,
  NAME.bcp in build_cross/bin where mfmxctl finds it) and so does
  run_native_tests.sh (test physics_build).  Generated .bp, headers and
  .bcp are no longer committed, so the --check tests are gone.  The
  .bcp blobs build byte-identical to the committed ones they replace.
- **DReg and Res, a second physics (2026-11-28, host-tested,
  cross-built, not yet run):** scripts/ulamlite/dreg/{dreg,res}.ulam,
  the same steps and draws as native types 2 and 3 (a native swap with
  an empty site is a copy and an erase); bytephys_test compares 24000
  events site by site against a copy of the native code.  New opcode
  OP_NEW (0x1f, `new TYPE16`, ( sn -- )): a new atom of a type fixed at
  verify time (INACCESSIBLE refused); ulam-lite `ew[n] = Res;`, and `is
  Inaccessible`.  OP_COUNT is now 32 = OPS_SLOTS, so no masked byte
  faults BF_OPCODE any more (each runs some opcode; still never a wild
  jump).  Blobs record OP_COUNT, so the old ones are refused and every
  blob was regenerated (bfb.bcp checksum now 0xea8b444b).  ulamlite.py
  SETS carry a first type each (dreg from 9); bpasm builds the set into
  srcs/host/tools/ByteDReg.h and physics/dreg.bcp (208 bytes).  The host
  draws 9 and 10 as darker native DReg / Res (isBytecodeType 7..10).
  EWP image 144852 bytes (blob at 0x235e0).
- **Loadable physics, step 3 (2026-11-28, measured, run
  20261128-083650: every EWP ran the loaded blob, `.bv:1:0:0:2:1:
  7ed764ec`; timing as before, FB4 9403 cycles/event, FB1 1681, bench
  call 43.3 F):** the start-time load (section 9 'Loadable physics').  Host:
  the layout-config flag `physics = true`, mfmxctl `--physics` and the
  `physics` command (applied at `start`, Machine._apply_physics),
  T6Image::attachPhysics (reads, verifyBCP, fit check against
  L1_IMAGE_LIMIT) / attachNoPhysics (the empty marker), and
  CodeManager::deployPhysics writing the words after the code (multicast
  and unicast alike).  EWP: openImages takes the blob at
  `__hostblock_end` rounded to 16 if its magic is nonzero, else BP_BCP;
  `.bv` grew LOADED and SUM (runsum reads both forms); hart B data ends
  at 0x10e0.  bpasm.py also writes physics/bfb.bcp (and --check checks
  it).  Mock MFMx: attachPhysics checks the header only.
- **BCP blobs (2026-11-28, measured, runs 022755 and 030540):**
  Liv's start-time loadable physics, step 2: an image is one
  pointer-free blob (section 3), still compiled in (BP_BCP).
  verifyBCP(bytes, size) replaces verify(Image) (constexpr, byte reads);
  openBCP fills a BCPView (Image is gone; Program is (view, function));
  entryFor(view, type) replaces programFor.  bpasm.py packs the blob
  (pack_bcp) and emits BP_FUNC_<NAME>, BP_PROG_FUNCS, BP_PROG_NAMES.
  The EWP opens the physics and bench blobs once (mBCP, mBenchBCP in
  hart B fast RAM, +80 bytes: data ends at 0x10c0); `BCPBAD` mark if one
  fails.  RUN 20261128-014339 RAN NO BYTECODE: the open sat in initB,
  which nothing calls (since bb5c983); the cache and dispatch resets
  there never ran either, harmless because fast RAM is zero at reset
  and bind() empties the cache.  Now opened at the first event that
  needs it (f1e7905's late reopen proved the open itself works on the
  hardware: `.bv:0:0:1:0:0:2`).  MEASURED with that reopen (run
  20261128-022755): same as before the blobs: bench call 43.3 F / 50.6
  L, enter 49.5 / 58.6; getm1 46.3 / 56.5 (was 48.6 / 58.7: the
  Layout now sits in the view in fast RAM); FB4 9376 cycles/event
  (2.87x), FB1 1663 (3.60x); 1.13 cache misses per million events, 0
  scans.  bytephys_test: hand-made images are packed by a C++ packBCP,
  which must give bpasm's exact bytes for the physics; damage of every
  kind is refused (magic, version, opcode count, size, checksum, a
  misaligned or out-of-bounds table, reserved words, a member over 32
  bits or a ref past the ats, a type naming no function, a bad opcode
  under a fixed checksum, room too small, a misaligned blob).  FB1/FB4
  blob: 280 bytes (170 of code).
- **Cheaper cache hits (2026-11-28, host-tested, cross-built, not yet
  run):** Liv: no tuning for leaf calls, do as little as possible on a
  hit.  The resolver is now bind(img), once per run() (a different image
  empties the cache: one physics at a time, which one may be chosen at
  start), then chunk(c).  A HIT: mSlotOf[c & 63] names a slot and its
  u16 tag (the chunk number) confirms it: two byte loads, a compare,
  nothing written.  A stale hint (another chunk with the same low bits,
  or the slot reused) scans the 12 tags out of line and rewrites the
  hint; a chunk in no slot is a miss, copied into the next slot in turn
  (FIFO, since hits leave no use record).  The refresh is off the hit
  path: Physics re-copies one slot from L1 every 1024 events, between
  events (refreshOne, round robin), so each slot every ~12,000.  run()
  reads the image's tables through locals after entry (InPlace keeps
  mCode / mChunkStart from bind).  `.bc:MISSES:SCANS:REFRESHES:BYTES.`
  (no hit count); runsum prints misses and scans per million events.
  HB fast-RAM data ends at 0x1070.  bytephys_test: hint hits count
  nothing, a shared hint entry falls back to a scan, FIFO order,
  rebinding, refreshOne round robin and repair.
  MEASURED (run 20261128-003440, 954157f): bench `call` 43.3 cycles per
  insn F / 50.7 L (was 138.8 / 52.3), `enter` 49.5 / 59.3 (was 114.3 /
  58.5): code in fast RAM now beats L1 for calls, ~20 cycles per
  transfer above the old whole-program cache; the locals barely moved
  L.  Other patterns unchanged.  `.bc`: 1.75 misses per million
  events, 0 scans.  FB4 9436 cycles/event (2.88x), FB1 1764 (3.61x;
  FB1 has moved ~5% between runs).  Stack high-water 880, headroom
  3104 bytes.

- **Microbenchmark (2026-11-27):** Bench atoms (type 31) run 26
  per-opcode programs from benchgen.py, from L1 and from fast RAM, plus
  native load probes; `.pb` marks, runsum section (section 10).  bpasm
  emits BP_PROG_COUNT / BP_PROG_LIST / BP_PROG_NAMES for every set.
  Not yet run on the QB.

- **Loop optimization (2026-11-27):** rotated loops, for counters on the
  operand stack (with fallback to a slot), one-jump `if (c) break;` /
  `continue;`, constant conditions folded.  FB4 494 -> 374 instructions
  per event, FB1 141 -> 113 (test mix).  Not yet run on the QB.

- **ulam-lite tests (2026-11-27):** a test-only physics
  (scripts/ulamlite/tests, BytePhysTests.h) runs every compiler feature
  FB1/FB4 do not; it found one bug, now fixed: a local declared without
  an initializer inside a loop kept its last value instead of starting
  at 0 again.

- **Type numbers and fast path (2026-11-27):** ulamlite.py assigns
  element type numbers (from 7, by name; no more `= N`); bpasm emits a
  type -> program table and Physics.cpp dispatches every compiled type
  through it.  getBits/setBits take a one-word fast path (no u64) when
  a member sits inside one 32-bit word.  Not yet run on the QB.

- **ulam-lite milestone 1 (2026-11-27):** scripts/ulamlite/ulamlite.py
  compiles ulam-like source to bpasm (section 13).  FB1 and FB4 now
  come from bfb1.ulam / bfb4.ulam / aging.ulam (programs renamed
  BP_PROG_BFB1 / BP_PROG_BFB4); the hand-written .bp files moved to
  scripts/bytephys/hand/.  Host test: compiled code identical to native
  for 18,000 windows.  Cost: FB4 494 instructions per event (hand 369),
  FB1 mean 141 in the test mix (hand 112).  Not yet run on the QB.

- **Version 2 (2026-11-27):** frames.  Local slots (32, shared by all
  frames), `enter`/`loadl`/`storel` (opcodes 19-1b), call entries that
  save the caller's frame, faults 12-13; bpasm `func NAME args | locals`
  with named slots.  Host test: recursion that reads its own local after
  the recursive call, argument order, frame faults.  FB1/FB4 unchanged
  (no locals needed).  Not yet run on the QB.

- **Version 1 (2026-11-27):** declared layouts.  `quark` and `element`
  declarations in .bp source; getm/setm (opcodes 17, 18) by member id
  through a generated Layout, checked against the site's type (faults
  10, 11); add, sub and setm saturate.  FB1 and FB4 rewritten with an
  Aging quark (fuse, age) laid out like the native types' storage.
  Host test: identical to native away from 2^32, saturation, getBits /
  setBits against a bit model at every position and width.  Not yet
  run on the QB.

- **Version 0 (2026-11-26):** the spike.  23 opcodes, 4 fields, 9
  faults; FB1 and FB4 written by hand; proven identical to native on the
  host; timed on the QB (section 10).


## 13. xulam: compiling ulam-like source to bcp assembly

xulam ("MFMx's ulam"; ulam-lite until 2026-11-28) is the language and
`physics/xulam/xulam` its compiler (xulam.py until 2026-12-11; the
passes are in physics/xulam/xulamc/).  A phys (physics/phys/NAME/,
physics/README.md) is compiled as a whole: its *.xulam become GENERATED
.bcpasm files (one per quark, one per element, named after it in lower
case), which bcpasm then assembles into the phys's .phys and C++
header.  xulam (physics/xulam/xulam in the tree, `mfmx-xulam` from
the wheel since 2026-12-16) is the one command for both:
sources on the command line like any compiler, shared ones found
through -I DIR and the stdlib (physics/README.md "Building"); the cross
build and the native tests run it with each phys's build.args.  The
phys today: bfb (BFB1, BFB4; compiled into the EWP), tests
(bytephys_test only), dreg (DReg, Res; loaded with `physics dreg`) and
default (all four, no start element; loaded unless a run chooses
another, `physics none` for the compiled-in bfb; was bfbdreg until
2026-12-09).  Nothing
generated is committed, so nothing can go stale; `xulam --print
FILE.xulam` shows the assembly.  The extensions (since 2026-12-07,
.ulam and .bp before: xulam has left ulam behind) name the tool that
reads the file: `.xulam` for xulam, `.bcpasm` for bcpasm; xulam
refuses the old ones with the new name.

ulam's own grammar, the reference when xulam grows (follow it unless
there is a reason not to, and say so here): doc/grammar/grammar.txt in
the ULAM repository,
https://github.com/elenasa/ULAM/blob/master/doc/grammar/grammar.txt
(Liv's pick; the wiki's "Appendix B: Grammar" also has it).

The language is a small subset in ulam's spirit, grown as needed:

```
quark Aging {                       // physics/stdlib/aging.xulam
  Unsigned(32) fuse;
  Unsigned(32) age;
}

element BFB4 {                      // bfb4.xulam (type number assigned)
  Aging a;
  Void behave() {
    a.age++;                        // self's member (= ew[0]'s)
    for (Unsigned sn = 1; sn < 41; sn++)
      ew[sn] = self;                // MAX FB!
  }
}
```

**Declarations:** `quark NAME { members }`; `element NAME {
constants, members, methods }`.  Members are `Unsigned(n)` (1..32),
`Unsigned` (32), `Bool` (1 bit) or a quark; they pack as in section 5.
`constant Unsigned cNAME = 21;` is inlined.

**Annotations** (Liv 2026-12-10): `@name` is a token of its own (an
identifier right after `@`), optionally followed by `(VALUE, ...)`
with names, numbers or strings, and any number of them may come before
any declaration.  The `()` can be optional because no declaration
starts with `(`.  A metadata token of its own keeps metadata out of the
grammar's way: `[..]` collided with array suffixes on members, `(*
*)` would with a unary `*`, and `[[ ]]` with nested indexing.  Only an
element's annotations mean anything yet; one anywhere else (a quark,
member, method, constant, typedef) is refused, so a typo is never
silently ignored, and those places are ready for later uses (census
stats, getColor hints: DEFERRED_ISSUES.md).

**Element metadata** (2026-12-06, Liv; @ form 2026-12-10):
`@symbol(DR) @color(0xff8888) @doc("TEXT")` before `element DReg {`,
one value each.  `symbol` (1-3 chars, a letter or _ then letters,
digits or _; case matters; unique within the phys) goes into the blob's
symbol table, the only key that reaches L1 (section 3 'Atom symbols');
an element without one has a number only, with no default from its
name (unlike ulam's two letters).  `color` (a number) and `doc` (a
string) go to the .phys file's appendix.  Any other name, or one given
twice, is an error; names never abbreviate (`@sy(Fo)` is an error:
abbreviation is for mfmxctl words, not source, Liv 2026-12-06).  The
old form, `element DReg [symbol=DR, color=.., doc=".."] {`, still
compiles with the same checks (docs/COMPAT.md xulam-bracket-meta), but
not both forms on one element.
New keys go in META_KINDS (xulamc/common.py) and META_KEYS (bcpasm.py), which
writes them to the .bcpasm as `meta KEY VALUE` lines after the element
line.  Today: dreg's DReg and Res are DR and Re; bfb's BFB1 and BFB4 are
BF1 and BF4.  `elements` heads its columns `type sym element
name`, so a 4-char element name is not taken for a symbol.

**Type numbers:** as in culam, the compiler assigns them, which is why
a whole physics compiles at once (every `is TYPE` and every table then
agrees).  Elements are numbered from the phys's first type
(xulam's --first-type; 7 = `FIRST_TYPE`, above the native types 0..6,
which the EWP runs natively whatever a blob says, so xulam warns below
7, an error with -Werror) in order of name: BFB1 is 7, BFB4 is 8; dreg starts at 9, so DReg
is 9 and Res 10 and no two phys share a number.  Adding an element can
renumber the ones after it.  bcpasm turns the numbers into a table,
inside the BCP blob (type -> entry function; `BP_FIRST_TYPE` /
`BP_TYPE_COUNT` in BytePrograms.h), and the EWP runs any type it finds
there (entryFor) (Physics.cpp's
default case).  Some tests and command files still seed by number
(`seed 3 8`), so Physics.cpp static_asserts that BFB1 and BFB4 kept
7 and 8; a renumbering fails the build with a message saying so.
(`.pt` timing no longer depends on the numbers: since 2026-12-07 its
slots go to whatever types run.)

**Methods:** `Void behave()` is the event (entry, offset 0); returning
from it commits the window (halt1).  Other methods take Unsigned(n),
Bool, array and reference parameters (slice 3, below) and return
Void, Unsigned(n), Bool, an array or a reference (slice 4); they compile to
`func`-style frames (enter, loadl/storel) and `call`/`ret`.

**Statements:** blocks; locals (`Unsigned x = e;`, `Unsigned(4) n;`,
`Bool b;` -- zero if not initialized); `=`, `+=`, `-=`, `*=`, `/=`,
`%=` (the last three since 2026-12-08; x op= v is x = x op v) on
locals and self's members, also as VALUES since 2026-12-15 (as in
ulam: `random.oddsOf(w, sum += w)`, `a = b = 0`; the value is what x
then holds, clamped to its bits like `++x`; right to left; x is a
local, a member or an array element with a plain index, read back
after the store; tests/assignx.xulam); `ew[e] = self;`, `ew[e] = ew[f];`,
`ew[e] = TYPE.instanceof;` (a new atom of that type, OP_NEW, or an
erase for `Empty.instanceof`; as in ulam -- the bare `ew[e] = Empty;`
and `ew[e] = ELEMENT;` are refused since 2026-12-07, the message
giving the new form); if/else, while, for, break, continue, return;
calls; and any `++`/`--` below, whose value then goes unused.

**Atom &** (2026-12-15, S0 of DEFERRED_ISSUES 'EVENT STORAGE'), as in
ulam: `Atom & a = ew[i];` names a SITE, fixed at the binding (i is
read once; `Atom & h = a;` names the same site).  It is a local slot
holding the site number, and its uses compile to the whole-site ops:
`a is T`, `(T &) a` (the checked cast, so `T & t = (T &) a;`),
`ew[j] = a` (copy from a's site), `a = ew[k]`, `a = self`, `a =
T.instanceof` (writes a's site: copy, new, empty), `a.isAccessible()`.
No new opcode.  With a constant site (`Atom & g = ew[8];`, or a
named constant) there is no slot: every use is `ew[8]` written out,
as a reference to a member costs nothing.  Refused: any other use of a (a number, `a++`, `ew[a]`,
`a += ...`), an Atom parameter, and `Atom x = ...;`, an Atom as a VALUE
(a copy of an atom), which needs event storage (S1 on).
tests/atomref.xulam.

**References** (slice 1, 2026-12-10; section 11 has the whole design):
`Aging & rage = self.a;` then `rage.fuse++;`.  A reference is a local
naming a member of self, `TYPE & NAME = MEMBER;` (MEMBER, MEMBER.inner,
self.MEMBER, or another reference), and xulam resolves it: every use
in its scope compiles as the member written out, so it costs nothing.
As in ulam it must be initialized, its TYPE is exactly the member's
(typedefs resolved), it is never rebound (`NAME = v` writes the
member), and a local of the same name in an inner block hides it.
`self.MEMBER` is MEMBER everywhere, as in ulam (self.method() too).
Since slice 4 a reference may name a local of the same method too
(`Unsigned & r = x;`, `Hue & r = h;`, `Unsigned(8) & lo = h.lo;`),
resolved the same way; while it lives, an inner local may not take
that local's name (the reference's uses would reach the new one).

**Runtime references** (slice 2, 2026-12-10): another atom's members,
through the checked cast, as in ulam:

```
TRefs & t = (TRefs &) ew[1];        // BF_TYPE unless ew[1] is a TRefs
t.r0 = 1000;
t.nest.p.hi += 7;
TRPair & tp = t.nest.p;             // an alias through t (no code)
TRPair & q = ((TCasts &) ew[2]).pair;   // a ref to a quark inside
TRPair & qq = (TRPair &) ew[2];     // any element holding a TRPair
```

TYPE in `(TYPE &) ew[i]` is an element, Self, or a quark (then the atom
may be any element holding it once).  A cast is only a reference's
initializer, possibly followed by `.member...` down to a quark: the
reference is then a local slot holding the ref (section 5.4), made by
`cast` (plus `push OFF << 16; add` for a member inside), and `t.m` is
`loadl t; getr/setr/addr PATH`.  Every access rechecks the atom's
type, so a reference into a site that was emptied or overwritten
faults (BF_TYPE) rather than reading the new atom.  A reference may
name a member of a runtime reference (`tp` above): an alias, as in
slice 1.  Self's members compile the same way with self's ref, the
constant `push TYPE` (BFB4's `a.age++` is `push 8; addr BFB4.a.age
1`), and `x += k`, `x -= k` with a constant k up to 127 (128) are one
`addr`.  Not yet: a cast as a value anywhere else (`n = (A &)
ew[1];`), a runtime reference to an Unsigned or Bool (`Unsigned & x =
((A &) ew[1]).n;`: name it through a reference to the element), a
whole element as a value or assigned (`a = ...`; a whole quark is
fine since slice 4), a reference in a for's init, `as`.  getColor may
not cast (it sees only self).

**Reference parameters and quark methods** (slice 3, 2026-12-10):

```
quark TQCount {
  constant Unsigned cSTEP = 3;
  Unsigned(8) n;
  Void bump() { n += cSTEP; hit(); }  // self is a reference
  Unsigned get() { return n; }
  Unsigned get(Unsigned k) { return n * k; }   // overloaded by count
  Void addTo(Unsigned(8) & x) { x += n; }
}
element TQuarks {
  TQPair p;  Unsigned(8) total;
  Void behave() {
    p.a.bump();                       // a quark member's method
    p.b.addTo(total);                 // a reference argument
    TQuarks & o = (TQuarks &) ew[1];
    o.p.a.bump();                     // another atom's quark
    copyN(self, o);
  }
  Void copyN(Self & from, Self & to) { to.total = from.total; }
}
```

A parameter `TYPE & NAME` takes a reference: TYPE an element (Self),
a quark, Unsigned(n), Bool or an array (ARGB).  The argument is what
it refers to, of exactly that type: `self`, a member of self or of a
reference, a reference, or `(TYPE &) ew[i]` (plus `.member...`); since
slice 4 also a local or a local quark's member (a `refl` ref, below),
or what a reference-returning method returns.  The callee gets the ref in
a local slot: a quark or element one as for a runtime reference,
`Unsigned(4) & x` as the bits it names (`loadl x; getr 0 4`), so `x
= v`, `x++`, `x[1] = v` write the caller's member.  A self member's
ref is a constant (type | first bit << 16, one push).

A quark may have methods (and constants).  Their self is a
reference: the hidden first argument, local slot 0, so a member `n`
inside one is `loadl 0; getr TQCount.n`.  `q.m(args)` calls quark q's
method with q as its self, q a quark member of self or of a
reference, or a reference; inside a quark, `m(args)` (or
`self.m(args)`) is one of its own, on the same self.  A quark's
methods compile once, into its own .bcpasm (`tqcount.bcpasm`, no
program), and are called across files (bcpasm `call tqcount.m_bump`);
only the methods some element reaches are emitted.  Methods (of
elements too) may share a name if they take different numbers of
arguments, as in ulam; their labels are then m_NAME_N.  In a quark,
Self is the quark (`(Self &) ew[i]` casts to it); `is Self` and
`Self.instanceof` want an element.  getColor's rules (no `ew[...]`, no
random draws) follow its calls into quark methods.  Calling another
element's methods comes later.

**Local quarks and reference returns** (slice 4, 2026-12-10):

```
quark TLPair {
  Unsigned(8) lo;  Unsigned(8) hi;
  Void swap() { Unsigned t = lo; lo = hi; hi = t; }
  Unsigned(8) & larger() { if (lo > hi) return lo; return hi; }
}
element TLocalRefs {
  TLPair pair;  Unsigned(8) k;  TLPair other;
  TLPair & pick(Bool first) { if (first) return pair; return other; }
  Void add(Unsigned(8) & x, Unsigned d) { x += d; }
  Void behave() {
    TLPair p;                         // a local quark: one slot, zeroed
    p.lo = 250;  p.swap();            // its members; a method on it
    add(p.lo, 2);                     // a local's member by reference
    TLPair & rp = p;                  // a reference to a local
    pair = p;                         // a whole quark, into a member
    TLPair q = pair;                  // and out again
    Unsigned(8) & big = q.larger();   // a returned reference into q
    pick(false).lo++;                 // through a returned reference
  }
}
```

A local of a quark type holds the whole quark in one slot (at most 32
bits; bigger is refused), zeroed when declared, or a copy of a whole
quark of the same type (a member, a local, a reference, or what a
`TYPE &` method returns): `getr 0 W` through its ref, or a `loadl`.
A whole quark is assigned the same way (`pair = p;`, `r = p;` through
a reference r writes what r names; never `+=` and such).  A whole
quark is still no value in arithmetic, a comparison or a return.  Its
members (`p.lo`) and methods (`p.swap()`) go through `refl SLOT`, a ref
to the slot (section 5.4 'Local refs'); so does a local, or a local
quark's member, given to a reference parameter (`add(x, 5)`).  A
reference to a local inside its own method costs nothing (slice 1's
resolution).  A local of an element type (a whole atom) comes later.

A method may return a reference, `TYPE & NAME(...)`, TYPE as for a
reference parameter; `return` gives what a reference argument could
be (self, a member, a reference, a cast, a call) but never the
method's own local, which is gone once it returns (ulam's rule; the
machine faults BF_LOCAL if one escapes anyway).  The call's ref can
initialize a reference (`TYPE & r = m(...);`), be a reference argument
or another reference return, or name members (`m().lo`, `m().lo++`,
`m().swap()`); read as a value, a scalar one reads what it names
(`n = count() + 1;`), a whole quark is copied only into a quark (`Hue
h = m();`).  A method that falls off its end returns ref 0, which
faults BF_TYPE if used (it names an Empty at site 0, which the center
never is).

**Expressions:** unsigned literals (decimal, 0x), true/false,
constants, locals, self's members (`a.age`), `+ -` (saturating), `*`
(saturating), `/ %` (unsigned; by 0 faults, a constant 0 is an
error; since 2026-12-08, binding tighter than `+ -`, as in C),
`== != < <= > >=`, `&& || !` (short-circuit, so random draws happen
only when reached), `++x`, `--x`, `x++`, `x--` on an Unsigned local
or member (since 2026-12-07; as in ulam, `++x` is the new value and
`x++` the old, so `random.between(0, n++)` works; x steps as `x += 1`
would, saturating and clamped to its bits), method calls,
`random.between(lo, hi)`, `random.oneIn(n)`, `random.oddsOf(a, b)`
(true with odds a in b: MFM's create(b) < a, one draw; since
2026-12-08), `ew[e] is TYPE`, and
`ew[e].isAccessible()`, false for a site off the edge of the universe
(as in ulam; `is Inaccessible` until 2026-12-07, which made
Inaccessible a pseudo-type; it is now an ordinary name).

**Types in code:** a TYPE (`is`, `.instanceof`) is an element, `Empty`
(the built-in type 0), or `Self`, the element being defined (as in
ulam; since 2026-12-07).  No element or quark may be called Empty or
Self.  In a quark's methods Self is the quark (slice 3, below).

**Semantics:** every value is a u32 on the operand stack.  Storing into
an Unsigned(n) member or local clamps to n bits (members by setr and
addr, setm before 2026-12-10; locals and arguments by compiled code), Bool stores are 0 or 1.
`ew[dst] = src` evaluates src first (C++17 order), so draw order
matches native C++.  A call's arguments are evaluated left to right,
every call, built-ins too (Liv 2026-12-08).

**Type rules (since 2026-12-07; xulam's Check pass, xulamc/check.py, before any
code):** every expression has a type: Unsigned(n), or Bool for
comparisons, `!`, `&&`, `||`, `is`, `ew[i].isAccessible()`,
`random.oneIn(n)`, `true` and `false`.  As in ulam, `==` and `!=`
never compare a Bool with an Unsigned (`0 == random.oneIn(n)` is an
error: write `!random.oneIn(n)`), `++ -- += -=` change an Unsigned
only (`b++;` on a Bool is an error, as a statement too), and a site
number is an Unsigned.  Elsewhere a Bool still counts as 0 or 1 (`+`,
`-`, `<` ..., conditions, assignment, arguments, returns), as before:
ulam would want a cast, and xulam has none yet (Liv 2026-12-07: keep
it loose for now).

**Int** (Int slice 1, 2026-12-11; ulam's rules, read from its manual
and compiler): `Int` (32 bits) and `Int(n)`, 1 <= n <= 32, two's
complement, as members (bcpasm `int NAME BITS`), quark members,
locals, parameters, returns, references (`Int(6) & x`) and reference
returns; `constant Int c = -5;`.  Arithmetic SATURATES, as everywhere
in ulam: in the s32 range on the stack (`sadd ssub smul sdiv smod` on
the EXT page; `/` truncates toward 0, `%` has the dividend's sign),
and storing into an Int(n) clamps to its range (`fit n ss` for a local,
argument or return, setr/addr's signed field for a member).
- Unary minus, `-x`, takes an Int (as in ulam: an Unsigned is an
  error), saturating (`-INT_MIN` is INT_MAX); `-5` is an Int constant.
- A number is flexible, as ulam's are: it takes the other side's
  type, so `a + 1` is an Int for an Int a, and `u + 1` stays
  Unsigned.
- Signed wins: `+ - * / %` and the comparisons with an Int and an
  Unsigned operand are signed and an Int (`slt` for `<`); an
  Unsigned(32) operand is first saturated into the Int range (`fit 32
  us`: at most INT_MAX), so a huge one does not turn negative (ulam
  widens instead;
  xulam's values are 32 bits).  `x > 0` on an Int is a real signed
  test (the jnz shortcut is Unsigned only).
- An Int never mixes with a Bool.  Into an Int goes any Int
  (saturating), an Unsigned(m) narrower than it (always safe), or a
  number that fits; an Int never goes into an Unsigned, a Bool or an
  array, and an Unsigned(32) not into an Int(32): those want a cast
  (below).  Site numbers, array indexes and random's arguments are
  Unsigneds; arrays of Int come later.
- Value casts (Int slice 2), as in ulam: `(Int) x`, `(Int(n)) x`,
  `(Unsigned) x`, `(Unsigned(n)) x` of an Int, an Unsigned or a Bool (0
  or 1), SATURATING in the destination type: `(Unsigned) -3` is 0,
  `(Int(4)) 100` is 7, `(Int) 0xffffffff` is INT_MAX.  At most one
  `fit` (`fit n su`, `fit n us`, `fit n ss`, `fit n`), none when the
  value already fits.  `(Bool) b` only of a Bool: of a number it is an
  error, as in ulam (compare it: `x != 0`); a cast of an array is too.
  Casts bind like unary operators: `(Int) u * 2` is `((Int) u) * 2`.
  Typedef'd types (ARGB) do not cast yet.
- Since Int slice 2 a store into a local, argument or return skips its
  clamp when the value's type already fits (an Unsigned(8) member into
  an Unsigned(8) local, a cast to the same type).
- A narrow Int local passed by reference (`bump(c)`) may come back
  holding just its n bits, as the callee wrote them, so xulam reads
  such a local as `refl SLOT; getr s0 n` (sign-extending), never by
  loadl.
- Since Int slice 1 every narrow Unsigned store clamps with one `fit
  n` instead of six instructions (dup, push, lt, jnz, drop, push).

**Arrays (since 2026-12-08):** `Unsigned(8) c[4];`, `Bool f[8];` as
members, locals, parameters, returns and typedefs: 1-D, Unsigned(n) or
Bool elements, at most 32 bits in all, packed in one u32 (one member
of that many bits; getel/setel, section 4), element 0 the most
significant.  `a[i]` reads and `a[i] = v`, `a[i] += v` write (op=
wants a plain index: a number or a name); an element store
saturates.  A constant index past the end is an error, a run-time one
faults (BF_INDEX).  A whole array copies, compares (== !=) and
returns, and takes an Unsigned, so `ARGB c = 0xff336699;` (loose, as
Bools are); never a Bool, never another array type, never arithmetic.

**typedef** (since 2026-12-08), as in ulam: `typedef Unsigned(4)
Nibbles[4];` at the top level or in an element; every typedef is
global to the phys.  **ARGB** is built in, as ulam's UrSelf has it:
`typedef Unsigned(8) ARGB[4];`, c[0] alpha, c[1] red, c[2] green, c[3]
blue, so 0xAARRGGBB reads as one.

**getColor** (since 2026-12-08): `ARGB getColor(Unsigned selector) {
... }` in an element is how the host draws its atoms (section 3
'Colors'; mfmxctl `colors N` picks the selector).  On the host it runs
on a COPY of the atom, which is all it has (Liv 2026-12-11): it may
change self's members like any method, as in ulam, and the changes are
thrown away after the call.  It and everything it calls may not use
`ew[...]` or draw random numbers, which the host has not got (an error
names what and where); what xulam cannot see (a reference, later)
stops the call at run time instead (BF_SITE), and the atom gets its
fallback color.  behave() may call it like any method (its writes then
stick).  `super.getColor(s)`
is UrSelf's, as in ulam: the element's declared `color=` (alpha 0xff),
white if it declares none; xulam has no inheritance yet, so super is
always UrSelf and this is its only super call (a constant; the
selector is still evaluated).  Blends: `(a[1] * 3 + b[1]) / 4`, or
ColorUtils' between.

**ColorUtils** (since 2026-12-08): ulam's stdlib quark, built in and
used as in ulam: `ColorUtils cu;` as a member or a local (no bits),
then `cu.color(0xAARRGGBB)`, `cu.color(r, g, b)` (alpha 0xff, each the
low 8 bits), `cu.between(a, b, pctOfA)` (pct clamped to 100, alpha
a's), `cu.modify(c, pct)` (pct of the way to white), `cu.brighter(c)`
(x 100/70, saturating; black becomes 0xff030303) and `cu.dimmer(c)`
(x 70/100); brighter and dimmer set alpha 0xff.  Integer division
truncates, as in ColorUtils.ulam.  Since references' slice 3
(2026-12-10) it is a real quark of no bits, written in xulam (xulamc/stdquarks.py
COLORUTILS_SRC) and compiled like any other into colorutils.bcpasm,
with only the methods a phys calls; a local `ColorUtils cu;` is a
reference nothing reads.  (Until then each call was rewritten into a
copy in the element, and names starting `ColorUtils_` and `_cu_` were
xulam's; now ColorUtils is the only reserved name.)  Its pure code is
fine in getColor.

**Not yet:** `as`; calling another element's methods; Atom (whole
element) locals, event globals, transients and class ids (design notes
in DEFERRED_ISSUES 'xulam references: what is left'); quark-valued
parameters and returns (a reference
works); references as data members: never (Liv 2026-12-10); arrays of
Int; casts to typedef'd types; bit ops; arrays over 32 bits, arrays of quarks, arrays
in quarks' code; making atoms of a declared type; inheritance,
templates, virtual methods.

**Testing (since slice g, 2026-12-17):** FB1 and FB4, DReg and Res are
checked against native (bytephys_test).  The language is XULAM's to
test (its corpus, tests/xulam, its parity gate gate3); MFMx's
physics/phys/tests is now a small .xulam phys of only what MFMx's
machinery needs (a checked cast that faults, getColor and HostColors,
types with and without symbols, a function longer than a code-cache
chunk), in ByteTests.h.  BEFORE slice g, the old compiler was checked
by a separate TEST-ONLY phys,
`physics/phys/tests/*.xulam` (TMethods, TLoops, TLocals, TWindow,
TIncDec, TArrays: arrays, typedef, ARGB and getColor, run by behave
and by the host's runColor, TCompound: `*= /= %=`, TColorUtils: every
ColorUtils method, by behave and runColor,
TRefs: references into self, slice 1, TCasts and TCastFail: runtime
references and the checked cast, slice 2, TQuarks: quark methods,
overloads and reference parameters, into self and another atom,
slice 3, TLocalRefs: local quarks, references to locals and
reference return types, slice 4, TInts: Int(n) everywhere, Int slice
1,
TFallback: every way a stack counter falls back to a slot, and returns
from inside stack-counter loops), compiled with its own type numbers
and assembled into BytePhysTests.h (namespace
`BytePhys::Tests`), which only bytephys_test includes, so none of it
reaches the EWP.  Each test element computes into its own members and
the C++ test compares them with hand-computed values: value methods,
recursion, narrow and Bool parameters, returns and locals, while /
break / continue (inner loop only), `|| && !`, comparisons as values,
shadowing, a local re-zeroed on every pass of a loop, `is`, site
copies, and that short-circuited random draws are never drawn.
run_native_tests.sh builds every in-tree phys each time.

**Code quality:** close to hand-written.  The compiler tracks the
operand stack depth through every instruction it emits, and:
- **rotates loops**: the test sits at the bottom, so a pass costs one
  conditional jump instead of a test, a jump out and a jump back;
- **keeps simple for counters on the operand stack**: a `for` whose
  init declares an `Unsigned` counter and whose step only changes it
  keeps it on the stack, read with `dup` / `over`, dropped at the end
  (and before any `return` inside the loop).  If the body assigns the
  counter, declares a local of the same name, or reads it deeper than
  `over` reaches (e.g. an inner loop reading an outer counter), that
  loop is compiled again with the counter in a local slot;
- turns `if (c) break;` / `if (c) continue;` into one conditional jump,
  and drops tests of constant conditions (`while (true)`).

FB4 now runs 9 instructions per neighbor, 374 per event (hand-written
369; before these optimizations 494).  FB1 averages 113 in the test mix
(hand 112, before 141).
