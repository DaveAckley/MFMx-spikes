# SPDX-License-Identifier: GPL-3.0-or-later
# install.cmake -- put the xulam compiler into the mfmx wheel, so that
# `pip install .` gives a `mfmx-xulam` command (pyproject.toml
# [project.scripts]: mfmx.xulam.xulamc.driver:main) usable from any
# directory, outside the MFMx tree.  Installed in mfmx/xulam/: the
# compiler (the package xulamc/; the tree's physics/xulam/xulam command
# is not needed), the assembler, the stdlib (stdlib/*.xulam, xulam's last search directory),
# and a copy of BytePhys.h, the machine's spec, which bcpasm
# reads the opcode and field numbers from (it looks beside itself
# first, then in the tree).  A .phys made by a wheel that does not match
# the EWP is refused at `start` by verifyBCP (OP_COUNT, BCP_VERSION).
# Included from the top CMakeLists.txt, host (wheel) build only.
include_guard()

install(FILES
  ${CMAKE_SOURCE_DIR}/physics/bcpasm/bcpasm.py
  ${CMAKE_SOURCE_DIR}/srcs/shared/include/BytePhys.h
  DESTINATION mfmx/xulam)

# the compiler itself (since 2026-12-11; was the one file xulam.py)
install(DIRECTORY ${CMAKE_SOURCE_DIR}/physics/xulam/xulamc/
  DESTINATION mfmx/xulam/xulamc
  FILES_MATCHING PATTERN "*.py")

# the xulam stdlib (physics/stdlib), searched last for a source
install(DIRECTORY ${CMAKE_SOURCE_DIR}/physics/stdlib/
  DESTINATION mfmx/xulam/stdlib
  FILES_MATCHING PATTERN "*.xulam")
