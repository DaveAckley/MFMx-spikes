#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""xulam.py -- the xulam compiler ("MFMx's ulam", a small ulam-like
language; it was called ulam-lite until 2026-11-28): .xulam and
.bcpasm sources in, one phys out (NAME.phys, and a C++ header if asked).
(Until 2026-12-07 they were .ulam and .bp, and the phys NAME.bcp; xulam
has left ulam behind, a source's extension names the tool that reads
it, and NAME.phys is the phys itself, a BCP blob inside.)

This file is the command; the compiler is the package beside it,
xulamc/ (its __init__.py lists the modules: lexer, parser, check, gen,
driver ...; split out of this file 2026-12-11).  What others import
from here (compile_all, sources, CompileError, SRC_EXT, main) is
re-exported below.

A phys (physics/README.md) is compiled as a whole, like any compiler's
program: the .xulam sources given become one GENERATED .bcpasm per
quark and per element (aging.bcpasm, bfb1.bcpasm, ...), and bcpasm
assembles those, with any .bcpasm sources given, into NAME.phys.
Manual: physics/BYTEPHYS.md section 13.  `xulam.py --help` lists the options; @FILE reads more
arguments from FILE (the in-tree phys keep theirs in build.args).  A
relative source not in the current directory is looked for in each
-I DIR, then in the stdlib (common.STDLIB).  The mfmx wheel installs
this file and xulamc/ as the command `xulam` (physics/install.cmake).

The language (milestone 1):

  quark Aging {                        // a bundle of members
    Unsigned(32) fuse;
    Unsigned(32) age;
    Void older() { age++; }            // methods: self is a reference
  }
  @symbol(BF1)                         // annotations (optional)
  element BFB1 {                       // an atom type
    constant Unsigned cOLD = 21;
    Aging a;                           // members: Unsigned(n) (1..32),
                                       //   Unsigned (= 32), Bool, a quark
    Void behave() { ... }              // the event: runs on ew[0]
    Void kabam() { ... }               // more methods: Void, Unsigned,
    Unsigned f(Unsigned x) { ... }     //   Bool; params and locals
  }

Annotations (Liv 2026-12-10): @name is a token of its own, optionally
followed by (VALUE, ...) (names, numbers, strings), and any number of
them may come before any declaration.  Only an element's mean anything
yet: @symbol(DR) (1-3 chars, a letter or _ then letters, digits or _;
case matters; unique within the phys) names the type in the blob's
symbol table (BytePhys.h SYMBOLS); an element without one has a number
only.  @color(0xRRGGBB) and @doc("TEXT") go to the .phys file's
appendix, for host tools.  Any other annotation, or one anywhere else
(a quark, member, method, constant, typedef), is an error for now, so
a typo is never ignored.  The old form, [key=value, ...] after the
element's name, still compiles (docs/COMPAT.md xulam-bracket-meta).

Statements: { ... }, local declarations (Unsigned x = 3; Unsigned(4) n;
Bool b;), assignment (= += -= *= /= %=) on locals, self's members (a.age) and
window sites (ew[e] = self / ew[e] / TYPE.instanceof, the last a new
atom of that type, as in ulam; the bare ew[e] = TYPE went 2026-12-07),
if / else, while, for, break, continue, return, method calls.
Expressions: unsigned literals, constants, locals, self's members,
+ - * (saturating), / % (unsigned; by 0 faults), == != < <= > >=, && || ! (short-circuit), ++x --x
x++ x-- on an Unsigned local or member (as in ulam: ++x gives the new
value, x++ the old; alone as statements, both just step x), method
calls (arguments evaluated left to right), random.between(lo, hi),
random.oneIn(n), random.oddsOf(a, b), ew[e] is TYPE,
ew[e].isAccessible() (false for a site off the edge; as in ulam; `is
Inaccessible` until 2026-12-07).  A TYPE is an element, the built-in
Empty, or Self: the element being defined, as in ulam.

References (2026-12-10; BYTEPHYS.md sec 13): TYPE & r = MEMBER; (an
alias, no code), TYPE & r = (TYPE &) ew[i]; (the checked cast: another
atom), reference parameters (Void f(Aging & a), Unsigned(4) & n), and
quark methods, called as q.older() on a quark member or reference, with
q as their self.  Methods may share a name with different numbers of
parameters, as in ulam.  ulam's ColorUtils is a built-in quark of no
bits (`ColorUtils cu;` then cu.between(a, b, pct) ...;
xulamc/stdquarks.py).

Semantics follow the machine (BytePhys.h): values are u32; + and -
saturate; storing into Unsigned(n) (member or local) clamps to n bits;
Bool stores are 0 or 1.  A member named bare (a.age) is self's, i.e.
ew[0]'s.  behave() returning ends the event and commits the window.
Evaluation order: ew[dst] = src evaluates src first (as C++17 does).

Type numbers: like culam, the compiler assigns them, so a whole phys
is compiled at once.  Elements are numbered from the phys's first type
(--first-type; FIRST_TYPE, above the native types 0..6 of ewp
Physics.cpp, by default) in order of name, so bfb's BFB1 is 7 and
BFB4 is 8, and dreg's DReg is 9 and Res 10.  Adding an element can
renumber the ones sorting after it: seeding and timing by number (seed
3 8, .pt slots) follow the generated BP_TYPE_<NAME> values.  A phys
whose types start below FIRST_TYPE gets a warning (the EWP runs its
native types for those numbers, never the phys's code); -Werror makes
that, and any other warning, an error.

Usage:
  xulam.py [options] SOURCE...   (xulam.py --help)
  e.g.  xulam.py -o out --first-type 9 dreg.xulam res.xulam  -> out/dreg.phys
"""

import os
import sys

# The package xulamc/ beside this file, and bcpasm (physics/bcpasm in
# the tree; beside this file when installed, physics/install.cmake).
# Put on sys.path here: python -I (the build's way) adds neither.
HERE = os.path.dirname(os.path.abspath(__file__))
_TREE_BCPASM = os.path.join(HERE, "..", "bcpasm")
for _d in (_TREE_BCPASM if os.path.isdir(_TREE_BCPASM) else HERE, HERE):
    if _d not in sys.path:
        sys.path.insert(0, _d)

from xulamc.common import CompileError, FIRST_TYPE, STDLIB  # noqa: E402,F401
from xulamc.driver import compile_all, main, sources  # noqa: E402,F401
from xulamc.files import ASM_EXT, PHYS_EXT, SRC_EXT  # noqa: E402,F401

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
