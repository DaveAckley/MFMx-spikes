# SPDX-License-Identifier: GPL-3.0-or-later
# host/CMakeLists.txt

# Create the Python module target
pybind11_add_module(MFMx src/mfmx_wrapper.cpp)

target_sources(MFMx PRIVATE
    src/BGRImage.cpp
    src/BHLog.cpp
    src/BHTag.cpp
    src/Blackhole.cpp
    src/CodeManager.cpp
    src/CommsModule.cpp
    src/EthLinks.cpp
    src/EthSeamHost.cpp
    src/EWControl.cpp
    src/FATAL.cpp
    src/FailStrings.cpp
    src/HostColors.cpp
    src/HostCommsMap.cpp
    src/HostRandom.cpp
    src/HostUtils.cpp
    src/ImageManager.cpp
    src/Layout.cpp
    src/LiveAER.cpp
    src/OurMutex.cpp
    src/OurTLBs.cpp
    src/OurTLBsPhaser.cpp
    src/OurTLBsTransports.cpp
    src/QuietBox.cpp
    src/STVL.cpp
    src/StringBlock.cpp
    src/T6Image.cpp
    src/TimeDefs.cpp
    src/XMark.cpp
    src/XUtilsHost.cpp
    src/ZHostDecompressor.cpp
    ${SHARED_SOURCES}
)

# Add C++ compiler options specifically for pymain ---
target_compile_options(MFMx PRIVATE
  -g          # Add debug symbols
  # -O0         # Disable optimizations (often desired for debugging)
    #  -Wall       # Enable all common warnings
    #  -Wextra     # Enable extra warnings
    -Wno-unused-parameter  # stuff we want
    -Wno-unused-variable   # to live with
    # Add any other host-specific C++ flags here
  )

  target_include_directories(MFMx PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/include
    ${CMAKE_CURRENT_SOURCE_DIR}/host/include
    ${SHARED_INCLUDE_DIRS} ${XULAM_INCLUDE_DIR}
  )

  get_filename_component(SPIKE_NAME "${CMAKE_SOURCE_DIR}" NAME)
  
  target_compile_definitions(MFMx PRIVATE
    BUILD_HOST   # add -DBUILD_HOST to gcc lines
    SPIKE_DIR="${CMAKE_SOURCE_DIR}"
    SPIKE_NAME="${SPIKE_NAME}"
  )

  target_link_libraries(MFMx PRIVATE pybind11::headers)
  install(TARGETS MFMx DESTINATION mfmx)

# The file id table for Python records (docs/MARKS.md), generated with
# FileIDs.h by the primary build; Records.py finds it beside the module
install(FILES "${FILE_IDS_HEADER_DIR_FOR_THIS_BUILD}/FileIDs.py"
  DESTINATION mfmx)

# Which XULAM (and MFMx) commit this build compiled, rewritten at every
# build (cmake/WriteBuildInfo.cmake), installed beside the module: each
# run prints it and runsum shows it (Liv 2026-12-19)
add_custom_target(mfmx_buildinfo ALL
  COMMAND ${CMAKE_COMMAND}
    -DOUT=${CMAKE_CURRENT_BINARY_DIR}/BuildInfo.py
    -DXULAM_DIR=${XULAM_DIR}
    -DMFMX_DIR=${CMAKE_SOURCE_DIR}
    -P ${CMAKE_SOURCE_DIR}/cmake/WriteBuildInfo.cmake
  BYPRODUCTS ${CMAKE_CURRENT_BINARY_DIR}/BuildInfo.py
  COMMENT "Recording which XULAM this build compiled")
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/BuildInfo.py" DESTINATION mfmx)

# The `mfmxctl` command (pyproject.toml [project.scripts]): a launcher
# that runs this checkout's EWD/mfmxctl.py (ctl.py.in says why)
configure_file(python/ctl.py.in "${CMAKE_CURRENT_BINARY_DIR}/ctl.py" @ONLY)
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/ctl.py" DESTINATION mfmx)

# The `xulam` command (pyproject.toml [project.scripts]): a launcher
# that runs XULAM_DIR's compiler, for out-of-tree phys (xulam.py.in)
configure_file(python/xulam.py.in "${CMAKE_CURRENT_BINARY_DIR}/xulam.py"
  @ONLY)
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/xulam.py" DESTINATION mfmx)

# The host ARC tools (arcclk for `clock`), installed beside the module
add_subdirectory(arc)

  add_definitions(-DPROJECT_SOURCE_DIR=${CMAKE_CURRENT_SOURCE_DIR})

# If you need to link specific libraries for hostmain
# target_link_libraries(hostmain PRIVATE
#    pymain
# )

# If you also need specific linker options for hostmain (e.g., for system libraries)
# target_link_options(hostmain PRIVATE
#     -pthread # Example: Link with pthreads on host
# )

# If you need to link specific libraries for hostmain
# target_link_libraries(hostmain PRIVATE
#     some_host_library
# )

# target_sources(hostmain PRIVATE
#   src/host_utility.cpp # Add other host-specific source files here
#   ${CMAKE_SOURCE_DIR}/shared/src/shared_utility.cpp # Add shared source files here
# )
