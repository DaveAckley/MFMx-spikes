#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# host_build_test.sh -- build the REAL host module (MFMx .so, as the pip
# build in build_all.sh step 2 does, but with plain CMake) and the arc
# tools into OUTDIR, then run host_module_check.py against the module.
# No hardware, no riscv toolchain: FileIDs.h is generated as hostcheck.sh
# does (cmake/GenerateFileIDs.cmake, primary mode, configure only).
#
#   host_build_test.sh OUTDIR
#
# The Python (and its pybind11) is $MFMX_PYTHON, else python3; one
# without pybind11 skips the test (prints SKIP, exits 0), so the native
# suite still runs where it is not installed.
set -u
OUT=$1
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../../../.." && pwd)
PY=${MFMX_PYTHON:-python3}

PBDIR=$("$PY" -I -m pybind11 --cmakedir 2>/dev/null) || PBDIR=""
if [ -z "$PBDIR" ] || [ ! -d "$PBDIR" ]; then
    echo "SKIP: no pybind11 in $PY (set MFMX_PYTHON)"
    exit 0
fi
PYEXE=$("$PY" -I -c 'import sys; print(sys.executable)')

# FileIDs.h, fresh
mkdir -p "$OUT/fileids"
printf '%s\n' 'cmake_minimum_required(VERSION 3.16)' \
    'project(host_build_fileids NONE)' \
    'set(CMAKE_SOURCE_DIR "${MFMX_ROOT}")' \
    'set(PRIMARY_CMAKE_RUNNING TRUE)' \
    'include("${MFMX_ROOT}/cmake/GenerateFileIDs.cmake")' \
    'generate_file_ids_header(FileIDs.h)' > "$OUT/fileids/CMakeLists.txt"
cmake -S "$OUT/fileids" -B "$OUT/fileids-b" -DMFMX_ROOT="$ROOT" \
    > "$OUT/fileids.log" 2>&1 || { cat "$OUT/fileids.log"; exit 1; }

# the host build: non-primary, as pip runs it
cmake -S "$ROOT" -B "$OUT/b" -DPRIMARY_CMAKE_RUNNING=OFF \
    -DEXTERNAL_FILE_IDS_HEADER_DIR="$OUT/fileids-b" \
    -DCMAKE_PREFIX_PATH="$PBDIR" -DPython_EXECUTABLE="$PYEXE" \
    > "$OUT/configure.log" 2>&1 || { tail -30 "$OUT/configure.log"; exit 1; }
cmake --build "$OUT/b" -j "$(nproc)" > "$OUT/build.log" 2>&1 || {
    grep -E "error|Error" "$OUT/build.log" | head -20; exit 1; }

MOD=$(dirname "$(ls "$OUT"/b/srcs/host/MFMx*.so)")

# the build says which XULAM it compiled (cmake/WriteBuildInfo.cmake),
# beside the module, where mfmxctl looks
grep -q '^XULAM = "[0-9a-f]\{7,\} ' "$MOD/BuildInfo.py" 2>/dev/null || {
    echo "no BuildInfo.py naming a XULAM commit beside the module ($MOD)"
    exit 1; }

# the `xulam` launcher (xulam.py.in), configured with this build's
# XULAM_DIR, runs that checkout's compiler
"$PY" -I "$MOD/xulam.py" --help 2>&1 | grep -q -- '--depfile' || {
    echo "xulam.py beside the module ($MOD) does not run XULAM's compiler"
    "$PY" -I "$MOD/xulam.py" --help 2>&1 | head -5
    exit 1; }

"$PY" -I "$HERE/host_module_check.py" "$MOD"
