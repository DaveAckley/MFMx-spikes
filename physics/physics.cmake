# SPDX-License-Identifier: GPL-3.0-or-later
# physics.cmake -- build the in-tree phys (physics/README.md) as part of
# the cross build, with XULAM's xulam compiler (python -m xulamc from
# the sibling checkout, XULAM_DIR: srcs/shared/SharedDefinitions.cmake;
# since slice g, 2026-12-17; shared sources from physics/stdlib, by
# -I in a phys's build.args).  Each
# phys keeps its xulam arguments in physics/phys/NAME/build.args, read
# from that directory.  The C++ headers go to ${CMAKE_BINARY_DIR}/physics/
# include, the .phys files to ${CMAKE_BINARY_DIR}/bin (beside ewp.bin,
# where mfmxctl looks for images), the .bcpasm assembly to
# physics/gen/NAME.
# A phys rebuilds when a file in its directory changes (the glob; it
# also sees a NEW source there), when the compiler or xulam/vm.h (the
# machine) change, or when any other file it read changes (xulam's
# depfile, CMake 3.20+).  Only that phys rebuilds.  Images that include a generated header get PHYSICS_INCLUDE_DIR
# and depend on the `physics` target.  Included from
# srcs/cross/CMakeLists.txt.
include_guard()

find_program(PHYSICS_PYTHON NAMES python3 python NO_CMAKE_FIND_ROOT_PATH)
if(NOT PHYSICS_PYTHON)
  message(FATAL_ERROR "physics: no python3 to run XULAM's xulam")
endif()

set(PHYSICS_DIR ${CMAKE_SOURCE_DIR}/physics)
set(PHYSICS_OUT ${CMAKE_BINARY_DIR}/physics)
set(PHYSICS_INCLUDE_DIR ${PHYSICS_OUT}/include)
set(PHYSICS_BCP_DIR ${CMAKE_BINARY_DIR}/bin)
# the command: XULAM's compiler, from its source tree
set(PHYSICS_XULAM ${CMAKE_COMMAND} -E env PYTHONPATH=${XULAM_DIR}/src
    PYTHONDONTWRITEBYTECODE=1 ${PHYSICS_PYTHON} -m xulamc)

file(GLOB_RECURSE PHYSICS_TOOLS CONFIGURE_DEPENDS
  ${XULAM_DIR}/src/xulamc/*.py
  ${XULAM_DIR}/src/xulamc/lib/*.xulam)
file(GLOB PHYSICS_STDLIB CONFIGURE_DEPENDS ${PHYSICS_DIR}/stdlib/*.xulam)
list(APPEND PHYSICS_TOOLS ${PHYSICS_STDLIB}
  ${PHYSICS_DIR}/bcpasm/benchgen.py ${XULAM_INCLUDE_DIR}/xulam/vm.h)

set(PHYSICS_ALL_OUTPUTS)

# physics_phys(NAME [EXTRA SOURCE...]): one phys, from its build.args
function(physics_phys name)
  set(dir ${PHYSICS_DIR}/phys/${name})
  file(GLOB own CONFIGURE_DEPENDS ${dir}/*)
  set(args @build.args ${ARGN} -o ${PHYSICS_INCLUDE_DIR}
           --phys-dir ${PHYSICS_BCP_DIR})
  execute_process(
    COMMAND ${PHYSICS_XULAM} ${args} --outputs
    WORKING_DIRECTORY ${dir}
    OUTPUT_VARIABLE outs
    OUTPUT_STRIP_TRAILING_WHITESPACE
    RESULT_VARIABLE rc)
  if(NOT rc EQUAL 0)
    message(FATAL_ERROR "physics: xulam --outputs failed for ${name}")
  endif()
  string(REPLACE "\n" ";" outs "${outs}")
  set(depfile_args)
  if(CMAKE_VERSION VERSION_GREATER_EQUAL 3.20)
    set(depfile_args DEPFILE ${PHYSICS_OUT}/${name}.d)
    list(APPEND args --depfile ${PHYSICS_OUT}/${name}.d)
  else()            # no depfile: sources in other phys dirs (default)
    file(GLOB_RECURSE own CONFIGURE_DEPENDS ${PHYSICS_DIR}/phys/*)
  endif()
  set(pre)
  if(name STREQUAL "bench")
    set(pre COMMAND ${PHYSICS_PYTHON} -I ${PHYSICS_DIR}/bcpasm/benchgen.py
            ${ARGN})
  endif()
  add_custom_command(
    OUTPUT ${outs}
    ${pre}
    COMMAND ${PHYSICS_XULAM} ${args}
            -S ${PHYSICS_OUT}/gen/${name}
    WORKING_DIRECTORY ${dir}
    DEPENDS ${own} ${PHYSICS_TOOLS}
    ${depfile_args}
    COMMENT "Building the ${name} phys (xulam)"
    VERBATIM)
  set(PHYSICS_ALL_OUTPUTS ${PHYSICS_ALL_OUTPUTS} ${outs} PARENT_SCOPE)
endfunction()

physics_phys(bfb)
physics_phys(dreg)
physics_phys(mix)        # Mixer: references (casts, quark methods)
physics_phys(tests)
physics_phys(bench ${PHYSICS_OUT}/gen/benchsrc)
physics_phys(default)    # what a run loads unless it chooses another
physics_phys(vm2)        # hand bcpasm: XULAM VM 2's pool, IMAGE, classes
physics_phys(soak5)      # default + Wisp: XULAM phase 5's new things
physics_phys(soak6)      # soak5 + XBits: the bitwise ops, self-checked
physics_phys(soak7)      # default + virtual calls, stored values: ditto
physics_phys(soak8)      # default + symmetries, swap, class ids: ditto
physics_phys(ancestor211)  # Liv's Ancestor211, ulam 5
physics_phys(ancestor211u) # the same as a unicellular creature

add_custom_target(physics ALL DEPENDS ${PHYSICS_ALL_OUTPUTS})
