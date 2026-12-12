# SPDX-License-Identifier: GPL-3.0-or-later
"""xulamc -- the xulam compiler, as modules (split out of xulam.py on
2026-12-11; xulam.py is still the command and re-exports what others
import).  In the order a compile runs:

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
  driver.py     compile_all, the command line, building a phys
  initfiles.py  xulam --init

Nothing here imports xulam.py; xulam.py puts its own directory (this
package's parent) and bcpasm's on sys.path first, in the tree and
installed alike (python -I adds neither).  Modules import each other
relatively (from .common import ...).
"""
