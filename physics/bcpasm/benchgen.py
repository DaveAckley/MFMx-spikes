#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""benchgen.py -- the BytePhys per-opcode microbenchmark programs.

The bench phys (physics/phys/bench): benchgen.py DIR writes its .bcpasm
files (GENERATED, in a build directory; DIR ends up holding just the
current set: a stale generated file is removed, so a dropped pattern
never runs), and the xulam driver assembles
them (`xulam @physics/phys/bench/build.args DIR`) into ByteBench.h,
namespace BytePhys::Bench.  The
EWP runs them when an event lands on a Bench atom (type 7, one of the
EWP's internal types 0..15, `seed 3 7`; 31 until 2026-12-18):
ewp/src/Physics.cpp runBench, `.pb` marks, runsum.py's
'bytecode microbenchmark' section.  BYTEPHYS.md section 10.

Every program has the same frame: open a 6-slot frame, put the refs
the memory and class patterns use in locals 2..5 (a 12-byte POOL
atom value, a 12-byte ARENA one, self's WINDOW ref and its Word B;
XULAM VM 2, 2026-12-18), push two dummies (so over/swap have
operands), then loop PASSES times over a body of COPIES copies of one
PATTERN, with the loop counter on the operand stack:

        enter 0 6
        alloc pool 12 / storel 2
        alloc arena 12 / storel 3
        pushref Bench / storel 4
        pushclass Bench 16 / storel 5
        push 5
        push 6
        push PASSES
  loop: PATTERN x COPIES
        push 1 / sub / dup / jnz loop
        drop / drop / drop / halt1

`base` has an empty body, so (cycles - base cycles) / (insns - base
insns) is the mean cost of one instruction of the pattern.  Every
pattern leaves the operand stack as it found it.  `{n}` in a pattern
is a label unique to that copy, `{a}` and `{b}` are 2k and 2k + 1 in copy
k.

Usage:
  benchgen.py DIR        write the generated .bcpasm files into DIR
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

PASSES = 50
COPIES = 8
BENCH_TYPE = 7                  # ewp/src/Physics.cpp PHY_BENCH

# name (at most 7 chars: it rides in the .pb mark) -> pattern
PATTERNS = [
    ("base", []),
    ("jmp", ["jmp {n}", "{n}:"]),
    ("push8", ["push 7", "drop"]),
    ("push32", ["push 100000", "drop"]),
    ("dup", ["dup", "drop"]),
    ("over", ["over", "drop"]),
    ("swap", ["swap", "swap"]),
    ("add", ["push 0", "add"]),
    ("sub", ["push 0", "sub"]),
    ("eq", ["dup", "dup", "eq", "drop"]),
    ("lt", ["dup", "dup", "lt", "drop"]),
    ("jz", ["push 1", "jz loop"]),              # never taken
    ("jnz", ["push 1", "jnz {n}", "{n}:"]),     # always taken
    ("call", ["call f_ret"]),                   # call + ret
    ("enter", ["call f_enter"]),                # call + enter + ret
    ("loadl", ["loadl 0", "drop"]),
    ("storel", ["dup", "storel 1"]),
    ("getf", ["push 0", "getf stg0", "drop"]),
    ("setf", ["push 0", "push 3", "setf stg1"]),
    ("getm1", ["push 0", "getm Bench.c", "drop"]),      # one word
    ("getm2", ["push 0", "getm Bench.b", "drop"]),      # straddles
    ("setm1", ["push 0", "push 9", "setm Bench.c"]),
    ("setm2", ["push 0", "push 9", "setm Bench.b"]),
    ("copy", ["push 0", "push 0", "copy"]),             # site 0 to 0
    ("between", ["push 1", "push 10", "between", "drop"]),
    ("onein", ["push 2", "onein", "drop"]),
    # references (2026-12-10, slice 2): xulam's self accesses, self's
    # ref pushed as the compiler does (`pushref Bench`, a push32 of an
    # XURef since XULAM VM 2 slice b, 2026-12-18; a push8 of the type
    # before, so these timings now carry 3 more code bytes); compare
    # getm1/getm2/setm1
    ("getr1", ["pushref Bench", "getr Bench.c", "drop"]),
    ("getr2", ["pushref Bench", "getr Bench.b", "drop"]),
    ("setr1", ["pushref Bench", "push 9", "setr Bench.c"]),
    ("addr1", ["pushref Bench", "addr Bench.c 1"]),   # x++
    ("bind", ["push 0", "bind Bench.c", "drop"]),
    # Int slice 1 (2026-12-11): the EXT page's cost (compare sadd with
    # add, slt with lt: one more dispatch from L1), fit (one primary op;
    # the clamp it replaced was six), and Int fields (compare with
    # getr1/setr1/addr1, and those with 20261210-153315's, from before
    # getr/setr/addr learned the signed bit)
    ("sadd", ["push 0", "sadd"]),
    ("slt", ["dup", "dup", "slt", "drop"]),
    ("fit", ["fit 8"]),                         # the counter fits: kept
    ("fitss", ["fit 8 ss"]),
    ("getrs", ["pushref Bench", "getr Bench.s", "drop"]),
    ("setrs", ["pushref Bench", "push 9", "setr Bench.s"]),
    ("addrs", ["pushref Bench", "addr Bench.s 1"]),
    # XULAM VM 2 MEMORY LEVELS (slice f, 2026-12-18; XULAM PLAN.md):
    # the same member read and write through a WINDOW ref (the site,
    # hart B fast RAM), a POOL ref (the Machine, fast RAM) and an ARENA
    # ref (L1), each ref from a local; getri reads an IMAGE constant
    # (the .phys: L1 on the EWP, a push32 for its ref)
    ("getrw", ["loadl 4", "getr Bench.c", "drop"]),
    ("getrp", ["loadl 2", "getr Bench.c", "drop"]),
    ("getra", ["loadl 3", "getr Bench.c", "drop"]),
    ("setrw", ["loadl 4", "push 9", "setr Bench.c"]),
    ("setrp", ["loadl 2", "push 9", "setr Bench.c"]),
    ("setra", ["loadl 3", "push 9", "setr Bench.c"]),
    ("getri", ["pushdata k", "getr 0 32", "drop"]),
    # XULAM VM 2 classes (slice e): is, as, and a virtual call to a
    # function that only opens a frame for self (compare enter: call +
    # enter 0 2 + ret)
    ("is", ["loadl 4", "loadl 5", "is Bench", "drop"]),
    ("as", ["loadl 4", "loadl 5", "as Bench", "drop", "drop", "drop"]),
    ("vcall", ["loadl 4", "loadl 5", "vcall Bench vf 2"]),
    # the bitwise EXT ops (2027-01-01; compare sadd; or and xor cost what
    # and does): modmask is the mask by division that `and` replaces
    ("and", ["push 255", "and"]),               # the counter fits: kept
    ("modmask", ["push 256", "mod"]),
    ("shl", ["push 0", "shl"]),
    ("popcnt", ["dup", "popcount", "drop"]),
    # bcopy (2027-01-01): an atom's 96 bits from the arena to the pool
    # (compare copy; a long copy is what soak7's XCopy1 and XCopy3 time)
    ("bcopy", ["loadl 3", "loadl 2", "bcopy 96"]),
    # symmap (2027-01-01, BCP version 11): a site number under a symmetry,
    # by its table, and under symmetry 0, which returns at once
    ("symmap", ["push 7", "push 3", "symmap", "drop"]),
    ("symmap0", ["push 7", "push 0", "symmap", "drop"]),
    # sitenum (BCP version 13): the site at (1, 0)
    ("sitenum", ["push 1", "sitenum", "drop"]),
    # sitexy (BCP version 14), and setrl and getrl, as `getr` and `setr`
    ("sitexy", ["push 1", "sitexy", "drop"]),
    # the code cache's MISS (2027-01-01): 16 functions of 248 bytes in
    # turn, 4 KB through a 3 KB cache, so in the F column every call misses
    # (and some returns: the caller goes too).  L runs in place: F cyc - L
    # cyc, over the 800 calls, is about what a miss costs
    ("miss", ["call f_miss{a}", "call f_miss{b}"]),
]

GEN = "; GENERATED by physics/bcpasm/benchgen.py: edit that, not this."
EXT = ".bcpasm"                 # bcpasm.SRC_EXT
# what benchgen has ever generated: bench.EXT, bNN_NAME.EXT.
# COMPAT(bp-gen): also the .bp names of builds before 2026-12-07.
GENERATED = re.compile(r"(bench|b\d\d_\w+)\.(bcpasm|bp)$")


def decl_text():
    # members: a fast-path member (c, inside mStg[1]) and one that
    # straddles mStg[0]/mStg[1] (b); s, an Int field in what was padding
    # (Int slice 1); idx is mData0, runBench's counter
    return "\n".join([
        GEN,
        "",
        f"element Bench {BENCH_TYPE}",
        "  unsigned a 8          ; bits 0..7",
        "  unsigned b 32         ; bits 8..39 (straddles two words)",
        "  unsigned c 16         ; bits 40..55 (one word)",
        "  int s 8               ; bits 56..63 (an Int(8), one word)",
        "  unsigned idx 16       ; bits 64..79 = mData0 (runBench's)",
        "",
        "; the vcall pattern's class: one virtual function, in the",
        "; first program's file (every program has f_virt)",
        "class Bench",
        "  virtual vf b00_base.f_virt",
        "",
        "data k 32 100000        ; getri's IMAGE constant",
        ""])


def prog_text(name, pattern):
    lines = [GEN,
             f"; bench {name}: {COPIES} copies of the pattern per pass, "
             f"{PASSES} passes",
             "",
             "        enter 0 6",
             "        alloc pool 12",
             "        storel 2",
             "        alloc arena 12",
             "        storel 3",
             "        pushref Bench",
             "        storel 4",
             "        pushclass Bench 16",
             "        storel 5",
             "        push 5",
             "        push 6",
             f"        push {PASSES}",
             "loop:"]
    for k in range(COPIES):
        for p in pattern:
            s = p.format(n=f"n{k}", a=2 * k, b=2 * k + 1)
            lines.append(s if s.endswith(":") else "        " + s)
    lines += ["        push 1",
              "        sub",
              "        dup",
              "        jnz loop",
              "        drop",
              "        drop",
              "        drop",
              "        halt1",
              "f_ret:",
              "        ret",
              "f_enter:",
              "        enter 0 2",
              "        ret",
              "f_virt:",
              "        enter 2 2",
              "        ret"]
    if name == "miss":                  # a jump over 245 bytes of filler
        for k in range(2 * COPIES):
            lines += [f"f_miss{k}:", f"        jmp m{k}"] + \
                ["        push 100000"] * 49 + [f"m{k}:", "        ret"]
    lines += [""]
    return "\n".join(lines)


def texts():
    out = {"bench" + EXT: decl_text()}
    for i, (name, pat) in enumerate(PATTERNS):
        assert len(name) <= 7, name
        # zero-padded index first, so bcpasm's sorted order is this order
        out[f"b{i:02d}_{name}{EXT}"] = prog_text(name, pat)
    return out


def main(argv):
    if len(argv) != 1 or argv[0].startswith("-"):
        print(__doc__.split("Usage:")[1].strip())
        return 2
    os.makedirs(argv[0], exist_ok=True)
    want = texts()
    for name in os.listdir(argv[0]):    # stale generated files go
        if GENERATED.match(name) and name not in want:
            os.remove(os.path.join(argv[0], name))
    for name, text in want.items():
        path = os.path.join(argv[0], name)
        old = open(path).read() if os.path.exists(path) else None
        if old != text:                 # untouched: make sees no change
            with open(path, "w") as f:
                f.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
