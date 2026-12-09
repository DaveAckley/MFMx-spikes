#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# cross_build_test.sh -- the primary (cross) build, as build_all.sh step 1
# runs it, into OUTDIR: the hub, EWP and E1 images and the phys.  A TEST
# build: -DCROSS_BUILD_HISTORY=OFF, so nothing is appended to
# TREE/../CROSS_BUILD_HISTORICAL/cross-builds.dat (only genuine builds
# go there, Liv 2026-12-09), and this checks that file did not change.
#
#   cross_build_test.sh OUTDIR
#
# Without the riscv toolchain the toolchain file names (srcs/cross/
# toolchain-cross.cmake) it says SKIP and exits 0.
set -u
OUT=$1
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../../../.." && pwd)
TC="$ROOT/srcs/cross/toolchain-cross.cmake"

BASE=$(sed -n 's/^set(COMPILER_BASE_DIR *\([^ )]*\)).*/\1/p' "$TC")
if [ ! -x "$BASE/bin/riscv32-tt-elf-g++" ]; then
    echo "SKIP: no riscv toolchain at ${BASE:-?} (srcs/cross/toolchain-cross.cmake)"
    exit 0
fi

mkdir -p "$OUT"
HIST="$ROOT/../CROSS_BUILD_HISTORICAL/cross-builds.dat"
before=$(cksum "$HIST" 2>/dev/null || echo none)

cmake -S "$ROOT" -B "$OUT/b" -DPRIMARY_CMAKE_RUNNING=1 \
    -DCMAKE_TOOLCHAIN_FILE="$TC" -DCROSS_BUILD_HISTORY=OFF \
    > "$OUT/configure.log" 2>&1 || { tail -30 "$OUT/configure.log"; exit 1; }
cmake --build "$OUT/b" -j "$(nproc)" > "$OUT/build.log" 2>&1 || {
    grep -E "error|Error" "$OUT/build.log" | head -20; exit 1; }

bad=0
sizes=""
for img in hub ewp e1fwd16; do
    f="$OUT/b/bin/$img.bin"
    if [ -s "$f" ]; then
        sizes="$sizes $img $(stat -c %s "$f")"
    else
        echo "FAIL no $img.bin"
        bad=1
    fi
done
after=$(cksum "$HIST" 2>/dev/null || echo none)
if [ "$before" != "$after" ]; then
    echo "FAIL a test build changed $HIST"
    bad=1
fi
[ $bad -eq 0 ] && echo "cross build ok:$sizes bytes; history untouched"
exit $bad
