# SPDX-License-Identifier: GPL-3.0-or-later
# physics.cmake -- build every phys (physics/README.md) as part of the
# cross build.  physics/build.py writes the generated .bp files and C++
# headers under ${CMAKE_BINARY_DIR}/physics and each phys's .bcp into
# ${CMAKE_BINARY_DIR}/bin (beside ewp.bin, where mfmxctl looks for
# images).  It reruns when any phys source, any tool, or BytePhys.h (the
# machine) changes; images that include a generated header get
# PHYSICS_INCLUDE_DIR and depend on the `physics` target.  Included from
# srcs/cross/CMakeLists.txt.
include_guard()

find_program(PHYSICS_PYTHON NAMES python3 python NO_CMAKE_FIND_ROOT_PATH)
if(NOT PHYSICS_PYTHON)
  message(FATAL_ERROR "physics: no python3 to run physics/build.py")
endif()

set(PHYSICS_DIR ${CMAKE_SOURCE_DIR}/physics)
set(PHYSICS_OUT ${CMAKE_BINARY_DIR}/physics)
set(PHYSICS_INCLUDE_DIR ${PHYSICS_OUT}/include)
set(PHYSICS_BCP_DIR ${CMAKE_BINARY_DIR}/bin)

file(GLOB_RECURSE PHYSICS_INPUTS CONFIGURE_DEPENDS
  ${PHYSICS_DIR}/build.py
  ${PHYSICS_DIR}/xulam/*.py
  ${PHYSICS_DIR}/bcpasm/*.py
  ${PHYSICS_DIR}/phys/*.ulam
  ${PHYSICS_DIR}/phys/*.bp
  ${PHYSICS_DIR}/phys/*.cfg)
list(APPEND PHYSICS_INPUTS ${CMAKE_SOURCE_DIR}/srcs/shared/include/BytePhys.h)

# what build.py writes (asked at configure time; a new phys reconfigures
# through the glob above)
execute_process(
  COMMAND ${PHYSICS_PYTHON} -I ${PHYSICS_DIR}/build.py --outputs
          ${PHYSICS_OUT} --bcpdir ${PHYSICS_BCP_DIR}
  OUTPUT_VARIABLE PHYSICS_OUTPUTS
  OUTPUT_STRIP_TRAILING_WHITESPACE
  RESULT_VARIABLE PHYSICS_RC)
if(NOT PHYSICS_RC EQUAL 0)
  message(FATAL_ERROR "physics: build.py --outputs failed")
endif()
string(REPLACE "\n" ";" PHYSICS_OUTPUTS "${PHYSICS_OUTPUTS}")

# build.py rewrites a file only when it changes, so the stamp is the
# OUTPUT and the headers / .bcp files are BYPRODUCTS
add_custom_command(
  OUTPUT ${PHYSICS_OUT}/build.stamp
  BYPRODUCTS ${PHYSICS_OUTPUTS}
  COMMAND ${PHYSICS_PYTHON} -I ${PHYSICS_DIR}/build.py ${PHYSICS_OUT}
          --bcpdir ${PHYSICS_BCP_DIR}
  DEPENDS ${PHYSICS_INPUTS}
  COMMENT "Building the phys (physics/build.py)"
  VERBATIM)
add_custom_target(physics ALL DEPENDS ${PHYSICS_OUT}/build.stamp)
