# SPDX-License-Identifier: GPL-3.0-or-later
"""Code generation: one checked element or quark -> its .bcpasm lines.
Gen trusts Check (types on the nodes, every error reported); it makes
only INTERNAL checks of its own.  The machine side is in ops.py."""
from .common import COMPARISONS, CompileError, INACCESSIBLE_TYPE
from .nodes import Block, Break, Continue, Dot, Index, Local, Name, Neg, \
    Num, Quark, Assign, Call, Cast
from .ops import ARITHMETIC, CMP, EFFECT, RANDOM, SIGNED
from .xtypes import VOID, is_bool, is_int, type_bits

# a member's line in a quark or element declaration (bcpasm): the kind
# -> its word and whether it gives its bits; an array is one packed
# Unsigned member (getel/setel), a quark its name
MEMBER_WORDS = {"u": ("unsigned", True), "i": ("int", True),
                "bool": ("bool", False)}


def member_line(name, typ):
    if typ[0] == "array":               # one packed member (getel/setel)
        return f"  unsigned {name} {type_bits(typ)}"
    if typ[0] in MEMBER_WORDS:
        word, sized = MEMBER_WORDS[typ[0]]
        return f"  {word} {name}" + (f" {typ[1]}" if sized else "")
    return f"  {typ[1]} {name}"


class NeedSlot(Exception):
    """A for loop counter cannot live on the operand stack (it is
    assigned in the body, or read too deep to reach with dup/over): the
    loop named by .name is redone with the counter in a local slot."""

    def __init__(self, name):
        super().__init__(name)
        self.name = name


class Gen:
    """Code for one element.

    Loops are rotated (the test at the bottom: one jump per pass, not
    two).  A for loop whose init declares an Unsigned counter and whose
    step only changes that counter keeps the counter ON THE OPERAND
    STACK instead of in a local slot, the way hand-written FB4 does;
    reads become dup / over, found by tracking the operand stack depth
    (self.depth) through every emitted instruction.  If the body assigns
    the counter or reads it deeper than over can reach, the loop is
    compiled again with a slot (NeedSlot).

    Dispatch: a statement's s_KIND, an expression's value v_KIND (KIND
    the node's kind, nodes.py)."""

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
        self.out.append(f"; {'Void' if ret == VOID else 'value'} "
                        f"{name}() -- {self.path}:{line}")
        enter_at = len(self.out)
        self.label(self.prog.label(self.name, m))
        self.out.append(None)       # the enter, once the locals are known
        self.stmt(body)
        if self.is_behave:
            self.emit("halt1             ; end of behave: commit")
        elif ret == VOID:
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

    def for_labels(self):
        return (self.new_label("for"), self.new_label("next"),
                self.new_label("ftest"), self.new_label("fend"))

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
        ltop, lnext, ltest, lend = self.for_labels()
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
        ltop, lnext, ltest, lend = self.for_labels()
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
        if self.ret == VOID:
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

    # -- expressions: value() pushes one, by its kind's v_KIND

    def value(self, e):
        """Push e's value; an Unsigned(32) meeting an Int (Check.widen)
        is saturated into the Int range first (signed wins, as in ulam,
        without a huge Unsigned turning negative)."""
        how = getattr(self, "v_" + e.kind, None)
        if how is None:
            raise CompileError(f"{self.path}:{e.line}: INTERNAL: cannot "
                               f"compute {type(e).__name__}")
        how(e)
        if getattr(e, "widen", False):
            self.emit("fit 32 us         ; an Unsigned as an Int")

    def v_num(self, e):
        self.emit(f"push {e.value}")

    def v_neg(self, e):
        if getattr(e, "const", None) is not None:   # -N, a constant Int
            self.emit(f"push {e.const & 0xffffffff}  ; {e.const}")
            return
        self.emit("push 0")             # -x: 0 - x, saturating (Int)
        self.value(e.expr)
        self.emit("ssub")

    def v_vcast(self, e):               # (TYPE) x: at most one fit
        self.value(e.expr)
        self.convert(e.expr.typ, e.to)

    def v_name(self, e):
        name = e.name
        if name in self.stackvars:      # a for counter on the stack
            k = self.depth - self.stackvars[name] - 1
            if k == 0:
                self.emit(f"dup               ; {name}")
            elif k == 1:
                self.emit(f"over              ; {name}")
            else:
                raise NeedSlot(name)    # too deep for dup/over
            return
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

    def v_dot(self, e):
        push, path = self.ref_path(e)
        push()
        self.emit(f"getr {path}")

    def v_call(self, e):
        self.call(e)
        m = getattr(e, "method", None)
        if m is not None and m.ret[0] == "ref":     # read what the
            path = self.raw_path(m.ret[1])          # ref names
            self.emit(f"getr {path}       ; {e.fn.name}()'s")

    def v_bin(self, e):
        if e.op in ARITHMETIC:
            self.value(e.left)
            self.value(e.right)
            self.emit(self.arith(e.op, getattr(e, "signed", False)))
        elif e.op in COMPARISONS:
            self.compare(e)
        else:                           # && ||
            self.truth_value(e)

    def v_not(self, e):
        self.truth_value(e)

    def v_is(self, e):
        self.is_test(e)

    def v_incdec(self, e):
        self.incdec(e)

    def v_assignx(self, e):
        """x = v, x op= v as a value (Check.t_assignx): the assignment,
        then x read back (what x now holds, as for ++x)."""
        self.s_assign(e.stmt)
        self.value(e.target)

    def v_index(self, e):               # a[i] (Check: an array)
        self.value(e.base)
        self.value(e.index)
        self.emit(f"getel {self.shape(e.base.typ)}")

    def truth_value(self, e):
        """&& || ! as a value: 1 or 0, by jumps."""
        lf, lend = self.new_label("f"), self.new_label("v")
        self.cond_false(e, lf)
        d = self.depth
        self.emit("push 1")
        self.emit(f"jmp {lend}")
        self.depth = d              # the other path
        self.label(lf)
        self.emit("push 0")
        self.label(lend)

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

    def compare_flag(self, e):
        """( -- flag ) for comparison e by ops.CMP: both operands, maybe
        swapped, then eq or lt (slt); -> whether the flag is negated
        (the truth of op is then flag == 0)."""
        swap, test, negate = CMP[e.op]
        self.value(e.left)
        self.value(e.right)
        if swap:
            self.emit("swap")
        self.emit("eq" if test == "eq" else self.less(e))
        return negate

    def compare(self, e):
        """Push 1 or 0 for a comparison."""
        if self.compare_flag(e):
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
            self.emit(RANDOM[fn.name])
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
                  (0 if m.ret == VOID else 1))
        return e.typ

    def cond_false(self, e, lf):
        """Jump to lf if e is false, else fall through."""
        if isinstance(e, Num):          # constant: jump or not, no test
            if e.value == 0:
                self.emit(f"jmp {lf}")
        elif e.kind == "not":
            self.cond_true(e.expr, lf)
        elif e.kind == "bin" and e.op == "&&":
            self.cond_false(e.left, lf)
            self.cond_false(e.right, lf)
        elif e.kind == "bin" and e.op == "||":
            lt = self.new_label("or")
            self.cond_true(e.left, lt)
            self.cond_false(e.right, lf)
            self.label(lt)
        elif e.kind == "bin" and e.op in COMPARISONS:
            self.cmp_jump(e, lf, False)
        else:
            self.value(e)
            self.emit(f"jz {lf}")

    def cond_true(self, e, lt):
        """Jump to lt if e is true, else fall through."""
        if isinstance(e, Num):
            if e.value != 0:
                self.emit(f"jmp {lt}")
        elif e.kind == "not":
            self.cond_false(e.expr, lt)
        elif e.kind == "bin" and e.op == "||":
            self.cond_true(e.left, lt)
            self.cond_true(e.right, lt)
        elif e.kind == "bin" and e.op == "&&":
            lf = self.new_label("and")
            self.cond_false(e.left, lf)
            self.cond_true(e.right, lt)
            self.label(lf)
        elif e.kind == "bin" and e.op in COMPARISONS:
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
        # the pushed flag is the truth of op unless CMP negates it
        positive = not self.compare_flag(e)
        self.emit(f"{'jnz' if positive == on_true else 'jz'} {lab}")
