# SPDX-License-Identifier: GPL-3.0-or-later
# The top-level entry points.  Every build is out of source (CMake
# writes into build_cross/ and build_host/), so this Makefile is never
# generated over; CMakeLists.txt refuses an in-source cmake.

.PHONY: all nuke verbose test help

all:                    ## the whole build: hub + EWP + host (QB)
	./scripts/build_all.sh

nuke:                   ## delete the build dirs first, then build
	./scripts/build_all.sh nuke

verbose:                ## the build with CMake's verbose output
	./scripts/build_all.sh -v

test:                   ## every native test (also MFMX_PYTHON=...)
	./srcs/host/tools/tests/run_native_tests.sh

help:                   ## this list
	@grep -E '^[a-z]+:.*##' Makefile | sed 's/:.*##/\t/'
