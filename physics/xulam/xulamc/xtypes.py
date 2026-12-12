# SPDX-License-Identifier: GPL-3.0-or-later
"""Types.  Still tuples: ("u", BITS) Unsigned(n), ("i", BITS) Int(n),
("bool",), ("void",), ("quark", NAME) (an element too, where a reference
names one), ("ref", TYPE), and since 2026-12-08 ("array", ELEMENT TYPE,
N): N Unsigned(n) or Bool elements packed in at most 32 bits (getel /
setel).  A typedef name parses as ("quark", NAME) and Program resolves
it."""

U32 = ("u", 32)
I32 = ("i", 32)
BOOL = ("bool",)
VOID = ("void",)
INT_MAX = 0x7fffffff

# ulam's UrSelf typedef, built in: ARGB c; c[0] is alpha, c[1] red,
# c[2] green, c[3] blue, so 0xAARRGGBB is a whole ARGB (BytePhys.h
# 'ARRAYS': element 0 is the most significant)
ARGB = ("array", ("u", 8), 4)
BUILTIN_TYPEDEFS = {"ARGB": ARGB}

# type keywords (Parser.type_): sized ones take an optional (n), 1..32
SIZED_TYPES = {"Unsigned": "u", "Int": "i"}
PLAIN_TYPES = {"Bool": BOOL, "Void": VOID}
# how show() writes each kind; a sized one shows its (n) unless 32
SHOWN = {"u": "Unsigned", "i": "Int", "bool": "Bool", "void": "Void"}


def is_bool(typ):
    return typ == BOOL


def is_int(typ):
    return typ is not None and typ[0] == "i"


def show(typ):
    """A type as xulam writes it."""
    if typ == ARGB:
        return "ARGB"
    if typ[0] == "array":
        return f"{show(typ[1])}[{typ[2]}]"
    if typ[0] in SIZED_TYPES.values():
        return SHOWN[typ[0]] + ("" if typ[1] == 32 else f"({typ[1]})")
    return SHOWN.get(typ[0], typ[-1])


def type_bits(typ):
    """Bits of a scalar or array type."""
    if typ[0] == "array":
        return type_bits(typ[1]) * typ[2]
    return typ[1] if typ[0] in ("u", "i") else 1
