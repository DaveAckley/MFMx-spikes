#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""symbols_test.py -- native test of atom symbols and element metadata
(xulam/vm.h 'SYMBOLS' and 'APPENDIX'), MFMx's side: a phys compiled by
XULAM's xulam (the sibling checkout, $XULAM_DIR or ../XULAM) gives the
header's symbol constants and the .phys file's appendix, which
bcpfile and its `elements` report read, and the mock module strips
the appendix before it loads a blob.  (The C++ side, verifyBCP and
the lookups, is bytephys_test's testSymbols; the annotations
themselves, @symbol @color @doc and their errors, are XULAM's to test
since slice g, 2026-12-17.)  No hardware.
Run: python3 symbols_test.py
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
EWD = os.path.join(ROOT, "srcs", "host", "python", "EWD")
XULAM = os.environ.get("XULAM_DIR") or os.path.join(ROOT, "..", "XULAM")
sys.path.insert(0, EWD)
sys.path.insert(0, os.path.join(EWD, "mock"))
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


ELEM = """{pre}
element {name} {{
  Unsigned(4) n;
  Void behave() {{ n = 1u; }}
}}
"""


def compile_src(tmp, decls):
    """decls: [(name, annotations)] -> (header text, .phys bytes), by
    XULAM's xulam (python -m xulamc), as physics.cmake runs it."""
    src = os.path.join(tmp, "src")
    os.makedirs(src, exist_ok=True)
    for name, pre in decls:
        with open(os.path.join(src, name + ".xulam"), "w") as f:
            f.write(ELEM.format(name=name, pre=pre))
    out = os.path.join(tmp, "out")
    r = subprocess.run([sys.executable, "-m", "xulamc", ".", "--name", "t",
                        "--no-start", "--header", "t.h", "-o", out],
                       cwd=src, capture_output=True, text=True,
                       env={**os.environ,
                            "PYTHONPATH": os.path.join(XULAM, "src"),
                            "PYTHONDONTWRITEBYTECODE": "1"})
    if r.returncode:
        print(r.stderr)
        return "", b""
    with open(os.path.join(out, "t.h")) as f, \
            open(os.path.join(out, "t.phys"), "rb") as g:
        return f.read(), g.read()


def main():
    with tempfile.TemporaryDirectory() as tmp:
        text, blob = compile_src(tmp, [
            ("Alpha", '@symbol(Al) @color(0x123456)\n@doc("a \\"b\\" c")'),
            ("Beta", ""),
            ("Gamma", "@symbol(g_2)")])
        check(blob != b"", "xulam compiles the three elements")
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
        check(got == [(16, "Al", "Alpha"), (17, "", "Beta"),
                      (18, "g_2", "Gamma")], f"bcpfile: types {got}")
        check(p["types"][0]["color"] == "0x123456" and
              p["types"][0]["doc"] == 'a "b" c', "bcpfile: color, doc")
        rep = bcpfile.elements_report(path)
        check("  17  17   Beta" in rep,
              "report: unsymboled type: its number")

        # the mock loads the blob only, appendix stripped
        img = T6Image("t", 0, path)
        check(img.attachPhysics(path) == "" and
              len(img.physics) == size, "mock: appendix stripped")
    print(f"symbols_test: {checks - bad}/{checks} checks passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
