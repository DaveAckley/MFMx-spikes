#pragma once    /* -*- C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later

#include "utils.h"

/// FATAL #defined separately in {host|cross}/include/FATAL.h 
#include "FATAL.h"

#define XX(name) name,
enum FAILCode {                 // Declare failcodes outside MFM:: grr
  DUMMY = -100,
#include "FailCodes.h"
};
#undef XX

#define FAIL(code) FATAL(FAILCode::code)
/// ENGINE_FAIL: like FAIL, but never recoverable: always hangs the hart even
/// if a RecoverPoint is installed (cross/include/RecoverPoint.h).  For "the
/// engine is broken", not "this event's physics did something illegal".
#define ENGINE_FAIL(code) FATAL_HARD(FAILCode::code)

#define MFM_API_ASSERT(expr,code) do { if (__builtin_expect(!(expr), 0)) FAIL(code); } while (0)
#define MFM_API_ASSERT_NONNULL(expr) MFM_API_ASSERT((expr)!=0,NULL_POINTER)
#define MFM_API_ASSERT_NULL(expr) MFM_API_ASSERT((expr)==0,NON_NULL_POINTER)
#define MFM_API_ASSERT_ZERO(expr) MFM_API_ASSERT((expr)==0,NON_ZERO)
#define MFM_API_ASSERT_NONZERO(expr) MFM_API_ASSERT((expr)!=0,ZERO)
#define MFM_API_ASSERT_ARG(expr) MFM_API_ASSERT(expr,ILLEGAL_ARGUMENT)
#define MFM_API_ASSERT_STATE(expr) MFM_API_ASSERT(expr,ILLEGAL_STATE)
