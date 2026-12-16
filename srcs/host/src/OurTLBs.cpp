// SPDX-License-Identifier: GPL-3.0-or-later
// OurTLBs: the TLB windows, word reads and writes through them, the
// pinned host RAM and the fleet reset.  The transports are in
// OurTLBsTransports.cpp, the PHASER in OurTLBsPhaser.cpp (OurTLBs.h).
#include <atomic>
#include "OurTLBs.h"
#include <cstring>
#include "TC.h"
#include "BHLog.h"
#include "PHASER.h"

#include <sys/ioctl.h>
#include <sys/mman.h>
#include <errno.h>
#include "Constants.h"
#include "DefinedConstants.h" // T6_ENTRY_*: the harts' start addresses
#include "HostUtils.h"
#include "ImageManager.h"
#include "HostBlock.h" // for HOST_COMMS_MAP_CHUNK_SIZE
#include "BlockCode.h"
#include "T6Grid.h"
#include "Blackhole.h"
#include "dev_mem_map.h" // for MEM_LOCAL_BASE


namespace MFM {

  OurTLBs::OurTLBs(Blackhole & bh)
    : mDevChipNum(U32_MAX)
    , mDevFD(-1)
    , mBlackholePtr(&bh)
    , mMapAllT6(0)
    , mT6HostBufferSize(0)
    , mDMABufferPretendDeleted(false)
    , mOnPhase(0)
    , mPhaseSeqnoToMatch(U32_MAX)
  {
    memset_s(mTLBInfos,0u,sizeof(mTLBInfos));
    memset_s(&mPinnedHostBuf,0u,sizeof(mPinnedHostBuf));
    // Set up mShadowPHASER to use as init for T6Image PHASER block
    mShadowPHASER.init();
    mShadowPHASER.payload().reinit(PhaserBolt::Cmd::HOLD_AT_BIRTH);
    mShadowPHASER.setCheck();      // the T6 checks every bolt's sum
  }

  ////////////////////////////////////////////////////////////////
  // PINNED HOST RAM (the T6s write their cars and acks into it)

  void OurTLBs::allocateHostRAM(size_t sizePerT6) {
    doHostRAMAllocation(sizePerT6);
    setHostMemoryBaseAddress();
  }

  void OurTLBs::doHostRAMAllocation(size_t sizePerT6) {
    size_t totalSize = sizePerT6 * TILE_COUNT;

    if (mDMABufferPretendDeleted) {
      // Just insist the current request is the same
      // as the pretend deleted one
      if (mT6HostBufferSize != sizePerT6)
        HOST_FATAL(UNSUPPORTED_OPERATION,
                   "Can't change size of host RAM per T6 (original %lu, now requested %lu)",
                   mT6HostBufferSize, sizePerT6);
      HTprintf("'Reallocated' host RAM buffer\n");
      mDMABufferPretendDeleted = false;
      return;
    }
    mT6HostBufferSize = sizePerT6;
    pinned_host_buffer_t* buf = &mPinnedHostBuf;

    if (mT6HostBufferSize == 0u || buf->size != 0u)
      HOST_FATAL(ILLEGAL_ARGUMENT,"WHY ARE WE HERE");

    const u32 PAGE_SIZE = 4096;
    buf->size = ((totalSize+PAGE_SIZE-1)/PAGE_SIZE) * PAGE_SIZE;
    HTprintf("Trying to allocate %lu [%lu = %u * %lu] for host RAM buffer for BH#%u\n",
             buf->size,
             totalSize,
             TILE_COUNT,
             mT6HostBufferSize,
             mDevChipNum);

    // A DMA allocation (tt-kmd ALLOCATE_DMA_BUF): works for any size up
    // to the DMA buffer limit, subject to host memory fragmentation.
    // (Pinning a regular or a huge-page mmap came first, #if 0'd out:
    // "Let's just jump to the last one which is the one that works for
    // me"; removed 2026-12-11, see git history.)
    void* memory;
    HTprintf("(DMA) Trying DMA allocation\n");
    {
      struct tenstorrent_allocate_dma_buf dma_req;
      memset_s(&dma_req, 0, sizeof(dma_req));
      dma_req.in.requested_size = buf->size;
      dma_req.in.flags = TENSTORRENT_ALLOCATE_DMA_BUF_NOC_DMA;
      if (ioctl(mDevFD, TENSTORRENT_IOCTL_ALLOCATE_DMA_BUF, &dma_req) >= 0) {
        HTprintf("(DMA) MMAP for %lu\n",buf->size);
        memory = mmap(NULL, buf->size, PROT_READ | PROT_WRITE, MAP_SHARED, mDevFD, dma_req.out.mapping_offset);
        if (memory != MAP_FAILED) {
          buf->host_ptr = memory;
          buf->noc_addr = dma_req.out.noc_address;
          HTprintf("(DMA) MMAP got %lu at hp %p..%p \n",
                    buf->size,
                    (char*)memory,
                    ((char*)memory)+buf->size);
          *(char*)memory = 'Z';
          HTprintf("(DMA) MMAP TEST wrote Z got '%c' at %p\n",
                   *(char*)buf->host_ptr, buf->host_ptr);

          return;
        }
      }
    }

    HOST_FATAL(UNSUPPORTED_OPERATION,"PIN FAILED");
  }

  void OurTLBs::deallocateHostRAM() {
    if (mDMABufferPretendDeleted)
      HOST_FATAL(ILLEGAL_STATE,"DMA buffer already deleted");

    LOGprintf(mDevChipNum,"(DMA) Trying to (pretend) free DMA allocation\n");
    // tt-kmd cannot free a DMA buffer (ioctl_free_dma_buf returns
    // -EINVAL: "unsupported until I figure out how to block freeing as
    // long as a mapping exists"); it goes when the device file closes.
    // So only pretend, and remember that we did: a later allocation of
    // the same size reuses it, and closing the chip clears the flag
    // (stopPretendingHostRAMisDeallocated).
    mDMABufferPretendDeleted = true;
  }

  void OurTLBs::stopPretendingHostRAMisDeallocated() {
    if (mDMABufferPretendDeleted) {
      mDMABufferPretendDeleted = false;
      mPinnedHostBuf.size = 0u; // finally record the allocation gone
    }
  }

  LogBlockStg & OurTLBs::getLogBlockStgHost(u32 tlbi) const {
    void * t6blockbase = mHostCommsMap.getHostBlockAddress(tlbi, BlockCode::BC_LOGBLOCK);
    MFM_API_ASSERT_NONNULL(t6blockbase);
    return *(LogBlockStg*) t6blockbase;
  }
  LogBlockStg::CAR_TYPE & OurTLBs::getLogBlockHost(u32 tlbi, u32 carnum) const {
    LogBlockStg & lbs = getLogBlockStgHost(tlbi);
    return lbs.getTC(carnum);
  }

  ACacheBlockStg & OurTLBs::getACacheBlockStgHost(u32 tlbi) const {
    void * t6blockbase = mHostCommsMap.getHostBlockAddress(tlbi, BlockCode::BC_ACACHEBLOCK);
    MFM_API_ASSERT_NONNULL(t6blockbase);
    return *(ACacheBlockStg*) t6blockbase;
  }
  ACacheBlockStg::CAR_TYPE & OurTLBs::getACacheBlockHost(u32 tlbi, u32 carnum) const {
    ACacheBlockStg & acbs = getACacheBlockStgHost(tlbi);
    return acbs.getTC(carnum);
  }

  ////////////////////////////////////////////////////////////////
  // THE TLB WINDOWS

  char * OurTLBs::getL1HostAddressForTLBI(u32 tlbi) {
    MFM_API_ASSERT(tlbi <= TLBI_LAST_TILE,ILLEGAL_ARGUMENT);
    MFM_API_ASSERT_NONNULL(mMapAllT6);
    return ((char*)mMapAllT6) + tlbi*TLB_WINDOW_SIZE;
  }

  void OurTLBs::allocateTLBs() {

    // allocate our 2MB tlbs
    for (u32 i = 0; i < TLB_COUNT; ++i) {

      struct tenstorrent_allocate_tlb tlbio;
      tlbio.in.size = TLB_WINDOW_SIZE;
      s32 ret = ioctl(mDevFD, TENSTORRENT_IOCTL_ALLOCATE_TLB, &tlbio);
      if (ret < 0) {
        perror("allocate TLB failed");
        ASSERT(ret >= 0);
      }
      mTLBInfos[i].mAllocOut = tlbio.out;
    }
  }

  void OurTLBs::deallocateTLBs() {

    // free the 2MB tlbs
    for (u32 i = 0; i < TLB_COUNT; ++i) {

      struct tenstorrent_free_tlb tlbio;
      tlbio.in.id = mTLBInfos[i].mAllocOut.id;
      s32 ret = ioctl(mDevFD, TENSTORRENT_IOCTL_FREE_TLB, &tlbio);
      if (ret < 0) {
        perror("free TLB failed");
        ASSERT(ret >= 0);
      }
    }
    memset_s(mTLBInfos,0u,sizeof(mTLBInfos));
  }

  void OurTLBs::configureTLBs() {
    // get addrs to cover all our T6 L1(-and-debug)-mapping needs
    mMapAllT6 = mmap(NULL, MMAP_SIZE, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    ASSERT(mMapAllT6 != MAP_FAILED);
    LOGprintf(mDevChipNum,"MMAP FOR T6 L1 AT %p .. %p\n", mMapAllT6, MMAP_SIZE + (char*) mMapAllT6);

    // one write-combining L1 window per tile
    for (u32 i = TLBI_FIRST_TILE; i <= TLBI_LAST_TILE; ++i) {
      U16C nocc = U16C::makeNoCCoordFromTLBI(i);
      U16CRange r;
      r.init(nocc);             // defaults to nocc<nocc+(1,1)
      configureL1Window(i,r, /*wc =*/ true);
    }

    // then the shared ones
    {
      void * ptr = configureMulticastWindow(TLBI_L1_MULTICAST, 0x0, /*wc=*/ true);
      LOGprintf(mDevChipNum,"L1MULTI %u mapped at %p\n",TLBI_L1_MULTICAST,ptr);
    }
    {
      void * ptr = configureMulticastWindow(TLBI_DEBUG_MULTICAST, 0xFFB12000, false);
      LOGprintf(mDevChipNum,"DEBUGMULTI %u mapped at %p\n",TLBI_DEBUG_MULTICAST,ptr);
    }
    {
      // 2M window with range to be set per-use, addressing
      // [RISCV_DEBUG_REGS_START_ADDR..RISCV_DEBUG_REGS_START_ADDR+2M)
      void * ptr = configureDebugWindow(TLBI_DEBUG_UNICAST);
      LOGprintf(mDevChipNum,"DEBUGUNI %u mapped at %p\n",TLBI_DEBUG_UNICAST,ptr);
    }
  }

  void OurTLBs::unconfigureTLBs() {
    // release the TLB map
    s32 ret = munmap(mMapAllT6, MMAP_SIZE);
    ASSERT(ret==0);

    // We believe there is nothing actually to do to 'unconfigure' the indiv TLBs?
  }

  void * OurTLBs::configureMulticastWindow(u32 tlbi, u32 address, bool wc) {
    return configureWindow(tlbi, {{1,2},{16+1,11+1}}, address, wc);
  }

  void * OurTLBs::configureL1Window(u32 tlbi, U16CRange range, bool wc) {
    return configureWindow(tlbi, range, 0u, wc);
  }

  void * OurTLBs::configureDebugWindow(u32 tlbi) {
    U16CRange range;
    range.init({0,0},{1,1});
    return configureWindow(tlbi, range, RISCV_DEBUG_REGS_START_ADDR, false);
  }

  OurTLBs::TLBInfo & OurTLBs::getTLBInfo(u32 tlbi) {
    MFM_API_ASSERT(tlbi < TLB_COUNT, ARRAY_INDEX_OUT_OF_BOUNDS);
    return mTLBInfos[tlbi];
  }

  void OurTLBs::TLBInfo::setDeployedImage(const T6Image & img) {
    mDeployedImage = &img;
    mCarsOutMask = 0u;  // new image: no cars are out
    {
      ImageBlockAddr * ibap = img.getImageBlockAddrForBlockCodeIfAny(BlockCode::BC_T6GRID);
      if (ibap && ibap->isValid()) {
        mT6GridStart = ibap->getBlockAddr();
      } else {
        mT6GridStart = 0u;
      }
    }
    {
      ImageBlockAddr * ibap = img.getImageBlockAddrForBlockCodeIfAny(BlockCode::BC_LOGBLOCK);
      if (ibap && ibap->isValid()) {
        mLogTransportBlockStart = ibap->getBlockAddr();
      } else {
        mLogTransportBlockStart = 0u;
      }
    }
    {
      ImageBlockAddr * ibap = img.getImageBlockAddrForBlockCodeIfAny(BlockCode::BC_ACACHEBLOCK);
      if (ibap && ibap->isValid()) {
        mACacheTransportBlockStart = ibap->getBlockAddr();
      } else {
        mACacheTransportBlockStart = 0u;
      }
    }
  }

  void * OurTLBs::configureDebugNoCOnly(U8C noc0) {
    const bool ismulti = false;
    const bool wc = false;
    const u32 address = RISCV_DEBUG_REGS_START_ADDR;
    const u32 tlbi = TLBI_DEBUG_UNICAST;

    struct tenstorrent_configure_tlb confio;
    memset_s(&confio,0,sizeof(confio));
    struct tenstorrent_configure_tlb_in & cfin = confio.in;

    cfin.id = mTLBInfos[tlbi].mAllocOut.id;
    mTLBInfos[tlbi].mRemoteBaseAddress = address;
    struct tenstorrent_noc_tlb_config & cfnoc = cfin.config;
    cfnoc.addr = address&~TLB_WINDOW_MASK; // window base address (rounded down to 2M)
    cfnoc.x_end = noc0.x;
    cfnoc.y_end = noc0.y;
    cfnoc.x_start = noc0.x;
    cfnoc.y_start = noc0.y;
    cfnoc.noc = 0u;
    cfnoc.mcast = ismulti;
    // ordering, linked and static_vc left 0 (as in configureWindow)
    bool configured = (ioctl(mDevFD,TENSTORRENT_IOCTL_CONFIGURE_TLB, &confio) >= 0);
    MFM_API_ASSERT(configured,ILLEGAL_STATE);

    // map window into our space
    u64 offset = wc ?
      mTLBInfos[tlbi].mAllocOut.mmap_offset_wc :
      mTLBInfos[tlbi].mAllocOut.mmap_offset_uc;
    void * ptr;
    if ((ptr = mmap((void*)(((char*) mMapAllT6) + tlbi*TLB_WINDOW_SIZE), TLB_WINDOW_SIZE,
                    PROT_READ | PROT_WRITE, MAP_SHARED | MAP_FIXED,
                    mDevFD, offset)) == MAP_FAILED)
      HOST_FATAL(OPERATION_FAILED,"MMAP FAIL");

    return ptr;
  }

  void * OurTLBs::configureWindow(u32 tlbi, U16CRange range, u32 address, bool wc) {
    ASSERT(range.area() > 0);
    u32 ismulti = range.area() > 1u;
    if (ismulti)
      LOGprintf(mDevChipNum,"CWD %d, %d (%d,%d) (%d,%d)\n",tlbi,ismulti,range.stop.x,range.stop.y,range.start.x,range.start.y);
    struct tenstorrent_configure_tlb confio;
    memset_s(&confio,0,sizeof(confio));
    struct tenstorrent_configure_tlb_in & cfin = confio.in;

    cfin.id = mTLBInfos[tlbi].mAllocOut.id;
    mTLBInfos[tlbi].mRemoteBaseAddress = address;
    struct tenstorrent_noc_tlb_config & cfnoc = cfin.config;
    cfnoc.addr = address&~TLB_WINDOW_MASK; // window base address (rounded down to 2M)
    cfnoc.x_end = range.stop.x-1;               // -1 for inclusive end coords
    cfnoc.y_end = range.stop.y-1;               //  ditto
    cfnoc.x_start = range.start.x;
    cfnoc.y_start = range.start.y;
    cfnoc.noc = 0u;
    cfnoc.mcast = ismulti;
    // ordering, linked and static_vc left 0: the kmd's defaults (what
    // ordering 0 means for posted writes is not known here)

    ASSERT(ioctl(mDevFD, TENSTORRENT_IOCTL_CONFIGURE_TLB, &confio) >= 0);

    // map window into our space
    u64 offset = wc ?
      mTLBInfos[tlbi].mAllocOut.mmap_offset_wc :
      mTLBInfos[tlbi].mAllocOut.mmap_offset_uc;
    void * ptr;
    if ((ptr = mmap((void*)(((char*) mMapAllT6) + tlbi*TLB_WINDOW_SIZE), TLB_WINDOW_SIZE,
                    PROT_READ | PROT_WRITE, MAP_SHARED | MAP_FIXED,
                    mDevFD, offset)) == MAP_FAILED)
      HOST_FATAL(OPERATION_FAILED,"MMAP FAIL");

    return ptr;
  }

  ////////////////////////////////////////////////////////////////
  // WORD WRITES AND READS THROUGH THE WINDOWS

  // Like writeToWords, but the packet only becomes "complete" (header ==
  // footer, and ankle) after everything else has been issued.  Payload and
  // ankle words go first, then a store fence (the windows are write
  // combining: the CPU may evict its buffers in any order; the fence makes
  // the payload leave first, and PCIe keeps posted writes in order), then
  // the footer and the header.  Header and footer may land in either order:
  // neither alone looks complete.  Without this the hub could see header ==
  // footer and reuse the car while payload words (flags 0, len 0) were still
  // in flight and landed in the middle of its next fill.  (The first version,
  // 4573687, also did two readbacks; seam17 ran clean with those.)
  void OurTLBs::writeToWordsOrdered(u32 tlbi, u32 destAddr, u32 * words, u32 wordCount) {
    if (wordCount < 3u) {
      writeToWords(tlbi, destAddr, words, wordCount);
      return;
    }
    u32 * tlbBase = (u32*) ((char*) mMapAllT6 + tlbi*TLB_WINDOW_SIZE);
    u32 destOffsetWords = (destAddr&TLB_WINDOW_MASK)>>2u;
    volatile u32 * dst = (volatile u32 *) (tlbBase + destOffsetWords);
    for (u32 i = 1u; i + 1u < wordCount; ++i)
      dst[i] = words[i];
#if defined(__x86_64__) || defined(__i386__)
    __builtin_ia32_sfence();        // order the write-combining buffers
#endif
    std::atomic_thread_fence(std::memory_order_seq_cst);
    dst[wordCount - 1u] = words[wordCount - 1u];   // footer
    dst[0] = words[0];              // header: now it is complete
  }

  void OurTLBs::writeToWords(u32 tlbi, u32 destAddr, u32 * words, u32 wordCount) {
    u32 * tlbBase = (u32*) ((char*) mMapAllT6 + tlbi*TLB_WINDOW_SIZE);
    u32 * destTop = (u32*) (((u64) destAddr)&~((u64) TLB_WINDOW_MASK));
    u32 destOffsetWords = (destAddr&TLB_WINDOW_MASK)>>2u;
    if (destTop != (u32*) (((u64) mTLBInfos[tlbi].mRemoteBaseAddress)&~((u64) TLB_WINDOW_MASK)))
      HOST_FATAL(BAD_ALIGNMENT,
                 "TOP BIT MISMATCH FOR TLBI %d base %p top %p (from 0x%x, wanted 0x%x)\n",
                 tlbi,tlbBase,destTop,destAddr,destOffsetWords<<2u);
    for (u32 i = 0u; i < wordCount; ++i)
      *(volatile uint32_t*)(tlbBase + destOffsetWords + i) = words[i];
  }

  u32 OurTLBs::readHartStackAfterFail(U8C fromNoC0, u8 hartnum, StackBlock & sb, u32 atfailsp, u32 * optBaseAddrPtr) {
    /* Read hartnum@fromnoc0's stack into sb, such that
       - caller clears sb if desired before call. then
       - the stack bottom (highest address) is prepended to sb first,
       - succeeding words (decreasing addresses) are then prepended in
         order,
       - until the value at 'atfailsp' has been prepended, or until 1KB of fastRAM
         noc has been prepended, whichever comes first,

       and finally return the number of words prepended.
    */
    static constexpr u32 FASTRAM_SLOWPATHS[] = {
      0xffb1'4000,              // HARTNUM_B
      0xffb1'8000,              // HARTNUM_T0
      0xffb1'a000,              // HARTNUM_T1
      0xffb1'c000,              // HARTNUM_T2
      0xffb1'6000               // HARTNUM_NC
    };
    static constexpr u32 FASTRAM_SIZES[] = {
      0x2000,              // HARTNUM_B
      0x1000,              // HARTNUM_T0
      0x1000,              // HARTNUM_T1
      0x1000,              // HARTNUM_T2
      0x2000               // HARTNUM_NC
    };

    const u32 MAX_STACK_WORDS = 256;

    const u32 BOTTOM_EXTENSION = 8;
    const u32 mappedStackBottomAddr = FASTRAM_SLOWPATHS[hartnum] + FASTRAM_SIZES[hartnum] - BOTTOM_EXTENSION;
    const u32 fastramStackBottomAddr = MEM_LOCAL_BASE + FASTRAM_SIZES[hartnum] - BOTTOM_EXTENSION;

    BHTag tag(T6TADR,mDevChipNum,fromNoC0.x,fromNoC0.y);
    Eprintf("<<%s>> #%u (%u,%u) %s STACKBOT:0x%08x MAPSTACK:0x%08x\n",
            tag.to_string().c_str(),
            mDevChipNum,
            fromNoC0.x,fromNoC0.y,
            hartName(hartnum),
            fastramStackBottomAddr,
            mappedStackBottomAddr);

    u32 wordsRead;
    u32 fastaddr;
    for (wordsRead = 0; wordsRead < MAX_STACK_WORDS; ++wordsRead) {
      u32 bytesRead = wordsRead<<2;
      u32 mappedaddr = mappedStackBottomAddr - bytesRead;
      u32 data;
      fastaddr = fastramStackBottomAddr - bytesRead;
      debugReadWords(fromNoC0,mappedaddr,&data,1);
      sb.push_front(data);
      if (fastaddr < atfailsp - 32) break; // take some extra ?
    }
    if (optBaseAddrPtr) *optBaseAddrPtr = fastaddr;
    return wordsRead;
  }

  void OurTLBs::readPCSnapshots(U8C fromNoC0, u32 words[5]) {
    debugReadWords(fromNoC0,RISCV_DEBUG_B_PC_SNAPSHOT,&words[HARTNUM_B],1);
    debugReadWords(fromNoC0,RISCV_DEBUG_NC_PC_SNAPSHOT,&words[HARTNUM_NC],1);
    debugReadWords(fromNoC0,RISCV_DEBUG_T0_PC_SNAPSHOT,&words[HARTNUM_T0],1);
    debugReadWords(fromNoC0,RISCV_DEBUG_T1_PC_SNAPSHOT,&words[HARTNUM_T1],1);
    debugReadWords(fromNoC0,RISCV_DEBUG_T2_PC_SNAPSHOT,&words[HARTNUM_T2],1);
  }

  void OurTLBs::debugReadWords(U8C fromNoC0,u32 srcByteAddr, u32 * words, u32 wordCount) {
    const u32 mapBase = RISCV_DEBUG_REGS_START_ADDR & ~TLB_WINDOW_MASK;
    const u32 mapEnd = mapBase + TLB_WINDOW_SIZE;

    MFM_API_ASSERT(srcByteAddr >= mapBase, ILLEGAL_ARGUMENT);
    MFM_API_ASSERT(srcByteAddr + (wordCount<<2) < mapEnd, ILLEGAL_ARGUMENT);

    u32 srcOffsetWords = srcByteAddr & TLB_WINDOW_MASK;
    u8 * ptr = (u8*) configureDebugNoCOnly(fromNoC0);

    for (u32 i = 0u; i < wordCount; ++i) {
      words[i] = *(volatile uint32_t*)(ptr + srcOffsetWords + (i<<2u));
    }
  }

  void OurTLBs::readFromWords(u32 tlbi, u32 srcByteAddr, u32 * words, u32 wordCount) {
    MFM_API_ASSERT(srcByteAddr < TLB_WINDOW_SIZE &&
                   4*wordCount < TLB_WINDOW_SIZE &&
                   srcByteAddr + 4*wordCount <= TLB_WINDOW_SIZE, BAD_ADDRESS);
    char * tlbBase = ((char*) mMapAllT6 + tlbi*TLB_WINDOW_SIZE);
    u32 srcTop = srcByteAddr&~TLB_WINDOW_MASK;
    u32 srcOffsetWords = srcByteAddr&TLB_WINDOW_MASK;
    if (srcTop != 0u)
      LOGprintf(mDevChipNum,"IGNORING TOP BITS FOR TLBI %d base %p top 0x%x (from 0x%x, using 0x%x)\n",
             tlbi,tlbBase,srcTop,srcByteAddr,srcOffsetWords<<2u);
    for (u32 i = 0u; i < wordCount; ++i)
      words[i] = *(volatile uint32_t*)(tlbBase + srcOffsetWords + (i<<2u));
  }

  ////////////////////////////////////////////////////////////////
  // THE FLEET RESET

  void OurTLBs::resetTheFleet() {
    // Everybody into soft reset
    write32(TLBI_DEBUG_MULTICAST,
            RISCV_DEBUG_REG_SOFT_RESET_0,
            SOFT_RESET_ALL_RISCV);

    // Set everybody's per-hart starting addresses: _BUD.S's jump table
    // (DefinedConstants.h T6_ENTRY_*; NC at 0x20, past the 0x10..0x1F
    // hole that Blackhole ARC firmware 19.3.0+ writes into)
    const MFM::u32 data[][2] = {
      {RISCV_DEBUG_REG_TRISC0_RESET_PC, T6_ENTRY_T0},
      {RISCV_DEBUG_REG_TRISC1_RESET_PC, T6_ENTRY_T1},
      {RISCV_DEBUG_REG_TRISC2_RESET_PC, T6_ENTRY_T2},
      {RISCV_DEBUG_REG_NCRISC_RESET_PC, T6_ENTRY_NC},
      {RISCV_DEBUG_REG_TRISC_RESET_PC_OVERRIDE, 0x1|0x2|0x4}, // use custom start addrs for T0,T1,T2
      {RISCV_DEBUG_REG_NCRISC_RESET_PC_OVERRIDE, 0x1},        // use custom start addr for NCRISC
    };

    // (No readback: the L1 windows cannot reach the debug registers at
    // 0xffb1'0000+.)
    for (MFM::u32 i = 0u; i < sizeof(data)/sizeof(data[0]); ++i) {
      write32(TLBI_DEBUG_MULTICAST, data[i][0], data[i][1]);
    }
  }

}
