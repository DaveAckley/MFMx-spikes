#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""xulam.py -- the xulam compiler ("MFMx's ulam", a small ulam-like
language; it was called ulam-lite until 2026-11-28): .xulam and
.bcpasm sources in, one phys out (NAME.phys, and a C++ header if asked).
(Until 2026-12-07 they were .ulam and .bp, and the phys NAME.bcp; xulam
has left ulam behind, a source's extension names the tool that reads
it, and NAME.phys is the phys itself, a BCP blob inside.)

A phys (physics/README.md) is compiled as a whole, like any compiler's
program: the .xulam sources given become one GENERATED .bcpasm per
quark and per element (aging.bcpasm, bfb1.bcpasm, ...), and bcpasm
assembles those, with any .bcpasm sources given, into NAME.phys.
Manual: physics/BYTEPHYS.md section 13.  `xulam.py --help` lists the options; @FILE reads more
arguments from FILE (the in-tree phys keep theirs in build.args).  A
relative source not in the current directory is looked for in each
-I DIR, then in the stdlib (STDLIB below).  The mfmx wheel installs
this file as the command `xulam` (physics/install.cmake).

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
bits (`ColorUtils cu;` then cu.between(a, b, pct) ...; COLORUTILS_SRC
below).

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

import argparse
import os
import re
import shlex
import sys
import tempfile

from dataclasses import dataclass, fields
from datetime import datetime, timezone
from typing import ClassVar
now = datetime.now(timezone.utc)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
# bcpasm: physics/bcpasm in the tree; beside this file when installed
# (the mfmx wheel's mfmx/xulam/, physics/install.cmake)
_TREE_BCPASM = os.path.join(HERE, "..", "bcpasm")
_INSTALLED = not os.path.isdir(_TREE_BCPASM)
sys.path.insert(0, HERE if _INSTALLED else _TREE_BCPASM)
import bcpasm  # noqa: E402

# the xulam stdlib: shared .xulam sources, searched last for a relative
# SOURCE (-I DIR before it); physics/stdlib in the tree, stdlib/ beside
# this file when installed
STDLIB = os.path.normpath(os.path.join(HERE, "stdlib") if _INSTALLED
                          else os.path.join(HERE, "..", "stdlib"))
GEN_MARK = f"; {now.isoformat()} GENERATED by physics/xulam/xulam.py "

SITES = 41
FIRST_TYPE = 7                  # ewp Physics.cpp: 0..6 are native types
INACCESSIBLE_TYPE = 511         # P4Atom::INACCESSIBLE_TYPE (MAX_TYPE)

# ulam's UrSelf typedef, built in: ARGB c; c[0] is alpha, c[1] red,
# c[2] green, c[3] blue, so 0xAARRGGBB is a whole ARGB (BytePhys.h
# 'ARRAYS': element 0 is the most significant)
ARGB = ("array", ("u", 8), 4)
BUILTIN_TYPEDEFS = {"ARGB": ARGB}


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


# ---------------------------------------------------------------- lexer

TOKEN = re.compile(r"""
    (?P<ws>\s+|//[^\n]*|/\*.*?\*/)
  | (?P<str>"(?:[^"\\\n]|\\.)*")
  | (?P<num>0[xX][0-9a-fA-F]+|\d+)
  | (?P<name>[A-Za-z_]\w*)
  | (?P<annot>@[A-Za-z_]\w*)
  | (?P<op>\+\+|--|\+=|-=|\*=|/=|%=|==|!=|<=|>=|&&|\|\||[-+*/%<>=!(){}\[\];,.&])
""", re.S | re.X)


class Tok:
    def __init__(self, kind, text, line):
        self.kind, self.text, self.line = kind, text, line

    def __repr__(self):
        return f"{self.text!r}@{self.line}"


def lex(src, path):
    out, pos, line = [], 0, 1
    while pos < len(src):
        m = TOKEN.match(src, pos)
        if not m:
            raise CompileError(f"{path}:{line}: bad character "
                               f"{src[pos]!r}")
        kind = m.lastgroup
        text = m.group(kind)
        if kind != "ws":
            out.append(Tok(kind, text, line))
        line += text.count("\n")
        pos = m.end()
    out.append(Tok("eof", "", line))
    return out


# ------------------------------------------------------------------ AST
# Named nodes (since 2026-12-07; were positional tuples).  Every node
# has the source line it starts on.  Types are still tuples:
# ("u", BITS), ("bool",), ("void",), ("quark", NAME), and since
# 2026-12-08 ("array", ELEMENT TYPE, N): N Unsigned(n) or Bool elements
# packed in at most 32 bits (getel/setel).  A typedef name parses as
# ("quark", NAME) and Program resolves it.

@dataclass
class Node:
    line: int


# -- declarations

@dataclass
class Member(Node):             # a quark's or element's data member
    name: str
    typ: tuple


@dataclass
class Param(Node):              # a method parameter
    name: str
    typ: tuple


@dataclass
class Method(Node):
    name: str
    ret: tuple                  # ("void",) for Void
    params: list                # of Param
    body: "Block"


@dataclass
class Quark(Node):
    name: str
    members: list               # of Member
    methods: list = None        # of Method (self is a reference)
    consts: dict = None         # constant name -> value
    num = None                  # (no type number: not an atom type)
    meta = {}


@dataclass
class Typedef(Node):            # typedef TYPE NAME[N]; (global, as ARGB)
    name: str
    typ: tuple


@dataclass
class Element(Node):
    name: str
    num: object                 # the type number (Program assigns it)
    members: list               # of Member
    methods: list               # of Method
    consts: dict                # constant name -> value
    meta: dict                  # [key=value, ...] -> {key: value text}


# -- statements (kind: Gen's s_KIND compiles it)

@dataclass
class Block(Node):
    kind: ClassVar[str] = "block"
    body: list                  # of statements


@dataclass
class If(Node):
    kind: ClassVar[str] = "if"
    cond: Node
    then: Node
    other: object               # a statement, or None


@dataclass
class While(Node):
    kind: ClassVar[str] = "while"
    cond: Node
    body: Node


@dataclass
class For(Node):
    kind: ClassVar[str] = "for"
    init: object                # a Local or simple statement, or None
    cond: object                # an expression, or None
    step: object                # a simple statement, or None
    body: Node


@dataclass
class Break(Node):
    kind: ClassVar[str] = "break"


@dataclass
class Continue(Node):
    kind: ClassVar[str] = "continue"


@dataclass
class Return(Node):
    kind: ClassVar[str] = "return"
    value: object               # an expression, or None


@dataclass
class Local(Node):              # a local declaration
    kind: ClassVar[str] = "local"
    name: str
    typ: tuple
    init: object                # an expression, or None
    ref: bool = False           # TYPE & NAME = MEMBER; (Check.refs
                                # replaces it before anything compiles)


@dataclass
class Assign(Node):             # target op value; op is = or COMPOUND
    kind: ClassVar[str] = "assign"
    op: str
    target: Node
    value: Node
    shown: str = None           # "++" or "--" for x++; ++x; (op is += -=)
                                # (x op= v is x = x op v, op ARITHMETIC's)


@dataclass
class ExprStmt(Node):           # an expression as a statement (a call)
    kind: ClassVar[str] = "expr"
    expr: Node


# -- expressions

@dataclass
class Num(Node):                # a literal (true and false are 1 and 0)
    value: int
    boolean: bool = False       # true or false: a Bool, not a number


@dataclass
class Name(Node):
    name: str


@dataclass
class Bin(Node):                # left op right
    op: str
    left: Node
    right: Node


@dataclass
class Not(Node):
    expr: Node


@dataclass
class Neg(Node):                # -x (Int slice 1): x an Int, or a number
    expr: Node


@dataclass
class VCast(Node):              # (TYPE) x, a value cast (Int slice 2)
    to: tuple                   # ("i", n), ("u", n) or ("bool",)
    expr: Node


@dataclass
class IncDec(Node):             # ++x --x (when "pre"), x++ x-- ("post")
    when: str
    op: str                     # "++" or "--"
    target: Node


@dataclass
class Dot(Node):                # obj.name
    obj: Node
    name: str


@dataclass
class Index(Node):              # base[index]
    base: Node
    index: Node


@dataclass
class Call(Node):               # fn(args)
    fn: Node
    args: list


@dataclass
class Is(Node):                 # site is TYPE
    site: Node
    tname: str


@dataclass
class Cast(Node):               # (TYPE &) ew[i]: the checked cast
    tname: str
    expr: Node


# --------------------------------------------------------------- parser

class Parser:
    def __init__(self, toks, path):
        self.t, self.i, self.path = toks, 0, path
        self.inner_typedefs = []        # typedefs written in an element

    def peek(self, k=0):
        return self.t[self.i + k]

    def err(self, msg, tok=None):
        tok = tok or self.peek()
        raise CompileError(f"{self.path}:{tok.line}: {msg} "
                           f"(at {tok.text!r})")

    def take(self, text=None, kind=None):
        tok = self.peek()
        if (text is not None and tok.text != text) or \
           (kind is not None and tok.kind != kind):
            self.err(f"expected {text or kind}")
        self.i += 1
        return tok

    def at(self, text):
        return self.peek().text == text

    def maybe(self, text):
        if self.at(text):
            self.i += 1
            return True
        return False

    # -- top level

    def unit(self):
        decls = []
        while self.peek().kind != "eof":
            annots = self.annotations()
            if self.at("quark"):
                self.no_annotations(annots, "a quark")
                decls.append(self.quark())
            elif self.at("element"):
                decls.append(self.element(annots))
            elif self.at("typedef"):
                self.no_annotations(annots, "a typedef")
                decls.append(self.typedef())
            else:
                self.err("expected quark, element or typedef")
        return decls + self.inner_typedefs

    # -- annotations (Liv 2026-12-10): @name, a token of its own, with an
    # optional (VALUE, ...) after it, before any declaration.  Nothing a
    # declaration starts with is '(', so the () can be optional.  Only
    # an element's @symbol @color @doc mean anything yet; the rest parse
    # and are refused, so a typo is never silently ignored.

    def annotations(self):
        """-> [(tok, name, [value tok, ...])], maybe empty."""
        out = []
        while self.peek().kind == "annot":
            tok = self.take(kind="annot")
            args = []
            if self.maybe("("):
                while not self.at(")"):
                    v = self.peek()
                    if v.kind not in ANNOT_VALUES:
                        self.err(f"{tok.text}(...) holds names, numbers "
                                 "or strings")
                    self.i += 1
                    args.append(v)
                    if not self.maybe(","):
                        break
                self.take(")")
            out.append((tok, tok.text[1:], args))
        return out

    def no_annotations(self, annots, what):
        if annots:
            tok = annots[0][0]
            self.err(f"no annotation on {what} yet ({tok.text}); only an "
                     "element takes @" + ", @".join(META_KINDS), tok)

    def typedef(self):
        """typedef TYPE NAME; or typedef TYPE NAME[N]; (as in ulam).
        Every typedef is global to the phys, wherever it is written."""
        line = self.take("typedef").line
        typ = self.type_()
        name = self.take(kind="name").text
        typ = self.array_suffix(typ)
        self.take(";")
        return Typedef(line, name, typ)

    def array_suffix(self, typ):
        """NAME[N] after a declared name: an array of N typ elements."""
        if not self.at("["):
            return typ
        tok = self.take("[")
        n = int(self.take(kind="num").text, 0)
        self.take("]")
        if typ[0] not in ("u", "bool"):
            self.err("array elements are Unsigned(n) or Bool (arrays of "
                     "Int come later)", tok)
        bits = typ[1] if typ[0] == "u" else 1
        if n < 1 or bits * n > 32:
            self.err(f"an array is 1 or more elements in at most 32 bits "
                     f"(here {n} x {bits})", tok)
        return ("array", typ, n)

    def quark(self):
        line = self.take("quark").line
        name = self.take(kind="name").text
        members, methods, consts = self.body()
        return Quark(line, name, members, methods, consts)

    def body(self):
        """{ constants, typedefs, members, methods } of an element or a
        quark -> (members, methods, consts)."""
        self.take("{")
        members, methods, consts = [], [], {}
        while not self.maybe("}"):
            annots = self.annotations()
            if self.at("constant"):
                self.no_annotations(annots, "a constant")
            elif self.at("typedef"):
                self.no_annotations(annots, "a typedef")
            else:
                self.no_annotations(annots, "a member or method")
            if self.maybe("constant"):
                ctyp = self.type_()
                cname = self.take(kind="name").text
                self.take("=")
                neg = self.maybe("-")   # constant Int c = -3; (Int slice 1)
                v = int(self.take(kind="num").text, 0)
                if neg and ctyp[0] != "i":
                    self.err(f"constant {cname}: a negative constant is an "
                             "Int (constant Int NAME = -N;)")
                consts[cname] = -v if neg else v
                self.take(";")
                continue
            if self.at("typedef"):      # (global, like a top-level one)
                self.inner_typedefs.append(self.typedef())
                continue
            tline = self.peek().line
            typ = self.type_(void_ok=True)
            ref = self.at("&")
            if ref:                     # TYPE & NAME(...): a reference
                if typ == ("void",):    # return type (slice 4)
                    self.err("Void & is no type")
                self.take("&")
            mname = self.take(kind="name").text
            if self.at("("):
                methods.append(self.method(("ref", typ) if ref else typ,
                                           mname, tline))
            elif ref:
                self.err(f"data member {mname} cannot be a reference (never, "
                         "Liv 2026-12-10): a reference is a local, a "
                         "parameter or a return type")
            else:
                if typ == ("void",):
                    self.err("a member cannot be Void")
                typ = self.array_suffix(typ)
                self.take(";")
                members.append(Member(tline, mname, typ))
        return members, methods, consts

    def element(self, annots=()):
        line = self.take("element").line
        name = self.take(kind="name").text
        if self.at("="):
            self.err("the compiler assigns type numbers (like culam): "
                     "drop the '= N'")
        num = None                      # assigned by Program
        meta = self.element_meta(annots)
        if self.at("["):                # COMPAT(xulam-bracket-meta)
            if annots:
                self.err("element metadata both as @annotations and "
                         "[..]: use only the @ form")
            meta = self.meta_block()
        members, methods, consts = self.body()
        return Element(line, name, num, members, methods, consts, meta)

    def element_meta(self, annots):
        """@symbol(NAME) @color(N) @doc("TEXT") before `element` -> {key:
        value text}.  symbol (1-3 chars) goes into the blob's symbol
        table; color and doc into the .phys file's appendix (bcpasm
        'meta')."""
        meta = {}
        for tok, key, args in annots:
            if len(args) != 1 and key in META_KINDS:
                self.err(f"@{key} takes one value: @{key}(...)", tok)
            self.put_meta(meta, tok, key, args[0] if args else None)
        return meta

    def put_meta(self, meta, ktok, key, vtok):
        if key not in META_KINDS:
            self.err(f"no element key {key} "
                     f"({', '.join(META_KINDS)})", ktok)
        if key in meta:
            self.err(f"{key} given twice", ktok)
        if vtok.kind != META_KINDS[key]:
            self.err(f"expected {META_KINDS[key]}", vtok)
        if key == "symbol" and not SYMBOL_RE.match(vtok.text):
            self.err("a symbol is 1-3 chars: a letter or _, then "
                     "letters, digits or _", vtok)
        if key == "symbol" and vtok.text == EMPTY_SYMBOL:
            self.err(f"symbol {EMPTY_SYMBOL} is Empty's (the host's "
                     "census shows it so)", vtok)
        meta[key] = vtok.text

    def meta_block(self):
        """COMPAT(xulam-bracket-meta): the old [key=value, ...] after an
        element's name (until 2026-12-10), the same keys and checks as
        the @ annotations."""
        self.take("[")
        meta = {}
        while True:
            ktok = self.take(kind="name")
            if ktok.text not in META_KINDS:
                self.err(f"no element key {ktok.text} "
                         f"({', '.join(META_KINDS)})", ktok)
            self.take("=")
            self.put_meta(meta, ktok, ktok.text, self.peek())
            self.i += 1
            if not self.maybe(","):
                break
        self.take("]")
        return meta

    def type_(self, void_ok=False):
        tok = self.take(kind="name")
        if tok.text == "Unsigned":
            bits = 32
            if self.maybe("("):
                bits = int(self.take(kind="num").text, 0)
                self.take(")")
            if not 1 <= bits <= 32:
                self.err("Unsigned(n) needs 1 <= n <= 32", tok)
            return ("u", bits)
        if tok.text == "Int":           # Int slice 1 (2026-12-11)
            bits = 32
            if self.maybe("("):
                bits = int(self.take(kind="num").text, 0)
                self.take(")")
            if not 1 <= bits <= 32:
                self.err("Int(n) needs 1 <= n <= 32", tok)
            return ("i", bits)
        if tok.text == "Bool":
            return ("bool",)
        if tok.text == "Void":
            if not void_ok:
                self.err("Void only as a return type", tok)
            return ("void",)
        return ("quark", tok.text)

    def method(self, ret, name, line):
        self.take("(")
        params = []
        if not self.at(")"):
            while True:
                ptok = self.peek()
                typ = self.type_()
                if self.maybe("&"):     # a reference parameter (slice 3)
                    pname = self.take(kind="name").text
                    if self.at("["):
                        self.err("a reference is not an array (a typedef "
                                 "names an array type)")
                    params.append(Param(line, pname, ("ref", typ)))
                    if not self.maybe(","):
                        break
                    continue
                pname = self.take(kind="name").text
                typ = self.array_suffix(typ)
                if typ[0] == "quark":   # (a typedef name: Program decides)
                    typ = ("quark", typ[1], ptok)
                params.append(Param(line, pname, typ))
                if not self.maybe(","):
                    break
        self.take(")")
        return Method(line, name, ret, params, self.block())

    # -- statements

    def block(self):
        line = self.take("{").line
        body = []
        while not self.maybe("}"):
            body.append(self.stmt())
        return Block(line, body)

    def is_local_decl(self):
        tok = self.peek()
        if tok.text in ("Unsigned", "Bool", "Int"):
            return self.peek(1).kind == "name" or \
                self.peek(1).text in ("(", "&")
        # TYPE NAME: a typedef'd type (ARGB c;); no expression starts
        # with two names.  TYPE & NAME: a reference (no bitwise & yet;
        # a statement never starts with a & b anyway)
        if tok.kind == "name" and self.peek(1).text == "&":
            return self.peek(2).kind == "name"
        return tok.kind == "name" and self.peek(1).kind == "name"

    def stmt(self):
        tok = self.peek()
        line = tok.line
        if tok.text == "{":
            return self.block()
        if tok.text == "if":
            self.i += 1
            self.take("(")
            cond = self.expr()
            self.take(")")
            then = self.stmt()
            other = self.stmt() if self.maybe("else") else None
            return If(line, cond, then, other)
        if tok.text == "while":
            self.i += 1
            self.take("(")
            cond = self.expr()
            self.take(")")
            return While(line, cond, self.stmt())
        if tok.text == "for":
            self.i += 1
            self.take("(")
            init = None if self.at(";") else self.simple()
            self.take(";")
            cond = None if self.at(";") else self.expr()
            self.take(";")
            step = None if self.at(")") else self.simple()
            self.take(")")
            return For(line, init, cond, step, self.stmt())
        if tok.text in ("break", "continue"):
            self.i += 1
            self.take(";")
            return Break(line) if tok.text == "break" else Continue(line)
        if tok.text == "return":
            self.i += 1
            val = None if self.at(";") else self.expr()
            self.take(";")
            return Return(line, val)
        s = self.simple()
        self.take(";")
        return s

    def simple(self):
        """A declaration, assignment, ++/--, or expression statement."""
        line = self.peek().line
        if self.is_local_decl():
            typ = self.type_()
            if self.maybe("&"):         # a reference, as in ulam
                name = self.take(kind="name").text
                if self.at("["):
                    self.err("a reference is not an array (a typedef "
                             "names an array type)")
                if not self.maybe("="):
                    self.err(f"reference {name} needs = MEMBER: what it "
                             "refers to, fixed for good")
                return Local(line, name, typ, self.expr(), True)
            name = self.take(kind="name").text
            typ = self.array_suffix(typ)
            init = self.expr() if self.maybe("=") else None
            return Local(line, name, typ, init)
        e = self.expr()
        for op in ("=",) + COMPOUND:
            if self.maybe(op):
                return Assign(line, op, e, self.expr())
        if isinstance(e, IncDec):   # x++; ++x; whose value goes unused
            return Assign(line, "+=" if e.op == "++" else "-=", e.target,
                          Num(line, 1), e.op)
        return ExprStmt(line, e)

    # -- expressions, loosest first

    def expr(self):
        return self.binary(0)

    LEVELS = [("||",), ("&&",), ("==", "!="), ("<", "<=", ">", ">="),
              ("+", "-"), ("*", "/", "%")]

    def binary(self, level):
        if level == len(self.LEVELS):
            return self.unary()
        left = self.binary(level + 1)
        while self.peek().text in self.LEVELS[level]:
            tok = self.take()
            right = self.binary(level + 1)
            left = Bin(tok.line, tok.text, left, right)
        return left

    def unary(self):
        if self.at("!"):
            line = self.take().line
            return Not(line, self.unary())
        if self.at("-"):                # -x, as in ulam (Int slice 1)
            line = self.take().line
            return Neg(line, self.unary())
        if self.at("++") or self.at("--"):  # ++x: as in ulam, a value
            tok = self.take()
            return IncDec(tok.line, "pre", tok.text, self.postfix())
        return self.postfix()

    def postfix(self):
        e = self.primary()
        while True:
            if self.at("."):
                self.take()
                e = Dot(e.line, e, self.take(kind="name").text)
            elif self.at("["):
                self.take()
                idx = self.expr()
                self.take("]")
                e = Index(e.line, e, idx)
            elif self.at("("):
                self.take()
                args = []
                if not self.at(")"):
                    while True:
                        args.append(self.expr())
                        if not self.maybe(","):
                            break
                self.take(")")
                e = Call(e.line, e, args)
            elif self.at("is"):
                self.take()
                e = Is(e.line, e, self.take(kind="name").text)
            elif self.at("++") or self.at("--"):  # x++: the old value
                return IncDec(e.line, "post", self.take().text, e)
            else:
                return e

    def primary(self):
        tok = self.take()
        if tok.kind == "num":
            v = int(tok.text, 0)
            if v >= 1 << 32:
                self.err("number too big for 32 bits", tok)
            return Num(tok.line, v)
        if tok.kind == "name":
            if tok.text == "true":
                return Num(tok.line, 1, True)
            if tok.text == "false":
                return Num(tok.line, 0, True)
            return Name(tok.line, tok.text)
        if tok.text == "(":
            if self.peek().kind == "name" and self.peek(1).text == "&" \
                    and self.peek(2).text == ")":
                tname = self.take().text        # (TYPE &) x, as in ulam
                self.take("&")
                self.take(")")
                return Cast(tok.line, tname, self.unary())
            if self.peek().text in ("Int", "Unsigned", "Bool") and (
                    self.peek(1).text == ")" or
                    (self.peek(1).text == "(" and self.peek(3).text == ")"
                     and self.peek(4).text == ")")):
                to = self.type_()               # (TYPE) x, as in ulam: a
                self.take(")")                  # value cast (Int slice 2)
                return VCast(tok.line, to, self.unary())
            e = self.expr()
            self.take(")")
            return e
        self.err("expected an expression", tok)


# ----------------------------------------------------------- ColorUtils
# ulam's ColorUtils quark (ULAM share/ulam/stdlib/ColorUtils.ulam), built
# in since 2026-12-08 and used as in ulam: `ColorUtils cu;` (a member or
# a local, no bits) and then cu.color(0xAARRGGBB), cu.color(r, g, b)
# (alpha 0xff), cu.between(a, b, pctOfA) (alpha a's), cu.modify(c, pct)
# (pct toward white), cu.brighter(c), cu.dimmer(c).  Since references'
# slice 3 (2026-12-10) it is a real quark, written below in xulam and
# compiled like any other (only the methods a phys calls are emitted);
# until then each call was rewritten into a copy in the element.  Its
# stores saturate, as ulam's narrowing casts of an Unsigned do
# (brighter(0xff..) stays 0xff); color(r, g, b) keeps each one's low 8
# bits, as ulam's Bits(8) do.

COLORUTILS_SRC = """
quark ColorUtils {
  ARGB color(Unsigned hex) { return hex; }
  ARGB color(Unsigned r, Unsigned g, Unsigned b) {
    ARGB c = 0xff000000;              // ulam's Byte (Bits(8)) params: the
    c[1] = r % 256;                   // low 8 bits, as ulam's & 0xff
    c[2] = g % 256;
    c[3] = b % 256;
    return c;
  }
  ARGB between(ARGB a, ARGB b, Unsigned pct) {
    if (pct > 100) pct = 100;
    Unsigned rest = 100 - pct;
    a[1] = (a[1] * pct + b[1] * rest) / 100;
    a[2] = (a[2] * pct + b[2] * rest) / 100;
    a[3] = (a[3] * pct + b[3] * rest) / 100;
    return a;
  }
  ARGB modify(ARGB c, Unsigned pct) {
    return between(0xffffffff, c, pct);
  }
  ARGB brighter(ARGB c) {
    if (c[1] == 0 && c[2] == 0 && c[3] == 0) return 0xff030303;
    c[0] = 0xff;
    c[1] = brighten1(c[1]);
    c[2] = brighten1(c[2]);
    c[3] = brighten1(c[3]);
    return c;
  }
  Unsigned brighten1(Unsigned v) {
    if (v < 3) v = 3;
    return v * 100 / 70;
  }
  ARGB dimmer(ARGB c) {
    c[0] = 0xff;
    c[1] = c[1] * 70 / 100;
    c[2] = c[2] * 70 / 100;
    c[3] = c[3] * 70 / 100;
    return c;
  }
}
"""
COLORUTILS_PATH = "<built-in ColorUtils>"


# ------------------------------------------------------------- checking

class Program:
    """Every quark and element of a compile, by name."""

    def __init__(self, units, first_type=FIRST_TYPE):
        self.quarks, self.elements = {}, {}
        self.typedefs = dict(BUILTIN_TYPEDEFS)
        for path, decls in units:
            for d in decls:
                if isinstance(d, Typedef):
                    if d.name in self.typedefs or d.name in (
                            "Self", "Empty", "ColorUtils"):
                        raise CompileError(f"{path}:{d.line}: typedef "
                                           f"{d.name}: that name is taken")
                    self.typedefs[d.name] = d.typ
                    continue
                table = self.quarks if isinstance(d, Quark) else \
                    self.elements
                if d.name == "Empty":   # built in, as in ulam (type 0)
                    raise CompileError(f"{path}:{d.line}: Empty is a "
                                       "built-in element (type 0); choose "
                                       "another name")
                if d.name == "Self":    # as in ulam: the type being defined
                    raise CompileError(f"{path}:{d.line}: Self names the "
                                       "type being defined; choose another "
                                       "name")
                if d.name == "ColorUtils":  # built in, as in ulam's stdlib
                    raise CompileError(f"{path}:{d.line}: ColorUtils is "
                                       "built in (ulam's quark); choose "
                                       "another name")
                if d.name in self.quarks or d.name in self.elements:
                    raise CompileError(f"{path}:{d.line}: {d.name} declared "
                                       f"twice")
                table[d.name] = (path, d)
        # ulam's ColorUtils, built in: a quark of no bits (COLORUTILS_SRC)
        (cu,) = Parser(lex(COLORUTILS_SRC, COLORUTILS_PATH),
                       COLORUTILS_PATH).unit()
        self.quarks[cu.name] = (COLORUTILS_PATH, cu)
        for i, name in enumerate(sorted(self.elements)):
            self.elements[name][1].num = first_type + i
        if first_type + len(self.elements) >= INACCESSIBLE_TYPE:
            raise CompileError("too many element types")
        symbols = {}                    # unique within the phys; optional
        for name, (path, d) in sorted(self.elements.items()):
            sym = d.meta.get("symbol")
            if sym in symbols:
                raise CompileError(f"{path}:{d.line}: symbol {sym} is also "
                                   f"{symbols[sym]}'s")
            if sym:
                symbols[sym] = name
        for name in self.typedefs:
            if name in self.quarks or name in self.elements:
                where, d = (self.quarks.get(name) or self.elements[name])
                raise CompileError(f"{where}:{d.line}: {name} is a typedef "
                                   "too (ARGB is built in, as in ulam)")
        for table in (self.elements, self.quarks):
            for name, (path, d) in table.items():
                for m in d.members:
                    m.typ = self.resolve(m.typ)
                    self.check_type(m.typ, path, m.line)
        for name, (path, d) in list(self.elements.items()) + \
                list(self.quarks.items()):
            for m in d.methods or ():
                for p in m.params:
                    if p.typ[0] == "ref":
                        p.typ = self.ref_type(p.typ, name, path, m.line,
                                              p.name)
                    elif p.typ[0] == "quark":
                        p.typ = self.resolve(p.typ[:2])
                        if p.typ[0] == "quark":
                            raise CompileError(
                                f"{path}:{m.line}: a {p.typ[1]} parameter "
                                f"is a reference: {p.typ[1]} & "
                                f"{p.name} (at {p.name!r})")
                if m.ret[0] == "ref":   # TYPE & NAME(...) (slice 4)
                    m.ret = self.ref_type(m.ret, name, path, m.line, m.name)
                    continue
                m.ret = self.resolve(m.ret)
                if m.ret[0] == "quark":
                    raise CompileError(f"{path}:{m.line}: {m.name} returns "
                                       f"a {m.ret[1]}: methods return Void, "
                                       "Unsigned(n), Bool, an array or a "
                                       f"reference ({m.ret[1]} & "
                                       f"{m.name}(...))")
        # methods by (name, parameter count): as in ulam, one name may
        # take different numbers of arguments (ColorUtils' color)
        self.mtables = {}
        for name, (path, d) in list(self.elements.items()) + \
                list(self.quarks.items()):
            t = {}
            for m in d.methods or ():
                k = (m.name, len(m.params))
                if k in t:
                    raise CompileError(f"{path}:{m.line}: two methods "
                                       f"{m.name} of {k[1]} parameter(s) "
                                       f"in {name}")
                t[k] = m
            self.mtables[name] = t
        # getColor's purity (Check.pure), across elements and quarks:
        # method key -> (line, what it does) / {callee key: line}
        self.impure, self.calls = {}, {}

    def ref_type(self, typ, owner, path, line, what):
        """A reference parameter's or return type, ("ref", T) as parsed
        -> resolved: T an element (Self: owner, the one being defined),
        a quark, or what a value can be."""
        t = self.resolve(typ[1])
        if t == ("quark", "Self"):
            t = ("quark", owner)
        if t[0] == "quark" and t[1] not in self.quarks \
                and t[1] not in self.elements:
            raise CompileError(f"{path}:{line}: {what}: no element or "
                               f"quark {t[1]}")
        return ("ref", t)

    def label(self, owner, m):
        """The bcpasm label of owner's method m: m_NAME, or m_NAME_N when
        owner has NAME with another number of parameters."""
        same = sum(1 for k in self.mtables[owner] if k[0] == m.name)
        return f"m_{m.name}" if same == 1 else f"m_{m.name}_{len(m.params)}"

    @staticmethod
    def mkey(owner, m):
        """A method's key in impure and calls: OWNER.NAME/N."""
        return f"{owner}.{m.name}/{len(m.params)}"

    def resolve(self, typ):
        """A typedef name's type; any other type as it is."""
        if typ[0] == "quark" and typ[1] in self.typedefs:
            return self.typedefs[typ[1]]
        return typ

    def check_type(self, typ, path, line):
        if typ[0] == "quark" and typ[1] not in self.quarks:
            raise CompileError(f"{path}:{line}: no quark {typ[1]}")

    def members_of(self, typ):
        """Member list of a quark type, or of an element (a reference
        to a whole element is ("quark", ELEMENT) in Check)."""
        if typ[1] in self.quarks:
            return self.quarks[typ[1]][1].members
        return self.elements[typ[1]][1].members

    def bits(self, typ):
        """Bits of a member type, a quark's the sum of its members' (as
        bcpasm packs them: in order, from bit 0)."""
        if typ[0] == "quark":
            return sum(self.bits(m.typ) for m in self.members_of(typ))
        return type_bits(typ)

    def offset(self, root, names):
        """First bit of member path names inside element or quark root."""
        typ, off = ("quark", root), 0
        for n in names:
            for m in self.members_of(typ):
                if m.name == n:
                    typ = m.typ
                    break
                off += self.bits(m.typ)
        return off


# ------------------------------------------------------------ type check

U32 = ("u", 32)
BOOL = ("bool",)


def is_bool(typ):
    return typ == BOOL


def show(typ):
    """A type as xulam writes it."""
    if typ == ARGB:
        return "ARGB"
    if typ[0] == "array":
        return f"{show(typ[1])}[{typ[2]}]"
    if typ[0] == "u":
        return "Unsigned" if typ[1] == 32 else f"Unsigned({typ[1]})"
    if typ[0] == "i":
        return "Int" if typ[1] == 32 else f"Int({typ[1]})"
    return {"bool": "Bool", "void": "Void"}.get(typ[0], typ[-1])


def is_int(typ):
    return typ is not None and typ[0] == "i"


I32 = ("i", 32)
INT_MAX = 0x7fffffff
# the signed ops (BytePhys.h 'EXT'), for an arithmetic op whose result is
# an Int
SIGNED = {"+": "sadd", "-": "ssub", "*": "smul", "/": "sdiv", "%": "smod"}


class Check:
    """The check pass for one element (restructure steps 2 and 3,
    2026-12-07): resolves every name, gives every expression its type
    (stored on the node as .typ: ("u", BITS), ("bool",), or None for a
    Void call; an assignment's target gets one too) and reports every
    error in the element's code, before Gen emits any.  Gen trusts it:
    it makes no checks of its own (only INTERNAL ones) and reads .typ.

    New rules (as in ulam): == and != compare two of a kind, never a
    Bool with an Unsigned (0 == random.oneIn(n) is an error); ++ -- +=
    -= change an Unsigned, never a Bool; a site number is an Unsigned.
    Bool and Unsigned still mix everywhere else (+ - and ordering take
    a Bool as 0 or 1; conditions, && || !, assignment, arguments,
    returns), as xulam always let them: ulam would want casts there,
    and xulam has none yet."""

    def __init__(self, prog, path, elem):
        self.prog, self.path, self.elem = prog, path, elem
        # a quark's methods (slice 3): self is a reference, the hidden
        # first argument; no behave, no getColor of the host's
        self.quark = isinstance(elem, Quark)
        self.methods = prog.mtables[elem.name]      # (name, nparams) ->
        if self.quark:
            return
        b = self.methods.get(("behave", 0))
        if b is None:
            other = [m for k, m in self.methods.items() if k[0] == "behave"]
            if other:
                self.err(other[0].line, "behave() must be Void behave()")
            self.err(elem.line, f"{elem.name} has no behave()")
        if b.ret != ("void",):
            self.err(b.line, "behave() must be Void behave()")
        for (name, _), g in self.methods.items():
            if name == "getColor" and (g.ret != ARGB or len(g.params) != 1
                                       or g.params[0].typ[0] != "u"):
                self.err(g.line, "getColor is ARGB getColor(Unsigned "
                         "selector), as in ulam")

    def err(self, line, msg):
        raise CompileError(f"{self.path}:{line}: {msg}")

    def key(self, m):
        return self.prog.mkey(self.elem.name, m)

    def run(self):
        ms = list(self.methods.values())
        if not self.quark:
            ms.sort(key=lambda m: m.name != "behave")   # behave first
        for m in ms:
            self.cur = self.key(m)
            self.prog.calls[self.cur] = {}
            # narrow Int locals passed by reference (Int slice 1): a
            # callee writes only their w bits, so Gen reads them
            # sign-extended (refl; getr sOFF w), not by loadl
            m.addressed = self.addressed = set()
            self.ret = m.ret
            self.scopes = [{}]
            self.loops = 0
            # a reference parameter is a runtime reference (its type,
            # as ref_declare records one); any other is a local
            self.refs = [{p.name: p.typ if p.typ[0] == "ref" else
                          ("local", p.typ) for p in m.params}]
            m.body = self.ref_stmt(m.body)      # (before anything reads it)
            for p in m.params:
                self.declare(p.name, p.typ, m.line)
            self.stmt(m.body)
        g = self.methods.get(("getColor", 1))
        if g is not None and not self.quark:
            self.pure(self.key(g), g.line, set())

    def pure(self, key, line, seen):
        """getColor runs on the host with only a copy of self (BytePhys.h
        'COLORS', ByteColor.h): it and every method it calls (quarks'
        too) may not touch ew[...] or draw random numbers, which the host
        has not got (it would stop the call at run time, BF_SITE, and the
        atom would get its fallback color).  Writes to self are fine
        (Liv 2026-12-11, as in ulam): they change the copy, which is
        thrown away, so the color still depends only on the atom and
        the selector, as the host's color cache needs."""
        seen.add(key)
        top = key.split(".", 1)[1].startswith("getColor/") and \
            key.startswith(self.elem.name + ".")
        if key in self.prog.impure:
            at, what = self.prog.impure[key]
            name = key.split("/")[0]
            if name.startswith(self.elem.name + "."):
                name = name[len(self.elem.name) + 1:]
            via = "" if top else f" (in {name}, line {at})"
            self.err(at if top else line,
                     f"getColor runs on the host with only a copy of self: "
                     f"it {what}{via}")
        for callee in self.prog.calls.get(key, {}):
            if callee not in seen:
                self.pure(callee, line, seen)

    def does(self, line, what):
        """Note an impure act of the current method (the first one)."""
        self.prog.impure.setdefault(self.cur, (line, what))

    def assignable(self, dst, src, line, what, e=None):
        """Arrays never mix with Bools or with other arrays; an Unsigned
        goes into an array and back (loose, as Bool and Unsigned are;
        0xAARRGGBB is an ARGB).  Int (slice 1, ulam's rules): an Int
        goes into any Int (saturating into a narrower one); an Unsigned
        into an Int only if the Int is wider (always safe) or it is a
        constant that fits; never an Int into an Unsigned, a Bool or an
        array, nor a Bool into an Int: those want a value cast (Int
        slice 2).  e: the value's node, to know a constant."""
        if src is None or dst is None or dst == src:
            return
        if is_int(dst) or is_int(src):
            lv = self.lit_value(e)
            if is_int(dst) and is_int(src):
                return
            if is_int(dst) and src[0] == "u":
                if lv is not None:
                    if lv > INT_MAX:
                        self.err(line, f"{what}: {lv} is too big for an Int")
                    return
                if src[1] < dst[1]:
                    return
            self.err(line, f"{what}: {show(src)} does not go into "
                     f"{show(dst)} without a cast ({show(dst)}) x")
        arrays = [t for t in (dst, src) if t[0] == "array"]
        if arrays and (is_bool(dst) or is_bool(src) or len(arrays) == 2):
            self.err(line, f"{what}: {show(src)} does not go into "
                     f"{show(dst)}")

    def lit_value(self, e):
        """The value of a constant expression (a number, -number or a
        constant: a 'flexible' literal, which takes the other side's
        type, as ulam's numbers do), else None."""
        if isinstance(e, Num) and not e.boolean:
            return e.value
        if isinstance(e, Neg):
            v = self.lit_value(e.expr)
            return None if v is None else -v
        if isinstance(e, Name) and e.name in self.elem.consts and \
                self.local(e.name) is None and \
                self.member(e.name) is None:
            return self.elem.consts[e.name]
        return None

    # -- references, slice 1 (2026-12-10; CLOSED_ISSUES 'XULAM
    # REFERENCES'): TYPE & NAME = MEMBER; names a member of self, so the
    # compiler resolves it: every use of NAME in its scope becomes the
    # member's path, as if written out, and the declaration goes.  No
    # opcode, no cost.  As in ulam a reference is initialized and never
    # rebound (NAME = v writes what it names).  self.a.b is a.b, here
    # and everywhere (as in ulam).  Since slice 4 a reference to a local
    # of the same method (or a member of a local quark) is resolved the
    # same way; a local may then not be hidden by an inner one of its
    # name while the reference lives.  Runtime references ((TYPE &)
    # ew[i], slice 2; a method's returned reference, slice 4) and
    # reference parameters (slice 3) stay names: the ref is in a slot.

    REF_TAKEN = ("self", "super", "ew", "random", "true", "false")

    def ref_find(self, name):
        """(declared?, target): target a member path (Node) for a
        resolved reference, ("ref", T) for a runtime one, ("local", T)
        for a local or parameter holding a value."""
        for scope in reversed(self.refs):
            if name in scope:
                return True, scope[name]
        return False, None

    def ref_stmt(self, s):
        """s with every reference resolved; a reference's declaration
        becomes an empty block."""
        if s is None or isinstance(s, (Break, Continue)):
            return s
        if isinstance(s, Block):
            self.refs.append({})
            s.body = [self.ref_stmt(x) for x in s.body]
            self.refs.pop()
        elif isinstance(s, Local):
            if s.init is not None:
                s.init = self.ref_expr(s.init)
            self.ref_hides(s.name, s.line)
            if s.ref:
                if self.ref_declare(s):
                    return s            # a runtime reference: a local
                return Block(s.line, [])
            prev = self.refs[-1].get(s.name)
            if prev is not None and not (isinstance(prev, tuple) and
                                         prev[0] == "local"):
                self.err(s.line, f"{s.name} declared twice")
            self.refs[-1][s.name] = ("local", self.prog.resolve(s.typ))
        elif isinstance(s, For):
            self.refs.append({})
            if isinstance(s.init, Local) and s.init.ref:
                self.err(s.line, "a reference in a for's init: declare it "
                         "before the loop")
            s.init = self.ref_stmt(s.init)
            if s.cond is not None:
                s.cond = self.ref_expr(s.cond)
            s.body = self.ref_stmt(s.body)
            s.step = self.ref_stmt(s.step)
            self.refs.pop()
        elif isinstance(s, If):
            s.cond = self.ref_expr(s.cond)
            s.then = self.ref_stmt(s.then)
            s.other = self.ref_stmt(s.other)
        elif isinstance(s, While):
            s.cond = self.ref_expr(s.cond)
            s.body = self.ref_stmt(s.body)
        elif isinstance(s, Return):
            if s.value is not None:
                s.value = self.ref_expr(s.value)
        elif isinstance(s, Assign):
            s.target = self.ref_expr(s.target)
            s.value = self.ref_expr(s.value)
        elif isinstance(s, ExprStmt):
            s.expr = self.ref_expr(s.expr)
        return s

    def ref_expr(self, e):
        """e with every reference replaced by its target (a runtime
        reference, held in a local, stays a name)."""
        if isinstance(e, Name):
            _, target = self.ref_find(e.name)
            return e if not isinstance(target, Node) else \
                self.ref_copy(target, e.line)
        if isinstance(e, Cast):
            e.expr = self.ref_expr(e.expr)
        if isinstance(e, Dot):
            e.obj = self.ref_expr(e.obj)
            if isinstance(e.obj, Name) and e.obj.name == "self":
                return Name(e.line, e.name)         # self.a is a
        elif isinstance(e, Call):
            if isinstance(e.fn, Dot):               # (a method's name is
                e.fn = self.ref_expr(e.fn)          # never a reference)
            e.args = [self.ref_expr(a) for a in e.args]
        elif isinstance(e, Bin):
            e.left = self.ref_expr(e.left)
            e.right = self.ref_expr(e.right)
        elif isinstance(e, (Not, Neg, VCast)):
            e.expr = self.ref_expr(e.expr)
        elif isinstance(e, IncDec):
            e.target = self.ref_expr(e.target)
        elif isinstance(e, Index):
            e.base = self.ref_expr(e.base)
            e.index = self.ref_expr(e.index)
        elif isinstance(e, Is):
            e.site = self.ref_expr(e.site)
        return e

    def ref_hides(self, name, line):
        """A new local or reference named name may not hide a local that
        a resolved reference in scope names (the reference's uses would
        then reach the new one)."""
        _, outer = self.ref_find(name)
        if not (isinstance(outer, tuple) and outer[0] == "local"):
            return
        for scope in self.refs:
            for rname, target in scope.items():
                if not isinstance(target, Node):
                    continue
                root = target
                while isinstance(root, Dot):
                    root = root.obj
                if isinstance(root, Name) and root.name == name:
                    self.err(line, f"{name} would hide the local that "
                             f"reference {rname} names")

    def ref_copy(self, e, line):
        """A fresh copy of a member path, at the use's line."""
        if isinstance(e, Dot):
            return Dot(line, self.ref_copy(e.obj, line), e.name)
        return Name(line, e.name)

    def ref_declare(self, s):
        name, line, target = s.name, s.line, s.init
        if name in self.REF_TAKEN:
            self.err(line, f"{name} is taken; choose another name")
        if name in self.refs[-1]:
            self.err(line, f"{name} declared twice")
        if name in self.elem.consts or self.member(name) is not None:
            self.err(line, f"reference {name} hides a member or constant")
        root = target
        while isinstance(root, Dot):
            root = root.obj
        if isinstance(root, Index) and isinstance(root.base, Name) and \
                root.base.name == "ew":
            self.err(line, "a reference into another atom goes through "
                     "the checked cast: TYPE & NAME = (TYPE &) ew[i]; "
                     "(TYPE its element, or a quark it holds)")
        if not isinstance(root, (Name, Cast, Call)):
            self.err(line, "a reference names a member of self (MEMBER, "
                     "MEMBER.inner or self.MEMBER), a local, another "
                     "reference, (TYPE &) ew[i], or what a method returns")
        want = self.prog.resolve(s.typ)
        if want == ("quark", "Self"):
            want = ("quark", self.elem.name)
        if want[0] == "quark" and want[1] not in self.prog.quarks and \
                want[1] not in self.prog.elements:
            self.err(line, f"no element or quark {want[1]}")
        if isinstance(root, Call):
            # what a method returns (slice 4): a runtime reference, its
            # type checked by s_local (the call's arguments may use
            # locals, which are not declared during this pass)
            s.typ = ("ref", want)
            self.refs[-1][name] = s.typ
            return True
        typ = self.member_type(target, line, whole_ok=True, casting=True)
        if want != typ:
            self.err(line, f"{name} is {show(want)} &, but what it names "
                     f"is {show(typ)}")
        if isinstance(root, Cast):
            # a runtime reference: a local holding the ref (Gen: cast,
            # then the offset of any members named after it)
            if typ[0] != "quark":
                self.err(line, f"a reference into another atom names an "
                         f"element or a quark, so far: {show(want)} & "
                         f"NAME = (TYPE &) ew[i]; then NAME.member")
            s.typ = ("ref", typ)
            self.refs[-1][name] = s.typ
            return True
        self.refs[-1][name] = target
        return False

    # -- names

    def declare(self, name, typ, line):
        if name in self.scopes[-1]:
            self.err(line, f"{name} declared twice")
        if name in self.elem.consts or self.member(name) is not None:
            self.err(line, f"local {name} hides a member or constant")
        self.scopes[-1][name] = typ

    def local(self, name):
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    def member(self, name):
        for m in self.elem.members:
            if m.name == name:
                return m.typ
        return None

    def local_type(self, name):
        """The type of a local or parameter that holds a value (not a
        reference): in Check's scopes, or while the reference pass runs,
        its refs.  None for anything else."""
        t = self.local(name)
        if t is None:
            _, f = self.ref_find(name)
            if isinstance(f, tuple) and f[0] == "local":
                t = f[1]
        return t if t is not None and t[0] != "ref" else None

    def quark_value(self, e, want, line, what):
        """e as a whole quark of type want (slice 4: a local quark's
        value, its initializer, a whole-quark assignment): a local, a
        member of self, of a local or of a reference, a reference to
        one, or what a TYPE & method returns."""
        if not isinstance(e, (Name, Dot, Call)):
            self.err(line, f"{what}: a {want[1]} takes a {want[1]}: a "
                     "local, a member or a reference")
        got = self.member_type(e, line, whole_ok=True)
        if got != want:
            self.err(line, f"{what}: {show(got)} does not go into a "
                     f"{want[1]}")
        e.typ = got

    def ref_root(self, name):
        """The element or quark a runtime reference named name refers
        to, or None if name is no such reference (in Check's scopes, or
        while the reference pass runs, its refs)."""
        t = self.ref_target(name)
        return t[1] if t is not None and t[0] == "quark" else None

    def ref_target(self, name):
        """The type a runtime reference (local or parameter) named name
        refers to: ("quark", ELEMENT or QUARK), or a value's type; None
        if name is no such reference."""
        t = self.local(name)
        if t is None:
            declared, t = self.ref_find(name)
        if isinstance(t, tuple) and t[0] == "ref":
            return t[1]
        return None

    def ref_scalar(self, name):
        """The type an Unsigned/Bool/array reference local or parameter
        named name refers to (slice 3), else None."""
        t = self.local(name)
        if t is not None and t[0] == "ref" and t[1][0] != "quark":
            return t[1]
        return None

    def cast_type(self, e, line):
        """(TYPE &) ew[i] -> TYPE's name (an element or quark; Self is
        the element being defined).  The site is checked by s_local, after
        the reference pass (its locals are not declared yet then)."""
        if not (isinstance(e.expr, Index) and isinstance(e.expr.base, Name)
                and e.expr.base.name == "ew"):
            self.err(line, f"a cast takes a site: ({e.tname} &) ew[i]")
        n = self.elem.name if e.tname == "Self" else e.tname
        if n == "Empty":
            self.err(line, "(Empty &): Empty has no members")
        if n not in self.prog.elements and n not in self.prog.quarks:
            self.err(line, f"({e.tname} &): no element or quark {e.tname}")
        e.rname = n
        return n

    def member_type(self, e, line, whole_ok=False, casting=False):
        """self's member a.b.c, or one of a runtime reference r.b.c ->
        its scalar type (Gen.ref_path's rules and messages); whole_ok:
        a quark or element too (a reference's target); casting: the
        root may be (TYPE &) ew[i] (a reference's initializer)."""
        names = []
        while isinstance(e, Dot):
            names.append(e.name)
            e = e.obj
        names.reverse()
        if isinstance(e, Cast):
            if not casting:
                self.err(line, "a cast makes a reference: TYPE & NAME = "
                         "(TYPE &) ew[i]; then NAME.member")
            typ = ("quark", self.cast_type(e, line))
        elif isinstance(e, Call):       # what a method returns (slice 4)
            t = self.call(e)
            if t is None or t[0] != "ref":
                self.err(line, f"{show(t) if t else 'Void'} is no "
                         "reference: only what a TYPE & method returns has "
                         "members")
            typ = t[1]
        elif not isinstance(e, Name):
            self.err(line, "not a member of self")
        elif self.ref_target(e.name) is not None:
            typ = self.ref_target(e.name)
        elif self.local_type(e.name) is not None:
            typ = self.local_type(e.name)   # a local (quark: slice 4)
        else:
            typ = self.member(e.name)
            if typ is None:
                self.err(line, f"{self.elem.name} has no member {e.name}")
        for n in names:
            if typ[0] != "quark":
                self.err(line, f"{n}: not inside a quark")
            found = [m.typ for m in self.prog.members_of(typ) if m.name == n]
            if not found:
                self.err(line, f"{typ[1]} has no member {n}")
            typ = found[0]
        if typ[0] == "quark" and not whole_ok:
            self.err(line, f"a whole {typ[1]} is not a value (name a "
                     "member)")
        return typ

    def type_name(self, tname, line, what):
        """As Gen.type_name: an element, Empty or Self -> its name."""
        if tname == "Self" and self.quark:
            self.err(line, f"{what}: Self in a quark is the quark; this "
                     "takes an element")
        if tname == "Self":
            return self.elem.name
        if tname == "Empty" or tname in self.prog.elements:
            return tname
        if tname == "Inaccessible":
            self.err(line, "Inaccessible is not a type: a site off the "
                     "edge is !ew[i].isAccessible()")
        if tname is None:
            self.err(line, f"{what}: TYPE.{what}, TYPE an element, Self "
                     "or Empty")
        self.err(line, f"no element {tname}")

    def window(self, e, line):
        if not (isinstance(e, Name) and e.name == "ew"):
            self.err(line, "only ew[...] can be indexed")
        self.does(line, "uses ew[...]")

    def site(self, e):
        """A site number: an Unsigned."""
        t = self.value(e)
        if is_bool(t) or is_int(t):
            self.err(e.line, f"a site number is an Unsigned, not "
                     f"{'a Bool' if is_bool(t) else 'an Int'}")
        if isinstance(e, Num) and e.value >= SITES:
            self.err(e.line, f"site {e.value} is past 40")

    # -- statements

    def stmt(self, s):
        getattr(self, "s_" + s.kind)(s)

    def s_block(self, s):
        self.scopes.append({})
        for x in s.body:
            self.stmt(x)
        self.scopes.pop()

    def s_local(self, s):
        if s.ref:                       # a runtime reference (ref_declare
            root = s.init               # checked the rest)
            while isinstance(root, Dot):
                root = root.obj
            if isinstance(root, Cast):  # its site
                self.window(root.expr.base, s.line)
                self.site(root.expr.index)
            else:                       # what a method returns (slice 4)
                got = self.member_type(s.init, s.line, whole_ok=True)
                if got != s.typ[1]:
                    self.err(s.line, f"{s.name} is {show(s.typ[1])} &, but "
                             f"what it names is {show(got)}")
            self.declare(s.name, s.typ, s.line)
            return
        s.typ = self.prog.resolve(s.typ)    # (Gen reads it too)
        if s.typ[0] == "quark" and s.typ[1] in self.prog.quarks and \
                self.prog.bits(s.typ) == 0:
            if s.init is not None:
                self.err(s.line, f"a {s.typ[1]} takes no value (it has no "
                         "bits)")
            # a quark of no bits (ColorUtils cu;): only its methods mean
            # anything, so it is a reference nothing reads (Gen: 0)
            s.typ = ("ref", s.typ)
            self.declare(s.name, s.typ, s.line)
            return
        if s.typ[0] == "quark" and s.typ[1] not in self.prog.quarks:
            if s.typ[1] in self.prog.elements or s.typ[1] == "Self":
                self.err(s.line, f"a local {s.typ[1]} (a whole atom) comes "
                         f"later; a reference to one is {s.typ[1]} & NAME = "
                         f"({s.typ[1]} &) ew[i];")
            self.err(s.line, f"no quark {s.typ[1]}")
        if s.typ[0] == "quark":         # a local quark (slice 4): one slot
            bits = self.prog.bits(s.typ)
            if bits > 32:
                self.err(s.line, f"a local quark fits one 32-bit slot: "
                         f"{s.typ[1]} has {bits} bits")
            if s.init is not None:
                self.quark_value(s.init, s.typ, s.line, s.name)
            self.declare(s.name, s.typ, s.line)
            return
        if s.init is not None:
            self.assignable(s.typ, self.value(s.init), s.line, s.name,
                            s.init)
        self.declare(s.name, s.typ, s.line)

    def s_expr(self, s):
        if not isinstance(s.expr, Call):
            self.err(s.line, "an expression statement must be a call")
        self.call(s.expr)

    def s_assign(self, s):
        line, op, lhs, rhs = s.line, s.op, s.target, s.value
        if isinstance(lhs, Index) and isinstance(lhs.base, Name) and \
                lhs.base.name == "ew":
            self.site_assign(s)
            return
        if isinstance(lhs, Index):              # a[i] op= v
            typ = self.element(lhs, writing=True)
            if op != "=" and not isinstance(lhs.index, (Num, Name)):
                self.err(line, f"{op} on an array element takes a plain "
                         "index (a number or a name)")
        elif isinstance(lhs, Name) and self.local(lhs.name) is not None:
            typ = self.local(lhs.name)
            if typ[0] == "ref":             # writes what it refers to
                typ = typ[1]                # (never rebinds it, as in ulam)
        else:
            typ = self.member_type(lhs, line, whole_ok=True)
        if typ[0] == "quark":               # a whole quark (slice 4)
            if typ[1] in self.prog.elements:
                self.err(line, f"a whole {typ[1]} is not a value: assign "
                         "its members")
            if self.prog.bits(typ) == 0:
                self.err(line, f"a {typ[1]} has no bits to assign")
            if op != "=":
                self.err(line, f"{op} on a whole {typ[1]} (name a member)")
            lhs.typ = typ
            self.quark_value(rhs, typ, line, "=")
            return
        if op != "=" and typ[0] == "array":
            self.err(line, f"{op} on a whole array (name an element)")
        lhs.typ = typ
        shown = s.shown or op
        if op != "=" and is_bool(typ):
            self.err(line, f"{shown} needs an Unsigned or an Int")
        vt = self.value(rhs)
        if op != "=" and is_bool(vt):
            self.err(line, f"{op} takes an Unsigned or an Int, not a Bool")
        if op in ("/=", "%=") and isinstance(rhs, Num) and rhs.value == 0:
            self.err(line, f"{op} by 0")
        if op != "=" and (is_int(typ) or is_int(vt)):
            # x op= v is x = x op v: signed if either is an Int (ulam:
            # signed wins), and then only an Int can take the result
            s.signed = True
            self.widen(rhs, vt)
            self.assignable(typ, I32, line, shown)
            return
        self.assignable(typ, vt, line, "=", rhs if op == "=" else None)

    def widen(self, e, t):
        """e, of type t, meets an Int (signed wins): an Unsigned(32)
        that is no constant may exceed the Int range, so Gen saturates
        it there first (fit 32 us: at most INT_MAX); narrower ones always
        fit; a constant
        must fit."""
        lv = self.lit_value(e)
        if lv is not None:
            if lv > INT_MAX:
                self.err(e.line, f"{lv} is too big for an Int")
            return
        if t == U32:
            e.widen = True

    def element(self, e, writing=False):
        """a[i] (a an array local or member of self) -> the element type;
        stores the array's type on e.base."""
        base = e.base
        if isinstance(base, Name) and self.local(base.name) is not None:
            at = self.local(base.name)
            if at[0] == "ref" and at[1][0] != "quark":
                at = at[1]                  # an array through a reference
        elif isinstance(base, (Name, Dot)):
            at = self.member_type(base, e.line)
        else:
            self.err(e.line, "only ew[...] and arrays can be indexed")
        if at[0] != "array":
            self.err(e.line, f"only ew[...] and arrays can be indexed "
                     f"({show(at)} is no array)")
        base.typ = at
        it = self.value(e.index)
        if is_bool(it) or is_int(it):
            self.err(e.line, f"an array index is an Unsigned, not "
                     f"{'a Bool' if is_bool(it) else 'an Int'}")
        if isinstance(e.index, Num) and e.index.value >= at[2]:
            self.err(e.line, f"index {e.index.value} is past the end of "
                     f"{show(at)}")
        e.typ = at[1]
        return at[1]

    def site_assign(self, s):
        """ew[dst] = self / ew[src] / TYPE.instanceof."""
        line, lhs, src = s.line, s.target, s.value
        if s.op != "=":
            self.err(line, "only = for a whole site")
        self.window(lhs.base, line)
        if isinstance(src, Dot) and src.name == "instanceof":
            tname = src.obj.name if isinstance(src.obj, Name) else None
            self.type_name(tname, line, "instanceof")
            self.site(lhs.index)
            return
        if isinstance(src, Name) and (src.name in ("Empty", "Self") or
                                      src.name in self.prog.elements):
            self.err(line, f"a new atom is {src.name}.instanceof, as "
                     f"in ulam (ew[i] = {src.name}.instanceof)")
        if isinstance(src, Name) and src.name == "self":
            pass
        elif isinstance(src, Index):
            self.window(src.base, line)
            self.site(src.index)
        else:
            self.err(line, "a site takes self, ew[i], or "
                     "TYPE.instanceof (a new atom; TYPE an element, "
                     "Self or Empty)")
        self.site(lhs.index)

    def s_if(self, s):
        self.value(s.cond)
        self.stmt(s.then)
        if s.other is not None:
            self.stmt(s.other)

    def s_while(self, s):
        self.value(s.cond)
        self.loops += 1
        self.stmt(s.body)
        self.loops -= 1

    def s_for(self, s):
        self.scopes.append({})
        if s.init is not None:
            self.stmt(s.init)
        if s.cond is not None:
            self.value(s.cond)
        self.loops += 1
        self.stmt(s.body)
        self.loops -= 1
        if s.step is not None:
            self.stmt(s.step)
        self.scopes.pop()

    def s_break(self, s):
        if not self.loops:
            self.err(s.line, "break outside a loop")

    def s_continue(self, s):
        if not self.loops:
            self.err(s.line, "continue outside a loop")

    def s_return(self, s):
        if self.ret == ("void",):
            if s.value is not None:
                self.err(s.line, "a Void method returns no value")
            return
        if s.value is None:
            self.err(s.line, "return needs a value")
        if self.ret[0] == "ref":            # TYPE & m(...) (slice 4)
            self.ref_arg(s.value, self.ret[1], s.line, "the result",
                         "the return value")
            root = s.value
            while isinstance(root, Dot):
                root = root.obj
            if isinstance(root, Name) and \
                    self.local_type(root.name) is not None:
                self.err(s.line, f"returns a reference to local "
                         f"{root.name}, which is gone once the method "
                         "returns (as in ulam)")
            return
        self.assignable(self.ret, self.value(s.value), s.line, "return",
                        s.value)

    # -- expressions

    def value(self, e):
        """e's type, which must be a value (not Void)."""
        t = self.expr(e)
        if t is None:
            self.err(e.line, "a Void method has no value")
        return t

    def expr(self, e):
        t = self.type_of(e)
        e.typ = t
        return t

    def type_of(self, e):
        line = e.line
        if isinstance(e, Num):
            return BOOL if e.boolean else U32
        if isinstance(e, Name):
            t = self.local(e.name)
            if t is not None and t[0] == "ref":
                if t[1][0] == "quark":
                    self.err(line, f"{e.name} is a whole {t[1][1]}, not a "
                             "value (name a member)")
                return t[1]                 # through a reference
            if t is not None and t[0] == "quark":
                self.err(line, f"{e.name} is a whole {t[1]}, not a value "
                         "(name a member)")
            if t is not None:
                return t
            if e.name in self.elem.consts:      # a negative one is an Int
                return I32 if self.elem.consts[e.name] < 0 else U32
            return self.member_type(e, line)
        if isinstance(e, VCast):        # (TYPE) x (Int slice 2)
            return self.vcast(e)
        if isinstance(e, Neg):          # -x (Int slice 1)
            t = self.value(e.expr)
            if self.lit_value(e) is not None:
                e.const = self.lit_value(e)     # -3: an Int constant
                if e.const < -INT_MAX - 1:
                    self.err(line, f"{e.const} is too small for an Int")
                return I32
            if not is_int(t):
                self.err(line, f"unary - takes an Int, not {show(t)} (as in "
                         "ulam; cast it: -((Int) x))")
            return I32
        if isinstance(e, Dot):
            return self.member_type(e, line)
        if isinstance(e, Cast):
            self.err(line, "a cast makes a reference: TYPE & NAME = "
                     "(TYPE &) ew[i]; then NAME.member")
        if isinstance(e, Call):
            t = self.call(e)
            if t is not None and t[0] == "ref":     # TYPE & m(): read
                if t[1][0] == "quark":              # what it names
                    self.err(line, f"{e.fn.name}() returns a whole "
                             f"{t[1][1]}, not a value (name a member: "
                             f"{e.fn.name}().member)")
                return t[1]
            return t
        if isinstance(e, Bin):
            return self.binary(e)
        if isinstance(e, Not):
            self.value(e.expr)
            return BOOL
        if isinstance(e, Is):
            if not isinstance(e.site, Index):
                self.err(line, "is: ew[i] is TYPE")
            self.window(e.site.base, line)
            self.type_name(e.tname, line, "is")
            self.site(e.site.index)
            return BOOL
        if isinstance(e, IncDec):
            return self.incdec(e)
        if isinstance(e, Index):
            if isinstance(e.base, Name) and e.base.name == "ew":
                self.err(line, "a whole site is not a value (use ew[i] is "
                         "T)")
            return self.element(e)
        self.err(line, f"cannot compute {type(e).__name__.lower()}")

    def vcast(self, e):
        """(TYPE) x, as in ulam (Int slice 2): to an Int(n) or an
        Unsigned(n) from an Int, an Unsigned or a Bool (0 or 1),
        SATURATING in the destination type, as ulam's casts do ((Unsigned)
        -3 is 0, (Int(4)) 100 is 7); to a Bool only from a Bool (ulam
        refuses a number: compare it instead).  Its type is TYPE."""
        t = self.value(e.expr)
        to = e.to
        if t[0] == "array":
            self.err(e.line, f"({show(to)}): {show(t)} is an array (name "
                     "an element)")
        if is_bool(to) and not is_bool(t):
            self.err(e.line, f"(Bool) of {show(t)}: a number is no truth "
                     "value (as in ulam): compare it, as x != 0")
        return to

    def binary(self, e):
        op = e.op
        a = self.value(e.left)
        b = self.value(e.right)
        if op not in ("==", "!=") and "array" in (a[0], b[0]):
            self.err(e.line, f"{op}: an array is not a number or a truth "
                     "value (name an element)")
        if op in ("==", "!=") and a[0] == b[0] == "array" and a != b:
            self.err(e.line, f"{op} compares {show(a)} with {show(b)}")
        if op in ("/", "%") and isinstance(e.right, Num) and \
                e.right.value == 0:
            self.err(e.line, f"{op} by 0")
        if op in ("&&", "||"):
            return BOOL
        if is_int(a) or is_int(b):
            # Int slice 1, as in ulam: signed wins (Unsigned with Int is
            # signed: the op and the result), and an Int never mixes
            # with a Bool
            if is_bool(a) or is_bool(b):
                self.err(e.line, f"{op}: an Int does not mix with a Bool "
                         "(as in ulam)")
            e.signed = True
            self.widen(e.left, a)
            self.widen(e.right, b)
            return BOOL if op in COMPARISONS else I32
        if op in ("==", "!="):
            if is_bool(a) != is_bool(b):
                self.err(e.line, f"{op} compares a Bool with an Unsigned "
                         "(they do not mix, as in ulam)")
            return BOOL
        # + - < <= > >= still take a Bool as 0 or 1 (tests/locals.xulam,
        # methods.xulam and loops.xulam count truths that way): ulam
        # would want a cast, and xulam has none yet
        return BOOL if op in COMPARISONS else U32

    def incdec(self, e):
        op, x = e.op, e.target
        if isinstance(x, Name) and self.local(x.name) is not None:
            typ = self.local(x.name)
            if typ[0] == "ref" and typ[1][0] != "quark":
                typ = typ[1]                # through a reference
        elif not isinstance(x, (Name, Dot)):
            self.err(e.line, f"{op} needs a local or a member of self")
        else:
            typ = self.member_type(x, e.line)
        if typ[0] not in ("u", "i"):
            self.err(e.line, f"{op} needs an Unsigned or an Int")
        return typ

    def call(self, e):
        """A call's type: its method's return type, None for Void."""
        line, fn, args = e.line, e.fn, e.args
        if isinstance(fn, Dot) and isinstance(fn.obj, Name) and \
                fn.obj.name == "super":
            # super.getColor(s): UrSelf's, the declared color (white if
            # none), as in ulam; xulam has no inheritance yet, so super
            # is always UrSelf and this is the only super call
            if fn.name != "getColor" or len(args) != 1:
                self.err(line, "super.getColor(selector) is the only super "
                         "call so far (UrSelf's: the declared color=)")
            if is_bool(self.value(args[0])):
                self.err(line, "super.getColor takes an Unsigned, not a "
                         "Bool")
            e.typ = ARGB
            return ARGB
        if isinstance(fn, Dot) and isinstance(fn.obj, Name) and \
                fn.obj.name == "random":
            want = {"between": 2, "oneIn": 1, "oddsOf": 2}.get(fn.name)
            if want is None:
                self.err(line, f"random has no {fn.name} (between, oneIn, "
                         "oddsOf)")
            if len(args) != want:
                self.err(line, f"random.{fn.name} takes {want} "
                         "argument(s)")
            for a in args:
                at = self.value(a)
                if is_bool(at) or is_int(at):
                    self.err(line, f"random.{fn.name} takes Unsigneds, "
                             f"not {'a Bool' if is_bool(at) else 'an Int'}")
            self.does(line, "draws random numbers")
            t = U32 if fn.name == "between" else BOOL      # oneIn, oddsOf
            e.typ = t
            return t
        if isinstance(fn, Dot) and isinstance(fn.obj, Index):
            if fn.name != "isAccessible" or args:
                self.err(line, "a site's only method is ew[i].isAccessible()")
            self.window(fn.obj.base, line)
            self.site(fn.obj.index)
            e.typ = BOOL
            return BOOL
        if isinstance(fn, Dot):
            # OBJ.m(args): a quark's method, OBJ a quark member of self,
            # of a reference, or a reference (slice 3); OBJ is its self
            otyp = self.member_type(fn.obj, line, whole_ok=True)
            if otyp[0] != "quark":
                self.err(line, f"{fn.name}: only quarks have methods (not "
                         f"{show(otyp)})")
            if otyp[1] in self.prog.elements:
                self.err(line, f"{fn.name}: calling another element's "
                         "methods comes later (a quark's work)")
            owner = otyp[1]
        elif isinstance(fn, Name):
            owner = self.elem.name
        else:
            self.err(line, "unknown method")
        table = self.prog.mtables[owner]
        m = table.get((fn.name, len(args)))
        if m is None:
            have = sorted(k[1] for k in table if k[0] == fn.name)
            if have:
                self.err(line, f"{fn.name} takes "
                         f"{' or '.join(map(str, have))} argument(s)")
            self.err(line, "unknown method" if owner == self.elem.name
                     else f"{owner} has no method {fn.name}")
        if fn.name == "behave" and not self.quark and owner == self.elem.name:
            self.err(line, "behave() cannot be called")
        for a, p in zip(args, m.params):
            if p.typ[0] == "ref":
                self.ref_arg(a, p.typ[1], line, p.name)
            else:
                self.assignable(p.typ, self.value(a), line, p.name, a)
        self.prog.calls[self.cur].setdefault(self.prog.mkey(owner, m), line)
        e.owner, e.method = owner, m        # (Gen)
        t = None if m.ret == ("void",) else m.ret
        e.typ = t
        return t

    def ref_arg(self, a, want, line, name, what="the argument"):
        """What a reference parameter (or, slice 4, a TYPE & method's
        return) named name refers to, of type want exactly: self, a
        member (of self, of a local or of a reference), a local, a
        reference, (TYPE &) ew[i] (plus members), or what a TYPE &
        method returns."""
        if isinstance(a, Name) and a.name == "self":
            got = ("quark", self.elem.name)
        elif not isinstance(a, (Name, Dot, Cast, Call)):
            self.err(line, f"{name} is a reference: pass a member, a "
                     "local, a reference, self or (TYPE &) ew[i]")
        else:
            got = self.member_type(a, line, whole_ok=True, casting=True)
            root = a
            while isinstance(root, Dot):
                root = root.obj
            if isinstance(root, Cast):      # (member_type skipped it)
                self.window(root.expr.base, line)
                self.site(root.expr.index)
            lt = self.local_type(a.name) if isinstance(a, Name) else None
            if is_int(lt) and lt[1] < 32:
                self.addressed.add(a.name)
        if got != want:
            self.err(line, f"{name} is {show(want)} &, but {what} is "
                     f"{show(got)}")


# --------------------------------------------------------------- codegen

def type_bits(typ):
    """Bits of a scalar or array type."""
    if typ[0] == "array":
        return type_bits(typ[1]) * typ[2]
    return typ[1] if typ[0] in ("u", "i") else 1


def member_line(name, typ):
    if typ[0] == "array":               # one packed member (getel/setel)
        return f"  unsigned {name} {type_bits(typ)}"
    if typ[0] == "u":
        return f"  unsigned {name} {typ[1]}"
    if typ[0] == "i":                   # bcpasm: an Int(n) field
        return f"  int {name} {typ[1]}"
    if typ[0] == "bool":
        return f"  bool {name}"
    return f"  {typ[1]} {name}"


class NeedSlot(Exception):
    """A for loop counter cannot live on the operand stack (it is
    assigned in the body, or read too deep to reach with dup/over): the
    loop named by .name is redone with the counter in a local slot."""

    def __init__(self, name):
        super().__init__(name)
        self.name = name


# operand stack effect of each emitted instruction (call and enter are
# worked out from the method)
EFFECT = {"push": 1, "dup": 1, "drop": -1, "swap": 0, "over": 1,
          "add": -1, "sub": -1, "eq": -1, "lt": -1, "jmp": 0, "jz": -1,
          "jnz": -1, "ret": 0, "halt0": 0, "halt1": 0, "getf": 0,
          "setf": -2, "copy": -2, "empty": -1, "between": -1, "onein": 0,
          "getm": 0, "setm": -2, "loadl": 1, "storel": -1, "new": -1,
          "getel": -1, "setel": -2, "mul": -1, "div": -1, "mod": -1,
          "bind": 0, "cast": 0, "getr": 0, "setr": -2, "addr": -1,
          "refl": 1, "fit": 0, "sadd": -1, "ssub": -1, "smul": -1,
          "sdiv": -1, "smod": -1, "slt": -1}

COMPARISONS = ("==", "!=", "<", "<=", ">", ">=")
ARITHMETIC = {"+": "add", "-": "sub", "*": "mul", "/": "div", "%": "mod"}


class Gen:
    """Code for one element.

    Loops are rotated (the test at the bottom: one jump per pass, not
    two).  A for loop whose init declares an Unsigned counter and whose
    step only changes that counter keeps the counter ON THE OPERAND
    STACK instead of in a local slot, the way hand-written FB4 does;
    reads become dup / over, found by tracking the operand stack depth
    (self.depth) through every emitted instruction.  If the body assigns
    the counter or reads it deeper than over can reach, the loop is
    compiled again with a slot (NeedSlot)."""

    def __init__(self, prog, path, elem):
        self.prog, self.path = prog, path
        self.line, self.name, self.num = elem.line, elem.name, elem.num
        self.members, self.consts = elem.members, elem.consts or {}
        self.meta = elem.meta
        # a quark (slice 3): its methods take self, a reference, as a
        # hidden first argument (local slot 0)
        self.quark = isinstance(elem, Quark)
        self.methods = prog.mtables[elem.name]
        self.out = []
        self.nlabel = 0
        self.depth = 0

    def err(self, line, msg):
        raise CompileError(f"{self.path}:{line}: {msg}")

    def emit(self, s, effect=None):
        """One instruction; effect: its operand stack effect, if not
        EFFECT's (a call's)."""
        self.out.append(f"        {s}")
        self.depth += EFFECT[s.split()[0]] if effect is None else effect

    def snapshot(self):
        return (len(self.out), self.nlabel, dict(self.locals),
                [set(x) for x in self.scopes], self.depth,
                dict(self.stackvars), list(self.counters), list(self.loops))

    def restore(self, snap):
        (n, self.nlabel, self.locals, self.scopes, self.depth,
         self.stackvars, self.counters, self.loops) = snap
        del self.out[n:]

    def label(self, lab):
        self.out.append(f"{lab}:")

    def new_label(self, what):
        self.nlabel += 1
        return f"L{self.nlabel}_{what}"

    # -- methods

    def compile(self, used=None):
        """The .bcpasm lines.  used: for a quark, the keys (Program.mkey)
        of the methods anything calls; only those are emitted."""
        if self.quark:
            lines = [f"quark {self.name}"]
            lines += [member_line(m.name, m.typ) for m in self.members]
            for m in self.methods.values():
                if self.prog.mkey(self.name, m) in used:
                    self.method(m)
            return lines + [""] + self.out
        lines = [f"element {self.name} {self.num}"]
        lines += [f"meta {k} {v}" for k, v in self.meta.items()]
        lines += [member_line(m.name, m.typ) for m in self.members]
        ms = sorted(self.methods.values(), key=lambda m: m.name != "behave")
        for m in ms:
            self.method(m)
        if ("getColor", 1) in self.methods:
            # the host's entry (BytePhys.h 'COLORS'): the selector comes
            # preloaded; the color is left on the stack at the halt
            self.out += ["; getColor for the host: selector -- color",
                         "colorfunc c_getColor",
                         "c_getColor:",
                         "        call " + self.prog.label(
                             self.name, self.methods[("getColor", 1)]),
                         "        halt1"]
        return lines + [""] + self.out

    def method(self, m):
        line, name, ret, params, body = m.line, m.name, m.ret, m.params, \
            m.body
        self.ret = ret
        self.addressed = getattr(m, "addressed", set())     # (Check)
        self.is_behave = name == "behave" and not self.quark
        self.locals = {}            # name -> (slot, type); flat per method
        self.scopes = [set()]
        self.loops = []
        self.stackvars = {}         # for counter name -> its stack index
        self.counters = []          # stack indexes of live for counters
        self.depth = 0              # operand stack depth after enter
        if self.quark:              # the hidden self, slot 0
            self.declare("self", ("ref", ("quark", self.name)), line)
        for p in params:
            self.declare(p.name, p.typ, line)
        nargs = len(params) + (1 if self.quark else 0)
        self.out.append(f"; {'Void' if ret == ('void',) else 'value'} "
                        f"{name}() -- {self.path}:{line}")
        enter_at = len(self.out)
        self.label(self.prog.label(self.name, m))
        self.out.append(None)       # the enter, once the locals are known
        self.stmt(body)
        if self.is_behave:
            self.emit("halt1             ; end of behave: commit")
        elif ret == ("void",):
            self.emit("ret")
        else:                       # (a ref 0 names Empty at site 0: any
            self.emit("push 0            ; fell off the end: 0")
            self.emit("ret")        # use of it faults BF_TYPE)
        n = len(self.locals)
        if n > 255:
            self.err(line, "too many locals")
        if n:
            names = [k.lstrip("~").split("#")[0] for k, _ in
                     sorted(self.locals.items(), key=lambda kv: kv[1][0])]
            self.out[enter_at + 1] = (f"        enter {nargs} {n}"
                                      f"         ; {', '.join(names)}")
        else:
            del self.out[enter_at + 1]

    def declare(self, name, typ, line):
        if name in self.stackvars:
            raise NeedSlot(name)    # shadowing a stack counter: use a slot
        slot = len(self.locals)
        key = name if name not in self.locals else f"{name}#{slot}"
        self.locals[key] = (slot, typ)
        self.scopes[-1].add(name)
        return slot

    def find_local(self, name):
        # the most recent declaration of name still in scope
        for key in reversed(list(self.locals)):
            if key.split("#")[0] == name:
                return self.locals[key]
        return None

    def load_local(self, name, loc):
        """Push value local name (its (slot, type) loc).  A narrow Int
        passed by reference somewhere in the method (Check's addressed)
        may hold only its w bits, as a callee wrote them: read it
        sign-extended through its ref."""
        slot, typ = loc
        if is_int(typ) and typ[1] < 32 and name in self.addressed:
            self.emit(f"refl {slot}           ; {name}")
            self.emit(f"getr s0 {typ[1]}")
        else:
            self.emit(f"loadl {slot}")

    def value_local(self, name):
        """find_local, but None for a reference (what it names is read
        and written through getr/setr, not loadl/storel)."""
        loc = self.find_local(name)
        return None if loc is None or loc[1][0] == "ref" else loc

    def member(self, name):
        for m in self.members:
            if m.name == name:
                return m.typ
        return None

    # -- statements

    def stmt(self, s):
        kind, line = s.kind, s.line
        d = self.depth
        getattr(self, "s_" + kind)(s)
        if self.depth != d:
            raise CompileError(f"{self.path}:{line}: INTERNAL: {kind} "
                               f"left the operand stack at {self.depth}, "
                               f"not {d}")

    def s_block(self, s):
        self.scopes.append(set())
        saved = dict(self.locals)
        for x in s.body:
            self.stmt(x)
        # names leave scope; their slots stay allocated (flat frame)
        gone = self.scopes.pop()
        for key in list(self.locals):
            if key not in saved and key.split("#")[0] in gone:
                slot, typ = self.locals.pop(key)
                self.locals[f"~{key}#{slot}"] = (slot, typ)

    def s_local(self, s):
        line, name, typ, init = s.line, s.name, s.typ, s.init
        if s.ref:
            # TYPE & r = (CAST &) ew[i].m... (cast, then step to m...), or
            # = m(...).m... (slice 4): the ref goes into r's slot
            self.ref_value(init)
            slot = self.declare(name, typ, line)
            self.emit(f"storel {slot}          ; {name}")
            return
        if init is not None and typ[0] == "quark":
            self.quark_value(init, typ)     # a local quark (slice 4)
        elif init is not None:
            self.value(init)
        slot = self.declare(name, typ, line)
        if init is not None:
            self.store_local(slot, typ, getattr(init, "typ", None))
        else:                       # zero it every time it is reached
            self.emit("push 0")     # (a loop body reuses the slot)
            self.emit(f"storel {slot}")

    def s_expr(self, s):
        if self.call(s.expr) is not None:
            self.emit("drop              ; unused result")

    def s_assign(self, s):
        line, op, lhs, rhs = s.line, s.op, s.target, s.value
        if isinstance(lhs, Index) and getattr(lhs.base, "typ", None):
            self.array_store(s)                 # a[i] op= v (Check typed
            return                              # its base; never ew's)
        if isinstance(lhs, Index):              # ew[dst] = src (Check
            src = rhs                           # made sure of its form)
            if isinstance(src, Dot):
                # ew[dst] = TYPE.instanceof: a new atom, as in ulam
                tname = self.type_name(src.obj.name)
                self.value(lhs.index)
                self.emit("empty" if tname == "Empty" else f"new {tname}")
                return
            if isinstance(src, Name):           # self
                self.emit("push 0            ; self")
            else:                               # ew[i]
                self.value(src.index)
            self.value(lhs.index)
            self.emit("copy")
            return
        if isinstance(lhs, Name) and lhs.name in self.stackvars:
            raise NeedSlot(lhs.name)    # the body changes the counter
        if lhs.typ[0] == "quark":       # a whole quark (slice 4)
            loc = self.value_local(lhs.name) if isinstance(lhs, Name) \
                else None
            if loc is not None:         # into a local quark
                self.quark_value(rhs, lhs.typ)
                self.emit(f"storel {loc[0]}")
                return
            self.ref_value(lhs)
            self.quark_value(rhs, lhs.typ)
            self.emit(f"setr 0 {self.prog.bits(lhs.typ)}   ; whole "
                      f"{lhs.typ[1]}")
            return
        signed = getattr(s, "signed", False)    # (Check: an Int involved)
        if isinstance(lhs, Name) and self.value_local(lhs.name) is not None:
            loc = self.value_local(lhs.name)
            if op == "=":
                self.value(rhs)
            else:
                self.load_local(lhs.name, loc)
                self.value(rhs)
                self.emit(self.arith(op[:-1], signed))
            self.store_local(loc[0], loc[1],
                             getattr(rhs, "typ", None) if op == "=" else None)
            return
        push, path = self.ref_path(lhs)
        push()
        d = self.small_step(op, rhs)
        if d is not None:               # x += k, x -= k, x++: one addr
            self.emit(f"addr {path} {d}")   # (signed for an Int field)
            return
        if op == "=":
            self.value(rhs)
        else:
            self.emit("dup")
            self.emit(f"getr {path}")
            self.value(rhs)
            self.emit(self.arith(op[:-1], signed))
        if is_bool(lhs.typ):
            self.to_bool()
        self.emit(f"setr {path}")

    @staticmethod
    def arith(op, signed):
        """The instruction for arithmetic op: Int's saturating signed one
        (BytePhys.h 'EXT') when the result is an Int."""
        return SIGNED[op] if signed else ARITHMETIC[op]

    @staticmethod
    def small_step(op, rhs):
        """addr's d for x += k / x -= k with k a number (or -number) it
        can carry, else None."""
        if isinstance(rhs, Neg) and isinstance(rhs.expr, Num) and \
                not rhs.expr.boolean:
            k = -rhs.expr.value
        elif isinstance(rhs, Num) and not rhs.boolean:
            k = rhs.value
        else:
            return None
        if op not in ("+=", "-="):
            return None
        d = k if op == "+=" else -k
        return d if -128 <= d <= 127 else None

    def s_if(self, s):
        cond, then, other = s.cond, s.then, s.other
        jump = then
        while isinstance(jump, Block) and len(jump.body) == 1:
            jump = jump.body[0]
        if other is None and isinstance(jump, (Break, Continue)) and \
                self.loops:
            # if (c) break; / if (c) continue;  ->  one conditional jump
            lend, lcont = self.loops[-1]
            self.cond_true(cond, lend if isinstance(jump, Break) else lcont)
            return
        lelse = self.new_label("else")
        self.cond_false(cond, lelse)
        self.stmt(then)
        if other is None:
            self.label(lelse)
            return
        lend = self.new_label("endif")
        self.emit(f"jmp {lend}")
        self.label(lelse)
        self.stmt(other)
        self.label(lend)

    def s_while(self, s):
        """Rotated: jmp test; top: body; test: if cond goto top."""
        cond, body = s.cond, s.body
        ltop, ltest, lend = (self.new_label("while"),
                             self.new_label("wtest"), self.new_label("wend"))
        self.emit(f"jmp {ltest}")
        self.label(ltop)
        self.loops.append((lend, ltest))
        self.stmt(body)
        self.loops.pop()
        self.label(ltest)
        self.cond_true(cond, ltop)
        self.label(lend)

    def s_for(self, s):
        init, step = s.init, s.step
        if (isinstance(init, Local) and init.typ == ("u", 32) and
                isinstance(step, Assign) and isinstance(step.target, Name)
                and step.target.name == init.name):
            snap = self.snapshot()
            try:
                self.for_on_stack(s)
                return
            except NeedSlot as e:
                if e.name != init.name:
                    raise               # an outer loop's counter
                self.restore(snap)
        self.for_in_slot(s)

    def for_on_stack(self, s):
        """for (Unsigned i = a; cond; i op= e) with i on the operand
        stack:  push a; jmp test; top: body; next: step; test: if cond
        goto top; end: drop."""
        init, cond, step, body = s.init, s.cond, s.step, s.body
        name = init.name
        if init.init is not None:
            self.value(init.init)
        else:
            self.emit("push 0")
        outer = self.stackvars.get(name)
        self.stackvars[name] = self.depth - 1
        self.counters.append(self.depth - 1)
        ltop, lnext, ltest, lend = (self.new_label("for"),
                                    self.new_label("next"),
                                    self.new_label("ftest"),
                                    self.new_label("fend"))
        self.out[-1] += f"  ; {name} (on the stack)"
        self.emit(f"jmp {ltest}")
        self.label(ltop)
        self.loops.append((lend, lnext))
        self.stmt(body)
        self.loops.pop()
        self.label(lnext)
        op, rhs = step.op, step.value   # the counter is on top here
        self.value(rhs)
        if op == "=":
            self.emit("swap")
            self.emit("drop")
        else:
            self.emit(ARITHMETIC[op[:-1]])
        self.label(ltest)
        if cond is None:
            self.emit(f"jmp {ltop}")
        else:
            self.cond_true(cond, ltop)
        self.label(lend)
        self.emit(f"drop              ; {name}")
        self.counters.pop()
        if outer is None:
            del self.stackvars[name]
        else:
            self.stackvars[name] = outer

    def for_in_slot(self, s):
        """Rotated, counter in a local: init; jmp test; top: body; next:
        step; test: if cond goto top."""
        init, cond, step, body = s.init, s.cond, s.step, s.body
        self.scopes.append(set())
        if init is not None:
            self.stmt(init)
        ltop, lnext, ltest, lend = (self.new_label("for"),
                                    self.new_label("next"),
                                    self.new_label("ftest"),
                                    self.new_label("fend"))
        if cond is not None:
            self.emit(f"jmp {ltest}")
        self.label(ltop)
        self.loops.append((lend, lnext))
        self.stmt(body)
        self.loops.pop()
        self.label(lnext)
        if step is not None:
            self.stmt(step)
        if cond is None:
            self.emit(f"jmp {ltop}")
        else:
            self.label(ltest)
            self.cond_true(cond, ltop)
        self.label(lend)
        gone = self.scopes.pop()
        for key in list(self.locals):
            if key.split("#")[0] in gone and not key.startswith("~"):
                slot, typ = self.locals.pop(key)
                self.locals[f"~{key}#{slot}"] = (slot, typ)

    def s_break(self, s):
        self.emit(f"jmp {self.loops[-1][0]}")

    def s_continue(self, s):
        self.emit(f"jmp {self.loops[-1][1]}")

    def s_return(self, s):
        val = s.value
        d = self.depth
        if self.ret == ("void",):
            if self.is_behave:
                self.emit("halt1             ; return: commit")
            else:
                for _ in self.counters:     # leave the caller's stack clean
                    self.emit("drop              ; a loop counter")
                self.emit("ret")
            self.depth = d              # what follows is another path
            return
        if self.ret[0] == "ref":        # TYPE & m(...): the ref (slice 4)
            self.ref_value(val)
        else:
            self.value(val)
            self.fit(self.ret, getattr(val, "typ", None))
        for _ in self.counters:         # drop loop counters under the value
            self.emit("swap")
            self.emit("drop              ; a loop counter")
        self.emit("ret")
        self.depth = d

    # -- helpers

    @staticmethod
    def fits(src, typ):
        """Whether every value of type src already is one of typ, so a
        store needs no clamp: the same kind (Int, Unsigned or array, a
        Bool into a Bool) and no wider.  src None: unknown."""
        if src is None:
            return False
        if is_bool(typ) or is_bool(src):
            return is_bool(typ) and is_bool(src)
        if src[0] != typ[0] or src[0] not in ("u", "i", "array"):
            return False
        return type_bits(src) <= type_bits(typ) and (
            src[0] != "array" or src == typ)

    def fit(self, typ, src=None):
        """( v -- v as typ holds it ): clamp to an Unsigned(n)'s, an
        Int(n)'s or a small array's bits; a Bool is 0 or 1.  Nothing
        when src, the value's type (Check's), already fits (Int slice
        2)."""
        if self.fits(src, typ):
            return
        if typ[0] == "bool":
            self.to_bool()
        elif typ[0] in ("u", "array") and type_bits(typ) < 32:
            self.clamp(type_bits(typ))
        elif typ[0] == "i" and typ[1] < 32:
            self.emit(f"fit {typ[1]} ss        ; saturate to Int({typ[1]})")

    def store_local(self, slot, typ, src=None):
        self.fit(typ, src)
        self.emit(f"storel {slot}")

    def clamp(self, bits):
        """( v -- min(v, 2^bits - 1) ): one fit since Int slice 1 (was
        dup, push, lt, jnz, drop, push)."""
        self.emit(f"fit {bits}           ; saturate to {bits} bits")

    def to_bool(self):
        self.emit("push 0")
        self.emit("eq")
        self.emit("push 0")
        self.emit("eq")

    @staticmethod
    def shape(at):
        """getel/setel's W N for array type at."""
        return f"{type_bits(at[1])} {at[2]}"

    def array_store(self, s):
        """a[i] op= v: ( -- ), a an array local or member of self."""
        lhs, op = s.target, s.op
        base, at = lhs.base, lhs.base.typ
        loc = self.value_local(base.name) if isinstance(base, Name) else None
        if loc is None:
            push, path = self.ref_path(base)
            push()
            self.emit("dup")
            self.emit(f"getr {path}")
        else:
            self.emit(f"loadl {loc[0]}")
        self.value(lhs.index)
        if op == "=":
            self.value(s.value)
        else:                           # the element's old value first
            self.value(lhs)
            self.value(s.value)
            self.emit(ARITHMETIC[op[:-1]])
        self.emit(f"setel {self.shape(at)}")
        if loc is None:
            self.emit(f"setr {path}")
        else:
            self.emit(f"storel {loc[0]}")

    def ref_path(self, e):
        """A member a.b.c of self, or r.b.c of a runtime reference r
        (Check resolved it) -> (a function emitting the ref, the bcpasm
        path for getr/setr/addr).  Self's ref is a constant, its type
        number (BytePhys.h 'REFS': site 0, first bit 0, valid)."""
        names = []
        while isinstance(e, Dot):
            names.append(e.name)
            e = e.obj
        names.reverse()
        if isinstance(e, Call):         # m().b.c: what it returns (slice 4)
            target = e.method.ret[1]
            push = lambda: self.call(e)
            if target[0] != "quark":
                return push, self.raw_path(target)
            return push, f"{target[1]}.{'.'.join(names)}"
        loc = self.find_local(e.name)
        if loc is not None and loc[1][0] == "ref":
            slot, (_, target) = loc
            push = lambda: self.emit(f"loadl {slot}           ; {e.name}")
            if target[0] != "quark":    # Unsigned & x: the bits it names
                return push, self.raw_path(target)
            return push, f"{target[1]}.{'.'.join(names)}"
        if loc is not None and loc[1][0] == "quark":
            slot, (_, qname) = loc      # a local quark's member (slice 4)
            push = lambda: self.emit(f"refl {slot}           ; {e.name}")
            return push, f"{qname}.{'.'.join(names)}"
        return (self.push_self,
                f"{self.name}.{'.'.join([e.name] + names)}")

    @staticmethod
    def raw_path(target):
        """getr/setr/addr's OFF W for the bits a scalar ref names: 0 W,
        or s0 W for an Int (REF_OFF_SIGNED).  (No comment: addr puts its
        D after the path.)"""
        return f"{'s' if is_int(target) else ''}0 {type_bits(target)}"

    def push_self(self):
        """Self's ref: an element's is the constant, its type number; a
        quark method's is its hidden first argument."""
        if self.quark:
            self.emit(f"loadl {self.find_local('self')[0]}           ; self")
        else:
            self.emit(f"push {self.num}           ; self")

    def ref_value(self, e):
        """Push the ref a reference argument passes: self, a member of
        self or of a reference (its first bit), a reference, or (TYPE &)
        ew[i] and members (Check made sure).  Self's members are a
        constant in an element: type | first bit << 16."""
        names = []
        while isinstance(e, Dot):
            names.append(e.name)
            e = e.obj
        names.reverse()
        if isinstance(e, Name) and e.name == "self":
            root = self.name
            self.push_self()
        elif isinstance(e, Cast):
            root = e.rname
            self.value(e.expr.index)
            self.emit(f"cast {root}       ; ({e.tname} &) ew[...]")
        elif isinstance(e, Call):       # what a TYPE & method returns
            self.call(e)
            target = e.method.ret[1]
            if target[0] != "quark":
                return
            root = target[1]
        elif e.name in self.stackvars:  # a for counter: give it a slot
            raise NeedSlot(e.name)
        elif self.find_local(e.name) is not None:
            slot, typ = self.find_local(e.name)
            if typ[0] != "ref":         # a local itself (slice 4)
                self.emit(f"refl {slot}           ; {e.name}")
                if typ[0] != "quark":
                    return
                root = typ[1]
            else:
                self.emit(f"loadl {slot}           ; {e.name}")
                target = typ[1]
                if target[0] != "quark":
                    return
                root = target[1]
        else:                           # a member of self
            root, names = self.name, [e.name] + names
            if not self.quark:
                off = self.prog.offset(root, names)
                self.emit(f"push {self.num | off << 16}  ; "
                          f"self.{'.'.join(names)}")
                return
            self.push_self()
        off = self.prog.offset(root, names)
        if off:
            self.emit(f"push {off << 16}  ; .{'.'.join(names)}: from "
                      f"bit {off}")
            self.emit("add")

    def convert(self, src, to):
        """( v -- v as to ): a value cast's work (Int slice 2; Check made
        sure it is one), saturating in to; nothing when every src value
        already fits (a Bool is 0 or 1, an Unsigned(1))."""
        if is_bool(to):
            return
        if is_bool(src):
            src = ("u", 1)
        n = to[1]
        if is_int(to):
            if is_int(src) and src[1] > n:
                self.emit(f"fit {n} ss        ; (Int({n}))")
            elif src[0] == "u" and src[1] >= n:
                self.emit(f"fit {n} us        ; (Int({n})) of an Unsigned")
        elif is_int(src):
            self.emit(f"fit {n} su        ; (Unsigned({n})) of an Int")
        elif src[1] > n:
            self.emit(f"fit {n}           ; (Unsigned({n}))")

    def quark_value(self, e, typ):
        """Push a whole quark of type typ (slice 4; Check made sure of
        e): a local quark's slot, else its bits through a ref."""
        loc = self.value_local(e.name) if isinstance(e, Name) else None
        if loc is not None:
            self.emit(f"loadl {loc[0]}")
            return
        self.ref_value(e)
        self.emit(f"getr 0 {self.prog.bits(typ)}   ; whole {typ[1]}")

    # -- expressions

    def value(self, e):
        """Push e's value; an Unsigned(32) meeting an Int (Check.widen)
        is saturated into the Int range first (signed wins, as in ulam,
        without a huge Unsigned turning negative)."""
        self.value1(e)
        if getattr(e, "widen", False):
            self.emit("fit 32 us         ; an Unsigned as an Int")

    def value1(self, e):
        if isinstance(e, Num):
            self.emit(f"push {e.value}")
        elif isinstance(e, Neg) and getattr(e, "const", None) is not None:
            self.emit(f"push {e.const & 0xffffffff}  ; {e.const}")
        elif isinstance(e, VCast):      # (TYPE) x: at most one fit
            self.value(e.expr)
            self.convert(e.expr.typ, e.to)
        elif isinstance(e, Neg):        # -x: 0 - x, saturating (Int)
            self.emit("push 0")
            self.value(e.expr)
            self.emit("ssub")
        elif isinstance(e, Name) and e.name in self.stackvars:
            k = self.depth - self.stackvars[e.name] - 1
            if k == 0:
                self.emit(f"dup               ; {e.name}")
            elif k == 1:
                self.emit(f"over              ; {e.name}")
            else:
                raise NeedSlot(e.name)  # too deep for dup/over
        elif isinstance(e, Name):
            name = e.name
            loc = self.value_local(name)
            if loc is not None:
                self.load_local(name, loc)
            elif name in self.consts:
                self.emit(f"push {self.consts[name] & 0xffffffff}  ; "
                          f"{name}")
            else:
                push, path = self.ref_path(e)
                push()
                self.emit(f"getr {path}")
        elif isinstance(e, Dot):
            push, path = self.ref_path(e)
            push()
            self.emit(f"getr {path}")
        elif isinstance(e, Call):
            self.call(e)
            m = getattr(e, "method", None)
            if m is not None and m.ret[0] == "ref":     # read what the
                path = self.raw_path(m.ret[1])          # ref names
                self.emit(f"getr {path}       ; {e.fn.name}()'s")
        elif isinstance(e, Bin) and e.op in ARITHMETIC:
            self.value(e.left)
            self.value(e.right)
            self.emit(self.arith(e.op, getattr(e, "signed", False)))
        elif isinstance(e, Bin) and e.op in COMPARISONS:
            self.compare(e)
        elif isinstance(e, Is):
            self.is_test(e)
        elif isinstance(e, IncDec):
            self.incdec(e)
        elif isinstance(e, Index):          # a[i] (Check: an array)
            self.value(e.base)
            self.value(e.index)
            self.emit(f"getel {self.shape(e.base.typ)}")
        elif isinstance(e, (Bin, Not)):     # && || ! as a value
            lf, lend = self.new_label("f"), self.new_label("v")
            self.cond_false(e, lf)
            d = self.depth
            self.emit("push 1")
            self.emit(f"jmp {lend}")
            self.depth = d              # the other path
            self.label(lf)
            self.emit("push 0")
            self.label(lend)
        else:
            raise CompileError(f"{self.path}:{e.line}: INTERNAL: cannot "
                               f"compute {type(e).__name__}")

    def incdec(self, e):
        """++x / --x push the new value, x++ / x-- the old (as in ulam);
        either way x changes as x += 1 / x -= 1 would (saturating, then
        clamped to x's bits), and ++x's value is what x now holds."""
        when, op, x, typ = e.when, e.op, e.target, e.typ
        if isinstance(x, Name) and x.name in self.stackvars:
            raise NeedSlot(x.name)      # the body changes the counter
        step = self.arith("+" if op == "++" else "-", is_int(typ))
        if isinstance(x, Name) and self.value_local(x.name) is not None:
            loc = self.value_local(x.name)
            slot = loc[0]
            self.load_local(x.name, loc)
            if when == "post":
                self.emit("dup               ; the old value")
            self.emit("push 1")
            self.emit(step)
            self.fit(typ)
            if when == "pre":
                self.emit("dup               ; the new value")
            self.emit(f"storel {slot}")
            return
        push, path = self.ref_path(x)   # addr steps and clamps it
        d = 1 if op == "++" else -1
        push()
        self.emit("dup")
        if when == "pre":
            self.emit(f"addr {path} {d}")
            self.emit(f"getr {path}       ; the new value")
        else:
            self.emit(f"getr {path}       ; the old value")
            self.emit("swap")
            self.emit(f"addr {path} {d}")

    def type_name(self, tname):
        """An element type named in code (Check made sure of it): Self
        is the element being defined, as in ulam -> the element's name."""
        return self.name if tname == "Self" else tname

    def is_test(self, e):
        site, tname = e.site, e.tname
        shown = tname
        tname = self.type_name(tname)
        num = 0 if tname == "Empty" else self.prog.elements[tname][1].num
        self.value(site.index)
        self.emit("getf type")
        self.emit(f"push {num}           ; {tname}"
                  + (" (Self)" if shown == "Self" else ""))
        self.emit("eq")

    def compare(self, e):
        """Push 1 or 0 for a comparison."""
        op, a, b = e.op, e.left, e.right
        self.value(a)
        self.value(b)
        if op in (">", "<="):
            self.emit("swap")
        self.emit("eq" if op in ("==", "!=") else self.less(e))
        if op in ("!=", ">=", "<="):
            self.emit("push 0")
            self.emit("eq")

    @staticmethod
    def less(e):
        """lt, or Int's slt when comparison e is signed (Check)."""
        return "slt" if getattr(e, "signed", False) else "lt"

    def call(self, e):
        """Push a call's result; return its type (None for Void)."""
        fn, args = e.fn, e.args
        if isinstance(fn, Dot) and isinstance(fn.obj, Name) and \
                fn.obj.name == "super":     # super.getColor(s): a constant
            self.value(args[0])
            self.emit("drop              ; (the selector)")
            rgb = int(self.meta["color"], 0) & 0xffffff \
                if "color" in self.meta else 0xffffff
            self.emit(f"push {0xff000000 | rgb}  ; super.getColor: "
                      + ("color=" if "color" in self.meta else "white"))
            return e.typ
        if isinstance(fn, Dot) and isinstance(fn.obj, Name) and \
                fn.obj.name == "random":
            if fn.name == "oddsOf":
                # oddsOf(a, b), as MFM's: create(b) < a, one draw; a is
                # evaluated first (arguments go left to right)
                self.value(args[0])
                self.emit("push 0")
                self.value(args[1])
                self.emit("push 1")
                self.emit("sub")
                self.emit("between           ; create(b) = between(0, b-1)")
                self.emit("swap")
                self.emit("lt                ; create(b) < a")
                return e.typ
            for a in args:
                self.value(a)
            self.emit("between" if fn.name == "between" else "onein")
            return e.typ
        if isinstance(fn, Dot) and isinstance(fn.obj, Index):
            # ew[i].isAccessible(), as in ulam (Liv 2026-12-07): false for
            # a site off the edge of the universe (INACCESSIBLE_TYPE)
            self.value(fn.obj.index)
            self.emit("getf type")
            self.emit(f"push {INACCESSIBLE_TYPE}           ; off the edge")
            self.emit("eq")
            self.emit("push 0")
            self.emit("eq")
            return e.typ
        owner, m = e.owner, e.method        # (Check)
        hidden = 0
        if owner in self.prog.quarks:       # a quark's: self goes first
            hidden = 1
            if isinstance(fn, Dot):
                self.ref_value(fn.obj)
            else:
                self.push_self()            # (in a quark: one of its own)
        for a, p in zip(args, m.params):
            if p.typ[0] == "ref":
                self.ref_value(a)
            else:
                self.value(a)
                self.fit(p.typ, getattr(a, "typ", None))
        lab = self.prog.label(owner, m)
        if owner != self.name:              # another file's (bcpasm)
            lab = f"{owner.lower()}.{lab}"
        self.emit(f"call {lab}", -(hidden + len(m.params)) +
                  (0 if m.ret == ("void",) else 1))
        return e.typ

    def cond_false(self, e, lf):
        """Jump to lf if e is false, else fall through."""
        if isinstance(e, Num):          # constant: jump or not, no test
            if e.value == 0:
                self.emit(f"jmp {lf}")
        elif isinstance(e, Not):
            self.cond_true(e.expr, lf)
        elif isinstance(e, Bin) and e.op == "&&":
            self.cond_false(e.left, lf)
            self.cond_false(e.right, lf)
        elif isinstance(e, Bin) and e.op == "||":
            lt = self.new_label("or")
            self.cond_true(e.left, lt)
            self.cond_false(e.right, lf)
            self.label(lt)
        elif isinstance(e, Bin) and e.op in COMPARISONS:
            self.cmp_jump(e, lf, False)
        else:
            self.value(e)
            self.emit(f"jz {lf}")

    def cond_true(self, e, lt):
        """Jump to lt if e is true, else fall through."""
        if isinstance(e, Num):
            if e.value != 0:
                self.emit(f"jmp {lt}")
        elif isinstance(e, Not):
            self.cond_false(e.expr, lt)
        elif isinstance(e, Bin) and e.op == "||":
            self.cond_true(e.left, lt)
            self.cond_true(e.right, lt)
        elif isinstance(e, Bin) and e.op == "&&":
            lf = self.new_label("and")
            self.cond_false(e.left, lf)
            self.cond_true(e.right, lt)
            self.label(lf)
        elif isinstance(e, Bin) and e.op in COMPARISONS:
            self.cmp_jump(e, lt, True)
        else:
            self.value(e)
            self.emit(f"jnz {lt}")

    def cmp_jump(self, e, lab, on_true):
        """Jump to lab when the comparison is on_true."""
        op, a, b = e.op, e.left, e.right
        zero = isinstance(b, Num) and b.value == 0
        signed = getattr(e, "signed", False)
        if zero and (op in ("==", "!=") or
                     (op in (">", "<=") and not signed)):
            # x == 0 / x <= 0: x is zero; x != 0 / x > 0: x is nonzero
            # (for an Unsigned: an Int below 0 is neither)
            self.value(a)
            nonzero = op in ("!=", ">")
            self.emit(f"{'jnz' if nonzero == on_true else 'jz'} {lab}")
            return
        self.value(a)
        self.value(b)
        if op in (">", "<="):
            self.emit("swap")
        self.emit("eq" if op in ("==", "!=") else self.less(e))
        # the pushed flag is the truth of: ==, <, > (after swap), and the
        # NEGATION of: !=, >=, <=
        positive = op in ("==", "<", ">")
        self.emit(f"{'jnz' if positive == on_true else 'jz'} {lab}")


# --------------------------------------------------------------- driver

SRC_EXT = ".xulam"              # xulam source
ASM_EXT = bcpasm.SRC_EXT        # bcp assembly, xulam's output and bcpasm's input
PHYS_EXT = ".phys"              # the phys: a BCP blob (.bcp until 2026-12-07)
# the extensions before 2026-12-07: refused, with the new name
OLD_EXT = {".ulam": SRC_EXT, ".bp": ASM_EXT}


def sources(srcdir):
    return [os.path.join(srcdir, f) for f in sorted(os.listdir(srcdir))
            if f.endswith(SRC_EXT)]


def compile_all(paths, first_type=FIRST_TYPE):
    """-> {output file name: text}."""
    units = []
    for p in paths:
        src = open(p).read()
        units.append((p, Parser(lex(src, p), p).unit()))
    prog = Program(units, first_type)
    out = {}
    def rel(p):             # tree-relative inside MFMx, else as given
        if p.startswith("<"):           # built in (ColorUtils)
            return p
        r = os.path.relpath(os.path.abspath(p), ROOT)
        return p if r.startswith("..") else r
    # quarks first: getColor's purity check (Check.pure) follows calls
    # into their methods
    for name, (path, d) in list(prog.quarks.items()) + \
            list(prog.elements.items()):
        Check(prog, rel(path), d).run()
    # a quark's methods are emitted once, in its own .bcpasm, if anything
    # an element runs reaches them
    used, todo = set(), [k for k in prog.calls
                         if k.split(".")[0] in prog.elements]
    while todo:
        k = todo.pop()
        if k not in used:
            used.add(k)
            todo += list(prog.calls.get(k, {}))
    for name, (path, d) in prog.quarks.items():
        body = Gen(prog, rel(path), d).compile(used)
        held = any(m.typ == ("quark", name) for _, x in
                   list(prog.elements.values()) + list(prog.quarks.values())
                   for m in x.members)
        if path == COLORUTILS_PATH and len(body) == 2 and not held:
            continue                    # built in and unused: no file
        text = [GEN_MARK + f" from {rel(path)}: edit that, not this.", ""]
        out[name.lower() + ASM_EXT] = "\n".join(text + body) + "\n"
    for name, (path, d) in prog.elements.items():
        body = Gen(prog, rel(path), d).compile()
        text = [GEN_MARK + f" from {rel(path)}: edit that, not this.", ""]
        out[name.lower() + ASM_EXT] = "\n".join(text + body) + "\n"
    return out


class Args(argparse.ArgumentParser):
    """@FILE holds more arguments: shell-like words, # comments."""

    def convert_arg_line_to_args(self, line):
        return shlex.split(line, comments=True)


def parser():
    p = Args(prog="xulam", allow_abbrev=False, fromfile_prefix_chars="@",
             description=f"Compile xulam ({SRC_EXT}) and bcp assembly "
             f"({ASM_EXT}) into one phys: NAME{PHYS_EXT} and, if asked, "
             "a C++ header.",
             epilog="Paths are relative to the current directory.  "
             "Manual: physics/BYTEPHYS.md section 13.")
    p.add_argument("sources", nargs="*", metavar="SOURCE",
                   help=f"a {SRC_EXT} file (compiled), a {ASM_EXT} file "
                   f"(assembled as is) or a directory (its {SRC_EXT} and "
                   f"{ASM_EXT} files); at least one, unless --init")
    p.add_argument("--init", action="store_true",
                   help="make the current directory a new phys: "
                   "build.args, MyElement.xulam to edit, a Makefile and "
                   ".gitignore, so `xulam --init && make` builds NAME"
                   f"{PHYS_EXT}; refused in a directory that has one "
                   "already")
    p.add_argument("-I", dest="incdirs", action="append", default=[],
                   metavar="DIR", help="where to look for a relative "
                   "SOURCE that is not in the current directory (in the "
                   "order given; the stdlib is searched last)")
    p.add_argument("--no-stdlib", action="store_true",
                   help=f"do not search the stdlib ({STDLIB})")
    p.add_argument("-o", dest="outdir", default=".", metavar="DIR",
                   help="where the outputs go (default .)")
    p.add_argument("--name", help=f"the phys's name: NAME{PHYS_EXT} (default: "
                   "the current directory's name)")
    p.add_argument("--start", metavar="ELEMENT",
                   help="the phys's start element: what a run of it seeds "
                   "(mfmxctl's autoseed and seed) when mfmxctl's decay is "
                   f"not set; an element name, into the {PHYS_EXT} file's "
                   "appendix")
    p.add_argument("--no-start", action="store_true",
                   help="no start element, on purpose: a run of the phys "
                   "seeds nothing until mfmxctl's decay or seed N TYPE "
                   "says what (silences the warning; the default phys)")
    p.add_argument("--first-type", type=int, default=None,
                   metavar="N", help="the first element's type number "
                   f"(default {FIRST_TYPE}); elements are numbered in "
                   "order of name.  Rarely needed: the host learns each "
                   "phys's numbers from the phys itself")
    p.add_argument("--header", metavar="FILE",
                   help="also write a C++ header, FILE in the output "
                   "directory")
    p.add_argument("--namespace", metavar="NS",
                   help="the header's namespace, inside MFM::BytePhys")
    p.add_argument("--phys-dir", metavar="DIR",
                   help=f"write NAME{PHYS_EXT} there, not in the output "
                   "directory")
    p.add_argument("--no-phys", action="store_true",
                   help=f"write no {PHYS_EXT} (just the header)")
    p.add_argument("-S", dest="keep", metavar="DIR",
                   help=f"keep the {ASM_EXT} assembly in DIR")
    p.add_argument("--depfile", metavar="FILE",
                   help="write a make-style dependency file: every file "
                   "read, for every output")
    p.add_argument("--outputs", action="store_true",
                   help="print the paths it would write, and stop")
    p.add_argument("--print", action="store_true",
                   help=f"print the generated {ASM_EXT} assembly, and stop")
    p.add_argument("-Werror", dest="werror", action="store_true",
                   help="treat warnings as errors: report them, write "
                   "nothing and exit 1")
    return p


class DriverError(Exception):
    pass


def warn(a, msg):
    """A warning on stderr, or with -Werror an error (nothing written)."""
    if a.werror:
        raise DriverError(f"{msg} [-Werror]")
    print(f"xulam: warning: {msg}", file=sys.stderr)


def check_blob(a, name, blob):
    """Warnings about the assembled blob, before anything is written."""
    first = int.from_bytes(blob[24:26], "little")
    count = int.from_bytes(blob[26:28], "little")
    if count and first < FIRST_TYPE:
        warn(a, f"phys {name}: types {first}..{first + count - 1} start "
             f"below {FIRST_TYPE}; 0..{FIRST_TYPE - 1} are the EWP's native "
             "types, which run instead of the phys's code for those "
             f"numbers (use --first-type {FIRST_TYPE} or more)")


def find(s, path):
    """A SOURCE as given if it exists (or is absolute), else the first
    match along path (the -I dirs, then the stdlib)."""
    if os.path.exists(s) or os.path.isabs(s):
        return s
    for d in path:
        p = os.path.join(d, s)
        if os.path.exists(p):
            return p
    where = ", ".join(path) if path else "nowhere else"
    raise DriverError(f"{s}: no such file or directory (searched {where})"
                      + (f"; {OLD_NOTE}, so try {renamed(s)}"
                         if renamed(s) else ""))


OLD_NOTE = (f"xulam sources are {SRC_EXT} and bcp assembly {ASM_EXT} "
            "since 2026-12-07 (were .ulam and .bp)")


def renamed(path):
    """path with an old extension -> its new name, else None."""
    for old, new in OLD_EXT.items():
        if path.endswith(old):
            return path[:-len(old)] + new
    return None


def search_path(a):
    return a.incdirs + ([] if a.no_stdlib else [STDLIB])


def expand(sources, search=()):
    """SOURCEs -> (.xulam paths, .bcpasm paths), each in order; a
    directory gives its own files in order of name.  A relative SOURCE
    not found in the current directory is looked for along search.  A
    file with an old extension (.ulam, .bp), named or in a directory,
    is an error that gives its new name: never silently skipped."""
    exts = (SRC_EXT, ASM_EXT)
    ulams, bps = [], []
    for s in sources:
        s = find(s, search)
        if os.path.isdir(s):
            names = sorted(os.listdir(s))
            old = [n for n in names if renamed(n)]
            if old:
                raise DriverError(
                    f"{s}: has {', '.join(old)}; {OLD_NOTE}: rename "
                    + ("it" if len(old) == 1 else "them"))
            paths = [os.path.join(s, n) for n in names if n.endswith(exts)]
            if not paths:
                raise DriverError(f"{s}: no {SRC_EXT} or {ASM_EXT} files")
        elif os.path.isfile(s):
            if renamed(s):
                raise DriverError(f"{s}: {OLD_NOTE}: rename it "
                                  f"{os.path.basename(renamed(s))}")
            if not s.endswith(exts):
                raise DriverError(f"{s}: not a {SRC_EXT} or {ASM_EXT} file")
            paths = [s]
        else:
            raise DriverError(f"{s}: no such file or directory")
        for path in paths:
            (ulams if path.endswith(SRC_EXT) else bps).append(path)
    seen = set()
    for path in ulams + bps:
        real = os.path.realpath(path)
        if real in seen:
            raise DriverError(f"{path}: given twice")
        seen.add(real)
    return ulams, bps


def phys_name(a):
    """--name, else the current directory's name: a phys is a directory
    (physics/phys/dreg builds dreg.phys), so building in one names the
    phys after it (Liv 2026-12-07; was the first source's name)."""
    if a.name:
        return a.name
    name = os.path.basename(os.getcwd())
    if not name:
        raise DriverError("no phys name from the directory /: give --name")
    return name


def outputs(a, name):
    out = []
    if a.header:
        out.append(os.path.join(a.outdir, a.header))
    if not a.no_phys:
        out.append(os.path.join(a.phys_dir or a.outdir, name + PHYS_EXT))
    return out


def write(path, data):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "wb" if isinstance(data, bytes) else "w") as f:
        f.write(data)


def depfile(path, targets, deps):
    esc = lambda p: os.path.abspath(p).replace(" ", "\\ ")
    lines = [" ".join(esc(t) for t in targets) + ": \\"]
    lines += [f"  {esc(d)} \\" for d in deps]
    lines.append("")
    write(path, "\n".join(lines) + "\n")


def build(a, workdir):
    """-> the note line.  workdir: where generated .bcpasm files go."""
    name = phys_name(a)
    ulams, given = expand(a.sources, search_path(a))
    gen = compile_all(ulams, a.first_type) if ulams else {}
    if a.print:
        for f, text in gen.items():
            print(f"==== {f}")
            print(text, end="")
        return None
    bps = {}
    for path in given:
        bps.setdefault(os.path.basename(path), []).append(path)
    for f, text in gen.items():
        path = os.path.join(workdir, f)
        write(path, text)
        bps.setdefault(f, []).append(path)
    for f, paths in bps.items():
        if len(paths) > 1:
            raise DriverError(f"two sources make {f}: {', '.join(paths)}")
    order = [bps[f][0] for f in sorted(bps)]
    if a.start and a.no_start:
        raise DriverError(f"phys {name}: --start and --no-start both given")
    text, blob = bcpasm.assemble_files(order, a.header or "", name,
                                       a.namespace or None, start=a.start)
    if blob is not None:
        check_blob(a, name, blob)
        if not a.start and not a.no_start and not a.no_phys:
            # run 20261207-031627: test10 loaded, autoseed dropped native
            # FB4, test10's elements never ran
            warn(a, f"phys {name}: no --start ELEMENT, so a run of it "
                 "seeds nothing until something does (mfmxctl's decay, "
                 "or seed N TYPE)")
    outs = outputs(a, name)
    note = [f"phys {name}:"]
    if a.header:
        write(outs[0], text)
        note.append(a.header)
    if not a.no_phys:
        if blob is None:
            raise DriverError(f"phys {name}: no code, so no {PHYS_EXT}")
        write(outs[-1], blob)
        size = int.from_bytes(blob[8:12], "little")
        note.append(f"{name}{PHYS_EXT} ({size} bytes + {len(blob) - size} "
                    "of appendix)"
                    + (f", start {a.start}" if a.start else ""))
    if a.depfile:
        tools = [os.path.abspath(__file__), bcpasm.__file__, bcpasm.HDR]
        depfile(a.depfile, outs, ulams + given + tools + a.argfiles)
    return " ".join(note)


# ---------------------------------------------------------------- --init
# What `xulam --init` writes (Liv 2026-12-07, after ulam's --initialize:
# `cd NEWDIR && xulam --init && make` gives a compiled phys from a
# standing start).  Here, not in files beside xulam.py, because the wheel
# installs only xulam.py, bcpasm.py, BytePhys.h and the stdlib.

INIT_ELEMENT = """\
// MyElement.xulam -- a first element to edit (made by xulam --init).
// Alone, it makes another of its kind in a random neighboring site;
// crowded, it goes away.  So they blink in and out across the grid.
//
// ew[0] is this atom's own site; ew[1]..ew[8] its eight neighbors
// (1..4 the nearest), out to ew[40].  The language: physics/BYTEPHYS.md
// section 13 in the MFMx tree.  Load the phys in mfmxctl with
// `physics PATH/NAME.phys` before 'start'.  build.args names MyElement
// the start element, so autoseed seeds it (and `seed 3` adds three).
@symbol(ME)
element MyElement {
  Void behave() {
    for (Unsigned sn = 1; sn <= 8; sn++) {
      if (ew[sn] is Self) {            // a neighbor: too crowded
        ew[0] = Empty.instanceof;      // so delete myself
        return;
      }
    }
    Unsigned n = random.between(1, 8); // alone: pick a neighboring site
    if (!ew[n].isAccessible()) return; // (off the edge of the universe)
    ew[n] = Self.instanceof;           // and make a new MyElement there
  }
}
"""

INIT_MAKEFILE = """\
# Makefile for a xulam phys (made by xulam --init).  `make` builds
# NAME.phys, NAME being this directory's name; it rebuilds when a source
# here, build.args, or any other file the last build read (a stdlib
# source, xulam itself: xulam's --depfile) changes.
NAME := $(notdir $(CURDIR))
XULAM ?= xulam

$(NAME).phys: $(wildcard *.xulam *.bcpasm) build.args
\t$(XULAM) @build.args --depfile $(NAME).d

-include $(NAME).d

clean:
\trm -f $(NAME).phys $(NAME).d

.PHONY: clean
"""

INIT_GITIGNORE = "# built by make (xulam --init)\n*.phys\n*.d\n"


def init_args(a):
    # --first-type goes in commented out unless --init was given one:
    # the host learns a phys's element numbers from the phys itself.
    first = f"--first-type {a.first_type}"
    if not a.first_type_given:
        first = (f"# {first}   # only to pin element numbers; "
                 f"{FIRST_TYPE} is the default")
    lines = ["# xulam's arguments for this phys (made by xulam --init):",
             "#   make   (or: xulam @build.args)",
             "# The phys is named after this directory, NAME.phys,"
             " unless --name says.",
             first,
             f"--start {a.start or 'MyElement'}"
             "    # what a run seeds (mfmxctl), unless its decay is set"]
    if a.name:
        lines.append(f"--name {shlex.quote(a.name)}")
    lines += [".               # every .xulam and .bcpasm here",
              "# shared sources by name, from -I DIR or the xulam stdlib:",
              "# aging.xulam", ""]
    return "\n".join(lines)


def init(a):
    """xulam --init: the current directory becomes a new phys.  Refused,
    writing nothing, where one seems to be already."""
    if a.sources:
        raise DriverError("--init takes no SOURCE: it starts a phys in "
                          "the current directory")
    name = phys_name(a)
    here = sorted(os.listdir("."))
    taken = [f for f in here
             if f in ("build.args", "Makefile", "makefile", "GNUmakefile",
                      "MyElement" + SRC_EXT)
             or f.endswith((SRC_EXT, ASM_EXT, PHYS_EXT))
             or renamed(f)]
    if taken:
        raise DriverError(f"--init: {os.getcwd()} already has "
                          f"{', '.join(taken)}; nothing written (start in "
                          "a new directory)")
    if not os.access(".", os.W_OK):
        raise DriverError(f"--init: {os.getcwd()} is not writable; "
                          "nothing written")
    files = [("build.args", init_args(a), "xulam's arguments "
              "(xulam @build.args)"),
             ("MyElement" + SRC_EXT, INIT_ELEMENT, "an element to edit"),
             ("Makefile", INIT_MAKEFILE, f"`make` builds {name}{PHYS_EXT}")]
    if not os.path.exists(".gitignore"):
        files.append((".gitignore", INIT_GITIGNORE, "ignores what make "
                      "builds"))
    done = []
    try:
        for f, text, _ in files:
            write(f, text)
            done.append(f)
    except OSError as e:                # all or nothing
        for f in done:
            os.remove(f)
        raise DriverError(f"--init: {e}; nothing left written") from e
    width = max(len(f) for f, _, _ in files)
    out = [f"xulam --init: a new phys '{name}' in {os.getcwd()}:"]
    out += [f"  {f:{width}s}  {what}" for f, _, what in files]
    if len(files) == 3:
        out.append("  (.gitignore was there already: left alone)")
    out.append(f"next: make; then in mfmxctl, before 'start': physics "
               f"{os.path.join(os.getcwd(), name + PHYS_EXT)}")
    return "\n".join(out)


def main(argv=None):
    """The `xulam` command (the wheel's entry point calls main())."""
    if argv is None:
        argv = sys.argv[1:]
    p = parser()
    a = p.parse_args(argv)
    a.argfiles = [w[1:] for w in argv if w.startswith("@")]
    a.first_type_given = a.first_type is not None
    if a.first_type is None:
        a.first_type = FIRST_TYPE
    if not a.init and not a.sources:
        p.error("the following arguments are required: SOURCE "
                "(or --init)")
    try:
        if a.init:
            print(init(a))
            return 0
        if a.outputs:
            print("\n".join(outputs(a, phys_name(a))))
            return 0
        if a.keep:
            os.makedirs(a.keep, exist_ok=True)
            note = build(a, a.keep)
        else:
            with tempfile.TemporaryDirectory(prefix="xulam-") as work:
                note = build(a, work)
    except (CompileError, DriverError) as e:
        print(f"xulam: {e}", file=sys.stderr)
        return 1
    except SystemExit as e:             # bcpasm reports this way
        print(f"xulam: {e}", file=sys.stderr)
        return 1
    except OSError as e:                # an unwritable -o DIR, a bad path
        print(f"xulam: {e}", file=sys.stderr)
        return 1
    if note:
        print(note)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
