#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# run_native_tests.sh -- build and run every native (no hardware, no pybind)
# test of the eth-seam work, from anywhere:
#
#     srcs/host/tools/tests/run_native_tests.sh            # all of them
#     srcs/host/tools/tests/run_native_tests.sh ethlinks   # matching names
#     srcs/host/tools/tests/run_native_tests.sh --python VENV/bin/python
#                         # host_build etc. with that Python (MFMX_PYTHON)
#     ASAN=1 srcs/host/tools/tests/run_native_tests.sh     # ASan/UBSan
#
# The tests live here (srcs/host/tools/tests); the hardware probes they
# mock-run, with their T6 / E1 images, in ../probes; the production E1
# image in srcs/cross/images/e1fwd.
#
# Needs g++ and gcc (no riscv toolchain).  Builds into a temp directory and
# prints one PASS/FAIL line per test; exits nonzero if any test fails or
# does not build.  host_build also needs cmake and a Python with
# pybind11 ($MFMX_PYTHON, else python3; without it, it says SKIP), and
# cross_build the riscv toolchain (else SKIP; a test build, so nothing
# goes into ../CROSS_BUILD_HISTORICAL).
#
# The tests that include MFMx headers (MDist.h, DemoGlobal.h) build with
# -I host/include for its FATAL.h and link host/src/FATAL.cpp (unoptimized
# builds reference DieHereNow), and need -Wno-unused-parameter /
# -Wno-unused-function because those headers carry unused statics.

HERE=$(cd "$(dirname "$0")" && pwd)
SRCS=$(cd "$HERE/../../.." && pwd)
ROOT=$(cd "$SRCS/.." && pwd)
PROBES=$(cd "$HERE/../probes" && pwd)
ARC=$(cd "$SRCS/host/arc" && pwd)      # arcpeek, arcmsg, arcclk + ArcHost.h
export SRCS ROOT PROBES ARC   # the sh -c test builders below use them
INC="-I$SRCS/host/include -I$SRCS/shared/include"
CXXFLAGS="-std=c++17 -O2 -Wall -Wextra -Werror -Wno-unused-function -Wno-unused-parameter"
if [ "${ASAN:-0}" = 1 ]; then
  CXXFLAGS="-std=c++17 -g -Wall -Wextra -Wno-unused-function -Wno-unused-parameter -fsanitize=address,undefined"
fi
CFLAGS="-O2 -Wall -pthread"
# --python PATH: the Python for host_build, feed_bitrate_test,
# feed_sendq_test and overlay_dim_test (pybind11, OpenCV, Pillow), as MFMX_PYTHON does; a
# plain argument, so the whole command can be allowed as it is
if [ "${1:-}" = "--python" ]; then
  [ $# -ge 2 ] || { echo "usage: $0 [--python PATH] [NAME]" >&2; exit 2; }
  export MFMX_PYTHON="$2"
  shift 2
fi
WANT="${1:-}"

OUT=$(mktemp -d /tmp/native-tests.XXXXXX)
trap 'rm -rf "$OUT"' EXIT
pass=0
fail=0

# run NAME BUILD-COMMAND...   (the build command writes $OUT/NAME)
run() {
  local name=$1
  shift
  if [ -n "$WANT" ] && [[ "$name" != *$WANT* ]]; then
    return
  fi
  if ! "$@" > "$OUT/$name.build" 2>&1; then
    echo "FAIL  $name (does not build)"
    sed 's/^/        /' "$OUT/$name.build" | head -15
    fail=$((fail + 1))
    return
  fi
  if "$OUT/$name" > "$OUT/$name.log" 2>&1; then
    echo "PASS  $name   $(tail -1 "$OUT/$name.log" | cut -c1-60)"
    pass=$((pass + 1))
  else
    echo "FAIL  $name"
    # the failing checks first, then the end of the log
    grep -a "FAIL" "$OUT/$name.log" | head -10 | sed 's/^/        /'
    tail -4 "$OUT/$name.log" | sed 's/^/        /'
    fail=$((fail + 1))
  fi
}

cd "$HERE"
# The phys first (the xulam driver, each with its build.args, as
# physics/physics.cmake does): bytephys_test includes their generated
# headers, which are never in the tree.
PHYS_OUT="$OUT/physics"
XULAM="$ROOT/physics/xulam/xulam.py"
build_phys() {      # NAME [EXTRA SOURCE...]
  n=$1
  shift
  (cd "$ROOT/physics/phys/$n" &&
   python3 -I "$XULAM" @build.args "$@" -o "$PHYS_OUT/include" \
     --phys-dir "$PHYS_OUT/bin" -S "$PHYS_OUT/gen/$n")
}
if { build_phys bfb && build_phys dreg && build_phys mix &&
     build_phys tests &&
     python3 -I "$ROOT/physics/bcpasm/benchgen.py" "$PHYS_OUT/gen/benchsrc" &&
     build_phys bench "$PHYS_OUT/gen/benchsrc" &&
     build_phys default; } > "$OUT/physics.log" 2>&1
then
  echo "PASS  physics_build   $(grep -c '^phys ' "$OUT/physics.log") phys built"
  pass=$((pass + 1))
else
  echo "FAIL  physics_build (xulam)"
  sed 's/^/        /' "$OUT/physics.log" | tail -10
  fail=$((fail + 1))
fi
INC="$INC -I$PHYS_OUT/include"
run ethseam_test g++ $CXXFLAGS $INC ethseam_test.cpp $SRCS/host/src/FATAL.cpp \
  -o "$OUT/ethseam_test"
run hubparity_test g++ $CXXFLAGS $INC hubparity_test.cpp $SRCS/host/src/FATAL.cpp \
  -o "$OUT/hubparity_test"
run ethlinks_test g++ $CXXFLAGS $INC ethlinks_test.cpp \
  $SRCS/host/src/EthLinks.cpp $SRCS/host/src/EthSeamHost.cpp $SRCS/host/src/FATAL.cpp \
  -o "$OUT/ethlinks_test"
# (e1fwd 13-15 and their tests removed 2026-11-28: git show pre-cleanup:PATH)
run e1fwd_hosttest16 gcc $CFLAGS $SRCS/cross/images/e1fwd/hosttest16.c -o "$OUT/e1fwd_hosttest16"
run t6pp_hosttest gcc $CFLAGS $PROBES/t6pp/hosttest.c -o "$OUT/t6pp_hosttest"
run t6pp_hosttest2 gcc $CFLAGS $PROBES/t6pp/hosttest2.c -o "$OUT/t6pp_hosttest2"
run t6pp_hosttest3 gcc $CFLAGS $PROBES/t6pp/hosttest3.c -o "$OUT/t6pp_hosttest3"
# arcpeek (read-only ARC/telemetry reader): build it, then a runner script checks its --mock table walk
run arcpeek_mock sh -c 'g++ '"$CXXFLAGS"' "$ARC"/arcpeek.cpp -o "$1/arcpeek_bin" && printf "#!/bin/sh\n\"%s/arcpeek_bin\" --mock | grep -q \"low16 = 800\" && \"%s/arcpeek_bin\" --mock | grep -q \"ARC alive\" && echo mock-table-walk-ok\n" "$1" "$1" > "$1/arcpeek_mock" && chmod +x "$1/arcpeek_mock"' x "$OUT"
# arcmsg (TEST + GET_AICLK on the ARC message queue): mock queue round trip, and no-hardware without --dev
run arcmsg_mock sh -c 'g++ '"$CXXFLAGS"' "$ARC"/arcmsg.cpp -o "$1/arcmsg_bin" && printf "#!/bin/sh\n\"%s/arcmsg_bin\" --mock | grep -q \"TRANSPORT OK\" && \"%s/arcmsg_bin\" --mock | grep -q \"AICLK 800 MHz\" && ! \"%s/arcmsg_bin\" 2>/dev/null && echo mock-queue-ok\n" "$1" "$1" "$1" > "$1/arcmsg_mock" && chmod +x "$1/arcmsg_mock"' x "$OUT"
# arcclk (host fmax cap + GO_BUSY, release; never FORCE_AICLK): mock
# at 1000, a fake thermal limit below the cap, release, its refusals
# (forced clock, too big a step, out of range, hot), no --force option,
# no --dev, and no 0x33 (FORCE_AICLK) anywhere in the source; --busy to
# the fake fmax, under a fake thermal limit, refused hot; and a fake
# firmware 18.8 (MOCK_FW=18, no 0x23): --at fails and says so, --release
# still works; the version gate (--busy only on 18.8 .. 19.x, --at only
# from 19.8, --release always); the ARCCLK result line for a read, busy,
# release, two refusals (hot; --at on 18.8) and a device that will not
# open
run arcclk_mock sh -c 'g++ '"$CXXFLAGS"' "$ARC"/arcclk.cpp -o "$1/arcclk_bin" && ! grep -q "= 0x33" "$ARC"/arcclk.cpp "$ARC"/ArcHost.h && printf "#!/bin/sh\nB=\"%s/arcclk_bin\"\n\"\$B\" --mock | grep -q \"^ARCCLK action=read result=read sent=none mhz=800 fmax=1350 mode=3 fw=0x13080000\$\" && \"\$B\" --mock --busy | grep -q \"^ARCCLK action=busy result=ok sent=yes mhz=1350 fmax=1350 mode=3 \" && \"\$B\" --mock --release | grep -q \"^ARCCLK action=release result=released sent=yes mhz=800 \" && MOCK_TEMP=65 \"\$B\" --mock --busy | grep -q \"^ARCCLK action=busy result=refused sent=none \" && MOCK_FW=18 \"\$B\" --mock --at 1000 | grep -q \"^ARCCLK action=at result=refused sent=none \" &&MOCK_NO_OPEN=1 \"\$B\" --mock --busy 2>/dev/null | grep -q \"^ARCCLK action=busy result=error sent=none mhz=- fmax=- mode=- fw=-\$\" && \"\$B\" --mock --busy --settle 1 | grep -q \"settled 1 ms later: POWER 64 -> 64 W\" && ! \"\$B\" --mock --busy | grep -q settled &&\"\$B\" --mock --at 1000 | grep -q \"OK: capped at 1000 MHz and busy, running 1000 MHz\" && MOCK_THERMAL_CAP=950 \"\$B\" --mock --at 1000 | grep -q \"BELOW CAP\" && \"\$B\" --mock --release | grep -q \"released: idle\" && MOCK_MODE=2 \"\$B\" --mock --at 1000 | grep -q \"REFUSED: the clock is FORCED\" && \"\$B\" --mock --at 1300 | grep -q \"REFUSED: 800 -> 1300\" && \"\$B\" --mock --at 1500 | grep -q \"REFUSED: 1500 MHz is outside\" && MOCK_TEMP=65 \"\$B\" --mock --at 1000 | grep -q \"REFUSED: ASIC_TEMP\" && \"\$B\" --mock --busy | grep -q \"OK: busy, running 1350 MHz (the firmware fmax)\" && MOCK_THERMAL_CAP=1100 \"\$B\" --mock --busy | grep -q \"OK: busy, running 1100 MHz, under\" && MOCK_TEMP=65 \"\$B\" --mock --busy | grep -q \"REFUSED: ASIC_TEMP\" && MOCK_MODE=2 \"\$B\" --mock --busy | grep -q \"REFUSED: the clock is FORCED\" && ! MOCK_FW=18 \"\$B\" --mock --at 1000 >/dev/null && MOCK_FW=18 \"\$B\" --mock --at 1000 | grep -q \"no host fmax in this firmware\" && MOCK_FW=18 \"\$B\" --mock --release | grep -q \"nothing to restore\" && MOCK_FW=18 \"\$B\" --mock --release >/dev/null && MOCK_FW=18 \"\$B\" --mock --busy | grep -q \"OK: busy\" && MOCK_FW=17 \"\$B\" --mock --busy | grep -q \"is outside 18.8\" && MOCK_FW=20 \"\$B\" --mock --busy | grep -q \"is outside 18.8\" && MOCK_FW=20 \"\$B\" --mock --at 1000 | grep -q \"no host fmax\" && MOCK_FW=17 \"\$B\" --mock --release | grep -q \"released: idle\" && ! \"\$B\" --mock --force 1000 2>/dev/null && ! \"\$B\" --at 1000 2>/dev/null && echo mock-clock-ok\n" "$1" > "$1/arcclk_mock" && chmod +x "$1/arcclk_mock"' x "$OUT"
# t6arc (T6 reads the ARC telemetry over the NoC): image logic against a fake NoC, then the host runner's mock run
# (the mock never executes the image, so any small file stands in for the .bin: no riscv toolchain needed)
# (t6arc 1-3 and t6arcrun 1-3 removed 2026-11-28: git show pre-cleanup:PATH)
run t6arcrun_mock sh -c 'g++ '"$CXXFLAGS"' "$PROBES"/t6arcrun4.cpp -o "$1/t6arcrun_bin" && printf "#!/bin/sh\ncd \"%s\" || exit 1\n\"%s/t6arcrun_bin\" --mock --go --image \"%s\" | grep -q \"T6 READ OK\" && echo mock-run-ok\n" "$PROBES" "$1" "$PROBES/t6pp/t6arc4.c" > "$1/t6arcrun_mock" && chmod +x "$1/t6arcrun_mock"' x "$OUT"
run t6arc4_hosttest gcc $CFLAGS $PROBES/t6pp/hosttest_arc4.c -o "$OUT/t6arc4_hosttest"
# t6l1rd (does a T6 L1 read land at the return address or by the mod-64 rule?): image vs fake NoC under both rules, host runner mock (both rules)
run t6l1rd_hosttest gcc $CFLAGS $PROBES/t6pp/hosttest_l1rd.c -o "$OUT/t6l1rd_hosttest"
run t6l1rdrun_mock sh -c 'g++ '"$CXXFLAGS"' "$PROBES"/t6l1rdrun.cpp -o "$1/t6l1rdrun_bin" && printf "#!/bin/sh\ncd \"%s\" || exit 1\n\"%s/t6l1rdrun_bin\" --mock --go --image \"%s\" | grep -q \"AT THE RETURN ADDRESS\" && T6L1RD_MOCK_RULE64=1 \"%s/t6l1rdrun_bin\" --mock --go --image \"%s\" | grep -q \"MOD-64 rule too\" && echo mock-both-rules-ok\n" "$PROBES" "$1" "$PROBES/t6pp/t6l1rd.c" "$1" "$PROBES/t6pp/t6l1rd.c" > "$1/t6l1rdrun_mock" && chmod +x "$1/t6l1rdrun_mock"' x "$OUT"
# t6sjlj (RISC-V setjmp/longjmp on a T6 hart): the C tests with libc setjmp natively, host runner mock (pass and a forced failure)
run t6sjlj_hosttest gcc $CFLAGS $PROBES/t6pp/hosttest_sjlj.c -o "$OUT/t6sjlj_hosttest"
run t6sjrun_mock sh -c 'g++ '"$CXXFLAGS"' "$PROBES"/t6sjrun.cpp -o "$1/t6sjrun_bin" && printf "#!/bin/sh\ncd \"%s\" || exit 1\n\"%s/t6sjrun_bin\" --mock --go --image \"%s\" | grep -q \"WORKS on a T6\" && T6SJ_MOCK_FAIL=3 \"%s/t6sjrun_bin\" --mock --go --image \"%s\" | grep -q \"1 of 7 tests FAILED\" && echo mock-pass-and-fail-ok\n" "$PROBES" "$1" "$PROBES/t6pp/t6sjlj.c" "$1" "$PROBES/t6pp/t6sjlj.c" > "$1/t6sjrun_mock" && chmod +x "$1/t6sjrun_mock"' x "$OUT"
# physguard (RecoverPoint: FAIL recovery protocol, per-hart slot, RecoverSuspend, recovery rule; libc setjmp)
run physguard_test g++ $CXXFLAGS -I$SRCS/cross/include $INC physguard_test.cpp -o "$OUT/physguard_test"
# nuke: geometry over the real 140-hub layout, and the host side (blast rides one NEW_LEADER bolt as words 2..4)
run nukeblast_test g++ $CXXFLAGS $INC nukeblast_test.cpp $SRCS/host/src/FATAL.cpp -o "$OUT/nukeblast_test"
# bytecode physics spike: bytecode FB1/FB4 == native FB1/FB4 window by window, machine faults; BytePrograms.h current
run bytephys_test g++ $CXXFLAGS $INC bytephys_test.cpp $SRCS/host/src/FATAL.cpp $SRCS/host/src/HostColors.cpp -pthread -o "$OUT/bytephys_test"
# the lock-free shared getColor table: single-threaded checks and a
# 16-thread hammer, then again under ThreadSanitizer (fewer ops)
run colortable_test g++ $CXXFLAGS $INC colortable_test.cpp -pthread -o "$OUT/colortable_test"
# (setarch -R: TSan refuses the high ASLR entropy of Ubuntu 24.04's
# kernel, 'unexpected memory mapping'; with ASLR off for this one
# process it runs)
run colortable_tsan sh -c 'g++ -std=c++17 -O1 -g -Wall -Wextra -Werror -fsanitize=thread -DHAMMER_OPS=200000u '"$INC"' colortable_test.cpp -pthread -o "$1/colortable_tsan_bin" && printf "#!/bin/sh\nexec setarch \"\$(uname -m)\" -R \"%s/colortable_tsan_bin\"\n" "$1" > "$1/colortable_tsan" && chmod +x "$1/colortable_tsan"' x "$OUT"
# EW lattice + rect-snap hub geometry (branch diagonal-tiles): tiling, center walk, bands agree at both ends
run ewlattice_test g++ $CXXFLAGS $INC ewlattice_test.cpp $SRCS/host/src/FATAL.cpp -o "$OUT/ewlattice_test"
# caching policies: pair agreement, event reach, one borrower per site,
# elision only on a repeated corner
run cachepolicy_test g++ $CXXFLAGS -DBUILD_HOST $INC $ROOT/scripts/cachepolicy/cachepolicy_test.cpp -o "$OUT/cachepolicy_test"
# EWLattice.h vs geomlab's own rect-snap model, site by site (needs numpy)
run geomlab_crosscheck sh -c 'printf "#!/bin/sh\npython3 \"%s\" --crosscheck --out \"%s\"\n" "$ROOT/scripts/geomlab/geomlab.py" "$1/geomlab" > "$1/geomlab_crosscheck" && chmod +x "$1/geomlab_crosscheck"' x "$OUT"
run nuke_cycle_test sh -c 'printf "#!/bin/sh\npython3 \"%s\"\n" "$(pwd)/nuke_cycle_test.py" > "$1/nuke_cycle_test" && chmod +x "$1/nuke_cycle_test"' x "$OUT"
run liveaer_test sh -c 'printf "#!/bin/sh\npython3 \"%s\"\n" "$ROOT/scripts/aer/liveaer_test.py" > "$1/liveaer_test" && chmod +x "$1/liveaer_test"' x "$OUT"
run records_test sh -c 'printf "#!/bin/sh\npython3 \"%s\"\n" "$ROOT/scripts/records/records_test.py" > "$1/records_test" && chmod +x "$1/records_test"' x "$OUT"
run zoom_test sh -c 'printf "#!/bin/sh\npython3 \"%s\"\n" "$(pwd)/zoom_test.py" > "$1/zoom_test" && chmod +x "$1/zoom_test"' x "$OUT"
run notch_test sh -c 'printf "#!/bin/sh\npython3 \"%s\"\n" "$(pwd)/notch_test.py" > "$1/notch_test" && chmod +x "$1/notch_test"' x "$OUT"
# the live census's logic (census.py): formats, sorts, max and the rest
run census_test sh -c 'printf "#!/bin/sh\npython3 \"%s\"\n" "$(pwd)/census_test.py" > "$1/census_test" && chmod +x "$1/census_test"' x "$OUT"
# the REAL host module (MFMx .so) and arc tools built with CMake, then
# imported: QuietBox's C++ census of an unbooted grid (SKIP without
# pybind11 in $MFMX_PYTHON or python3)
run host_build sh -c 'printf "#!/bin/sh\nexec \"%s/host_build_test.sh\" \"%s/hostbuild\"\n" "$(pwd)" "$1" > "$1/host_build" && chmod +x "$1/host_build"' x "$OUT"
# the cross build (hub, EWP, E1 images, phys) as build_all.sh step 1,
# but a TEST build: nothing goes into ../CROSS_BUILD_HISTORICAL (SKIP
# without the riscv toolchain)
run cross_build sh -c 'printf "#!/bin/sh\nexec \"%s/cross_build_test.sh\" \"%s/crossbuild\"\n" "$(pwd)" "$1" > "$1/cross_build" && chmod +x "$1/cross_build"' x "$OUT"
# the feed's encoded bitrate (FEEDSTAT kbps) with a real ffmpeg writing
# only local files: flat frames, then noise (SKIP without OpenCV or
# ffmpeg in $MFMX_PYTHON / python3)
run feed_bitrate_test sh -c 'printf "#!/bin/sh\nexec \"\${MFMX_PYTHON:-python3}\" -I \"%s\"\n" "$(pwd)/feed_bitrate_test.py" > "$1/feed_bitrate_test" && chmod +x "$1/feed_bitrate_test"' x "$OUT"
# the RTMP leg's backlog (FEEDSTAT sendq): tcpq on a loopback socket
# that is never read, the feed's record and runsum (no ffmpeg; SKIP
# without /proc or OpenCV in $MFMX_PYTHON / python3)
run feed_sendq_test sh -c 'printf "#!/bin/sh\nexec \"\${MFMX_PYTHON:-python3}\" -I \"%s\"\n" "$(pwd)/feed_sendq_test.py" > "$1/feed_sendq_test" && chmod +x "$1/feed_sendq_test"' x "$OUT"
# the logo block's dimmed backing, an L, with the real renderOverlay
# (SKIP without OpenCV in $MFMX_PYTHON / python3)
run overlay_dim_test sh -c 'printf "#!/bin/sh\nexec \"\${MFMX_PYTHON:-python3}\" -I \"%s\"\n" "$(pwd)/overlay_dim_test.py" > "$1/overlay_dim_test" && chmod +x "$1/overlay_dim_test"' x "$OUT"
# atom symbols and element metadata: xulam, bcpasm, bcpfile, the mock
run symbols_test sh -c 'printf "#!/bin/sh\npython3 \"%s\"\n" "$(pwd)/symbols_test.py" > "$1/symbols_test" && chmod +x "$1/symbols_test"' x "$OUT"
# the xulam driver as a command: sources, @FILE, outputs, depfile, errors
run xulam_test sh -c 'printf "#!/bin/sh\npython3 \"%s\"\n" "$(pwd)/xulam_test.py" > "$1/xulam_test" && chmod +x "$1/xulam_test"' x "$OUT"

echo
echo "$pass passed, $fail failed"
[ $fail -eq 0 ]
