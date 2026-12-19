# SPDX-License-Identifier: GPL-3.0-or-later
# WriteBuildInfo.cmake -- run as a script at BUILD time (cmake -P):
#   cmake -DOUT=FILE -DXULAM_DIR=DIR -DMFMX_DIR=DIR -P WriteBuildInfo.cmake
#
# Writes FILE, a small Python module (BuildInfo.py) saying which XULAM
# and which MFMx commit this build compiled (each `git log -1` as
# "HASH SUBJECT", plus " [dirty]" with uncommitted changes), so every
# run can name the XULAM behind its EWP image and phys (Liv 2026-12-19:
# record what XULAM each experiment used).  The host build installs it
# beside the MFMx module, as FileIDs.py; mfmxctl prints it at start and
# runsum's 'run' section shows it.  FILE is rewritten only when its text
# changes, so an unchanged build stays up to date.

function(head_of dir out)
  execute_process(
    COMMAND git -C "${dir}" log -1 --format=%h\ %s
    OUTPUT_VARIABLE log
    OUTPUT_STRIP_TRAILING_WHITESPACE
    RESULT_VARIABLE rc
    ERROR_QUIET)
  if(NOT rc EQUAL 0 OR NOT log)
    set(${out} "unknown (no git at ${dir})" PARENT_SCOPE)
    return()
  endif()
  execute_process(
    COMMAND git -C "${dir}" diff --quiet HEAD
    RESULT_VARIABLE dirty
    ERROR_QUIET)
  if(NOT dirty EQUAL 0)
    string(APPEND log " [dirty]")
  endif()
  # a subject is free text: keep it a valid Python string
  string(REPLACE "\\" "\\\\" log "${log}")
  string(REPLACE "\"" "\\\"" log "${log}")
  set(${out} "${log}" PARENT_SCOPE)
endfunction()

head_of("${XULAM_DIR}" xulam)
head_of("${MFMX_DIR}" mfmx)

set(text "# Automatically generated at build time (cmake/WriteBuildInfo.cmake).
# Do not edit.  What this build compiled: `git log -1` of each tree.
XULAM = \"${xulam}\"
XULAM_DIR = \"${XULAM_DIR}\"
MFMX = \"${mfmx}\"
")

set(old "")
if(EXISTS "${OUT}")
  file(READ "${OUT}" old)
endif()
if(NOT old STREQUAL text)
  file(WRITE "${OUT}" "${text}")
endif()
