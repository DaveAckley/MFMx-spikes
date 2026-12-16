# SPDX-License-Identifier: GPL-3.0-or-later
"""What `mfmx-xulam --init` writes (Liv 2026-12-07, after ulam's
--initialize: `cd NEWDIR && mfmx-xulam --init && make` gives a compiled phys from a
standing start).  Texts in code, not files, so the wheel carries them
with the compiler."""
import os
import shlex

from .common import FIRST_TYPE
from .files import (ASM_EXT, DriverError, PHYS_EXT, SRC_EXT, phys_name,
                    renamed, write)

INIT_ELEMENT = """\
// MyElement.xulam -- a first element to edit (made by mfmx-xulam
// --init).
// Alone, it makes another of its kind in a random neighboring site;
// crowded, it goes away.  So they blink in and out across the grid.
//
// ew[0] is this atom's own site; ew[1]..ew[8] its eight neighbors
// (1..4 the nearest), out to ew[40].  The language: physics/BYTEPHYS.md
// section 13 in the MFMx tree.  Load the phys in mfmxctl with
// `physics PATH/NAME.phys` before 'start'.  build.args names MyElement
// the start element, so autoseed seeds it (and `seed 3` adds three).
@symbol(ME)
element MyElement {
  Void behave() {
    for (Unsigned sn = 1; sn <= 8; sn++) {
      if (ew[sn] is Self) {            // a neighbor: too crowded
        ew[0] = Empty.instanceof;      // so delete myself
        return;
      }
    }
    Unsigned n = random.between(1, 8); // alone: pick a neighboring site
    if (!ew[n].isAccessible()) return; // (off the edge of the universe)
    ew[n] = Self.instanceof;           // and make a new MyElement there
  }
}
"""

INIT_MAKEFILE = """\
# Makefile for a xulam phys (made by mfmx-xulam --init).  `make` builds
# NAME.phys, NAME being this directory's name; it rebuilds when a source
# here, build.args, or any other file the last build read (a stdlib
# source, xulam itself: xulam's --depfile) changes.
NAME := $(notdir $(CURDIR))
XULAM ?= mfmx-xulam

$(NAME).phys: $(wildcard *.xulam *.bcpasm) build.args
\t$(XULAM) @build.args --depfile $(NAME).d

-include $(NAME).d

clean:
\trm -f $(NAME).phys $(NAME).d

.PHONY: clean
"""

INIT_GITIGNORE = "# built by make (mfmx-xulam --init)\n*.phys\n*.d\n"


def init_args(a):
    # --first-type goes in commented out unless --init was given one:
    # the host learns a phys's element numbers from the phys itself.
    first = f"--first-type {a.first_type}"
    if not a.first_type_given:
        first = (f"# {first}   # only to pin element numbers; "
                 f"{FIRST_TYPE} is the default")
    lines = ["# xulam's arguments for this phys (made by mfmx-xulam --init):",
             "#   make   (or: mfmx-xulam @build.args)",
             "# The phys is named after this directory, NAME.phys,"
             " unless --name says.",
             first,
             f"--start {a.start or 'MyElement'}"
             "    # what a run seeds (mfmxctl), unless its decay is set"]
    if a.name:
        lines.append(f"--name {shlex.quote(a.name)}")
    lines += [".               # every .xulam and .bcpasm here",
              "# shared sources by name, from -I DIR or the xulam stdlib:",
              "# aging.xulam", ""]
    return "\n".join(lines)


def init(a):
    """xulam --init: the current directory becomes a new phys.  Refused,
    writing nothing, where one seems to be already."""
    if a.sources:
        raise DriverError("--init takes no SOURCE: it starts a phys in "
                          "the current directory")
    name = phys_name(a)
    here = sorted(os.listdir("."))
    taken = [f for f in here
             if f in ("build.args", "Makefile", "makefile", "GNUmakefile",
                      "MyElement" + SRC_EXT)
             or f.endswith((SRC_EXT, ASM_EXT, PHYS_EXT))
             or renamed(f)]
    if taken:
        raise DriverError(f"--init: {os.getcwd()} already has "
                          f"{', '.join(taken)}; nothing written (start in "
                          "a new directory)")
    if not os.access(".", os.W_OK):
        raise DriverError(f"--init: {os.getcwd()} is not writable; "
                          "nothing written")
    files = [("build.args", init_args(a), "xulam's arguments "
              "(mfmx-xulam @build.args)"),
             ("MyElement" + SRC_EXT, INIT_ELEMENT, "an element to edit"),
             ("Makefile", INIT_MAKEFILE, f"`make` builds {name}{PHYS_EXT}")]
    if not os.path.exists(".gitignore"):
        files.append((".gitignore", INIT_GITIGNORE, "ignores what make "
                      "builds"))
    done = []
    try:
        for f, text, _ in files:
            write(f, text)
            done.append(f)
    except OSError as e:                # all or nothing
        for f in done:
            os.remove(f)
        raise DriverError(f"--init: {e}; nothing left written") from e
    width = max(len(f) for f, _, _ in files)
    out = [f"xulam --init: a new phys '{name}' in {os.getcwd()}:"]
    out += [f"  {f:{width}s}  {what}" for f, _, what in files]
    if len(files) == 3:
        out.append("  (.gitignore was there already: left alone)")
    out.append(f"next: make; then in mfmxctl, before 'start': physics "
               f"{os.path.join(os.getcwd(), name + PHYS_EXT)}")
    return "\n".join(out)
