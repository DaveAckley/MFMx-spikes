#pragma once    /* -*- C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later

#include "EwpBlock.h" // for EwpPayload
#include "RecoverPoint.h" // for RecoverPoint
#include "xulam/vm.h"     // the bytecode spike's machine
#include "ByteCache.h"    // its programs, cached in fast RAM

namespace MFM {
  struct Physics {
    EventWindow mFastEW;

    u32 mEWsAttempted;
    u32 mEWsSucceeded;
    u32 mEWsFailed;
    u32 mEWsPhysFailed;         // FAILed in physics, recovered (subset of Failed)
    u32 mEWsSincePew;           // attempts since the last pew* marks (no %)

    RecoverPoint mRecover;      // FAIL during physics jumps here (this hart's
                                // fAll.mRecover points at it while physics
                                // runs); lives here, not on the stack

    // Bytecode physics (xulam/vm.h, types 16 and up): the machine's
    // operand and call stacks live here in fast RAM, beside mFastEW.
    xulam::vm::Machine mVM;

    // The code chunks in use, copied into fast RAM (ByteCache.h): opcode
    // fetches cost 2 cycles there against 8+ in L1.  12 slots of 256
    // bytes, ~3 KB: Liv's hart B budget is ~2 KB stack reserve + ~3 KB
    // cache (BYTEPHYS.md).  Counts go out as `.bc` every 100,000 events,
    // with the stack high-water `.sw`.  One slot is re-copied from L1
    // every CODE_REFRESH_EVENTS events (each slot every 12 x that).
    enum : u32 {
      CODE_CACHE_SLOTS = 12,
      CODE_REFRESH_EVENTS = 1024,       //< a power of two
    };
    xulam::vm::CodeCache<CODE_CACHE_SLOTS> mCodeCache;

    // The opened BCP blobs (xulam/vm.h 'BCP'): the physics (types 16 and
    // up) and the microbenchmark (compiled in, type 7).  The physics is the one
    // the host wrote after the image (mfmxctl --physics), or, given the
    // empty marker, the compiled-in BP_BCP (openImages).  Opened at the
    // first event that needs one: fast RAM is zero at reset, so
    // mBCPTried starts at 0; nothing calls initB.
    xulam::vm::BCPView mBCP;
    xulam::vm::BCPView mBenchBCP;
    void openImages() ;         // at the first event that needs one
    u32 mBCPTried;              //< 1 once openImages ran (0 at reset)
    u32 mBCPOpen;               //< its openBCP answer, physics
    u32 mBenchOpen;             //< and bench (0 = opened)
    u32 mBCPLoaded;             //< 1: the physics came from the host
    u32 mBCPSum;                //< the physics blob's checksum word

    // Physics timing (`.pt` mark): per slot, its type's events,
    // wall-clock ticks (AI clock cycles) spent in guardedPhysics, and
    // bytecode instructions, since the slot's last mark.  A slot belongs
    // to the first untimed type that needs one and is freed when it
    // reports, so the timed types follow the event mix (Liv 2026-12-07).
    enum : u32 {
      PT_SLOTS = 4,             //< types timed at once
    };
    u32 mPtType[PT_SLOTS];      //< owner; 0 (Empty, never timed) = free
    u32 mPtEvents[PT_SLOTS];
    u32 mPtTicks[PT_SLOTS];
    u32 mPtInsns[PT_SLOTS];
    u32 mPtSinceFlush;          //< timed-type events since the last flush
    void notePhysicsTime(u32 type, u32 ticks) ;
    void reportPhysicsTime(u32 slot) ;

    enum GuardedResult : u32 { GR_FALSE = 0, GR_TRUE = 1, GR_JUMPED = 2 };
    GuardedResult guardedPhysics() ;

    bool doTransition(EwpPayload & ewt) ;

    void ewL1ToFast(EventWindow & ewl) {
      memcpy((void*) &mFastEW, (const void*) &ewl, sizeof(EventWindow));
    }
    void ewFastToL1(EventWindow & ewf) {
      memcpy((void*) &ewf, (const void*) &mFastEW, sizeof(EventWindow));
    }

    bool doFastPhysics() ;
    void noteCacheAndStack() ;  // `.bc` and `.sw` marks
    bool runBench() ;           // PHY_BENCH: one microbenchmark program
  };
};
