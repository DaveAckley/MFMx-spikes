#pragma once  /* -*- C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later

#include <cstdio>
#include "itype.h"
#include "Fail.h"

#define ASSERT(expr)                            \
  MFM_API_ASSERT(expr,ASSERTION_FAILED)

#define HOST_FATAL(code, ...)                           \
  do {                                                  \
    fprintf(stderr, "%s:%d: ",__FILE__,__LINE__);       \
    fprintf(stderr, __VA_ARGS__);                       \
    fprintf(stderr, "\n");                              \
    FATAL(code);                                        \
  } while (0)

#define FATAL(code) \
  DieHereNow(code,__FILE__,__LINE__,#code)

#define FATAL_HARD(code) FATAL(code)   // host has no recovery points

extern "C" void DieHereNow(signed code,const char * file,unsigned line,const char * scode) __attribute__((__noreturn__)) ;


