# SPDX-License-Identifier: GPL-3.0-or-later
"""The syntax tree.  Named nodes (since 2026-12-07; were positional
tuples).  Every node has the source line it starts on.  Statements and
expressions have a kind: Check and Gen dispatch on it (s_KIND for a
statement; Check's t_KIND and Gen's v_KIND for an expression).  Types
are tuples (xtypes.py)."""
from dataclasses import dataclass
from typing import ClassVar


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


# -- statements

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
    kind: ClassVar[str] = "num"
    value: int
    boolean: bool = False       # true or false: a Bool, not a number


@dataclass
class Name(Node):
    kind: ClassVar[str] = "name"
    name: str


@dataclass
class Bin(Node):                # left op right
    kind: ClassVar[str] = "bin"
    op: str
    left: Node
    right: Node


@dataclass
class Not(Node):
    kind: ClassVar[str] = "not"
    expr: Node


@dataclass
class Neg(Node):                # -x (Int slice 1): x an Int, or a number
    kind: ClassVar[str] = "neg"
    expr: Node


@dataclass
class VCast(Node):              # (TYPE) x, a value cast (Int slice 2)
    kind: ClassVar[str] = "vcast"
    to: tuple                   # ("i", n), ("u", n) or ("bool",)
    expr: Node


@dataclass
class IncDec(Node):             # ++x --x (when "pre"), x++ x-- ("post")
    kind: ClassVar[str] = "incdec"
    when: str
    op: str                     # "++" or "--"
    target: Node


@dataclass
class AssignExpr(Node):         # x = v, x op= v used as a value (as in
    kind: ClassVar[str] = "assignx"     # ulam; Liv 2026-12-15): its
    op: str                     # value is what x then holds.  A statement
    target: Node                # x = v; stays an Assign (Parser.simple)
    value: Node


@dataclass
class Dot(Node):                # obj.name
    kind: ClassVar[str] = "dot"
    obj: Node
    name: str


@dataclass
class Index(Node):              # base[index]
    kind: ClassVar[str] = "index"
    base: Node
    index: Node


@dataclass
class Call(Node):               # fn(args)
    kind: ClassVar[str] = "call"
    fn: Node
    args: list


@dataclass
class Is(Node):                 # site is TYPE
    kind: ClassVar[str] = "is"
    site: Node
    tname: str


@dataclass
class Cast(Node):               # (TYPE &) ew[i]: the checked cast
    kind: ClassVar[str] = "cast"
    tname: str
    expr: Node
