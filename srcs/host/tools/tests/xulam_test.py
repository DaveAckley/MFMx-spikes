#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""xulam_test.py -- native test of the xulam driver (physics/xulam/
xulam) as a command, the way a user or the build runs it: sources
on the command line relative to the current directory (files,
directories, .bcpasm), @FILE arguments, the outputs and their names,
--outputs, --depfile, --print, the old extensions (.ulam, .bp:
refused with the new name), and the errors.  No hardware.
Run: python3 xulam_test.py
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
XULAM = os.path.join(ROOT, "physics", "xulam", "xulam")
BENCHGEN = os.path.join(ROOT, "physics", "bcpasm", "benchgen.py")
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
        check(rc == 0 and "phys dreg: ByteDReg.h dreg.phys" in text,
              f"build.args: {text}")
        check(os.path.isfile(os.path.join(out, "ByteDReg.h")) and
              types(os.path.join(out, "dreg.phys")) ==
              [(9, "DR", "DReg"), (10, "Re", "Res")], "dreg outputs")
        ref = read(os.path.join(out, "dreg.phys"))

        # the same files named one by one, relative to another directory;
        # the name defaults to the current directory's (Liv 2026-12-07)
        out2 = os.path.join(tmp, "b")
        rc, text = xulam(PHYS, "--first-type", "9", "--start", "DReg",
                         "-o", out2, "dreg/dreg.xulam", "dreg/res.xulam")
        check(rc == 0 and "phys phys: phys.phys" in text and
              read(os.path.join(out2, "phys.phys")) == ref,
              f"files relative to the cwd, named after it: {text}")
        mydir = os.path.join(tmp, "my-phys")
        os.makedirs(mydir)
        rc, text = xulam(mydir, "--first-type", "9", "--outputs",
                         os.path.join(dreg, "dreg.xulam"))
        check(rc == 0 and text.splitlines() == ["./my-phys.phys"],
              f"--outputs names it after the directory too: {text}")
        rc, text = xulam("/", "--outputs", os.path.join(dreg, "dreg.xulam"))
        check(rc == 1 and "no phys name from the directory /: give --name"
              in text, f"in / there is no name: {text}")

        # the kept .bcpasm assembly is a source too
        gen = os.path.join(tmp, "gen")
        xulam(dreg, "@build.args", "-o", out2, "-S", gen)
        check(sorted(os.listdir(gen)) == ["dreg.bcpasm", "res.bcpasm"],
              f"-S keeps .bcpasm files: {os.listdir(gen)}")
        out3 = os.path.join(tmp, "c")
        rc, text = xulam(tmp, "-o", out3, "--name", "dreg", "--start",
                         "DReg", "gen")
        check(rc == 0 and read(os.path.join(out3, "dreg.phys")) == ref,
              f".bcpasm sources assemble to the same blob: {text}")

        # two phys directories make one phys, numbered in order of name;
        # aging.xulam comes from the stdlib (physics/stdlib)
        out4 = os.path.join(tmp, "d")
        rc, text = xulam(PHYS, "--name", "bfbdreg", "-o", out4, "bfb",
                         "dreg", "aging.xulam")
        both = [(7, "BF1", "BFB1"), (8, "BF4", "BFB4"), (9, "DR", "DReg"),
                (10, "Re", "Res")]
        check(rc == 0 and types(os.path.join(out4, "bfbdreg.phys")) == both,
              f"bfb + dreg in one phys: {text}")
        # the default phys (was bfbdreg until 2026-12-09): the same four,
        # no start element on purpose (--no-start), so no warning
        rc, text = xulam(os.path.join(PHYS, "default"), "@build.args",
                         "-o", out4)
        dflt = os.path.join(out4, "default.phys")
        check(rc == 0 and types(dflt) == both and "warning" not in text
              and bcpfile.start_type(dflt) is None,
              f"the default phys: {text}")

        # the search path: the cwd first, then -I DIRs in order, then
        # the stdlib; --no-stdlib drops it
        mine = os.path.join(tmp, "mine")
        os.makedirs(mine)
        with open(os.path.join(mine, "aging.xulam"), "w") as f:
            f.write("quark Aging { Unsigned(32) fuse; Unsigned(32) age; "
                    "Unsigned(3) extra; }\n")
        rc, text = xulam(bfb, "--print", "-I", mine, ".", "aging.xulam")
        check(rc == 0 and "unsigned extra 3" in text,
              f"-I comes before the stdlib: {text[:300]}")
        rc, text = xulam(bfb, "--print", ".", "aging.xulam")
        check(rc == 0 and "unsigned extra" not in text and
              "from physics/stdlib/aging.xulam" in text,
              f"the stdlib: {text[:300]}")
        rc, text = xulam(mine, "--print", "-I", bfb, "aging.xulam",
                         "bfb1.xulam")
        check(rc == 0 and "unsigned extra 3" in text,
              f"the cwd comes first, -I finds the rest: {text[:300]}")
        rc, text = xulam(bfb, "--print", "--no-stdlib", ".", "aging.xulam")
        check(rc == 1 and "aging.xulam: no such file" in text and
              "searched nowhere else" in text, f"--no-stdlib: {text}")

        # @FILE: comments, quoting; --no-phys; --phys-dir; --outputs
        args = os.path.join(tmp, "my.args")
        with open(args, "w") as f:
            f.write("# a comment\n--name 'my phys'  # trailing\n"
                    "--header My.h\n")
        out5 = os.path.join(tmp, "e")
        rc, text = xulam(dreg, "@" + args, "--no-phys", "-o", out5, ".")
        check(rc == 0 and os.listdir(out5) == ["My.h"],
              f"@FILE, --no-phys: {text} {os.listdir(out5)}")
        rc, text = xulam(dreg, "@" + args, "-o", "x", "--phys-dir", "y",
                         "--outputs", "nosuch.xulam")
        check(rc == 0 and text.splitlines() == ["x/My.h", "y/my phys.phys"],
              f"--outputs: {text}")

        # --depfile: every output, every file read
        dep = os.path.join(tmp, "dreg.d")
        rc, text = xulam(dreg, "@build.args", "-o", out, "--depfile", dep)
        d = read(dep, "r")
        check(rc == 0 and
              d.startswith(os.path.join(out, "ByteDReg.h") + " " +
                           os.path.join(out, "dreg.phys") + ":") and
              os.path.join(dreg, "res.xulam") in d and
              os.path.join(dreg, "build.args") in d and
              "BytePhys.h" in d, f"depfile: {d}")

        # --print
        rc, text = xulam(bfb, "--print", ".", "aging.xulam")
        check(rc == 0 and "==== aging.bcpasm" in text and
              "==== bfb1.bcpasm" in text, "--print")

        # installed as the wheel does it (physics/install.cmake): the
        # xulamc/ package, bcpasm.py and BytePhys.h in mfmx/xulam/, run
        # through the entry point (pyproject.toml: mfmx-xulam =
        # "mfmx.xulam.xulamc.driver:main"), far from the tree; the
        # BytePhys.h beside it is the one it reads
        site = os.path.join(tmp, "site", "mfmx", "xulam")
        os.makedirs(os.path.join(site, "xulamc"))
        pkg = os.path.join(ROOT, "physics", "xulam", "xulamc")
        for src in (os.path.join(ROOT, "physics", "bcpasm", "bcpasm.py"),
                    os.path.join(ROOT, "srcs", "shared", "include",
                                 "BytePhys.h")):
            with open(os.path.join(site, os.path.basename(src)), "w") as f:
                f.write(read(src, "r"))
        for n in sorted(os.listdir(pkg)):
            if n.endswith(".py"):
                with open(os.path.join(site, "xulamc", n), "w") as f:
                    f.write(read(os.path.join(pkg, n), "r"))
        launcher = os.path.join(tmp, "bin", "mfmx-xulam")
        os.makedirs(os.path.dirname(launcher))
        with open(launcher, "w") as f:
            f.write("import sys\n"
                    f"sys.path.insert(0, {os.path.join(tmp, 'site')!r})\n"
                    "from mfmx.xulam.xulamc.driver import main\n"
                    "sys.exit(main())\n")
        work = os.path.join(tmp, "elsewhere")
        os.makedirs(work)
        for f in ("dreg.xulam", "res.xulam"):
            with open(os.path.join(work, f), "w") as out_f:
                out_f.write(read(os.path.join(dreg, f), "r"))
        dep = os.path.join(tmp, "inst.d")
        r = subprocess.run([sys.executable, "-I", launcher, "--first-type",
                            "9", "--start", "DReg", "--depfile", dep,
                            "dreg.xulam", "res.xulam"],
                           cwd=work, capture_output=True, text=True)
        check(r.returncode == 0 and
              read(os.path.join(work, "elsewhere.phys")) == ref and
              os.path.join(site, "BytePhys.h") in read(dep, "r"),
              f"installed entry point: {r.stdout}{r.stderr}")
        # ... with its stdlib beside it: bfb from elsewhere
        os.makedirs(os.path.join(site, "stdlib"))
        with open(os.path.join(site, "stdlib", "aging.xulam"), "w") as f:
            f.write(read(os.path.join(ROOT, "physics", "stdlib",
                                      "aging.xulam"), "r"))
        for f in ("bfb1.xulam", "bfb4.xulam"):
            with open(os.path.join(work, f), "w") as out_f:
                out_f.write(read(os.path.join(bfb, f), "r"))
        r = subprocess.run([sys.executable, "-I", launcher, "--name", "bfb",
                            "--depfile", dep, "bfb1.xulam", "bfb4.xulam",
                            "aging.xulam"],
                           cwd=work, capture_output=True, text=True)
        check(r.returncode == 0 and
              os.path.join(site, "stdlib", "aging.xulam") in read(dep, "r")
              and types(os.path.join(work, "bfb.phys")) == both[:2],
              f"installed stdlib: {r.stdout}{r.stderr}")

        # --init (Liv 2026-12-07, after ulam's -i): a new phys from a
        # standing start, through the installed entry point (its texts
        # live in xulamc/initfiles.py, in the wheel): init, make, make again,
        # init again refused
        blinky = os.path.join(tmp, "blinky")
        os.makedirs(blinky)
        inst = [sys.executable, "-I", launcher]

        def inside(d, *args):
            r = subprocess.run(list(args), cwd=d, capture_output=True,
                               text=True)
            return r.returncode, r.stdout + r.stderr
        rc, text = inside(blinky, *inst, "--init")
        check(rc == 0 and "a new phys 'blinky'" in text and
              sorted(os.listdir(blinky)) == [".gitignore", "Makefile",
                                             "MyElement.xulam",
                                             "build.args"],
              f"--init writes the four files: {text}")
        # --first-type is commented out unless --init was given one
        # (Liv 2026-12-08: a xulam programmer need not care)
        args = read(os.path.join(blinky, "build.args"), "r")
        check("\n# --first-type 7 " in args and
              "\n--first-type" not in args,
              f"--init comments out --first-type: {args}")
        make = ["make", "XULAM=" + " ".join(inst)]
        rc, text = inside(blinky, *make)
        check(rc == 0 and "phys blinky: blinky.phys" in text and
              types(os.path.join(blinky, "blinky.phys")) ==
              [(7, "ME", "MyElement")], f"... and make builds it: {text}")
        rc, text = inside(blinky, *make)
        check(rc == 0 and "up to date" in text, f"make again: none: {text}")
        rc, text = inside(blinky, *inst, "--init")
        check(rc == 1 and "already has Makefile, MyElement.xulam, "
              "blinky.phys, build.args; nothing written" in text,
              f"--init twice is refused: {text}")
        # a .gitignore already there is left alone; no SOURCE with it
        mine2 = os.path.join(tmp, "with-git")
        os.makedirs(mine2)
        with open(os.path.join(mine2, ".gitignore"), "w") as f:
            f.write("mine\n")
        rc, text = inside(mine2, *inst, "--init")
        check(rc == 0 and "left alone" in text and
              read(os.path.join(mine2, ".gitignore"), "r") == "mine\n",
              f"--init keeps a .gitignore: {text}")
        pinned = os.path.join(tmp, "pinned")
        os.makedirs(pinned)
        rc, text = inside(pinned, *inst, "--init", "--first-type", "12")
        args = read(os.path.join(pinned, "build.args"), "r")
        check(rc == 0 and "\n--first-type 12\n" in args,
              f"--init --first-type 12 writes it live: {text}{args}")
        rc, text = inside(pinned, *make)
        check(rc == 0 and types(os.path.join(pinned, "pinned.phys")) ==
              [(12, "ME", "MyElement")], f"... and make uses it: {text}")
        rc, text = inside(mine2, *inst, "--init", "x.xulam")
        check(rc == 1 and "--init takes no SOURCE" in text,
              f"--init with a SOURCE: {text}")
        ro = os.path.join(tmp, "readonly")
        os.makedirs(ro)
        os.chmod(ro, 0o555)
        rc, text = inside(ro, *inst, "--init")
        os.chmod(ro, 0o755)
        check(rc == 1 and "is not writable; nothing written" in text and
              os.listdir(ro) == [], f"--init where it cannot write: {text}")
        rc, text = xulam(tmp)
        check(rc == 2 and "required: SOURCE (or --init)" in text,
              f"no SOURCE and no --init: {text}")

        # errors
        rc, text = xulam(tmp, "-o", out, "nosuch.xulam")
        check(rc == 1 and "nosuch.xulam: no such file" in text,
              f"a missing source: {text}")
        rc, text = xulam(tmp, "-o", out, "my.args")
        check(rc == 1 and "not a .xulam or .bcpasm file" in text,
              f"not a source: {text}")
        rc, text = xulam(PHYS, "-o", out, "dreg", "dreg/res.xulam")
        check(rc == 1 and "given twice" in text, f"twice: {text}")
        rc, text = xulam(tmp, "-o", out, "--name", "x", "gen",
                         "gen/dreg.bcpasm")
        check(rc == 1 and "given twice" in text, f".bcpasm twice: {text}")
        os.makedirs(os.path.join(tmp, "g2"))
        with open(os.path.join(tmp, "g2", "dreg.bcpasm"), "w") as f:
            f.write(read(os.path.join(gen, "dreg.bcpasm"), "r"))
        rc, text = xulam(tmp, "-o", out, "--name", "x", "gen", "g2")
        check(rc == 1 and "two sources make dreg.bcpasm" in text,
              f"one output name twice: {text}")
        rc, text = xulam(dreg, "--first", "9", ".")
        check(rc == 2 and "unrecognized" in text,
              f"options never abbreviate: {text}")
        with open(os.path.join(tmp, "bad.xulam"), "w") as f:
            f.write("element Bad { Void behave() { nosuch = 1; } }\n")
        rc, text = xulam(tmp, "-o", out, "bad.xulam")
        check(rc == 1 and text.startswith("xulam: bad.xulam:"),
              f"a compile error: {text}")
        # the start element (Liv 2026-12-07, after run 20261207-031627):
        # --start NAME into the appendix; bcpfile reads it; an unknown
        # name is an error; a .phys without one gets a warning
        st = os.path.join(tmp, "start")
        rc, text = xulam(dreg, "@build.args", "-o", st)
        check(rc == 0 and ", start DReg" in text and "warning" not in text
              and bcpfile.start_type(os.path.join(st, "dreg.phys")) ==
              (9, "DR") and
              b"\nstart 9 name=DReg\n" in read(os.path.join(st, "dreg.phys")),
              f"--start DReg: {text}")
        check("     9  DR   DReg  (start)" in
              bcpfile.elements_report(os.path.join(st, "dreg.phys")) and
              bcpfile.summary(os.path.join(st, "dreg.phys")).endswith(
                  "; start DR"), "elements and summary show the start")
        rc, text = xulam(dreg, "@build.args", "--start", "Nope", "-o", st)
        check(rc == 1 and "--start Nope: no such element in phys dreg "
              "(it has DReg, Res)" in text, f"--start unknown: {text}")
        rc, text = xulam(dreg, "--name", "nostart", "--first-type", "9",
                         "-o", st, ".")
        check(rc == 0 and "warning: phys nostart: no --start ELEMENT" in text
              and bcpfile.start_type(os.path.join(st, "nostart.phys")) is
              None, f"no --start warns: {text}")
        rc, text = xulam(dreg, "--name", "nostart", "--first-type", "9",
                         "--no-start", "-o", st, ".")
        check(rc == 0 and "warning" not in text,
              f"--no-start: none on purpose, no warning: {text}")
        rc, text = xulam(dreg, "@build.args", "--no-start", "-o", st)
        check(rc == 1 and "--start and --no-start both given" in text,
              f"--start with --no-start refused: {text}")
        rc, text = xulam(os.path.join(PHYS, "tests"), "@build.args",
                         "-o", st)
        check(rc == 0 and "warning" not in text,
              f"--no-phys needs no start: {text}")

        # as in ulam (Liv 2026-12-07): a site off the edge is
        # !ew[i].isAccessible(), not a type; Empty is built in; so an
        # element may be called Inaccessible but not Empty
        lang = os.path.join(tmp, "lang")
        os.makedirs(lang)

        def compile1(src):
            with open(os.path.join(lang, "t.xulam"), "w") as f:
                f.write(src)
            return xulam(lang, "--print", "t.xulam")
        rc, text = compile1("element A { Void behave() { "
                            "if (!ew[1].isAccessible()) return; "
                            "ew[1] = self; } }\n")
        check(rc == 0 and "push 511           ; off the edge" in text,
              f"ew[i].isAccessible(): {text}")
        rc, text = compile1("element A { Void behave() { "
                            "if (ew[1] is Inaccessible) return; } }\n")
        check(rc == 1 and "!ew[i].isAccessible()" in text,
              f"is Inaccessible is gone, pointing at isAccessible: {text}")
        rc, text = compile1("element A { Void behave() { "
                            "if (ew[1].isEmpty()) return; } }\n")
        check(rc == 1 and "only method is ew[i].isAccessible()" in text,
              f"a site has no other method: {text}")
        rc, text = compile1("element Empty { Void behave() { } }\n")
        check(rc == 1 and "Empty is a built-in element" in text,
              f"element Empty refused: {text}")
        rc, text = compile1("quark Empty { Unsigned(3) x; }\n")
        check(rc == 1 and "Empty is a built-in element" in text,
              f"quark Empty refused: {text}")
        rc, text = compile1("element Inaccessible { Void behave() { "
                            "if (ew[1] is Inaccessible) "
                            "ew[1] = Empty.instanceof; } }\n")
        check(rc == 0 and "; Inaccessible" in text,
              f"an element may be called Inaccessible: {text}")

        # as in ulam (Liv 2026-12-07): a new atom is TYPE.instanceof, the
        # bare form refused; Self is the element being defined; ++ and --
        # are values, before or after (incdec.xulam runs them)
        for bare in ("Empty", "A", "Self"):
            rc, text = compile1("element A { Void behave() { "
                                f"ew[1] = {bare}; }} }}\n")
            check(rc == 1 and f"a new atom is {bare}.instanceof" in text,
                  f"bare ew[1] = {bare} refused: {text}")
        rc, text = compile1("element A { Void behave() { "
                            "if (ew[1] is Self) ew[2] = Self.instanceof; "
                            "} }\n")
        check(rc == 0 and "; A (Self)" in text and "new A" in text,
              f"is Self, Self.instanceof: {text}")
        rc, text = compile1("element A { Void behave() { "
                            "ew[1] = Nope.instanceof; } }\n")
        check(rc == 1 and "no element Nope" in text,
              f"Nope.instanceof: {text}")
        rc, text = compile1("element A { Void behave() { "
                            "ew[41] = A.instanceof; } }\n")
        check(rc == 1 and "site 41 is past 40" in text,
              f"instanceof checks the site: {text}")
        rc, text = compile1("element Self { Void behave() { } }\n")
        check(rc == 1 and "Self names the type being defined" in text,
              f"element Self refused: {text}")
        rc, text = compile1("element A { Void behave() { Unsigned c = 0; "
                            "Unsigned n = random.between(0, c++); } }\n")
        check(rc == 0 and "dup               ; the old value" in text,
              f"c++ in an argument: {text}")
        rc, text = compile1("element A { Void behave() { Bool b; "
                            "Unsigned n = b++; } }\n")
        check(rc == 1 and "++ needs an Unsigned" in text,
              f"Bool++ refused: {text}")
        rc, text = compile1("element A { Void behave() { "
                            "Unsigned n = ew[1]++; } }\n")
        check(rc == 1 and "++ needs a local or a member of self" in text,
              f"ew[1]++ refused: {text}")

        # the type-check pass (2026-12-07): == and != never mix Bool and
        # Unsigned (Liv's Grass bug); ++ -- += -= never change a Bool,
        # as a statement either; a site number is an Unsigned
        rc, text = compile1("element A { Void behave() { Unsigned n = 0; "
                            "if (0 == random.oneIn(++n)) return; } }\n")
        check(rc == 1 and "== compares a Bool with an Unsigned" in text,
              f"0 == random.oneIn(n) refused: {text}")
        rc, text = compile1("element A { Bool b; Void behave() { "
                            "if (b != 1) return; } }\n")
        check(rc == 1 and "!= compares a Bool with an Unsigned" in text,
              f"Bool != 1 refused: {text}")
        rc, text = compile1("element A { Bool b; Void behave() { "
                            "if (b == true && random.oneIn(2) != false) "
                            "return; } }\n")
        check(rc == 0, f"Bool == true allowed: {text}")
        for stmt, op in (("b++;", "++"), ("--b;", "--"), ("b += 1;", "+=")):
            rc, text = compile1("element A { Bool b; Void behave() { "
                                f"{stmt} }} }}\n")
            check(rc == 1 and f"{op} needs an Unsigned" in text,
                  f"{stmt} refused: {text}")
        rc, text = compile1("element A { Bool b; Void behave() { "
                            "ew[b] = self; } }\n")
        check(rc == 1 and "a site number is an Unsigned" in text,
              f"ew[Bool] refused: {text}")

        # arrays, typedef, ARGB and getColor (2026-12-08; tests/arrays.xulam
        # runs them)
        def refused(body, want, what, members="ARGB c; Unsigned n;",
                extra=""):
            rc, text = compile1(f"element A {{ {members} Void behave() {{ "
                                f"{body} }} {extra} }}\n")
            check(rc == 1 and want in text, f"{what}: {text}")
        refused("n = random.oddsOf(1);", "random.oddsOf takes 2 argument",
                "oddsOf with one argument")
        refused("if (random.oddsOf(1, 4) == 1) n = 1;", "== compares a Bool "
                "with an Unsigned", "oddsOf is a Bool")
        refused("n = 3 / 0;", "/ by 0", "a constant / 0")
        refused("n = 3 % 0;", "% by 0", "a constant % 0")
        refused("n = c * 2;", "an array is not a number", "ARGB * 2")
        rc, text = compile1("element A { Unsigned n; Void behave() { "
                            "n = 1 + 2 * 3 - 8 / 2 % 3; } }\n")
        check(rc == 0 and "push 2\n        push 3\n        mul" in text
              and "push 8\n        push 2\n        div\n        push 3\n"
              "        mod" in text, f"* / % bind tighter than + -, "
              f"left to right: {text}")
        refused("Unsigned(8) a[5];", "at most 32 bits", "Unsigned(8)[5]")
        refused("c[4] = 1;", "index 4 is past the end of ARGB", "c[4]")
        refused("n[0] = 1;", "only ew[...] and arrays can be indexed",
            "an Unsigned indexed")
        refused("n = c + 1;", "an array is not a number", "ARGB + 1")
        refused("c += 1;", "+= on a whole array", "ARGB += 1")
        refused("Bool b = true; c = b;", "Bool does not go into ARGB",
            "Bool into an ARGB")
        refused("Unsigned(4) d[8]; c = d;", "Unsigned(4)[8] does not go into "
            "ARGB", "one array into another")
        refused("Unsigned i = 0; c[i++] += 1;", "plain index", "c[i++] += 1")
        # = and op= as values (2026-12-15; tests/assignx.xulam runs them)
        refused("Unsigned i = 0; n = (c[i++] = 1);", "plain index",
                "(c[i++] = 1) as a value")
        refused("n = (ew[1] = self);", "a site assignment is not a value",
                "(ew[1] = self) as a value")
        refused("Bool b; n = (b += 1);", "+= needs an Unsigned",
                "(Bool += 1) as a value")
        rc, text = compile1("element A { Unsigned n; Void behave() { "
                            "Unsigned s = 0; if (random.oddsOf(1, s += 2)) "
                            "n = s; } }\n")
        check(rc == 0, f"oddsOf(w, sum += w) compiles: {text}")
        # Atom & (2026-12-15, S0; tests/atomref.xulam runs it)
        refused("Atom x = ew[1];", "an Atom as a value", "Atom as a value")
        refused("Atom x;", "needs event storage", "an Atom local")
        refused("Atom & a = ew[1]; n = a;", "a is an Atom & (a site)",
                "an Atom & as a number")
        refused("Atom & a = ew[1]; a++;", "only = for a whole site",
                "a++ on an Atom &")
        refused("Atom & a = ew[1]; n = a++;", "a is an Atom & (a site)",
                "a++ on an Atom & as a value")
        refused("Atom & a = ew[1]; n = ew[a] is Empty;",
                "a is an Atom & (a site)", "ew[a]")
        refused("Atom & a = n;", "Atom & a names a site", "Atom & a = n")
        refused("Atom & a = ew[1]; a += ew[2];", "only = for a whole site",
                "a += ew[2]")
        refused("Atom & a = ew[1]; Atom & a = ew[2];", "declared twice",
                "two Atom & a")
        refused("", "an Atom & parameter or return comes later",
                "an Atom & parameter",
                extra="Void f(Atom & p) { }")
        rc, text = compile1("element A { Unsigned n; Void behave() { "
                            "Atom & a = ew[1]; if (a is Empty) a = self; "
                            "ew[2] = a; } }\n")
        check(rc == 0, f"Atom & a: is, a = self, ew[2] = a: {text}")
        # a constant site takes no slot: its uses are ew[N] written out
        rc, text = compile1("element A { Unsigned n; Void behave() { "
                            "Atom & a = ew[3]; Atom & b = a; "
                            "if (b is Empty) a = self; ew[2] = b; } }\n")
        check(rc == 0 and "storel" not in text and "loadl" not in text,
              f"Atom & a = ew[3]: no slot: {text}")
        refused("Atom & a = ew[41];", "site 41 is not 0..40",
                "Atom & a = ew[41]")
        # *= /= %= (2026-12-08; tests/compound.xulam runs them)
        refused("n /= 0;", "/= by 0", "a constant /= 0")
        refused("n %= 0;", "%= by 0", "a constant %= 0")
        refused("Bool b; b *= 2;", "*= needs an Unsigned", "Bool *= 2")
        refused("n *= true;", "*= takes an Unsigned or an Int, not a Bool",
                "n *= true")
        refused("c /= 2;", "/= on a whole array", "ARGB /= 2")
        refused("Unsigned i = 0; c[i++] %= 2;", "plain index", "c[i++] %= 2")
        rc, text = compile1("element A { Unsigned n; Void behave() { "
                            "Unsigned x = 5; x *= 3; n /= x; n %= 4; } }\n")
        check(rc == 0 and "mul" in text and "div" in text and "mod" in text,
              f"*= /= %= compile to mul div mod: {text}")
        # ulam's ColorUtils, built in (2026-12-08; tests/colorutils.xulam
        # runs it); a real quark since references' slice 3: its own
        # .bcpasm holds only the methods used (and what they call)
        rc, text = compile1("element A { ColorUtils cu; Void behave() { } "
                            "ARGB getColor(Unsigned s) { "
                            "return cu.modify(cu.dimmer(0xff808080), s); } "
                            "}\n")
        check(rc == 0 and "==== colorutils.bcpasm" in text and
              "m_modify:" in text and "m_between:" in text and
              "m_dimmer:" in text and "m_brighter" not in text and
              "call colorutils.m_dimmer" in text and
              "  ColorUtils cu" in text and "colorfunc c_getColor" in text,
              f"ColorUtils: used methods only, no bits: {text}")
        rc, text = compile1("element A { Void behave() { } }\n")
        check(rc == 0 and "colorutils" not in text,
              f"ColorUtils: no file when unused: {text}")
        refused("ColorUtils k; c = k.blend(c, c);", "ColorUtils has no "
                "method blend", "an unknown ColorUtils method")
        refused("ColorUtils k; c = k.color(1, 2);", "color takes 1 or 3 "
                "argument(s)", "color with two arguments")
        refused("ColorUtils k = 3;", "a ColorUtils takes no value",
                "a ColorUtils with a value")
        rc, text = compile1("@symbol(___) element A { Void behave() { } }\n")
        check(rc == 1 and "symbol ___ is Empty's" in text,
              f"symbol ___ refused: {text}")
        # @annotations (Liv 2026-12-10): parse before any declaration,
        # () optional; only an element's @symbol @color @doc mean
        # anything yet, so every other place is refused, not ignored
        for src, what in (
                ("@census quark Q { Unsigned(3) a; }\n"
                 "element A { Void behave() { } }\n", "a quark"),
                ("quark Q { @census(max) Unsigned(3) a; }\n"
                 "element A { Void behave() { } }\n", "a member or method"),
                ("element A { @census(mean, max) Unsigned(3) a;\n"
                 "  Void behave() { } }\n", "a member or method"),
                ("element A { @inline Void behave() { } }\n",
                 "a member or method"),
                ("element A { @x constant Unsigned c = 1;\n"
                 "  Void behave() { } }\n", "a constant"),
                ("@x typedef Unsigned(3) T;\n"
                 "element A { Void behave() { } }\n", "a typedef")):
            rc, text = compile1(src)
            check(rc == 1 and f"no annotation on {what} yet" in text,
                  f"annotation on {what} refused: {text}")
        rc, text = compile1("@symbol(Ab) @doc(\"d\") @color(0x1)\n"
                            "element A { Void behave() { } }\n")
        check(rc == 0, f"three annotations, () each: {text}")
        rc, text = compile1("@symbol(Ab\nelement A { Void behave() { } }\n")
        check(rc == 1 and "expected )" in text,
              f"an unclosed annotation: {text}")
        rc, text = compile1("@symbol(+) element A { Void behave() { } }\n")
        check(rc == 1 and "holds names, numbers or strings" in text,
              f"an annotation holding an operator: {text}")
        rc, text = compile1("@ symbol(Ab) element A { Void behave() { } }\n")
        check(rc == 1 and "bad character" in text,
              f"a lone @ is no token: {text}")
        rc, text = compile1("quark ColorUtils { Unsigned(3) a; }\n"
                            "element A { Void behave() { } }\n")
        check(rc == 1 and "ColorUtils is built in" in text,
              f"quark ColorUtils refused: {text}")
        refused("", "getColor is ARGB getColor(Unsigned selector)",
            "getColor's signature", extra="Unsigned getColor(Unsigned s) "
            "{ return 0; }")
        for code, what in (("if (ew[1] is Empty) return 0;", "uses ew"),
                           ("Bool b = random.oneIn(2);",
                            "draws random numbers")):
            refused("", "getColor runs on the host with only a copy of "
                f"self: it {what}", f"getColor {what}",
                extra=f"ARGB getColor(Unsigned s) {{ {code} return c; }}")
        # Liv 2026-12-11: getColor may write self (the host's copy), as
        # in ulam: directly, through a reference, in a quark method
        rc, text = compile1("quark Q { Unsigned(4) a; Void set() { a = 1; } }"
                            "\nelement A { Q q; ARGB c; Unsigned n; Void "
                            "behave() { } ARGB getColor(Unsigned s) { n = 1; "
                            "c[1] = 2; q.set(); f(n); return c; } "
                            "Void f(Unsigned & x) { x++; } }\n")
        check(rc == 0 and "colorfunc c_getColor" in text,
              f"getColor may change self's members: {text}")
        refused("", "uses ew[...] (in look", "getColor calls an impure method",
            extra="ARGB getColor(Unsigned s) { return look(); } "
            "ARGB look() { ew[1] = self; return c; }")
        rc, text = compile1("typedef Bool Flags[3];\n"
                            "element A { Flags f; Void behave() { "
                            "f[2] = true; ARGB k = 0xff00ff00; k[0] = 1; } "
                            "ARGB getColor(Unsigned s) { ARGB g = c(); "
                            "g[1] = 0; return g; } "
                            "ARGB c() { return 0xffffffff; } }\n")
        check(rc == 0 and "setel 1 3" in text and "getel" not in text.split(
            "m_getColor")[0] and "colorfunc c_getColor" in text,
              f"typedef, ARGB locals, a pure getColor: {text}")
        rc, text = compile1("element A { Void behave() { } ARGB "
                            "getColor(Unsigned s) { return "
                            "super.getColor(s); } }\n")
        check(rc == 0 and "push 4294967295  ; super.getColor: white" in text,
              f"super.getColor with no color= is white: {text}")
        refused("", "super.getColor(selector) is the only super call",
                "super.behave()", extra="ARGB getColor(Unsigned s) { "
                "super.behave(); return 0; }")
        rc, text = compile1("typedef Bool ARGB[2];\n"
                            "element A { Void behave() { } }\n")
        check(rc == 1 and "typedef ARGB: that name is taken" in text,
              f"ARGB is built in: {text}")

        # references, slice 1 (2026-12-10; tests/refs.xulam runs them):
        # an alias into self compiles exactly as the member written out
        def code(text):             # (the GENERATED line has the time)
            return [x for x in text.splitlines() if "GENERATED" not in x]
        quark = "quark Q { Unsigned(4) a; Unsigned(4) b; }\n"
        rc, text = compile1(quark + "element A { Q q; Unsigned n; Void "
                            "behave() { Q & r = self.q; Unsigned(4) & b = "
                            "r.b; r.a = 3; b++; n += r.a + b; } }\n")
        rc2, text2 = compile1(quark + "element A { Q q; Unsigned n; Void "
                              "behave() { q.a = 3; q.b++; n += q.a + q.b; "
                              "} }\n")
        check(rc == 0 and rc2 == 0 and code(text) == code(text2),
              f"a reference costs nothing: {text} {text2}")
        rc, text = compile1("element A { Unsigned n; Void behave() { "
                            "self.n = self.n + 1; } }\n")
        check(rc == 0 and "setr A.n" in text, f"self.MEMBER is MEMBER: {text}")
        for body, want, what in (
                ("Unsigned & r;", "reference r needs = MEMBER", "no target"),
                ("Unsigned & r = 3;", "a reference names a member of self",
                 "a number"),
                ("Unsigned x = 1; Unsigned & r = x; { Unsigned x = 2; "
                 "r = 3; }", "x would hide the local that reference r "
                 "names", "a local hiding one a reference names"),
                ("Unsigned & r = ew[1];", "a reference into another atom "
                 "goes through the checked cast", "ew[1]"),
                ("Bool & r = n;", "r is Bool &, but what it names is "
                 "Unsigned", "the wrong type"),
                ("Unsigned & r = n; Unsigned & r = n;", "r declared twice",
                 "twice"),
                ("Unsigned & r = n; Unsigned r = 1;", "r declared twice",
                 "a local beside it"),
                ("Unsigned & c = n;", "reference c hides a member",
                 "hiding a member"),
                ("Unsigned & self = n;", "self is taken", "named self"),
                ("Unsigned & r[2] = n;", "a reference is not an array",
                 "an array of references"),
                ("for (Unsigned & r = n; r < 3; r++) { }",
                 "a reference in a for's init", "in a for's init")):
            refused(body, want, f"reference: {what}")
        # slice 3 (2026-12-10; tests/quarks.xulam runs them): reference
        # parameters, quark methods (self a reference), overloads
        rc, text = compile1("element A { Unsigned(4) n; Void behave() { "
                            "f(n); } Void f(Unsigned(4) & x) { x++; x = "
                            "x + 2; } }\n")
        check(rc == 0 and "push 7  ; self.n" in text and
              "addr 0 4" in text and "getr 0 4" in text and
              "setr 0 4" in text, f"refs: an Unsigned(4) & parameter: {text}")
        rc, text = compile1("quark Q { Unsigned(4) a; Unsigned(4) b;\n"
                            "  Void bump() { b++; twice(); }\n"
                            "  Void twice() { a = b * 2; }\n"
                            "  Unsigned get() { return a; }\n"
                            "  Unsigned get(Unsigned k) { return a + k; }\n"
                            "  Void unused() { }\n}\n"
                            "element A { Unsigned n; Q q; Void behave() { "
                            "q.bump(); n = q.get() + q.get(1); "
                            "A & o = (A &) ew[1]; o.q.bump(); } }\n")
        check(rc == 0 and "==== q.bcpasm" in text and
              "m_get_0:" in text and "m_get_1:" in text and
              "m_unused" not in text and "addr Q.b 1" in text and
              "call m_twice" in text and "enter 1 1         ; self" in text
              and "push 2097159  ; self.q" in text and
              "call q.m_bump" in text and "call q.m_get_1" in text,
              f"refs: quark methods, overloads, unused ones dropped: {text}")
        for body, want, what, extra in (
                ("f(3);", "x is a reference: pass a member",
                 "a number for a ref", "Void f(Unsigned & x) { }"),
                ("Bool y = true; f(y);", "x is Unsigned &, but the "
                 "argument is Bool", "a local of the wrong type",
                 "Void f(Unsigned & x) { }"),
                ("f(c);", "x is Unsigned &, but the argument is ARGB",
                 "the wrong type", "Void f(Unsigned & x) { }"),
                ("n.go();", "only quarks have methods", "a method of n", ""),
                ("A & a = (A &) ew[1]; a.behave();", "calling another "
                 "element's methods comes later", "an element's method",
                 "")):
            refused(body, want, f"refs: {what}", extra=extra)
        rc, text = compile1("quark Q { Unsigned(4) a; Void roll() { a = "
                            "random.between(1, 3); } }\nelement A { Q q; "
                            "ARGB c; Void behave() { } ARGB getColor("
                            "Unsigned s) { q.roll(); return c; } }\n")
        check(rc == 1 and "it draws random numbers (in Q.roll" in text,
              f"refs: getColor calling a quark method that draws: {text}")
        refused("", "data member m cannot be a reference (never",
                "reference: a member", members="Unsigned & m;")
        rc, text = compile1(quark + "element A { Q q; Unsigned n; Void "
                            "behave() { Q & r = q; n = r; } }\n")
        check(rc == 1 and "a whole Q is not a value" in text,
              f"reference: a whole quark as a value: {text}")

        # references, slice 2 (2026-12-10; tests/refs.xulam runs them):
        # self's members through its constant ref (its type number), one
        # addr for a small step, and runtime references into other atoms
        rc, text = compile1("element A { Unsigned n; Void behave() { n++; "
                            "n -= 128; n += 129; } }\n")
        check(rc == 0 and "push 7           ; self" in text and
              "addr A.n 1" in text and "addr A.n -128" in text and
              "addr A.n 129" not in text and "getm" not in text,
              f"refs: self's ref, addr for small steps only: {text}")
        rc, text = compile1(quark + "element A { Q q; Unsigned n; Void "
                            "behave() { A & a = (A &) ew[1]; Q & r = "
                            "((Self &) ew[2]).q; Unsigned(4) & b = a.q.b; "
                            "a.n = r.a + b; b++; } }\n")
        check(rc == 0 and text.count("cast A") == 2 and
              "push 0" not in text.split("cast A")[2].split("storel")[0] and
              "setr A.n" in text and "getr Q.a" in text and
              "addr A.q.b 1" in text,
              f"refs: casts, a ref local, an alias through one: {text}")
        rc, text = compile1(quark + "element A { Unsigned n; Q q; Void "
                            "behave() { Q & r = ((A &) ew[1]).q; r.b = 1; "
                            "} }\n")
        check(rc == 0 and "push 2097152  ; .q: from bit 32" in text and
              "setr Q.b" in text,
              f"refs: a sub-reference steps to its first bit: {text}")
        for body, want, what in (
                ("n = (A &) ew[1];", "a cast makes a reference", "a value"),
                ("Unsigned & r = ((A &) ew[1]).n;", "names an element or a "
                 "quark, so far", "to a scalar"),
                ("A & a = (A &) ew[1]; Unsigned x = a;", "a is a whole A, "
                 "not a value", "a whole one as a value"),
                ("A & a = (A &) ew[1]; a = 3;", "a whole A is not a value",
                 "assigning a whole element"),
                ("A & a = (Empty &) ew[1];", "Empty has no members",
                 "(Empty &)"),
                ("A & a = (Nope &) ew[1];", "no element or quark Nope",
                 "an unknown type"),
                ("A & a = (A &) n;", "a cast takes a site", "not a site"),
                ("A & a = (A &) ew[41];", "site 41 is past 40",
                 "a site past 40"),
                ("Nope & a = (A &) ew[1];", "no element or quark Nope",
                 "an unknown reference type"),
                ("ARGB & a = (A &) ew[1];", "a is ARGB &, but what it names "
                 "is A", "the wrong type")):
            refused(body, want, f"refs: {what}")
        refused("", "getColor runs on the host with only a copy of self: "
                "it uses ew[...]",
                "refs: getColor casts", extra="ARGB getColor(Unsigned s) "
                "{ A & a = (A &) ew[1]; return a.c; }")

        # slice 4 (2026-12-10; tests/refs.xulam TLocalRefs runs them): local
        # quarks, references to locals, reference return types
        rc, text = compile1("element A { Unsigned n; Void behave() { "
                            "Unsigned x = 1; Unsigned & r = x; r = 3; "
                            "n = r; } }\n")
        rc2, text2 = compile1("element A { Unsigned n; Void behave() { "
                              "Unsigned x = 1; x = 3; n = x; } }\n")
        check(rc == 0 and rc2 == 0 and code(text) == code(text2),
              f"slice 4: a reference to a local costs nothing: {text}")
        q4 = ("quark Q { Unsigned(4) a; Unsigned(4) b;\n"
              "  Void bump() { b++; }\n"
              "  Unsigned(4) & big() { if (a > b) return a; return b; } }\n")
        rc, text = compile1(q4 + "element A { Q q; Unsigned n; Void behave() "
                            "{ Q h; h.a = 3; h.b++; q = h; Q k = q; n = k.a; "
                            "} }\n")
        check(rc == 0 and "refl 0           ; h" in text and
              "setr Q.a" in text and "addr Q.b 1" in text and
              "setr 0 8   ; whole Q" in text and
              "getr 0 8   ; whole Q" in text and "refl 1           ; k" in text,
              f"slice 4: a local quark, whole-quark copies: {text}")
        rc, text = compile1(q4 + "element A { Q q; Unsigned n; Void behave() "
                            "{ Q h = q; h.bump(); f(h.a); Unsigned(4) y = 2; "
                            "f(y); } Void f(Unsigned(4) & x) { x++; } }\n")
        check(rc == 0 and "refl 0           ; h\n        call q.m_bump" in text
              and "refl 1           ; y\n        call m_f" in text and
              "addr 0 4 1" in text,
              f"slice 4: a local quark's method, locals by reference: {text}")
        rc, text = compile1(q4 + "element A { Q q; Unsigned n; "
                            "Q & pick() { return q; } "
                            "Unsigned(4) & na() { return q.a; } "
                            "Void behave() { Q & r = pick(); r.b = 1; "
                            "pick().a = 2; n = na() + q.big(); "
                            "Q h = pick(); } }\n")
        check(rc == 0 and "call m_pick\n        storel 0          ; r" in text
              and "getr 0 4       ; na()'s" in text and
              "getr 0 4       ; big()'s" in text and
              "push 262144  ; .b: from bit 4" in text and
              "call m_pick\n        getr 0 8   ; whole Q" in text,
              f"slice 4: reference return types: {text}")
        rc, text = compile1(q4 + "element A { Q q; ARGB c; Void behave() { } "
                            "ARGB getColor(Unsigned s) { Q h = q; h.a = 1; "
                            "h.bump(); c[1] = h.a; return c; } }\n")
        check(rc == 0 and "colorfunc c_getColor" in text,
              f"slice 4: getColor with a local quark and its method: {text}")

        def refused4(body, want, what, extra=""):
            rc, text = compile1(q4 + f"element A {{ Q q; ARGB c; Unsigned n; "
                                f"Void behave() {{ {body} }} {extra} }}\n")
            check(rc == 1 and want in text, f"slice 4: {what}: {text}")
        for body, want, what, extra in (
                ("Q h; n = h;", "h is a whole Q, not a value", "a whole "
                 "local quark as a value", ""),
                ("A x;", "a local A (a whole atom) comes later",
                 "an element local", ""),
                ("Q h; h += 1;", "+= on a whole Q", "+= on a whole quark", ""),
                ("Q h = n;", "h: Unsigned does not go into a Q",
                 "a quark from a number", ""),
                ("", "returns a reference to local h", "returning a local",
                 "Q & bad() { Q h; return h; }"),
                ("", "returns a reference to local h", "returning a local "
                 "through a reference", "Q & bad() { Q h; Q & r = h; "
                 "return r; }"),
                ("", "the result is a reference: pass a member",
                 "returning a number", "Q & bad() { return 3; }"),
                ("", "the result is Q &, but the return value is Unsigned",
                 "returning the wrong type", "Q & bad() { return n; }"),
                ("n = pick() + 1;", "pick() returns a whole Q, not a value",
                 "a returned whole quark as a value",
                 "Q & pick() { return q; }"),
                ("", "Void & is no type", "Void &", "Void & f() { }")):
            refused4(body, want, what, extra)
        # Int slice 1 (2026-12-11; tests/ints.xulam runs them): Int(n),
        # unary minus, signed wins, fit for narrow stores
        rc, text = compile1("element A { Int(6) n; Unsigned(4) u; Void "
                            "behave() { Int a = -7; a += u; n = a / 2; n--; "
                            "Unsigned(4) k = 20; Unsigned w = 3; "
                            "if (a < w) n = 1; if (a > 0) u = 2; } }\n")
        check(rc == 0 and "int n 6" in text and "push 4294967289  ; -7"
              in text and "sadd" in text and "sdiv" in text and
              "addr A.n -1" in text and "fit 4           ; saturate" in text
              and "fit 32 us" in text and "slt" in text and
              "push 0\n        swap\n        slt" in text,
              f"ints: Int(n), -N, signed ops, fit, signed wins: {text}")
        rc, text = compile1("element A { Int(6) n; Void behave() { "
                            "Int(6) c = 1; bump(c); n = c; } "
                            "Void bump(Int(6) & x) { x -= 3; } }\n")
        check(rc == 0 and "refl 0           ; c\n        getr s0 6" in text
              and "addr s0 6 -3" in text,
              f"ints: a narrow Int local by reference: {text}")
        for body, want, what in (
                ("Unsigned x = -1;", "Int does not go into Unsigned without "
                 "a cast", "a negative into an Unsigned"),
                ("Int a = 1; n = a;", "Int does not go into Unsigned",
                 "an Int into an Unsigned"),
                ("Unsigned u = 1; Int a = u;", "Unsigned does not go into "
                 "Int without a cast", "Unsigned(32) into Int(32)"),
                ("Unsigned x = 1; x = -x;", "unary - takes an Int, not "
                 "Unsigned", "unary minus on an Unsigned"),
                ("Int a = 1; Int b = a + true;", "+: an Int does not mix "
                 "with a Bool", "Int with a Bool"),
                ("Int a = 1; Bool b = a;", "Int does not go into Bool",
                 "an Int into a Bool"),
                ("Int a = 1; ew[a] = self;", "a site number is an Unsigned, "
                 "not an Int", "an Int site"),
                ("Int a = 0x80000000;", "2147483648 is too big for an Int",
                 "a constant too big"),
                ("Int a = 1; n = random.between(a, 3);", "random.between "
                 "takes Unsigneds, not an Int", "an Int to random"),
                ("Int a = 1; Unsigned b = 1; b += a;", "Int does not go into "
                 "Unsigned", "+= an Int on an Unsigned")):
            refused(body, want, f"ints: {what}")
        refused("", "array elements are Unsigned(n) or Bool (arrays of Int "
                "come later)", "ints: an Int array", members="Int(4) a[2];")
        # Int slice 2 (2026-12-11): value casts, saturating, at most one
        # fit; a store skips its clamp when the value already fits
        rc, text = compile1("element A { Unsigned(4) n; Int(4) i; Bool b; "
                            "Void behave() { Int a = -3; Unsigned w = 1; "
                            "n = (Unsigned(4)) a; i = (Int(4)) w; "
                            "Unsigned x = (Unsigned) a; Int y = (Int) w; "
                            "Int z = (Int) b; Unsigned(4) q = n; "
                            "Unsigned(2) r = (Unsigned(2)) n; } }\n")
        check(rc == 0 and "fit 4 su        ; (Unsigned(4)) of an Int" in text
              and "fit 4 us        ; (Int(4)) of an Unsigned" in text and
              "fit 32 su" in text and "fit 32 us" in text and
              text.count("fit 2") == 1 and
              "getr A.n\n        storel 5" in text,
              f"ints: value casts; no clamp when it already fits: {text}")
        for body, want, what in (
                ("Bool b = (Bool) n;", "(Bool) of Unsigned: a number is no "
                 "truth "
                 "value", "(Bool) of a number"),
                ("n = (Unsigned) c;", "ARGB is an array", "a cast of an "
                 "array")):
            refused(body, want, f"ints: {what}")
        rc, text = compile1("quark Big { Unsigned a; Bool b; }\n"
                            "element A { Void behave() { Big g; } }\n")
        check(rc == 1 and "a local quark fits one 32-bit slot: Big has 33 "
              "bits" in text, f"slice 4: a local quark over 32 bits: {text}")
        os.makedirs(os.path.join(tmp, "empty"))
        rc, text = xulam(tmp, "-o", out, "empty")
        check(rc == 1 and "no .xulam or .bcpasm files" in text,
              f"an empty directory: {text}")

        # the old extensions (Liv 2026-12-07): refused, never skipped, the
        # message giving the new name; a missing old name says what to try
        old = os.path.join(tmp, "old")
        os.makedirs(old)
        for f in ("dreg.ulam", "res.ulam"):
            with open(os.path.join(old, f), "w") as out_f:
                out_f.write(read(os.path.join(dreg, f[:-5] + ".xulam"), "r"))
        with open(os.path.join(old, "x.bp"), "w") as f:
            f.write(read(os.path.join(gen, "dreg.bcpasm"), "r"))
        rc, text = xulam(old, "-o", out, "dreg.ulam")
        check(rc == 1 and "dreg.ulam: xulam sources are .xulam and bcp "
              "assembly .bcpasm since 2026-12-07" in text and
              "rename it dreg.xulam" in text, f"a .ulam source: {text}")
        rc, text = xulam(old, "-o", out, "x.bp")
        check(rc == 1 and "rename it x.bcpasm" in text,
              f"a .bp source: {text}")
        rc, text = xulam(tmp, "-o", out, "old")
        check(rc == 1 and "has dreg.ulam, res.ulam, x.bp;" in text and
              "rename them" in text, f"a directory of old files: {text}")
        with open(os.path.join(old, "new.xulam"), "w") as f:
            f.write(read(os.path.join(dreg, "res.xulam"), "r"))
        rc, text = xulam(tmp, "-o", out, "old")
        check(rc == 1 and "has dreg.ulam" in text,
              f"old files beside new ones are not skipped: {text}")
        rc, text = xulam(bfb, "--print", ".", "aging.ulam")
        check(rc == 1 and "aging.ulam: no such file" in text and
              "so try aging.xulam" in text, f"an old stdlib name: {text}")

        # benchgen owns its directory: a stale generated file (an old .bp,
        # a dropped pattern) goes; anything else stays
        bdir = os.path.join(tmp, "benchsrc")
        os.makedirs(bdir)
        for f in ("bench.bp", "b03_push32.bp", "b99_gone.bcpasm",
                  "notes.txt"):
            with open(os.path.join(bdir, f), "w") as out_f:
                out_f.write("stale\n")
        r = subprocess.run([sys.executable, "-I", BENCHGEN, bdir],
                           capture_output=True, text=True)
        have = sorted(os.listdir(bdir))
        check(r.returncode == 0 and "notes.txt" in have and
              "bench.bcpasm" in have and not any(
                  f.endswith(".bp") or f == "b99_gone.bcpasm"
                  for f in have), f"benchgen clears stale files: {have}")
        rc, text = xulam(os.path.join(PHYS, "bench"), "@build.args",
                         "-o", os.path.join(tmp, "bench"), bdir)
        check(rc == 0 and "phys bench: ByteBench.h" in text,
              f"the bench phys from benchgen's directory: {text}")

        # warnings (Liv 2026-12-07, run 20261207-002824: test10 from 3
        # seeded native FB4): types below 7 warn, the phys is still made;
        # -Werror refuses it and writes nothing
        low = os.path.join(tmp, "low")
        rc, text = xulam(dreg, "@build.args", "--first-type", "3", "-o", low)
        check(rc == 0 and "xulam: warning: phys dreg: types 3..4 start "
              "below 7" in text and "--first-type 7" in text and
              types(os.path.join(low, "dreg.phys"))[0] == (3, "DR", "DReg"),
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
