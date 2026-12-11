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
  
  class OurTLBs {
  public:

    // constants
    static constexpr u32 AHAX_CONSTANT2M = (1u<<21);
    static constexpr u32 AHAX_CONSTANT2M_MASK = AHAX_CONSTANT2M-1u;
    static constexpr u32 AHAX_TLBI_L1_FIRST_UNI = 0;
    static constexpr u32 AHAX_TLBI_L1_LAST_UNI = 139;
    static constexpr u32 AHAX_TLBI_L1_MULTI = (AHAX_TLBI_L1_LAST_UNI + 1);
    static constexpr u32 AHAX_TLBI_DEBUG_MULTI = (AHAX_TLBI_L1_MULTI + 1);
    static constexpr u32 AHAX_TLBI_DEBUG_UNI = (AHAX_TLBI_DEBUG_MULTI + 1);
    static constexpr u32 AHAX_TLBI_QB_UNI_UC = (AHAX_TLBI_DEBUG_UNI + 1);

    static constexpr u32 AHAX_LAST_TLBI_IN_USE = AHAX_TLBI_QB_UNI_UC;

    OurTLBs(Blackhole & bh) ;

    u8 phaseIndex() const ;
    u32 getOnPhase() const { return mOnPhase; }
    bool isPHASERReady() const { return mOnPhase == 140; }
    void shootPHASER(PhaserBolt::Cmd c, std::vector<s32> args) ;
    void firePHASER(PhaserBolt::Cmd c, std::vector<s32> args) ;  // non-blocking: write to L1 and return; poll onPhases()

    // ACCESS REAL HOST MEMORY (FOR INCOMING FROM T6s)
    LogBlockStg & getLogBlockStgHost(u32 tlbi) const ;
    LogBlockStg::CAR_TYPE & getLogBlockHost(u32 tlbi, u32 carnum) const ;

    ACacheBlockStg & getACacheBlockStgHost(u32 tlbi) const ;
    ACacheBlockStg::CAR_TYPE & getACacheBlockHost(u32 tlbi, u32 carnum) const ;

    // ACCESS FAKE MMAP'D ADDRS (TO R/W REMOTE T6s)
    char * getL1HostAddressForTLBI(u32 tlbi) ; //< host-mapped address of L1 addr 0 for T6 tlbi

    //    u32 getLogCarT6L1(u32 tlbi, u32 carnum) ;

    bool updateTransports(bool includeEWs) ;
    void updateLogBlocks(unsigned tlbi) ;

    void updateACacheBlocks(unsigned tlbi) ;
    void applyACacheBlock(ACacheBlockPayload& acbp, u32 tlbi) ;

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
    void writeToWords(u32 tlbi, u32 destByteAddr, u32 * words, u32 wordCount) ;
    void writeToWordsOrdered(u32 tlbi, u32 destByteAddr, u32 * words, u32 wordCount) ;
    void writePhaserBlock() ; //< mShadowPHASER to every T6, body first

    //    bool writeP4Atom(U16C gridAddress,const P4Atom atom) ;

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
      if (!all || tlbi > AHAX_TLBI_L1_LAST_UNI) return 0;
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
      u32 mEWTransportBlockStart;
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

      //Moved to HubValue: ZHostDecompressor mZHD; // everybody gets one, at least for now..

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
    static const u32 AHAX_TLB2M_COUNT = (AHAX_LAST_TLBI_IN_USE + 1);
    static const u32 AHAX_MMAP_SIZE = (AHAX_CONSTANT2M * AHAX_TLB2M_COUNT);

    // methods
    void * configureMulticastWindow(unsigned tlbi, u32 address, bool wc) ;
    void * configureL1Window(unsigned tlbi, U16CRange range, bool wc) ;
    void * configureWindow(unsigned tlbi, U16CRange range, u32 address, bool wc) ;
    void * configureDebugWindow(unsigned tlbi) ;
    void * configureDebugNoCOnly(U8C forNoC0) ;

    // data
    TLBInfo mTLBInfos[AHAX_TLB2M_COUNT];
    pinned_host_buffer_t mPinnedHostBuf; 
    u32 mDevChipNum;
    s32 mDevFD;
    Blackhole * mBlackholePtr;
    HostCommsMap mHostCommsMap;
    void * mMapAllT6;         //< start of ~140*2M addrs for host to R/W T6 (usually L1)
    size_t mT6HostBufferSize;   //< size of ~140*8K pinned host RAM for T6s to (R/)W 
    bool mDMABufferPretendDeleted;
    u64 mEWsShipped, mEWsReturned, mEWsCommitted;
    u32 mOnPhase;               // #TLBs matching mPhaseSeqnoToMatch
    u32 mUpdateOnPhaseCount;    // #calls since resetOnPhase
    AtomicLock mPhaseLock; // hold to read/modify mOnPhase or mOffTLBIs
    u32 mPhaseSeqnoToMatch;
    PhaserBlock mShadowPHASER;
  };
} // namespace MFM

