#pragma once          /* -*- mode: C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later

#include "utils.h"
#include "HostUtils.h"

#include "PHASER.h" // for struct PHASER
#include "FATAL.h"
#include "UxC.h" // for U16C
#include "TTKMDStuff.h"
#include "TC.h"
#include "T6Image.h"
#include "HostCommsMap.h"
#include "CommsModule.h"
#include "P4Atom.h"
#include "PT_LogBlock.h" // for LogBlockStg and frens
#include "PT_ACacheBlock.h" // ditto ACacheBlockStg
#include "ZHostDecompressor.h"

#include <pybind11/functional.h> // for std::function?

namespace MFM {

  class Blackhole; // FORWARD

  /* One chip's host-side windows onto its T6s, and what goes through
     them.  The code is in three files, one per job:

     - OurTLBs.cpp: the 2 MB TLB windows (one per tile, the L1 and
       debug multicasts, the debug unicast), word reads and writes
       through them, the pinned host RAM the T6s write into, and the
       fleet reset.
     - OurTLBsTransports.cpp: the T6 -> host transports (log cars and
       acache cars) and the empty cars sent back.
     - OurTLBsPhaser.cpp: the PHASER bolt (firePHASER) and its acks.

     (Names: AHAX_* until 2026-12-11.) */
  class OurTLBs {
  public:

    // A TLB window is 2 MB of NoC address space at one tile (or a
    // multicast rectangle)
    static constexpr u32 TLB_WINDOW_SIZE = (1u<<21);
    static constexpr u32 TLB_WINDOW_MASK = TLB_WINDOW_SIZE-1u;

    // The TLB indices (tlbi): one L1 window per tile, then the shared ones
    static constexpr u32 TLBI_FIRST_TILE = 0;
    static constexpr u32 TLBI_LAST_TILE = 139;
    static constexpr u32 TILE_COUNT = TLBI_LAST_TILE + 1u;
    static constexpr u32 TLBI_L1_MULTICAST = TLBI_LAST_TILE + 1u;
    static constexpr u32 TLBI_DEBUG_MULTICAST = TLBI_L1_MULTICAST + 1u;
    static constexpr u32 TLBI_DEBUG_UNICAST = TLBI_DEBUG_MULTICAST + 1u;
    static constexpr u32 TLBI_LAST_IN_USE = TLBI_DEBUG_UNICAST;

    OurTLBs(Blackhole & bh) ;

    u8 phaseIndex() const ;
    void firePHASER(PhaserBolt::Cmd c, std::vector<s32> args) ;  // non-blocking: write to L1 and return; poll onPhases()

    // ACCESS REAL HOST MEMORY (FOR INCOMING FROM T6s)
    LogBlockStg & getLogBlockStgHost(u32 tlbi) const ;
    LogBlockStg::CAR_TYPE & getLogBlockHost(u32 tlbi, u32 carnum) const ;

    ACacheBlockStg & getACacheBlockStgHost(u32 tlbi) const ;
    ACacheBlockStg::CAR_TYPE & getACacheBlockHost(u32 tlbi, u32 carnum) const ;

    // ACCESS FAKE MMAP'D ADDRS (TO R/W REMOTE T6s)
    char * getL1HostAddressForTLBI(u32 tlbi) ; //< host-mapped address of L1 addr 0 for T6 tlbi

    // Every tile's log and acache cars, once (the transport thread)
    void updateTransports() ;
    void updateLogBlocks(u32 tlbi) ;
    void updateACacheBlocks(u32 tlbi) ;

    void setDeviceInfo(u32 chipNum, s32 devfd) {
      mDevChipNum = chipNum;
      mDevFD = devfd;
      mHostCommsMap.init("OurBH#"+std::to_string(mDevChipNum));
    }

    const HostCommsMap & getHostCommsMap() const { return mHostCommsMap; }

    void addCommsModule(CommsModule & cm) {
      mHostCommsMap.addCommsModule(cm);
    }

    void setHostMemoryBaseAddress() {
      void * base = hostRAMPtr();
      MFM_API_ASSERT_NONNULL(base);
      mHostCommsMap.setHostMemoryBaseAddress(base);
    }

    void allocateHostRAM(size_t bufferSize) ;  // also setHostMemoryBaseAddress
    void doHostRAMAllocation(size_t sizePerT6) ;

    void deallocateHostRAM() ;
    void stopPretendingHostRAMisDeallocated() ;

    void allocateTLBs() ;
    void deallocateTLBs() ;

    void configureTLBs() ;
    void unconfigureTLBs() ;

    void resetTheFleet() ;

    //////
    void write32(u32 tlbi, u32 addr, u32 data) {
      writeToWords(tlbi, addr, &data, 1u);
    }
    void writeToBytes(u32 tlbi, u32 destByteAddr, u8 * bytes, u32 byteCount) {
      if (((((uintptr_t) bytes) & 0x3) != 0u) ||
          (byteCount & 0x3) != 0u)
        HOST_FATAL(BAD_ALIGNMENT,"BAD WRITE ALIGNMENT\n");
      writeToWords(tlbi, destByteAddr, (u32 *) bytes, byteCount/4u);
    }

    /* The two ways to write words to a tile (or a multicast).  Both are
       CPU stores into a write-combining window, so the CPU may send the
       words in any order and in any grouping.
       - writeToWords: no order at all.  For code, physics and anything
         nobody reads until it is all there.
       - writeToWordsOrdered: for a TC block (header, payload, ankle,
         footer) that a T6 polls for completeness: payload and ankle,
         a store fence, then footer and header, so the block cannot look
         complete before its body has LEFT THE CPU.  That is all it
         promises: arrival in L1 can still reorder (20261212-011521), so
         a receiver that needs the body must check it (the PHASER bolt's
         checksum, which goes out with plain writeToWords since
         2026-12-12).  Every car sent back still goes this way. */
    void writeToWords(u32 tlbi, u32 destByteAddr, u32 * words, u32 wordCount) ;
    void writeToWordsOrdered(u32 tlbi, u32 destByteAddr, u32 * words, u32 wordCount) ;
    void writePhaserBlock() ; //< mShadowPHASER to every T6, then sfence

    u32 read32(u32 tlbi, u32 addr) {
      u32 ret;
      readFromWords(tlbi, addr, &ret, 1u);
      return ret;
    }
    void readFromBytes(u32 tlbi, u32 srcByteAddr, u8 * bytes, u32 byteCount) {
      if (((((uintptr_t) bytes) & 0x3) != 0u) ||
          (byteCount & 0x3) != 0u)
        HOST_FATAL(BAD_ALIGNMENT,"BAD READ ALIGNMENT\n");
      readFromWords(tlbi, srcByteAddr, (u32 *) bytes, byteCount/4u);
    }

    void readFromWords(u32 tlbi, u32 srcByteAddr, u32 * words, u32 wordCount) ;
    void debugReadWords(U8C fromNoC0,u32 srcByteAddr, u32 * words, u32 wordCount) ;
    void readPCSnapshots(U8C fromNoC0, u32 words[5]) ;

    using StackBlock = std::deque<u32>;
    u32 readHartStackAfterFail(U8C fromNoC0, u8 hartnum, StackBlock & sb, u32 atfailsp, u32 * optBaseAddrPtr) ;

    bool hasHostRAM() const { return mPinnedHostBuf.host_ptr != 0; }
    size_t hostRAMSize() const { return mPinnedHostBuf.size; }
    void * hostRAMPtr() const { return mPinnedHostBuf.host_ptr; }
    u64 hostRAMNoCAddr() const { return mPinnedHostBuf.noc_addr; }

    u32 hostRAMSizePerT6() const { return mT6HostBufferSize; }

    void * hostRAMPtrForTLBI(u32 tlbi) const {
      char * all = (char*) hostRAMPtr();
      if (!all || tlbi > TLBI_LAST_TILE) return 0;
      return (void*) (all + tlbi * hostRAMSizePerT6());
    }

    struct membuf : std::streambuf {
      membuf(char* begin, u32 len) { this->setg(begin, begin, begin + len);}
    };



    struct TLBInfo {
      struct tenstorrent_allocate_tlb_out mAllocOut;
      const T6Image * mDeployedImage;
      u32 mT6GridStart;         //< if image has a T6Grid block
      u32 mACacheTransportBlockStart;
      u32 mLogTransportBlockStart;
      u32 mRemoteBaseAddress;
      u8 mFailStatus;
      u8 mNextLogBlockIndex;
      u8 mNextACacheBlockIndex;
      u32 mLastWatchdog[5];
      bool mStuckDog[5];
      bool mHasBeenDumped;
      u32 mLastPhaseSeqnoSeen;

      u32 mACBPacketsReceived;

      // Cars handed to ZHD and not yet returned (bit per car), and
      // returns refused because the car was not out (duplicates).
      u32 mCarsOutMask;
      u32 mDupReturns;

      void setDeployedImage(const T6Image & img) ;

      const T6Image * getDeployedImageIfAny() const {
        return mDeployedImage;
      }

      const T6Image & getDeployedImageOrDie() const {
        MFM_API_ASSERT_NONNULL(mDeployedImage);
        return *mDeployedImage;
      }

      u32 getLogBlockIndex() const { return mNextLogBlockIndex; }
      u32 advanceLogBlockIndex() {
        if (++mNextLogBlockIndex >= LogBlockStg::CAR_COUNT)
          mNextLogBlockIndex = 0u;
        return mNextLogBlockIndex;
      }

      u32 getACacheBlockIndex() const { return mNextACacheBlockIndex; }
      u32 advanceACacheBlockIndex() {
        if (++mNextACacheBlockIndex >= ACacheBlockStg::CAR_COUNT)
          mNextACacheBlockIndex = 0u;
        return mNextACacheBlockIndex;
      }
    };

    PhaserBlock & getShadowPHASER() { return mShadowPHASER; }

    TLBInfo & getTLBInfo(u32 tlbi) ;

    bool configureT6ImageForHostComms(T6Image & t6i) {
      return mHostCommsMap.configureT6ImageForHostComms(t6i);
    }

    u32 resetOnPhase(u8 seqnoToMatch) ;

    u32 updateOnPhase() ;

    u32 updateOnPhaseCount() ;

    u32 getOnPhase() ;

    std::string getNonPhaseTLBIs() ;

    std::vector<u32> getNonPhaseTLBIList() ; //< non-acking TLBI indices as a vector

    // What host RAM holds in TLBI's PHASER slot right now (a 64-byte
    // snapshot): the nonce the host last saw and wants, the slot's
    // header nonce, whether it is complete, and all 16 words in hex.
    // For a bolt timeout: old nonce intact = the ack never arrived,
    // torn = it arrived partly.  Reads only.
    std::string describePhaserSlot(u32 tlbi) ;

  private:
    static constexpr u32 TLB_COUNT = TLBI_LAST_IN_USE + 1u;
    static constexpr u32 MMAP_SIZE = TLB_WINDOW_SIZE * TLB_COUNT;

    // methods
    void * configureMulticastWindow(u32 tlbi, u32 address, bool wc) ;
    void * configureL1Window(u32 tlbi, U16CRange range, bool wc) ;
    void * configureWindow(u32 tlbi, U16CRange range, u32 address, bool wc) ;
    void * configureDebugWindow(u32 tlbi) ;
    void * configureDebugNoCOnly(U8C forNoC0) ;

    // An emptied car back to its tile: ordered, like every TC block
    void shipCarToT6(u32 tlbi, u32 destByteAddr, void * car, u32 bytes) ;

    // data
    TLBInfo mTLBInfos[TLB_COUNT];
    pinned_host_buffer_t mPinnedHostBuf;
    u32 mDevChipNum;
    s32 mDevFD;
    Blackhole * mBlackholePtr;
    HostCommsMap mHostCommsMap;
    void * mMapAllT6;         //< start of TLB_COUNT x 2M addrs for host to R/W T6 (usually L1)
    size_t mT6HostBufferSize;   //< size of ~140*8K pinned host RAM for T6s to (R/)W
    bool mDMABufferPretendDeleted;
    u32 mOnPhase;               // #TLBs matching mPhaseSeqnoToMatch
    u32 mUpdateOnPhaseCount;    // #calls since resetOnPhase
    AtomicLock mPhaseLock; // hold to read/modify mOnPhase or mOffTLBIs
    u32 mPhaseSeqnoToMatch;
    PhaserBlock mShadowPHASER;
  };
} // namespace MFM
