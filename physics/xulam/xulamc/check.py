# SPDX-License-Identifier: GPL-3.0-or-later
"""The check pass for one element or quark: references resolved, every
name found, every expression typed, every error reported, before any
code is generated."""
from .common import (COMPARISONS, CompileError, RANDOM_ARGS, REF_TAKEN,
                     SITES)
from .nodes import (Block, Break, Call, Cast, Continue, Dot, ExprStmt, For,
                    If, IncDec, Index, Local, Name, Neg, Node, Not, Num,
                    Quark, Return, Assign, AssignExpr, VCast, Bin, Is,
                    While)
from .xtypes import (ARGB, BOOL, I32, INT_MAX, U32, VOID, is_bool, is_int,
                     show)

ATOM_REF = ("atom",)        # Check.refs: a name bound by Atom & (a site
                            # in a slot); ("atom", N): the constant site N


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
    and xulam has none yet.

    Dispatch: a statement's s_KIND, an expression's t_KIND (KIND the
    node's kind, nodes.py)."""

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
        if b.ret != VOID:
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
            for p in m.params:
                t = p.typ[1] if p.typ[0] == "ref" else p.typ
                if t[:2] == ("quark", "Atom"):
                    self.err(m.line, f"{p.name}: an Atom parameter or "
                             "return comes later; pass the site number "
                             "(Unsigned) and bind Atom & a = ew[i]; in the "
                             "method")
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
            if s.typ == ("quark", "Atom"):
                return self.atom_declare(s)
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
            s.target = self.ref_site(s.target)  # a = X writes a's site
            site = isinstance(s.target, Index) and \
                isinstance(s.target.base, Name) and \
                s.target.base.name == "ew"
            s.value = self.ref_site(s.value) if site else \
                self.ref_expr(s.value)          # ew[j] = a copies a's site
        elif isinstance(s, ExprStmt):
            s.expr = self.ref_expr(s.expr)
        return s

    def ref_expr(self, e):
        """e with every reference replaced by its target (a runtime
        reference, held in a local, stays a name)."""
        if isinstance(e, Name):
            _, target = self.ref_find(e.name)
            if self.atom_ref(e.name) is not None:
                self.err(e.line, f"{e.name} is an Atom & (a site): use it as "
                         f"{e.name} is TYPE, (TYPE &) {e.name}, ew[j] = "
                         f"{e.name}, {e.name} = ew[k] / self / "
                         f"TYPE.instanceof, or {e.name}.isAccessible()")
            return e if not isinstance(target, Node) else \
                self.ref_copy(target, e.line)
        if isinstance(e, Cast):
            e.expr = self.ref_site(e.expr)
        if isinstance(e, Dot):
            e.obj = self.ref_site(e.obj)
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
        elif isinstance(e, AssignExpr):
            e.target = self.ref_expr(e.target)
            e.value = self.ref_expr(e.value)
        elif isinstance(e, Index):
            e.base = self.ref_expr(e.base)
            e.index = self.ref_expr(e.index)
        elif isinstance(e, Is):
            e.site = self.ref_site(e.site)
        return e

    # -- Atom & (S0 of DEFERRED 'EVENT STORAGE', 2026-12-15): Atom & a =
    # ew[i]; is a local slot holding the SITE NUMBER, fixed at the
    # binding as in ulam.  This pass lowers it: the declaration becomes
    # Unsigned a = i; and every use of a becomes ew[a] (a is T, (T &) a,
    # ew[j] = a, a = ew[k] / self / T.instanceof, a.isAccessible()), so
    # the existing whole-site ops compile it.  Anything else naming a is
    # refused: a is no value.  Atom as a value needs event storage (S1+).

    def atom_ref(self, name):
        """The Check.refs entry of an Atom & named name, else None."""
        t = self.ref_find(name)[1]
        return t if isinstance(t, tuple) and t[0] == "atom" else None

    def ref_site(self, e):
        """e, or ew[a] for a name a bound by Atom & (not walked again: its
        index names the site slot), or ew[N] for a constant site N."""
        t = self.atom_ref(e.name) if isinstance(e, Name) else None
        if t is None:
            return self.ref_expr(e)
        index = Num(e.line, t[1]) if len(t) > 1 else Name(e.line, e.name)
        return Index(e.line, Name(e.line, "ew"), index)

    def atom_declare(self, s):
        """Atom & a = ew[i]; (or = b, b another Atom &) -> Unsigned a = i;
        with a constant i, no slot: a's uses become ew[i] (as a resolved
        reference costs nothing).  Atom x; (a value) is refused."""
        name, line = s.name, s.line
        if not s.ref:
            self.err(line, f"Atom {name}: an Atom as a value (a copy of an "
                     "atom) needs event storage, which xulam has not got "
                     f"yet; Atom & {name} = ew[i]; names a site")
        if name in REF_TAKEN:
            self.err(line, f"{name} is taken; choose another name")
        if name in self.refs[-1]:
            self.err(line, f"{name} declared twice")
        if name in self.elem.consts or self.member(name) is not None:
            self.err(line, f"reference {name} hides a member or constant")
        self.ref_hides(name, line)
        init = s.init
        other = self.atom_ref(init.name) if isinstance(init, Name) else None
        if other is not None:
            if len(other) > 1:                  # b's constant site
                self.refs[-1][name] = other
                return Block(line, [])
            site = Name(init.line, init.name)   # b's site number
        elif isinstance(init, Index) and isinstance(init.base, Name) and \
                init.base.name == "ew":
            site = self.ref_expr(init.index)
            n = self.lit_value(site)
            if n is not None:                   # a constant: no slot
                if not 0 <= n < SITES:
                    self.err(line, f"site {n} is not 0..{SITES - 1}")
                self.refs[-1][name] = ("atom", n)
                return Block(line, [])
        else:
            self.err(line, f"Atom & {name} names a site: Atom & {name} = "
                     "ew[i]; (or another Atom &)")
        self.refs[-1][name] = ATOM_REF
        return Local(line, name, U32, site)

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
        if name in REF_TAKEN:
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
        fit; a constant must fit."""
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
        if self.ret == VOID:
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
        """e's type, by its kind's t_KIND."""
        how = getattr(self, "t_" + e.kind, None)
        if how is None:
            self.err(e.line, f"cannot compute {type(e).__name__.lower()}")
        return how(e)

    def t_num(self, e):
        return BOOL if e.boolean else U32

    def t_name(self, e):
        line = e.line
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

    def t_vcast(self, e):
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

    def t_neg(self, e):
        """-x (Int slice 1): an Int; -N a constant Int."""
        line = e.line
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

    def t_dot(self, e):
        return self.member_type(e, e.line)

    def t_cast(self, e):
        self.err(e.line, "a cast makes a reference: TYPE & NAME = "
                 "(TYPE &) ew[i]; then NAME.member")

    def t_call(self, e):
        t = self.call(e)
        if t is not None and t[0] == "ref":     # TYPE & m(): read
            if t[1][0] == "quark":              # what it names
                self.err(e.line, f"{e.fn.name}() returns a whole "
                         f"{t[1][1]}, not a value (name a member: "
                         f"{e.fn.name}().member)")
            return t[1]
        return t

    def t_bin(self, e):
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

    def t_not(self, e):
        self.value(e.expr)
        return BOOL

    def t_is(self, e):
        line = e.line
        if not isinstance(e.site, Index):
            self.err(line, "is: ew[i] is TYPE")
        self.window(e.site.base, line)
        self.type_name(e.tname, line, "is")
        self.site(e.site.index)
        return BOOL

    def t_incdec(self, e):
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

    def t_assignx(self, e):
        """x = v, x op= v as a value (ulam; Liv 2026-12-15).  Checked as
        the statement would be (s_assign), kept as e.stmt for Gen, which
        runs it and then reads x back: the value is what x now holds
        (after saturating and clamping to x's bits, like ++x).  x is read
        twice, so it must read the same both times: a local, a member,
        or an array element with a plain index (a number or a name)."""
        x = e.target
        if isinstance(x, Index):
            if isinstance(x.base, Name) and x.base.name == "ew":
                self.err(e.line, "a site assignment is not a value (make "
                         "it a statement)")
            if not isinstance(x.index, (Num, Name)):
                self.err(e.line, f"{e.op} as a value on an array element "
                         "takes a plain index (a number or a name)")
        elif not isinstance(x, (Name, Dot)):
            self.err(e.line, f"{e.op} needs a local, a member or an array "
                     "element")
        e.stmt = Assign(e.line, e.op, x, e.value)
        self.s_assign(e.stmt)
        typ = x.typ
        if typ[0] in ("quark", "array"):
            self.err(e.line, f"a whole {show(typ)} assignment is not a "
                     "value (make it a statement)")
        return typ

    def t_index(self, e):
        if isinstance(e.base, Name) and e.base.name == "ew":
            self.err(e.line, "a whole site is not a value (use ew[i] is "
                     "T)")
        return self.element(e)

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
            want = RANDOM_ARGS.get(fn.name)
            if want is None:
                self.err(line, f"random has no {fn.name} "
                         f"({', '.join(RANDOM_ARGS)})")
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
        t = None if m.ret == VOID else m.ret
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
