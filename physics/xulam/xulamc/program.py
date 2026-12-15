# SPDX-License-Identifier: GPL-3.0-or-later
"""Program: every quark, element and typedef of a compile, by name; type
numbers, symbols, resolved types, method tables, member offsets."""
from .common import CompileError, FIRST_TYPE, INACCESSIBLE_TYPE, RESERVED
from .lexer import lex
from .nodes import Quark, Typedef
from .parser import Parser
from .stdquarks import COLORUTILS_PATH, COLORUTILS_SRC
from .xtypes import BUILTIN_TYPEDEFS, type_bits


class Program:
    """Every quark and element of a compile, by name."""

    def __init__(self, units, first_type=FIRST_TYPE):
        self.quarks, self.elements = {}, {}
        self.typedefs = dict(BUILTIN_TYPEDEFS)
        for path, decls in units:
            for d in decls:
                if isinstance(d, Typedef):
                    if d.name in self.typedefs or d.name in RESERVED:
                        raise CompileError(f"{path}:{d.line}: typedef "
                                           f"{d.name}: that name is taken")
                    self.typedefs[d.name] = d.typ
                    continue
                table = self.quarks if isinstance(d, Quark) else \
                    self.elements
                if d.name in RESERVED:  # built in, as in ulam
                    raise CompileError(f"{path}:{d.line}: "
                                       + RESERVED[d.name])
                if d.name in self.quarks or d.name in self.elements:
                    raise CompileError(f"{path}:{d.line}: {d.name} declared "
                                       f"twice")
                table[d.name] = (path, d)
        # ulam's ColorUtils, built in: a quark of no bits (stdquarks.py)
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
        for name, (path, d) in self.everything():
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
        for name, (path, d) in self.everything():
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

    def everything(self):
        """[(name, (path, decl))]: the elements, then the quarks."""
        return list(self.elements.items()) + list(self.quarks.items())

    def ref_type(self, typ, owner, path, line, what):
        """A reference parameter's or return type, ("ref", T) as parsed
        -> resolved: T an element (Self: owner, the one being defined),
        a quark, or what a value can be."""
        t = self.resolve(typ[1])
        if t == ("quark", "Self"):
            t = ("quark", owner)
        if t == ("quark", "Atom"):      # Atom & a = ew[i]; is a local only
            raise CompileError(f"{path}:{line}: {what}: an Atom & "
                               "parameter or return comes later; pass the "
                               "site number (Unsigned) and bind Atom & a = "
                               "ew[i]; in the method")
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
