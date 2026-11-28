#pragma once                  // -*- C++ -*-
// SPDX-License-Identifier: GPL-3.0-or-later
#include "itype.h"
#include "Fail.h"

#ifndef BUILD_HOST  // then build for T6/RISCV
#include "FastLocal.h"          // for fAll
#include "Debug.h"

namespace MFM {
  
  inline bool tryLockASM(void* addr) {
    bool ret;
    asm volatile (
  "lw t1, (%1)      # get lock value\n\t"
  "bnez t1,1f       # jump ahead unless free\n\t"
  "li t1, 1         # init swap value\n\t"
  "amoswap.w t0, t1, (%1)   # try for lock\n"
"1:\txori %0,t1,1   # result is !bottom bit of t1\n\t"
        : "=r"(ret)             // output to ret reg
        : "r"(addr)             // input arg reg
        : "t0", "t1"            // clobbered temps
        );
    return ret;
  }
  
  inline void acquireLockASMOLD(void* addr) {
    asm volatile (
  "li t0, 1         # init swap value\n"
"1:\tlw t1, (%0)    # get lock value\n\t"
  "bnez t1,1b       # spin until zero\n\t"
  "amoswap.w t1, t0, (%0)   # try for lock\n\t"
  "bnez t1,1b       # spin until we grabbed it\n\t"
  " # We hold the lock\n\t"
        :                       // no output regs
        : "r"(addr)             // input arg
        : "t0", "t1"            // clobbered temps
        );
  }

  inline void acquireLockASM(void* addr) {
    asm volatile (
  "li t0, 1         # init swap value\n"
"1:\tamoswap.w t1, t0, (%0)   # try for lock\n\t"
  "bnez t1,1b       # spin until we grabbed it\n\t"
  " # We hold the lock\n\t"
        :                       // no output regs
        : "r"(addr)             // input arg
        : "t0", "t1"            // clobbered temps
        );
  }

  inline void releaseLockASM(void* addr) {
    asm volatile (
  "amoswap.w x0,x0,(%0)  # release lock by storing 0\n\t"                
        :                       // no output regs
        : "r"(addr)             // input arg
        :                       // no clobbered temps
        );
  }
}
#else

#include <stddef.h>
#include "OurMutex.h"

#endif
namespace MFM {  

  class AtomicLock {

#ifndef BUILD_HOST
  public:
    
    void /*  __attribute__ ((noinline))*/ lock()  {
      // don't try for the lock if already have it doh
      u8 hartplusone = fAll.mHartNum + 1;  // +1 so 0's not a hart
      memoryFence();
      if (mHartPlusOne == hartplusone) {
        //LOGXTAG(CALR0,callerPC(0));
        //LOGXTAG(CALRL,lockedAt());
        HBXTAG(CALR0,callerPC(0));
        HBXTAG(CALRL,lockedAt());
        HBASSERT_NE(mHartPlusOne,hartplusone); // LOCK_FAILURE
      }
      acquireLockASM(&mLock);
      mHartPlusOne = hartplusone;
      mPC = callerPC(0);
    }
    void /*  __attribute__ ((noinline))*/ unlock() {
      // don't release a lock that isn't ours doh
      u8 hartplusone = fAll.mHartNum + 1; 
      memoryFence();
      if (mHartPlusOne != hartplusone) {
        //LOGXTAG(CALR0,callerPC(0));
        //LOGXTAG(CALRL,lockedAt());
        HBXTAG(CALR0,callerPC(0));
        HBXTAG(CALRL,lockedAt());
        HBASSERT_EQ(mHartPlusOne,hartplusone); // WRONG_HART
      }
      mHartPlusOne = 0;
      mPC = 0;
      releaseLockASM(&mLock);
    }
    bool tryLock() {
      bool ret = tryLockASM(&mLock);
      if (ret) mPC = callerPC(0);
      memoryFence();
      return ret;
    }
    void * smellyPeekLock() const {
      memoryFence();
      return mPC;
    }
    void * lockedAt() const {
      return mPC;
    }

    //
    AtomicLock(const char * unusedName) : AtomicLock() { }
    AtomicLock()
      : mLock(0)
      , mPC(callerPC(0))
      , mHartPlusOne(0)
    {
      MFM_API_ASSERT_L1_ADDRESS(this);
    }
    
  private:
    u32 mLock;
    void * mPC;
    u8 mHartPlusOne;
#else
  public:
    void lock()  { mLock.lock(); }
    void unlock() { mLock.unlock(); }
    bool tryLock() { return mLock.tryLock(); }
    void * smellyPeekLock() const { return mLock.mThreadLockerId != 0u ? (void*) 1 : nullptr; }

    OurMutex & getMutex() { return mLock; }
    AtomicLock() : AtomicLock("HostAtomic") { }

    AtomicLock(const char * lockName)
      : mLock(lockName)
    { }
    
  private:
    OurMutex mLock;
#endif
    
  };

  struct AtomicScopeLock {
#ifndef BUILD_HOST
    // Declared FIRST: constructed before the lock is taken and destroyed after
    // it is released, so a FAIL anywhere while the lock is held (or in
    // lock()/unlock() themselves) hangs the hart instead of jumping to a
    // RecoverPoint and leaving the lock held forever (RecoverPoint.h).
    RecoverSuspend mNoRecovery;
#endif
    AtomicScopeLock(AtomicLock & lock)
      :
#ifndef BUILD_HOST
        mNoRecovery(fAll.mRecover),
#endif
        mAtomicLock(lock)
    {
      mAtomicLock.lock();
    }
    ~AtomicScopeLock() {
      mAtomicLock.unlock();
    }
    AtomicLock & mAtomicLock;
  };
}
