# SPDX-License-Identifier: GPL-3.0-or-later
"""Paths, limits, the error type and the source-level tables every pass
shares."""
import os
import re

# this package's parent: physics/xulam in the tree (beside the xulam
# command), mfmx/xulam in the wheel (physics/install.cmake)
XDIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.normpath(os.path.join(XDIR, "..", ".."))
# bcpasm: physics/bcpasm in the tree; beside this package when installed
TREE_BCPASM = os.path.join(XDIR, "..", "bcpasm")
INSTALLED = not os.path.isdir(TREE_BCPASM)
BCPASM_DIR = os.path.normpath(XDIR if INSTALLED else TREE_BCPASM)
# the xulam stdlib: shared .xulam sources, searched last for a relative
# SOURCE (-I DIR before it); physics/stdlib in the tree, stdlib/ beside
# this package when installed
STDLIB = os.path.normpath(os.path.join(XDIR, "stdlib") if INSTALLED
                          else os.path.join(XDIR, "..", "stdlib"))

SITES = 41
FIRST_TYPE = 7                  # ewp Physics.cpp: 0..6 are native types
INACCESSIBLE_TYPE = 511         # P4Atom::INACCESSIBLE_TYPE (MAX_TYPE)


class CompileError(Exception):
    pass


# element metadata, @key(value) before `element` (or the old [key=value,
# ...] after its name): key -> the token kind of its value
META_KINDS = {"symbol": "name", "color": "num", "doc": "str"}
ANNOT_VALUES = ("name", "num", "str")   # what an @name(...) may hold
SYMBOL_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,2}$")   # BytePhys.h SYMBOLS
EMPTY_SYMBOL = "___"            # Empty's, in the host's census (census.py)

# compound assignments: x op= v is x = x op v (*= /= %= since 2026-12-08)
COMPOUND = ("+=", "-=", "*=", "/=", "%=")

# binary operators, loosest first (Parser.binary)
LEVELS = [("||",), ("&&",), ("==", "!="), ("<", "<=", ">", ">="),
          ("+", "-"), ("*", "/", "%")]
COMPARISONS = ("==", "!=", "<", "<=", ">", ">=")

# names a quark, element or typedef may not take: name -> why
RESERVED = {
    "Empty": "Empty is a built-in element (type 0); choose another name",
    "Self": "Self names the type being defined; choose another name",
    "ColorUtils": "ColorUtils is built in (ulam's quark); choose another "
                  "name",
}

# names a reference may not take (Check.ref_declare)
REF_TAKEN = ("self", "super", "ew", "random", "true", "false")

# random.NAME(args): NAME -> its argument count (Check.call; Gen.call
# emits each, ops.RANDOM)
RANDOM_ARGS = {"between": 2, "oneIn": 1, "oddsOf": 2}
