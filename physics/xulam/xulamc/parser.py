# SPDX-License-Identifier: GPL-3.0-or-later
"""Tokens -> the syntax tree (nodes.py): recursive descent, one method
per construct; binary operators by precedence table (common.LEVELS)."""
from .common import (ANNOT_VALUES, COMPOUND, CompileError, EMPTY_SYMBOL,
                     LEVELS, META_KINDS, SYMBOL_RE)
from .nodes import (Assign, AssignExpr, Bin, Block, Break, Call, Cast,
                    Continue, Dot,
                    Element, ExprStmt, For, If, IncDec, Index, Is, Local,
                    Member, Method, Name, Neg, Not, Num, Param, Quark,
                    Return, Typedef, VCast, While)
from .xtypes import PLAIN_TYPES, SIZED_TYPES, VOID

# what a value type starts with (a local declaration, a value cast)
VALUE_TYPE_WORDS = tuple(SIZED_TYPES) + ("Bool",)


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
                if typ == VOID:         # return type (slice 4)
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
                if typ == VOID:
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
        """A type keyword (xtypes.SIZED_TYPES, PLAIN_TYPES), else a
        quark, element or typedef name (Program resolves it)."""
        tok = self.take(kind="name")
        kind = SIZED_TYPES.get(tok.text)
        if kind:                        # Unsigned, Int (since 2026-12-11)
            bits = 32
            if self.maybe("("):
                bits = int(self.take(kind="num").text, 0)
                self.take(")")
            if not 1 <= bits <= 32:
                self.err(f"{tok.text}(n) needs 1 <= n <= 32", tok)
            return (kind, bits)
        typ = PLAIN_TYPES.get(tok.text)
        if typ == VOID and not void_ok:
            self.err("Void only as a return type", tok)
        return typ or ("quark", tok.text)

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

    # -- statements: a keyword's own method (STATEMENTS), else simple()

    STATEMENTS = {"{": "block", "if": "if_", "while": "while_",
                  "for": "for_", "break": "jump", "continue": "jump",
                  "return": "return_"}

    def block(self):
        line = self.take("{").line
        body = []
        while not self.maybe("}"):
            body.append(self.stmt())
        return Block(line, body)

    def is_local_decl(self):
        tok = self.peek()
        if tok.text in VALUE_TYPE_WORDS:
            return self.peek(1).kind == "name" or \
                self.peek(1).text in ("(", "&")
        # TYPE NAME: a typedef'd type (ARGB c;); no expression starts
        # with two names.  TYPE & NAME: a reference (no bitwise & yet;
        # a statement never starts with a & b anyway)
        if tok.kind == "name" and self.peek(1).text == "&":
            return self.peek(2).kind == "name"
        return tok.kind == "name" and self.peek(1).kind == "name"

    def stmt(self):
        how = self.STATEMENTS.get(self.peek().text)
        if how:
            return getattr(self, how)()
        s = self.simple()
        self.take(";")
        return s

    def paren_expr(self):
        """( expr ) after if or while."""
        self.take("(")
        cond = self.expr()
        self.take(")")
        return cond

    def if_(self):
        line = self.take("if").line
        cond = self.paren_expr()
        then = self.stmt()
        other = self.stmt() if self.maybe("else") else None
        return If(line, cond, then, other)

    def while_(self):
        line = self.take("while").line
        cond = self.paren_expr()
        return While(line, cond, self.stmt())

    def for_(self):
        line = self.take("for").line
        self.take("(")
        init = None if self.at(";") else self.simple()
        self.take(";")
        cond = None if self.at(";") else self.expr()
        self.take(";")
        step = None if self.at(")") else self.simple()
        self.take(")")
        return For(line, init, cond, step, self.stmt())

    def jump(self):
        tok = self.take()               # break or continue
        self.take(";")
        return Break(tok.line) if tok.text == "break" else \
            Continue(tok.line)

    def return_(self):
        line = self.take("return").line
        val = None if self.at(";") else self.expr()
        self.take(";")
        return Return(line, val)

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
        if isinstance(e, AssignExpr):   # x = v; x op= v; a statement:
            return Assign(line, e.op, e.target, e.value)  # no value kept
        if isinstance(e, IncDec):   # x++; ++x; whose value goes unused
            return Assign(line, "+=" if e.op == "++" else "-=", e.target,
                          Num(line, 1), e.op)
        return ExprStmt(line, e)

    # -- expressions, loosest first

    def expr(self):
        """An expression, loosest first: an assignment (x = v, x op= v:
        a value too, as in ulam; right to left, so a = b = 0 sets both;
        Liv 2026-12-15), else the binary operators."""
        left = self.binary(0)
        for op in ("=",) + COMPOUND:
            if self.at(op):
                line = self.take().line
                return AssignExpr(line, op, left, self.expr())
        return left

    def binary(self, level):
        if level == len(LEVELS):
            return self.unary()
        left = self.binary(level + 1)
        while self.peek().text in LEVELS[level]:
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
            if self.peek().text in VALUE_TYPE_WORDS and (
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
