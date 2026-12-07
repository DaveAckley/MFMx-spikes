#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""xulam_test.py -- native test of the xulam driver (physics/xulam/
xulam.py) as a command, the way a user or the build runs it: sources
on the command line relative to the current directory (files,
directories, .bp), @FILE arguments, the outputs and their names,
--outputs, --depfile, --print, and the errors.  No hardware.
Run: python3 xulam_test.py
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
XULAM = os.path.join(ROOT, "physics", "xulam", "xulam.py")
PHYS = os.path.join(ROOT, "physics", "phys")
sys.path.insert(0, os.path.join(ROOT, "srcs", "host", "python", "EWD"))
import bcpfile    # noqa: E402

bad = 0
checks = 0


def check(ok, what):
    global bad, checks
    checks += 1
    if not ok:
        bad += 1
        print(f"FAIL: {what}")


def xulam(cwd, *args):
    """-> (exit code, stdout + stderr)."""
    r = subprocess.run([sys.executable, "-I", XULAM, *args], cwd=cwd,
                       capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def read(path, mode="rb"):
    with open(path, mode) as f:
        return f.read()


def types(path):
    return [(t["type"], t["symbol"], t["name"])
            for t in bcpfile.read(path)["types"]]


def main():
    dreg = os.path.join(PHYS, "dreg")
    bfb = os.path.join(PHYS, "bfb")
    with tempfile.TemporaryDirectory() as tmp:
        # a directory source, the build.args way, from the phys directory
        out = os.path.join(tmp, "a")
        rc, text = xulam(dreg, "@build.args", "-o", out)
        check(rc == 0 and "phys dreg: ByteDReg.h dreg.bcp" in text,
              f"build.args: {text}")
        check(os.path.isfile(os.path.join(out, "ByteDReg.h")) and
              types(os.path.join(out, "dreg.bcp")) ==
              [(9, "DR", "DReg"), (10, "Re", "Res")], "dreg outputs")
        ref = read(os.path.join(out, "dreg.bcp"))

        # the same files named one by one, relative to another directory;
        # the name defaults to the first source's
        out2 = os.path.join(tmp, "b")
        rc, text = xulam(PHYS, "--first-type", "9", "-o", out2,
                         "dreg/dreg.ulam", "dreg/res.ulam")
        check(rc == 0 and read(os.path.join(out2, "dreg.bcp")) == ref,
              f"files relative to the cwd, default name: {text}")

        # the kept .bp assembly is a source too
        gen = os.path.join(tmp, "gen")
        xulam(dreg, "@build.args", "-o", out2, "-S", gen)
        out3 = os.path.join(tmp, "c")
        rc, text = xulam(tmp, "-o", out3, "--name", "dreg", "gen")
        check(rc == 0 and read(os.path.join(out3, "dreg.bcp")) == ref,
              f".bp sources assemble to the same blob: {text}")

        # two phys directories make one phys: numbered in order of name
        out4 = os.path.join(tmp, "d")
        rc, text = xulam(PHYS, "--name", "bfbdreg", "-o", out4, "bfb",
                         "dreg")
        check(rc == 0 and types(os.path.join(out4, "bfbdreg.bcp")) ==
              [(7, "BF1", "BFB1"), (8, "BF4", "BFB4"), (9, "DR", "DReg"),
               (10, "Re", "Res")], f"bfb + dreg in one phys: {text}")

        # @FILE: comments, quoting; --no-bcp; --bcp-dir; --outputs
        args = os.path.join(tmp, "my.args")
        with open(args, "w") as f:
            f.write("# a comment\n--name 'my phys'  # trailing\n"
                    "--header My.h\n")
        out5 = os.path.join(tmp, "e")
        rc, text = xulam(dreg, "@" + args, "--no-bcp", "-o", out5, ".")
        check(rc == 0 and os.listdir(out5) == ["My.h"],
              f"@FILE, --no-bcp: {text} {os.listdir(out5)}")
        rc, text = xulam(dreg, "@" + args, "-o", "x", "--bcp-dir", "y",
                         "--outputs", "nosuch.ulam")
        check(rc == 0 and text.splitlines() == ["x/My.h", "y/my phys.bcp"],
              f"--outputs: {text}")

        # --depfile: every output, every file read
        dep = os.path.join(tmp, "dreg.d")
        rc, text = xulam(dreg, "@build.args", "-o", out, "--depfile", dep)
        d = read(dep, "r")
        check(rc == 0 and
              d.startswith(os.path.join(out, "ByteDReg.h") + " " +
                           os.path.join(out, "dreg.bcp") + ":") and
              os.path.join(dreg, "res.ulam") in d and
              os.path.join(dreg, "build.args") in d and
              "BytePhys.h" in d, f"depfile: {d}")

        # --print
        rc, text = xulam(bfb, "--print", ".")
        check(rc == 0 and "==== aging.bp" in text and
              "==== bfb1.bp" in text, "--print")

        # errors
        rc, text = xulam(tmp, "-o", out, "nosuch.ulam")
        check(rc == 1 and "nosuch.ulam: no such file" in text,
              f"a missing source: {text}")
        rc, text = xulam(tmp, "-o", out, "my.args")
        check(rc == 1 and "not a .ulam or .bp file" in text,
              f"not a source: {text}")
        rc, text = xulam(PHYS, "-o", out, "dreg", "dreg/res.ulam")
        check(rc == 1 and "given twice" in text, f"twice: {text}")
        rc, text = xulam(tmp, "-o", out, "--name", "x", "gen", "gen/dreg.bp")
        check(rc == 1 and "given twice" in text, f".bp twice: {text}")
        os.makedirs(os.path.join(tmp, "g2"))
        with open(os.path.join(tmp, "g2", "dreg.bp"), "w") as f:
            f.write(read(os.path.join(gen, "dreg.bp"), "r"))
        rc, text = xulam(tmp, "-o", out, "--name", "x", "gen", "g2")
        check(rc == 1 and "two sources make dreg.bp" in text,
              f"one output name twice: {text}")
        rc, text = xulam(dreg, "--first", "9", ".")
        check(rc == 2 and "unrecognized" in text,
              f"options never abbreviate: {text}")
        with open(os.path.join(tmp, "bad.ulam"), "w") as f:
            f.write("element Bad { Void behave() { nosuch = 1; } }\n")
        rc, text = xulam(tmp, "-o", out, "bad.ulam")
        check(rc == 1 and text.startswith("xulam: bad.ulam:"),
              f"a compile error: {text}")
        os.makedirs(os.path.join(tmp, "empty"))
        rc, text = xulam(tmp, "-o", out, "empty")
        check(rc == 1 and "no .ulam or .bp files" in text,
              f"an empty directory: {text}")
    print(f"xulam_test: {checks - bad}/{checks} checks passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
