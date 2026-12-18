# SPDX-License-Identifier: GPL-3.0-or-later
# This file defines variables for shared sources and includes.
# It does NOT create any targets itself.
#message(FORG in ${CMAKE_CURRENT_SOURCE_DIR} do)
# Define Shared Sources
# CURRENT_SOURCE_DIR is project root, so get our dir
set(SHARED_DIR ${CMAKE_CURRENT_SOURCE_DIR}/srcs/shared)
# Use CMAKE_CURRENT_SOURCE_DIR here as this file is within 'shared/'
set(SHARED_SOURCES_LIST
  ${SHARED_DIR}/src/AtomReport.cpp
  ${SHARED_DIR}/src/BlockCode.cpp
  ${SHARED_DIR}/src/Dirs.cpp
  ${SHARED_DIR}/src/EP.cpp
  ${SHARED_DIR}/src/FailCodes.cpp
  ${SHARED_DIR}/src/ImageBlock.cpp
  ${SHARED_DIR}/src/ImageCode.cpp
  ${SHARED_DIR}/src/MDist.cpp
  ${SHARED_DIR}/src/Point.cpp
  ${SHARED_DIR}/src/Random.cpp
  ${SHARED_DIR}/src/S8C.cpp
  ${SHARED_DIR}/src/lzmfmx.cpp
  ${SHARED_DIR}/src/mt19937.cpp
#  ${SHARED_DIR}/src/U8C.cpp eaten by the monster of UxC
#  ${SHARED_DIR}/src/LZSM.cpp
  # Add any other shared .cpp files here
)
set(SHARED_SOURCES "${SHARED_SOURCES_LIST}")

# Define Shared Include Directories
set(SHARED_INCLUDE_DIRS_LIST
  ${SHARED_DIR}/include
)
# Make the variable available in the parent scope
set(SHARED_INCLUDE_DIRS "${SHARED_INCLUDE_DIRS_LIST}")

# XULAM: the xulam VM (xulam/vm.h, namespace xulam::vm) and compiler.
# A SIBLING CHECKOUT, ../XULAM beside this tree (Liv 2026-12-17; to be
# revisited if and when), or $XULAM_DIR, or -DXULAM_DIR=PATH.
if(DEFINED ENV{XULAM_DIR})
  set(XULAM_DIR_DEFAULT "$ENV{XULAM_DIR}")
else()
  set(XULAM_DIR_DEFAULT "${CMAKE_CURRENT_SOURCE_DIR}/../XULAM")
endif()
set(XULAM_DIR "${XULAM_DIR_DEFAULT}" CACHE PATH "the XULAM checkout")
get_filename_component(XULAM_DIR "${XULAM_DIR}" ABSOLUTE)
set(XULAM_INCLUDE_DIR "${XULAM_DIR}/src/vm/include")
if(NOT EXISTS "${XULAM_INCLUDE_DIR}/xulam/vm.h")
  message(FATAL_ERROR "MFMx needs XULAM, and there is no "
    "${XULAM_INCLUDE_DIR}/xulam/vm.h: clone XULAM beside this tree "
    "(../XULAM), or give XULAM_DIR (environment or -D)")
endif()

# Say which XULAM this build uses, once per configure: the path and its
# commit at configure time (-dirty: uncommitted changes), so a build log
# shows whether MFMx and XULAM matched.
get_property(xulam_said GLOBAL PROPERTY MFMX_XULAM_SAID)
if(NOT xulam_said)
  set_property(GLOBAL PROPERTY MFMX_XULAM_SAID TRUE)
  execute_process(
    COMMAND git -C "${XULAM_DIR}" describe --always --dirty --exclude=*
    OUTPUT_VARIABLE xulam_commit
    OUTPUT_STRIP_TRAILING_WHITESPACE
    ERROR_QUIET)
  if(NOT xulam_commit)
    set(xulam_commit "no git")
  endif()
  message(STATUS "XULAM: ${XULAM_DIR} (${xulam_commit})")
endif()
