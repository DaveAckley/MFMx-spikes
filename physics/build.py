#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""build.py -- build every phys (or the named ones) into a build directory.

A phys is one complete compiled physics with its own type numbering:
physics/phys/NAME/, holding a phys.cfg and its sources (physics/README.md).
For each one this writes

  OUTDIR/gen/NAME/*.bp       the bcp assembly (xulam or benchgen output)
  OUTDIR/include/HEADER      the C++ header (blob, types, entry functions)
  BCPDIR/NAME.bcp            the blob, if the phys.cfg says bcp = yes

and OUTDIR/build.stamp.  BCPDIR is OUTDIR/bin unless --bcpdir says
otherwise (CMake passes the cross build's bin/, where mfmxctl finds
images).  A file is rewritten only when its contents change, so
nothing downstream rebuilds for nothing.  Nothing is written into the
source tree: generated files are never committed.

phys.cfg is `key = value` lines (`#` comments):
  generator   xulam (the phys's *.ulam) or benchgen (bcpasm/benchgen.py)
  first_type  xulam only: the first element type number (default 7)
  header      the C++ header's file name
  namespace   nested in MFM::BytePhys, or empty
  bcp         yes or no

Usage:
  physics/build.py OUTDIR [--bcpdir DIR] [NAME...]
  physics/build.py --outputs OUTDIR [--bcpdir DIR]   list what it writes
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PHYS = os.path.join(HERE, "phys")
sys.path.insert(0, os.path.join(HERE, "xulam"))
sys.path.insert(0, os.path.join(HERE, "bcpasm"))

import bcpasm      # noqa: E402
import benchgen    # noqa: E402
import xulam       # noqa: E402


def read_cfg(name):
    cfg = {"first_type": str(xulam.FIRST_TYPE), "namespace": "",
           "bcp": "no"}
    path = os.path.join(PHYS, name, "phys.cfg")
    for n, raw in enumerate(open(path), 1):
        line = raw.split("#")[0].strip()
        if not line:
            continue
        if "=" not in line:
            raise SystemExit(f"{path}:{n}: want key = value")
        k, v = (x.strip() for x in line.split("=", 1))
        cfg[k] = v
    for k in ("generator", "header"):
        if k not in cfg:
            raise SystemExit(f"{path}: no {k}")
    if cfg["generator"] not in ("xulam", "benchgen"):
        raise SystemExit(f"{path}: generator must be xulam or benchgen")
    return cfg


def all_phys():
    return sorted(d for d in os.listdir(PHYS)
                  if os.path.isfile(os.path.join(PHYS, d, "phys.cfg")))


def write_if_changed(path, data):
    mode = "wb" if isinstance(data, bytes) else "w"
    old = None
    if os.path.exists(path):
        old = open(path, "rb" if mode == "wb" else "r").read()
    if old != data:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, mode).write(data)
        return True
    return False


def outputs(name, cfg, outdir, bcpdir):
    out = [os.path.join(outdir, "include", cfg["header"])]
    if cfg["bcp"] == "yes":
        out.append(os.path.join(bcpdir, name + ".bcp"))
    return out


def build_one(name, outdir, bcpdir):
    cfg = read_cfg(name)
    src = os.path.join(PHYS, name)
    if cfg["generator"] == "xulam":
        bps = xulam.compile_all(xulam.sources(src), int(cfg["first_type"]))
    else:
        bps = benchgen.texts()
    gen = os.path.join(outdir, "gen", name)
    os.makedirs(gen, exist_ok=True)
    for f in os.listdir(gen):           # a source that went away
        if f.endswith(".bp") and f not in bps:
            os.remove(os.path.join(gen, f))
    for f, t in bps.items():
        write_if_changed(os.path.join(gen, f), t)
    text, blob = bcpasm.assemble(gen, cfg["header"], name,
                                 cfg["namespace"] or None)
    changed = write_if_changed(os.path.join(outdir, "include",
                                            cfg["header"]), text)
    note = f"{cfg['header']}"
    if cfg["bcp"] == "yes":
        if blob is None:
            raise SystemExit(f"phys {name}: no code, so no .bcp")
        changed |= write_if_changed(os.path.join(bcpdir, name + ".bcp"),
                                    blob)
        size = int.from_bytes(blob[8:12], "little")
        note += (f", {name}.bcp ({size} bytes + {len(blob) - size} of "
                 f"appendix)")
    print(f"phys {name}: {note}{'' if changed else ' (unchanged)'}")


def main(argv):
    listing = argv[:1] == ["--outputs"]
    if listing:
        argv = argv[1:]
    if not argv or argv[0].startswith("-"):
        print(__doc__.split("Usage:")[1].strip())
        return 2
    outdir = os.path.abspath(argv[0])
    rest = argv[1:]
    bcpdir = os.path.join(outdir, "bin")
    if rest[:1] == ["--bcpdir"]:
        bcpdir, rest = os.path.abspath(rest[1]), rest[2:]
    names = rest or all_phys()
    for n in names:
        if n not in all_phys():
            raise SystemExit(f"no phys {n} (have {', '.join(all_phys())})")
    if listing:
        for n in names:
            print("\n".join(outputs(n, read_cfg(n), outdir, bcpdir)))
        return 0
    try:
        for n in names:
            build_one(n, outdir, bcpdir)
    except xulam.CompileError as e:
        print(f"xulam: {e}", file=sys.stderr)
        return 1
    os.makedirs(outdir, exist_ok=True)
    open(os.path.join(outdir, "build.stamp"), "w").write("")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
