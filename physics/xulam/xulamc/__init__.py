# SPDX-License-Identifier: GPL-3.0-or-later
"""xulamc -- the xulam compiler, as modules (split out of xulam.py on
2026-12-11; the command is physics/xulam/xulam, and in the mfmx wheel
the `mfmx-xulam` command calls driver.main).  In the order a compile runs:

  common.py     paths, limits, CompileError, the source-level tables
  xtypes.py     types: ("u", n), ("i", n), ("bool",), arrays; show()
  lexer.py      text -> tokens
  nodes.py      the syntax tree (dataclasses)
  parser.py     tokens -> nodes
  stdquarks.py  built-in quarks written in xulam (ulam's ColorUtils)
  program.py    every quark and element of a compile, by name; numbers
  check.py      names and types of one element or quark, every error
  ops.py        the machine side: stack effects, opcodes by operator
  gen.py        one element or quark -> .bcpasm lines
  files.py      extensions, writing, the phys's name
  driver.py     compile_all, the command line, building a phys, main
  initfiles.py  xulam --init

To use the compiler from Python, put this package's parent directory
(physics/xulam) on sys.path and import xulamc.driver (compile_all,
sources, main).  Modules import each other relatively; bcpasm, which
lives elsewhere in the tree (beside this package when installed), is
put on sys.path here, before any module imports it.
"""
import sys as _sys

from .common import BCPASM_DIR as _BCPASM_DIR

if _BCPASM_DIR not in _sys.path:
    _sys.path.insert(0, _BCPASM_DIR)
