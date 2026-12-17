#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# hostcheck.sh -- syntax-check host C++ (srcs/host/src/*.cpp) without the
# QB: g++ -fsyntax-only with this tree's include paths.  The pybind glue
# cannot be built here (no tt libraries), but it can be parsed.  A hint
# only: the pybind11 here may differ from the QB's.
#
#   hostcheck.sh [--tree DIR] [--pybind DIR] FILE...
#   hostcheck.sh [--tree DIR] [--pybind DIR] --all
#
# FILE: a source in the tree's srcs/host/src: a bare name (CodeManager,
#   CodeManager.cpp), an absolute path, or a path relative to the tree.
#   Nothing else is accepted: no g++ flags, no file outside
#   srcs/host/src, so the command is safe to allow as a whole.
# --all: every srcs/host/src/*.cpp, one PASS/FAIL line each.
# --tree DIR: the MFMx-spikes checkout to check, an absolute path;
#   default: the one this script is in.  So a copy of the script kept
#   where only its owner can change it can check another checkout.
# --pybind DIR: the pybind11 include dir (DIR/pybind11/pybind11.h);
#   an absolute path; default: `python3 -m pybind11 --includes`, if
#   that works.
#
# Nothing depends on the current directory.  FileIDs.h is generated
# fresh (cmake/GenerateFileIDs.cmake, configure only) into a temporary
# dir, so no cross build is needed.
# Exit 0: every file passed.  1: one failed.  2: usage.

set -u

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

usage() {
    sed -n '4,28p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2
    exit 2
}

TREE=""
PYBIND=""
ALL=0
FILES=()
while [ $# -gt 0 ]; do
    case "$1" in
        --tree)
            [ $# -ge 2 ] || usage
            TREE="$2"
            shift 2
            ;;
        --pybind)
            [ $# -ge 2 ] || usage
            PYBIND="$2"
            shift 2
            ;;
        --all)
            ALL=1
            shift
            ;;
        -h|--help)
            usage
            ;;
        -*)
            echo "hostcheck: unknown option '$1'" >&2
            usage
            ;;
        *)
            FILES+=("$1")
            shift
            ;;
    esac
done

# ---- the tree: absolute, an MFMx-spikes checkout ----
if [ -z "$TREE" ]; then
    TREE="$HERE/../.."
else
    case "$TREE" in
        /*) ;;
        *) echo "hostcheck: --tree needs an absolute path: $TREE" >&2
           exit 2 ;;
    esac
fi
REPO=$(realpath -e -- "$TREE" 2>/dev/null) || {
    echo "hostcheck: no such tree: $TREE" >&2; exit 2; }
SRC="$REPO/srcs/host/src"
if [ ! -d "$SRC" ] || [ ! -f "$REPO/cmake/GenerateFileIDs.cmake" ]; then
    echo "hostcheck: not an MFMx-spikes checkout: $REPO" >&2
    exit 2
fi

# ---- the sources: only srcs/host/src/*.cpp ----
if [ $ALL -eq 1 ]; then
    [ ${#FILES[@]} -eq 0 ] || { echo "hostcheck: --all or FILEs" >&2; exit 2; }
    for f in "$SRC"/*.cpp; do FILES+=("$f"); done
fi
[ ${#FILES[@]} -gt 0 ] || usage

CHECK=()
for f in "${FILES[@]}"; do
    case "$f" in
        /*) path="$f" ;;                 # absolute
        */*) path="$REPO/$f" ;;          # relative to the tree, not cwd
        *.cpp) path="$SRC/$f" ;;
        *) path="$SRC/$f.cpp" ;;
    esac
    real=$(realpath -e -- "$path" 2>/dev/null) || {
        echo "hostcheck: no such file: $f" >&2; exit 2; }
    case "$real" in
        "$SRC"/*.cpp) ;;
        *) echo "hostcheck: not a srcs/host/src/*.cpp: $f" >&2; exit 2 ;;
    esac
    [ "$(dirname "$real")" = "$SRC" ] || {
        echo "hostcheck: not directly in srcs/host/src: $f" >&2; exit 2; }
    CHECK+=("$real")
done

# ---- pybind11 and Python headers ----
if [ -z "$PYBIND" ]; then
    # -I: isolated, so nothing in the current directory is imported
    inc=$(python3 -I -m pybind11 --includes 2>/dev/null | tr ' ' '\n' \
          | sed -n 's/^-I//p' | while read -r d; do
              [ -f "$d/pybind11/pybind11.h" ] && echo "$d" && break; done)
    PYBIND="$inc"
fi
case "$PYBIND" in
    /*|"") ;;
    *) echo "hostcheck: --pybind needs an absolute path: $PYBIND" >&2
       exit 2 ;;
esac
if [ -z "$PYBIND" ] || [ ! -f "$PYBIND/pybind11/pybind11.h" ]; then
    echo "hostcheck: no pybind11 headers (give --pybind DIR, DIR holding" \
         "pybind11/pybind11.h)" >&2
    exit 2
fi
PYINC=$(python3 -I -c 'import sysconfig; print(sysconfig.get_paths()["include"])')
[ -f "$PYINC/Python.h" ] || {
    echo "hostcheck: no Python.h in $PYINC (python3-dev)" >&2; exit 2; }

# ---- FileIDs.h, fresh ----
TMP=$(mktemp -d "${TMPDIR:-/tmp}/hostcheck-XXXXXX")
trap 'rm -rf "$TMP"' EXIT
mkdir "$TMP/proj"
cat > "$TMP/proj/CMakeLists.txt" <<EOF
cmake_minimum_required(VERSION 3.16)
project(hostcheck_fileids NONE)
set(CMAKE_SOURCE_DIR "\${MFMX_ROOT}")
set(PRIMARY_CMAKE_RUNNING TRUE)
include("\${MFMX_ROOT}/cmake/GenerateFileIDs.cmake")
generate_file_ids_header(FileIDs.h)
EOF
if ! cmake -S "$TMP/proj" -B "$TMP/b" -DMFMX_ROOT="$REPO" \
        > "$TMP/cmake.log" 2>&1 || [ ! -f "$TMP/b/FileIDs.h" ]; then
    cat "$TMP/cmake.log" >&2
    echo "hostcheck: could not generate FileIDs.h" >&2
    exit 2
fi

# ---- check ----
FLAGS=(-std=c++17 -fsyntax-only
       -I"$REPO/srcs/host/include" -I"$REPO/srcs/shared/include"
       -I"${XULAM_DIR:-$REPO/../XULAM}/src/vm/include"
       -I"$REPO/srcs/cross/include"
       -I"$PYBIND" -I"$PYINC" -I"$TMP/b"
       -DPROJECT_SOURCE_DIR=/x -DBUILD_HOST '-DSPIKE_DIR="x"')
bad=0
for f in "${CHECK[@]}"; do
    name=${f#"$REPO"/}
    if g++ "${FLAGS[@]}" "$f"; then
        echo "PASS  $name"
    else
        echo "FAIL  $name"
        bad=1
    fi
done
exit $bad
