#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""symbols_test.py -- native test of atom symbols and element metadata
(BytePhys.h 'SYMBOLS' and 'APPENDIX'), the Python side: xulam's
[key=value, ...] block and its errors, bcpasm's meta lines, symbol table
and appendix, bcpfile's `elements` report, and the mock module
stripping the appendix before it loads a blob.  (The C++ side,
verifyBCP and the lookups, is bytephys_test's testSymbols.)  No hardware.
Run: python3 symbols_test.py
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
EWD = os.path.join(ROOT, "srcs", "host", "python", "EWD")
sys.path.insert(0, os.path.join(ROOT, "physics", "xulam"))
sys.path.insert(0, os.path.join(ROOT, "physics", "bcpasm"))
sys.path.insert(0, EWD)
sys.path.insert(0, os.path.join(EWD, "mock"))
from xulamc import driver as xulam  # noqa: E402  (compile_all, sources)
import bcpasm     # noqa: E402
import bcpfile    # noqa: E402
from mfmx.MFMx import T6Image  # noqa: E402

bad = 0
checks = 0


def check(ok, what):
    global bad, checks
    checks += 1
    if not ok:
        bad += 1
        print(f"FAIL: {what}")


ELEM = """{pre}element {name} {post} {{
  Unsigned(4) n;
  Void behave() {{ n = 1; }}
}}
"""


def compile_src(tmp, decls):
    """decls: [(name, metadata)] -> (header text, .phys bytes), via xulam
    and bcpasm as the xulam driver does.  Metadata starting with '[' is
    the old block after the name (COMPAT(xulam-bracket-meta)); anything
    else, @annotations, goes before `element`."""
    src = os.path.join(tmp, "src")
    gen = os.path.join(tmp, "gen")
    for d in (src, gen):
        os.makedirs(d, exist_ok=True)
        for f in os.listdir(d):
            os.remove(os.path.join(d, f))
    for name, block in decls:
        old = block.startswith("[")
        with open(os.path.join(src, name.lower() + xulam.SRC_EXT), "w") as f:
            f.write(ELEM.format(name=name, pre="" if old else block + "\n",
                                post=block if old else ""))
    bps = xulam.compile_all(xulam.sources(src), 7)
    for f, t in bps.items():
        with open(os.path.join(gen, f), "w") as out:
            out.write(t)
    return bcpasm.assemble(gen, "t.h", "t")


def compile_fails(tmp, decls, want):
    try:
        compile_src(tmp, decls)
    except xulam.CompileError as e:
        return want in str(e)
    except SystemExit as e:
        return want in str(e)
    return False


def main():
    with tempfile.TemporaryDirectory() as tmp:
        text, blob = compile_src(tmp, [
            ("Alpha", '@symbol(Al) @color(0x123456)\n@doc("a \\"b\\" c")'),
            ("Beta", ""),
            ("Gamma", "@symbol(g_2)")])
        check('BP_SYMBOL_ALPHA = 0x00006c41u' in text and
              "BP_SYMBOL_BETA" not in text, "header: symbol constants")
        size = int.from_bytes(blob[8:12], "little")
        check(blob[size:].startswith(b"BCP-APPENDIX 1 checksum=0x"),
              "file: the appendix follows the blob")
        path = os.path.join(tmp, "t.phys")
        with open(path, "wb") as f:
            f.write(blob)
        p = bcpfile.read(path)
        got = [(t["type"], t["symbol"], t["name"]) for t in p["types"]]
        check(got == [(7, "Al", "Alpha"), (8, "", "Beta"),
                      (9, "g_2", "Gamma")], f"bcpfile: types {got}")
        check(p["types"][0]["color"] == "0x123456" and
              p["types"][0]["doc"] == 'a "b" c', "bcpfile: color, doc")
        rep = bcpfile.elements_report(path)
        check("   8  8    Beta" in rep, "report: unsymboled type: its number")

        # the mock loads the blob only, appendix stripped
        img = T6Image("t", 0, path)
        check(img.attachPhysics(path) == "" and
              len(img.physics) == size, "mock: appendix stripped")

        # errors
        check(compile_fails(tmp, [("A", "@symbol(Abcd)")], "1-3 chars"),
              "xulam: a 4-char symbol")
        check(compile_fails(tmp, [("A", "@symbol(9)")], "expected name"),
              "xulam: a symbol starting with a digit")
        check(compile_fails(tmp, [("A", "@symbol(Xy)"),
                                  ("B", "@symbol(Xy)")], "symbol Xy"),
              "xulam: one symbol twice")
        check(compile_fails(tmp, [("A", "@smybol(Xy)")], "no element key"),
              "xulam: an unknown annotation")
        # source keys never abbreviate (only mfmxctl words do; Liv)
        check(compile_fails(tmp, [("A", "@sy(Xy)")], "no element key sy"),
              "xulam: an abbreviated annotation is an error")
        check(compile_fails(tmp, [("A", "@symbol(Xy) @symbol(Xz)")],
                            "twice"), "xulam: an annotation twice")
        check(compile_fails(tmp, [("A", "@color(red)")], "expected num"),
              "xulam: color is a number")
        check(compile_fails(tmp, [("A", "@doc(x)")], "expected str"),
              "xulam: doc is a string")
        check(compile_fails(tmp, [("A", "@symbol")], "takes one value"),
              "xulam: @symbol with no value")
        check(compile_fails(tmp, [("A", "@symbol(Xy, Xz)")],
                            "takes one value"),
              "xulam: @symbol with two values")
        # case matters: Xy and xy are two symbols
        text, _ = compile_src(tmp, [("A", "@symbol(Xy)"),
                                    ("B", "@symbol(xy)")])
        check("BP_SYMBOL_B" in text, "xulam: case matters")

        # COMPAT(xulam-bracket-meta): the old [..] block still compiles,
        # with the same checks; not both forms on one element
        text, _ = compile_src(tmp, [
            ("Old", '[symbol=Od, color=0x10, doc="d"]')])
        check("BP_SYMBOL_OLD" in text, "xulam: the old [..] form compiles")
        check(compile_fails(tmp, [("A", "[symbol=Abcd]")], "1-3 chars"),
              "xulam: the old form keeps the symbol check")
        check(compile_fails(tmp, [("A", "[symbol=Xy, symbol=Xz]")],
                            "twice"), "xulam: the old form, a key twice")
        check(compile_fails(tmp, [("A", "[sy=Xy]")], "no element key sy"),
              "xulam: the old form, an unknown key")
        with open(os.path.join(tmp, "both.xulam"), "w") as f:
            f.write("@symbol(Bo)\nelement Both [symbol=Bo] "
                    "{ Void behave() { } }\n")
        try:
            xulam.compile_all([os.path.join(tmp, "both.xulam")], 7)
            both = False
        except xulam.CompileError as e:
            both = "only the @ form" in str(e)
        check(both, "xulam: @ and [..] on one element is an error")
    print(f"symbols_test: {checks - bad}/{checks} checks passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
