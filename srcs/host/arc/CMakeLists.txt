# SPDX-License-Identifier: GPL-3.0-or-later
# host/arc/CMakeLists.txt -- the host ARC tools (ArcHost.h): arcpeek
# (read-only), arcmsg (TEST, GET_AICLK), arcclk (the AI clock; mfmxctl's
# `clock` runs it).  Built with the MFMx module and installed beside it in
# the mfmx package, where machine_clock.py looks first.  No MFMx sources,
# no shared headers: each tool is one .cpp plus ArcHost.h.

foreach(tool arcpeek arcmsg arcclk)
  add_executable(${tool} ${tool}.cpp)
  target_compile_features(${tool} PRIVATE cxx_std_17)
  target_compile_options(${tool} PRIVATE -O2 -Wall -Wextra -Werror)
  install(TARGETS ${tool} DESTINATION mfmx)
endforeach()
