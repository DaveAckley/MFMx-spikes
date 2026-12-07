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

        # two phys directories make one phys, numbered in order of name;
        # aging.ulam comes from the stdlib (physics/stdlib)
        out4 = os.path.join(tmp, "d")
        rc, text = xulam(PHYS, "--name", "bfbdreg", "-o", out4, "bfb",
                         "dreg", "aging.ulam")
        both = [(7, "BF1", "BFB1"), (8, "BF4", "BFB4"), (9, "DR", "DReg"),
                (10, "Re", "Res")]
        check(rc == 0 and types(os.path.join(out4, "bfbdreg.bcp")) == both,
              f"bfb + dreg in one phys: {text}")
        rc, text = xulam(os.path.join(PHYS, "bfbdreg"), "@build.args",
                         "-o", out4)
        check(rc == 0 and types(os.path.join(out4, "bfbdreg.bcp")) == both,
              f"the bfbdreg phys: {text}")

        # the search path: the cwd first, then -I DIRs in order, then
        # the stdlib; --no-stdlib drops it
        mine = os.path.join(tmp, "mine")
        os.makedirs(mine)
        with open(os.path.join(mine, "aging.ulam"), "w") as f:
            f.write("quark Aging { Unsigned(32) fuse; Unsigned(32) age; "
                    "Unsigned(3) extra; }\n")
        rc, text = xulam(bfb, "--print", "-I", mine, ".", "aging.ulam")
        check(rc == 0 and "unsigned extra 3" in text,
              f"-I comes before the stdlib: {text[:300]}")
        rc, text = xulam(bfb, "--print", ".", "aging.ulam")
        check(rc == 0 and "unsigned extra" not in text and
              "from physics/stdlib/aging.ulam" in text,
              f"the stdlib: {text[:300]}")
        rc, text = xulam(mine, "--print", "-I", bfb, "aging.ulam",
                         "bfb1.ulam")
        check(rc == 0 and "unsigned extra 3" in text,
              f"the cwd comes first, -I finds the rest: {text[:300]}")
        rc, text = xulam(bfb, "--print", "--no-stdlib", ".", "aging.ulam")
        check(rc == 1 and "aging.ulam: no such file" in text and
              "searched nowhere else" in text, f"--no-stdlib: {text}")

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
        rc, text = xulam(bfb, "--print", ".", "aging.ulam")
        check(rc == 0 and "==== aging.bp" in text and
              "==== bfb1.bp" in text, "--print")

        # installed as the wheel does it (physics/install.cmake): three
        # files in mfmx/xulam/, run through the entry point
        # (pyproject.toml: xulam = "mfmx.xulam.xulam:main"), far from
        # the tree; the BytePhys.h beside it is the one it reads
        site = os.path.join(tmp, "site", "mfmx", "xulam")
        os.makedirs(site)
        for src in (XULAM, os.path.join(ROOT, "physics", "bcpasm",
                                        "bcpasm.py"),
                    os.path.join(ROOT, "srcs", "shared", "include",
                                 "BytePhys.h")):
            with open(os.path.join(site, os.path.basename(src)), "w") as f:
                f.write(read(src, "r"))
        launcher = os.path.join(tmp, "bin", "xulam")
        os.makedirs(os.path.dirname(launcher))
        with open(launcher, "w") as f:
            f.write("import sys\n"
                    f"sys.path.insert(0, {os.path.join(tmp, 'site')!r})\n"
                    "from mfmx.xulam.xulam import main\n"
                    "sys.exit(main())\n")
        work = os.path.join(tmp, "elsewhere")
        os.makedirs(work)
        for f in ("dreg.ulam", "res.ulam"):
            with open(os.path.join(work, f), "w") as out_f:
                out_f.write(read(os.path.join(dreg, f), "r"))
        dep = os.path.join(tmp, "inst.d")
        r = subprocess.run([sys.executable, "-I", launcher, "--first-type",
                            "9", "--depfile", dep, "dreg.ulam", "res.ulam"],
                           cwd=work, capture_output=True, text=True)
        check(r.returncode == 0 and
              read(os.path.join(work, "dreg.bcp")) == ref and
              os.path.join(site, "BytePhys.h") in read(dep, "r"),
              f"installed entry point: {r.stdout}{r.stderr}")
        # ... with its stdlib beside it: bfb from elsewhere
        os.makedirs(os.path.join(site, "stdlib"))
        with open(os.path.join(site, "stdlib", "aging.ulam"), "w") as f:
            f.write(read(os.path.join(ROOT, "physics", "stdlib",
                                      "aging.ulam"), "r"))
        for f in ("bfb1.ulam", "bfb4.ulam"):
            with open(os.path.join(work, f), "w") as out_f:
                out_f.write(read(os.path.join(bfb, f), "r"))
        r = subprocess.run([sys.executable, "-I", launcher, "--name", "bfb",
                            "--depfile", dep, "bfb1.ulam", "bfb4.ulam",
                            "aging.ulam"],
                           cwd=work, capture_output=True, text=True)
        check(r.returncode == 0 and
              os.path.join(site, "stdlib", "aging.ulam") in read(dep, "r")
              and types(os.path.join(work, "bfb.bcp")) == both[:2],
              f"installed stdlib: {r.stdout}{r.stderr}")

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

        # warnings (Liv 2026-12-07, run 20261207-002824: test10 from 3
        # seeded native FB4): types below 7 warn, the phys is still made;
        # -Werror refuses it and writes nothing
        low = os.path.join(tmp, "low")
        rc, text = xulam(dreg, "@build.args", "--first-type", "3", "-o", low)
        check(rc == 0 and "xulam: warning: phys dreg: types 3..4 start "
              "below 7" in text and "--first-type 7" in text and
              types(os.path.join(low, "dreg.bcp"))[0] == (3, "DR", "DReg"),
              f"a first type below 7 warns: {text}")
        low2 = os.path.join(tmp, "low2")
        rc, text = xulam(dreg, "@build.args", "--first-type", "3", "-Werror",
                         "-o", low2)
        check(rc == 1 and text.startswith("xulam: phys dreg: types 3..4")
              and "[-Werror]" in text and not os.path.exists(low2),
              f"-Werror makes it an error, writes nothing: {text}")
        rc, text = xulam(dreg, "@build.args", "-Werror", "-o", low2)
        check(rc == 0 and "warning" not in text,
              f"-Werror with nothing to warn about: {text}")
    print(f"xulam_test: {checks - bad}/{checks} checks passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
