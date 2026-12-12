// SPDX-License-Identifier: GPL-3.0-or-later
#include <atomic>
#include "OurTLBs.h"
#include <cstring>
//#include "BaseCar.h"
#include "TC.h"
#include "BHLog.h"
#include "XMark.h"
#include "LiveAER.h" // live mAER tap in updateLogBlocks
#include "PHASER.h"

// use the source AHAX ?
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <errno.h>
#include "Constants.h"
#include "HostUtils.h"
//#include "EWControl.h"
#include "ImageManager.h"
#include "HostBlock.h" // for HOST_COMMS_MAP_CHUNK_SIZE
#include "BlockCode.h"
#include "T6Grid.h"
#include "QuietBox.h"
#include "Blackhole.h"
#include "ZHostDecompressor.h"
#include <ctype.h> // for isprint
#include "dev_mem_map.h" // for MEM_LOCAL_BASE


namespace MFM {

  OurTLBs::OurTLBs(Blackhole & bh)
    : mDevChipNum(U32_MAX)
    , mDevFD(-1)
    , mBlackholePtr(&bh)
    , mMapAllT6(0)
    , mT6HostBufferSize(0)
    , mDMABufferPretendDeleted(false)
    , mEWsShipped(0)
    , mEWsReturned(0)
    , mEWsCommitted(0)
    , mOnPhase(0)
    , mPhaseSeqnoToMatch(U32_MAX)
  {
    memset_s(mTLBInfos,0u,sizeof(mTLBInfos));
    memset_s(&mPinnedHostBuf,0u,sizeof(mPinnedHostBuf));
    // Set up mShadowPHASER to use as init for T6Image PHASER block
    mShadowPHASER.init();
    mShadowPHASER.payload().reinit(PhaserBolt::Cmd::HOLD_AT_BIRTH);
  }

  void OurTLBs::allocateHostRAM(size_t sizePerT6) {
    doHostRAMAllocation(sizePerT6);
    setHostMemoryBaseAddress();
  }

  void OurTLBs::doHostRAMAllocation(size_t sizePerT6) {
    size_t totalSize = sizePerT6 * (AHAX_TLBI_L1_LAST_UNI+1u);

    if (mDMABufferPretendDeleted) {
      // Just insist the current request is the same
      // as the pretend deleted one
      if (mT6HostBufferSize != sizePerT6)
        HOST_FATAL(UNSUPPORTED_OPERATION,
                   "Can't change size of host RAM per T6 (original %lu, now requested %lu)",
                   mT6HostBufferSize, sizePerT6);
      HTprintf("'Reallocated' host RAM buffer\n");
      //LOGprintf(mDevChipNum,"'Reallocated' host RAM buffer\n");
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
             (AHAX_TLBI_L1_LAST_UNI+1u),
             mT6HostBufferSize,
             mDevChipNum);

    void* memory;
#if 0 // Let's just jump to the last one which is the one that works for me
    
    // Try doing a regular allocation and pinning it.
    // This should work for 4 KiB allocations, or for any size if an IOMMU is present and enabled.
    memory = mmap(NULL, buf->size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    LOGprintf(mDevChipNum,"(REGULAR) mmap returned %p\n",memory);
    {
      struct tenstorrent_pin_pages_extended pin_req;
      memset_s(&pin_req, 0, sizeof(pin_req));
      LOGprintf(mDevChipNum,"BEF pin req in.os = %u, in.flags = %u\n",pin_req.in.output_size_bytes,pin_req.in.flags);
      pin_req.in.output_size_bytes = sizeof(pin_req.out);
      pin_req.in.flags = TENSTORRENT_PIN_PAGES_NOC_DMA | TENSTORRENT_PIN_PAGES_NOC_TOP_DOWN;
      pin_req.in.size = buf->size;
      LOGprintf(mDevChipNum,"AFT pin req in.os = %u, in.flags = %u\n",pin_req.in.output_size_bytes,pin_req.in.flags);
      if (memory != MAP_FAILED) {
        pin_req.in.virtual_address = (uint64_t)(uintptr_t)memory;
        LOGprintf(mDevChipNum,"(REGULAR) IOCTL on %u\n",mDevFD);
        if (ioctl(mDevFD, TENSTORRENT_IOCTL_PIN_PAGES, &pin_req) >= 0) {
          buf->host_ptr = memory;
          buf->noc_addr = pin_req.out.noc_address;
          return;
        }
        LOGprintf(mDevChipNum,"(REGULAR) IOCTL failed: %s\n",strerror(errno));
        munmap(memory, buf->size);
      }
      // Try doing a huge page allocation and pinning it.
      // This should work for any size configured as a huge page size.
      memory = mmap(NULL, buf->size,
                    PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS |
                    MAP_HUGETLB | (__builtin_ctzll(buf->size) << MAP_HUGE_SHIFT), -1, 0);
      if (memory == MAP_FAILED) 
        LOGprintf(mDevChipNum,"(HUGE) mmap failed: %s\n",strerror(errno));
      else {
        pin_req.in.virtual_address = (uint64_t)(uintptr_t)memory;
        LOGprintf(mDevChipNum,"(HUGE) IOCTL on %u\n",mDevFD);
        if (ioctl(mDevFD, TENSTORRENT_IOCTL_PIN_PAGES, &pin_req) >= 0) {
          buf->host_ptr = memory;
          buf->noc_addr = pin_req.out.noc_address;
          return;
        }
        LOGprintf(mDevChipNum,"(HUGE) IOCTL failed: %s\n",strerror(errno));
        munmap(memory, buf->size);
      }
    }
#endif
    
    HTprintf("(DMA) Trying DMA allocation\n");
    // Try doing a DMA allocation.
    // This should work for any size up to the DMA buffer size limit, subject to host memory fragmentation.
    {
      struct tenstorrent_allocate_dma_buf dma_req;
      memset_s(&dma_req, 0, sizeof(dma_req));
      dma_req.in.requested_size = buf->size;
      dma_req.in.flags = TENSTORRENT_ALLOCATE_DMA_BUF_NOC_DMA;
      //LOGprintf(mDevChipNum,"(DMA) IOCTL on %u\n",mDevFD);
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
        //LOGprintf(mDevChipNum,"(DMA) MMAP failed: %s\n",strerror(errno));
      } else {
        //LOGprintf(mDevChipNum,"(DMA) IOCTL failed: %s\n",strerror(errno));
      }
    }

    HOST_FATAL(UNSUPPORTED_OPERATION,"PIN FAILED");
  }

  void OurTLBs::deallocateHostRAM() {
    if (mDMABufferPretendDeleted)
      HOST_FATAL(ILLEGAL_STATE,"DMA buffer already deleted");

    LOGprintf(mDevChipNum,"(DMA) Trying to (pretend) free DMA allocation\n");
    // Free a DMA allocation.
    {
      // UMMMMMMMM. So there's not much input in the freeing DMA
      // department:
      //
      //   struct tenstorrent_free_dma_buf_in {
      //   };
      //
      // plus this passage from tt-kmd memory.c:
      //
      //      long ioctl_free_dma_buf(struct chardev_private *priv,
      //                            struct tenstorrent_free_dma_buf __user *arg)
      //    {
      //            // This is unsupported until I figure out how to block freeing as long
      //            // as a mapping exists. Otherwise the dma buffer is freed when the
      //            // struct file is destroyed, and that's safe because the mapping
      //            // refcounts the file.
      //            return -EINVAL;
      //
      // Now, do we really HAVE a struct file in this case? I guess
      // maybe we do.. ..assuming /dev/tenstorrent/X is the 'struct
      // file' in question. Do we really think it is? Let's pretend
      // yes. But still, HTF are we going to account for the DMA buf
      // still existing -- like unless the device is closed? We have
      // to maintain a secret flag or something saying whether we've
      // 'pretend deleted the dma mapping'? And only clear that flag
      // when we reach closed?

      mDMABufferPretendDeleted = true;
    }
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

  char * OurTLBs::getL1HostAddressForTLBI(u32 tlbi) {
    MFM_API_ASSERT(tlbi <= AHAX_TLBI_L1_LAST_UNI,ILLEGAL_ARGUMENT);
    MFM_API_ASSERT_NONNULL(mMapAllT6);
    const TLBInfo & info = getTLBInfo(tlbi);
    char * tlbistart = ((char*)mMapAllT6) + tlbi*AHAX_CONSTANT2M;
    return tlbistart;
  }

  void OurTLBs::allocateTLBs() {

    // allocate our 2MB tlbs
    for (unsigned i = 0; i < AHAX_TLB2M_COUNT; ++i) {

      struct tenstorrent_allocate_tlb tlbio;
      tlbio.in.size = AHAX_CONSTANT2M;
      s32 ret = ioctl(mDevFD, TENSTORRENT_IOCTL_ALLOCATE_TLB, &tlbio);
      if (ret < 0) {
        perror("allocate TLB failed");
        ASSERT(ret >= 0);
      }
      mTLBInfos[i].mAllocOut = tlbio.out;

      /*
      if (i < 2u || i >= AHAX_TLB2M_COUNT-2u)
        LOGprintf(mDevChipNum,"TLBALLOC id=%u uc=0x%lx wc=0x%lx\n",
               mTLBInfos[i].mAllocOut.id,
               mTLBInfos[i].mAllocOut.mmap_offset_uc,
               mTLBInfos[i].mAllocOut.mmap_offset_wc);
      */
    }
  }

  void OurTLBs::deallocateTLBs() {

    // free the 2MB tlbs
    for (unsigned i = 0; i < AHAX_TLB2M_COUNT; ++i) {

      struct tenstorrent_free_tlb tlbio;
      tlbio.in.id = mTLBInfos[i].mAllocOut.id;
      s32 ret = ioctl(mDevFD, TENSTORRENT_IOCTL_FREE_TLB, &tlbio);
      if (ret < 0) {
        perror("free TLB failed");
        ASSERT(ret >= 0);
      }

      /*
      if (i < 2u || i >= AHAX_TLB2M_COUNT-2u)
        LOGprintf(mChipNum,"TLBFREE id=%u uc=0x%lx wc=0x%lx\n",
               mTLBInfos[i].mAllocOut.id,
               mTLBInfos[i].mAllocOut.mmap_offset_uc,
               mTLBInfos[i].mAllocOut.mmap_offset_wc);
      */
    }
    memset_s(mTLBInfos,0u,sizeof(mTLBInfos));
  }  

  void OurTLBs::configureTLBs() {
    // get addrs to cover all our T6 L1(-and-debug)-mapping needs
    mMapAllT6 = mmap(NULL, AHAX_MMAP_SIZE, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    ASSERT(mMapAllT6 != MAP_FAILED);
    LOGprintf(mDevChipNum,"MMAP FOR T6 L1 AT %p .. %p\n", mMapAllT6, AHAX_MMAP_SIZE + (char*) mMapAllT6);

    // configure and map all but the last three to the fleet - L1 uni
    for (unsigned i = AHAX_TLBI_L1_FIRST_UNI; i <= AHAX_TLBI_L1_LAST_UNI; ++i) {
      U16C nocc = U16C::makeNoCCoordFromTLBI(i);
      U16CRange r;
      r.init(nocc);             // defaults to nocc<nocc+(1,1)

      // configure as T6/L1 access window
      void * ptr = configureL1Window(i,r, /*wc =*/ true);  // XXXX HAD BEEN IN EFFECT true ?

    }
  
    // map last four
    {
      void * ptr = configureMulticastWindow(AHAX_TLBI_L1_MULTI, 0x0, /*wc=*/ true);
      LOGprintf(mDevChipNum,"L1MULTI %u mapped at %p\n",AHAX_TLBI_L1_MULTI,ptr);
    }
    {
      void * ptr = configureMulticastWindow(AHAX_TLBI_DEBUG_MULTI, 0xFFB12000, false);
      LOGprintf(mDevChipNum,"DEBUGMULTI %u mapped at %p\n",AHAX_TLBI_DEBUG_MULTI,ptr);
    }
    {
      // 2M window with range to be set per-use, addressing
      // [RISCV_DEBUG_REGS_START_ADDR..RISCV_DEBUG_REGS_START_ADDR+2M)
      void * ptr = configureDebugWindow(AHAX_TLBI_DEBUG_UNI);
      LOGprintf(mDevChipNum,"DEBUGUNI %u mapped at %p\n",AHAX_TLBI_DEBUG_UNI,ptr);
    }
    {
      // 2M window with range to be set per-use, with UC uncombining
      // order and addressing L1 [0..2M), meant for the old host-side
      // cache writes (gone 2026-12-11); unused now, left for the
      // OurTLBs cleanup (OPEN_ISSUES 'CLEANUP CANDIDATES' 3)
      U16CRange r;
      r.init({0,0},{1,1});
      void * ptr = configureL1Window(AHAX_TLBI_QB_UNI_UC,r,/* wc = */ false);
      LOGprintf(mDevChipNum,"QB_UNI_UC %u mapped at %p\n",AHAX_TLBI_QB_UNI_UC,ptr);
    }
  }

  void OurTLBs::unconfigureTLBs() {
    // release the TLB map
    s32 ret = munmap(mMapAllT6, AHAX_MMAP_SIZE);
    ASSERT(ret==0);

    // We believe there is nothing actually to do to 'unconfigure' the indiv TLBs?
  }  

  /*
  bool OurTLBs::writeP4Atom(U16C gridAddress,const P4Atom atom) {
    u32 bhchipNeeded;
    u32 tlbiTarget;
    U16C t6gridAddr;
    if (!T6Grid::mapGridAddress(gridAddress,bhchipNeeded,t6gridAddr))
      return false;
    FAIL(INCOMPLETE_CODE);
    return false;
  }
  */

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
    u32 * tlbBase = (u32*) ((char*) mMapAllT6 + tlbi*AHAX_CONSTANT2M);
    u32 destOffsetWords = (destAddr&AHAX_CONSTANT2M_MASK)>>2u;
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
    u32 * tlbBase = (u32*) ((char*) mMapAllT6 + tlbi*AHAX_CONSTANT2M);
    u32 * destTop = (u32*) (((u64) destAddr)&~((u64) AHAX_CONSTANT2M_MASK));
    u32 destOffsetWords = (destAddr&AHAX_CONSTANT2M_MASK)>>2u;
    if (destTop != (u32*) (((u64) mTLBInfos[tlbi].mRemoteBaseAddress)&~((u64) AHAX_CONSTANT2M_MASK)))
      HOST_FATAL(BAD_ALIGNMENT,
                 "TOP BIT MISMATCH FOR TLBI %d base %p top %p (from 0x%x, wanted 0x%x)\n",
                 tlbi,tlbBase,destTop,destAddr,destOffsetWords<<2u);
    for (u32 i = 0u; i < wordCount; ++i) {
      if (false && (i < 10u || i >= wordCount - 10u))
        LOGprintf(mDevChipNum,"WT %d/%d %p/0x%08x = 0x%08x\n",
               tlbi,i,
               (volatile uint32_t*)(tlbBase + destOffsetWords + i),
               destAddr+4u*i,
               words[i]);
      u32 ow = destOffsetWords+i;
      if (false && ow >= 0 && ow <= 8)
        Eprintf("(%u) da:%x+%dw WRITONG 0x%08x to 0x%x\n",
                tlbi, destAddr, wordCount, words[i], ow<<2);

      *(volatile uint32_t*)(tlbBase + destOffsetWords + i) = words[i];
    }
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
    const u32 STACK_CANARY_VALUE =  STACK_CANARY;  // see cross/src/_BUD.S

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
    const u32 mapBase = RISCV_DEBUG_REGS_START_ADDR & ~AHAX_CONSTANT2M_MASK;
    const u32 mapEnd = mapBase + AHAX_CONSTANT2M;

    MFM_API_ASSERT(srcByteAddr >= mapBase, ILLEGAL_ARGUMENT);
    MFM_API_ASSERT(srcByteAddr + (wordCount<<2) < mapEnd, ILLEGAL_ARGUMENT);

    u32 srcOffsetWords = srcByteAddr & AHAX_CONSTANT2M_MASK;
    u8 * ptr = (u8*) configureDebugNoCOnly(fromNoC0);

    for (u32 i = 0u; i < wordCount; ++i) {
      words[i] = *(volatile uint32_t*)(ptr + srcOffsetWords + (i<<2u));
    }
  }

  void OurTLBs::readFromWords(u32 tlbi, u32 srcByteAddr, u32 * words, u32 wordCount) {
    MFM_API_ASSERT(srcByteAddr < AHAX_CONSTANT2M &&
                   4*wordCount < AHAX_CONSTANT2M &&
                   srcByteAddr + 4*wordCount <= AHAX_CONSTANT2M, BAD_ADDRESS);
    char * tlbBase = ((char*) mMapAllT6 + tlbi*AHAX_CONSTANT2M);
    u32 srcTop = srcByteAddr&~AHAX_CONSTANT2M_MASK;
    u32 srcOffsetWords = srcByteAddr&AHAX_CONSTANT2M_MASK;
    if (srcTop != 0u)
      LOGprintf(mDevChipNum,"IGNORING TOP BITS FOR TLBI %d base %p top 0x%x (from 0x%x, using 0x%x)\n",
             tlbi,tlbBase,srcTop,srcByteAddr,srcOffsetWords<<2u);
    for (u32 i = 0u; i < wordCount; ++i) {
      words[i] = *(volatile uint32_t*)(tlbBase + srcOffsetWords + (i<<2u));
      if (false) {
        if (i < 20u || i >= wordCount - 20u)
          LOGprintf(mDevChipNum,"RF %d %p = 0x%08x (%d)\n",
                 i,(volatile uint32_t*)(tlbBase + srcOffsetWords + (i<<2u)),words[i],tlbi);
      }
    }
  }
  
  void * OurTLBs::configureMulticastWindow(u32 tlbi, u32 address, bool wc) {
    return configureWindow(tlbi, {{1,2},{16+1,11+1}}, address, wc);
    //return configureWindow(tlbi, {{1,2},{1,11}}, address, wc);
  }

  void * OurTLBs::configureL1Window(u32 tlbi, U16CRange range, bool wc) {
    return configureWindow(tlbi, range, 0u, wc);
  }

  void * OurTLBs::configureDebugWindow(u32 tlbi) {
    U16CRange range;
    range.init({0,0},{1,1});
    return configureWindow(tlbi, range, RISCV_DEBUG_REGS_START_ADDR, false);
  }
#if 0
  void * OurTLBs::reconfigureDebugWindow(u32 tlbi, U8C forNoC0) {
    U16CRange range;
    range.start = forNoC0;
    range.end = forNoC0+{1,1};
    return configureWindow(tlbi, range, RISCV_DEBUG_REGS_START_ADDR, false);
  }
#endif
  
  OurTLBs::TLBInfo & OurTLBs::getTLBInfo(u32 tlbi) {
    MFM_API_ASSERT(tlbi < AHAX_TLB2M_COUNT, ARRAY_INDEX_OUT_OF_BOUNDS);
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
#if 0
    {
      ImageBlockAddr * ibap = img.getImageBlockAddrForBlockCodeIfAny(BlockCode::BC_EWCARS);
      if (ibap && ibap->isValid()) {
        mEWTransportBlockStart = ibap->getBlockAddr();
      } else {
        mEWTransportBlockStart = 0u;
      }
    }
#endif
  }
  
  void * OurTLBs::configureDebugNoCOnly(U8C noc0) {
    const bool ismulti = false;
    const bool wc = false;
    const u32 address = RISCV_DEBUG_REGS_START_ADDR;
    const u32 tlbi = AHAX_TLBI_DEBUG_UNI;

    struct tenstorrent_configure_tlb confio;
    memset_s(&confio,0,sizeof(confio));
    struct tenstorrent_configure_tlb_in & cfin = confio.in;
    struct tenstorrent_configure_tlb_out & cfout = confio.out;

    cfin.id = mTLBInfos[tlbi].mAllocOut.id;
    mTLBInfos[tlbi].mRemoteBaseAddress = address;
    struct tenstorrent_noc_tlb_config & cfnoc = cfin.config;
    cfnoc.addr = address&~AHAX_CONSTANT2M_MASK; // window base address (rounded down to 2M)
    cfnoc.x_end = noc0.x;
    cfnoc.y_end = noc0.y;
    cfnoc.x_start = noc0.x;
    cfnoc.y_start = noc0.y;
    cfnoc.noc = 0u;
    cfnoc.mcast = ismulti;
    // cfnoc.ordering = 0u; // ??? 1 == strict? 0 == relaxed?
    // cfnoc.linked
    // cfnoc.static_vc
    bool configured = (ioctl(mDevFD,TENSTORRENT_IOCTL_CONFIGURE_TLB, &confio) >= 0);
    MFM_API_ASSERT(configured,ILLEGAL_STATE);

    // map window into our space
    u64 offset = wc ?
      mTLBInfos[tlbi].mAllocOut.mmap_offset_wc :
      mTLBInfos[tlbi].mAllocOut.mmap_offset_uc;
    void * ptr;
    if ((ptr = mmap((void*)(((char*) mMapAllT6) + tlbi*AHAX_CONSTANT2M), AHAX_CONSTANT2M,
                    PROT_READ | PROT_WRITE, MAP_SHARED | MAP_FIXED,
                    mDevFD, offset)) == MAP_FAILED)
      HOST_FATAL(OPERATION_FAILED,"MMAP FAIL");

    return ptr;
  }

  void * OurTLBs::configureWindow(u32 tlbi, U16CRange range, u32 address, bool wc) {
    ASSERT(range.area() > 0);
    unsigned ismulti = range.area() > 1u;
    if (ismulti)
      LOGprintf(mDevChipNum,"CWD %d, %d (%d,%d) (%d,%d)\n",tlbi,ismulti,range.stop.x,range.stop.y,range.start.x,range.start.y);
    struct tenstorrent_configure_tlb confio;
    memset_s(&confio,0,sizeof(confio));
    struct tenstorrent_configure_tlb_in & cfin = confio.in;
    struct tenstorrent_configure_tlb_out & cfout = confio.out;

    cfin.id = mTLBInfos[tlbi].mAllocOut.id;
    mTLBInfos[tlbi].mRemoteBaseAddress = address;
    struct tenstorrent_noc_tlb_config & cfnoc = cfin.config;
    cfnoc.addr = address&~AHAX_CONSTANT2M_MASK; // window starting address in (x,y) space?
    cfnoc.x_end = range.stop.x-1;               // -1 for inclusive end coords
    cfnoc.y_end = range.stop.y-1;               //  ditto
    cfnoc.x_start = range.start.x; // need start and end for unicast?
    cfnoc.y_start = range.start.y;
    cfnoc.noc = 0u;
    cfnoc.mcast = ismulti;
    // cfnoc.ordering = 0u; // ??? 1 == strict? 0 == relaxed?
    // cfnoc.linked
    // cfnoc.static_vc
    
    ASSERT(ioctl(mDevFD, TENSTORRENT_IOCTL_CONFIGURE_TLB, &confio) >= 0);

    // map window into our space
    u64 offset = wc ?
      mTLBInfos[tlbi].mAllocOut.mmap_offset_wc :
      mTLBInfos[tlbi].mAllocOut.mmap_offset_uc;
    void * ptr;
    if ((ptr = mmap((void*)(((char*) mMapAllT6) + tlbi*AHAX_CONSTANT2M), AHAX_CONSTANT2M,
                    PROT_READ | PROT_WRITE, MAP_SHARED | MAP_FIXED,
                    mDevFD, offset)) == MAP_FAILED)
      HOST_FATAL(OPERATION_FAILED,"MMAP FAIL");

    return ptr;
  }

  void OurTLBs::updateLogBlocks(unsigned tlbi) {
    HostCommsMap & hcm = mHostCommsMap;

    if (tlbi == 15) EACH(1'000'000,HTprintf("upLBK15 %u\n",__EACHNUM__));

    TLBInfo & tin = getTLBInfo(tlbi);
    const T6Image * image = tin.getDeployedImageIfAny();

    if (!image || tin.mLogTransportBlockStart == 0) { // no image? no log block? 
      HTprintf("BH%u NOLOGBLOCK? tlbi=%u\n",mDevChipNum,tlbi);
      return;
    }

    BHLog & bhl = BHLog::getTheBHLog();

    LogBlockStg & stg = getLogBlockStgHost(tlbi);
    if (false)
      EACH(100'000,
           HTprintf("BH%u %p LOGPERT6 T%u %p (0x%x)@%u\n",
                    mDevChipNum, this, tlbi, &stg, tin.mLogTransportBlockStart, __EACHNUM__));

    for (u32 tries = 0u; tries < LogBlockStg::CAR_COUNT; ++tries) {
      u32 car = tin.getLogBlockIndex();
      LogBlockStg::CAR_TYPE & lc = stg.getTC(car);
      TCMarker cs = lc.getHeader();

      U16C addr = U16C::makeNoCCoordFromTLBI(tlbi);
      if (!lc.isComplete() || lc.getTCState() != TCState::INBOUND_DEPARTED)
        break;
      else {
        /*if (tlbi == 15) HTprintf("upLBK15COMPL\n");
          else*/ EACH(1'000'000,HTprintf("upLBKTK (%u,%u) COMPL\n",addr.x,addr.y));

        if (false) HTprintf("BH%u tlbi %u LOGCR car%u %p\n", mDevChipNum, tlbi, car, &lc);
        TCMarker cs = lc.getHeader();
        LogBlockPayload & lb = lc.payload();

        if (false) HTprintf("LOGCS %u %p\n", *(u32*)(&cs), &lb);

        if (true /*cs.mCarType == CarType::STANDARD*/ ) {
          
          BHTag tag(TagType::T6TADR,mDevChipNum,addr.x,addr.y);

          if (false) {
            static constexpr u32 BUF_SIZ = 1000;
            char buf[BUF_SIZ];
            char * ptr = &buf[0];
            for (u32 i = 0; i < lb.mDataUsed; ++i) {
              if (i%10 == 0) ptr += sprintf(ptr,"\n");
              u8 ch = lb.mData[i];
              ptr += sprintf(ptr,"%3d:%02x%c",i,ch,
                             isprint(ch)?ch:'_');

            }

            HTprintf("BH%u INBOUND TRAFFIC FROM T%d car%u (%d,%d) %d bytes:%s\n",
                     mDevChipNum, tlbi, car, addr.x, addr.y, lb.mDataUsed,buf);
          }

          EACH(1,KTprintf(tag,"LOGBLK%u\n",__EACHNUM__));
          {                     // deal with the passengers
            membuf ibuf((char*) lb.mData, lb.mDataUsed);

            std::istream is(&ibuf);
            std::ofstream log = getOStreamLogForKey(tag);
            XMark xm(log);
            /*if (tlbi == 15) HTprintf("upLBK15PARS\n");
              else*/ EACH(1'000'000,HTprintf("upLBKTK (%u,%u) PARS\n",addr.x,addr.y));
            U8C noc = U8C::makeNoCCoordFromTLBI(tlbi);
            while (xm.parseFromIStream(is,noc,mDevChipNum,lb.mTicksBase)) {
              LiveAER::get().noteMark(mDevChipNum, noc.x, noc.y,
                                      xm.mTickStamp, xm.mMsg); //< live mAER
              xm.formatToOStream();
            }
          }
        }
          
        lc.reset();           // clean the car 
        lc.openTC();          // set state open
        lb.init();            // init the payload
        lc.closeTC(lb.getCurrentPayloadSize());
        lc.setDepartingTC(TCState::OUTBOUND_DEPARTED);
        { // APPARENTLY IT'S TIME TO ACTUALLY SHIP THIS MOFO
          u32 destByteAddr = tin.mLogTransportBlockStart + car * sizeof(lc);
          u32 wordcount = lc.currentTCSize() >> 2;
          writeToWords(tlbi, destByteAddr, (u32*) &lc, wordcount); 
          if (false)
            HTprintf("BH%u RETURNING EMPTY TO T%d car%u 0x%08x @ (%d,%d)\n",
                     mDevChipNum,
                     tlbi,
                     car,
                     destByteAddr,
                     addr.x, addr.y);
        } 
      }
      tin.advanceLogBlockIndex(); // check next car
    }
  }

  void OurTLBs::applyACacheBlock(ACacheBlockPayload & acb, u32 tlbi) {
    U16C addr = U16C::makeNoCCoordFromTLBI(tlbi);
    BHTag tag(TagType::T6TADR,mDevChipNum,addr.x,addr.y);
    u32 len = acb.getCurrentLength();
    EACH(100,KTprintf(tag,"applyACacheBlock %luB\n",len));
    TLBInfo & tinfo = getTLBInfo(tlbi);
    /*
    if (false && len > 0) {
      KTprintf(tag,"ACB@H 0x%x+%d %p\n",
               acb.getCurrentFlags(),
               len,
               &tinfo.mZHD
               );
    }
    */

  }

  void OurTLBs::updateACacheBlocks(unsigned tlbi) {
    HostCommsMap & hcm = mHostCommsMap;

    TLBInfo & tin = getTLBInfo(tlbi);
    const T6Image * image = tin.getDeployedImageIfAny();

    if (!image || tin.mACacheTransportBlockStart == 0) { // no image? no log block? 
      if (false) HTprintf("BH%u NOACACHEBLOCK? tlbi=%u\n",mDevChipNum,tlbi);
      return;
    }

    ACacheBlockStg & stg = getACacheBlockStgHost(tlbi);

    if (tlbi == 15) EACH(1'000'000,HTprintf("upACB15\n"));

    MFM_API_ASSERT_NONNULL(mBlackholePtr);
    Blackhole & bh = *mBlackholePtr;
    CodeManager & cm = bh.getCodeManager();
    CodeManager::HubValue & hv = cm.getHubValue(tlbi);
    ZHostDecompressor & zhd = hv.mZHD;
    ZHostDecompressor::PRB & prbi = zhd.mACBI;
    ZHostDecompressor::PRB & prbo = zhd.mACBO;

    // Forward new ACBs to ZHD, in order
    for (u32 tries = 0u; tries < ACacheBlockStg::CAR_COUNT; ++tries) {
      u32 car = tin.getACacheBlockIndex();
      ACacheBlockStg::CAR_TYPE & ac = stg.getTC(car);

      U16C addr = U16C::makeNoCCoordFromTLBI(tlbi);
      if (!ac.isComplete() || ac.getTCState() != TCState::INBOUND_DEPARTED) {
        if (tlbi == 15)
          EACH(1'000'000,HTprintf("upACB16 %u %u=?%u crdx%u %p\n",
                                ac.isComplete(),
                                ac.getTCState(),
                                TCState::INBOUND_DEPARTED,
                                car, &ac));
        break;
      }

      TCMarker cs = ac.getHeader();
      ACacheBlockPayload & acb = ac.payload();

      tin.mACBPacketsReceived++;
      if (false)
        HTprintf("applying %u ACB%u (%luB) from T%u\n",
                 tin.mACBPacketsReceived, car,acb.getCurrentLength(),tlbi);
      if (!prbi.add(ZHostDecompressor::CarACB(car,&ac)))
        break;

      tin.mCarsOutMask |= (1u << car);
      tin.advanceACacheBlockIndex(); // check next car
    }

    // RETURN ANY CARS BACK FROM ZHD
    {
      ZHostDecompressor::CarACB buf;
      while (prbo.remove(buf)) {
        u32 car = buf.first;
        MFM_API_ASSERT_NONNULL(buf.second);
        ACacheBlockStg::CAR_TYPE & oc = *buf.second;
        ACacheBlockPayload & ocp = oc.payload();

        // A return for a car the hub already has back would zero the
        // length of a car being filled.  Refuse it and say so.
        if (!(tin.mCarsOutMask & (1u << car))) {
          ++tin.mDupReturns;
          HTprintf("DUPRET tlbi%u car%u (%u so far)\n",
                   tlbi, car, tin.mDupReturns);
          continue;
        }
        tin.mCarsOutMask &= ~(1u << car);

        oc.reset();           // clean the car 
        oc.openTC();          // set state open
        ocp.init();           // init the payload
        zhd.stampFeedback(ocp); // restart request + where we stand; still empty
        oc.closeTC(ocp.getCurrentPayloadSize());
        oc.setDepartingTC(TCState::OUTBOUND_DEPARTED);

        { // APPARENTLY IT'S TIME TO ACTUALLY SHIP THIS MOFO
          U16C addr = U16C::makeNoCCoordFromTLBI(tlbi);
          u32 destByteAddr = tin.mACacheTransportBlockStart + car * sizeof(oc);
          u32 wordcount = oc.currentTCSize() >> 2;

          {
            BHTag tag(TagType::T6TADR,mDevChipNum,addr.x,addr.y);
            u32 len = ocp.getCurrentLength();
            TLBInfo & tinfo = getTLBInfo(tlbi);
            if (false)
              KTprintf(tag,"ACB@H<>S %p+%x 0x%08x\n",
                       &oc,
                       ocp.getCurrentFlags(),
                       destByteAddr);
          }

          writeToWordsOrdered(tlbi, destByteAddr, (u32*) &oc, wordcount);
          if (false)
            HTprintf("BH%u RETURNING ACB EMPTY TO T%d car%u 0x%08x @ (%d,%d)\n",
                     mDevChipNum,
                     tlbi,
                     car,
                     destByteAddr,
                     addr.x, addr.y);
        }
      }
    }
  }

  bool OurTLBs::updateTransports(bool includeEWs) {
    static bool first = true;
    BHTag tag(TagType::HOSTCT,mDevChipNum);

    for (unsigned tlbi = AHAX_TLBI_L1_FIRST_UNI; tlbi <= AHAX_TLBI_L1_LAST_UNI; ++tlbi) {
      updateLogBlocks(tlbi);
      updateACacheBlocks(tlbi);
    }

    return true;
  }

  u8 OurTLBs::phaseIndex() const { return mShadowPHASER.getHeader().getPacketNonce(); }

  // After the PHASER block's single multicast write: push it out of the
  // write-combining buffers now.  Without this the tail of the block could
  // sit in the CPU for tens of ms (20261205-122746: every chip-0 EWP echoed
  // the bolt with the old footer).  The T6 side also waits for a complete
  // block (T6PhaseLockedLoop::_boltDetectorNC).
  static inline void flushPhaserWrite() {
#if defined(__x86_64__) || defined(__i386__)
    __builtin_ia32_sfence();
#endif
    std::atomic_thread_fence(std::memory_order_seq_cst);
  }

  // The PHASER block's multicast write, body before markers.  A plain
  // writeToWords could land in any order, and the T6 checks only the
  // markers (header, ankle, footer), so it could take a new command with
  // the last bolt's args: 20261211-115313, three bh1 hubs read NEW_LEADER
  // with RUN_EVENTS(473, 1)'s args, saved for corner 473 and never acked.
  // writeToWordsOrdered issues payload and ankle, fences, then footer and
  // header; flushPhaserWrite then pushes those out at once.
  void OurTLBs::writePhaserBlock() {
    writeToWordsOrdered(OurTLBs::AHAX_TLBI_L1_MULTI, T6_PHASER_ADDR,
                        (u32*) &mShadowPHASER, sizeof(mShadowPHASER)/4);
    flushPhaserWrite();
  }

  void OurTLBs::shootPHASER(PhaserBolt::Cmd c, std::vector<s32> args) {
    BHTag tag(TagType::HOSTCT,mDevChipNum);
    HTprintf("%s OurTLBs::shootPHASER %u=%s+%u #%u\n",
             tag.to_string().c_str(),
             c,PhaserBolt::phaserCmdName(c),
             args.size(),
             mShadowPHASER.getHeader().getPacketNonce());
    u32 spin = 0;
#if 0
    if (false) {
      // wait for previous shot consensus
      while (mOnPhase < 140) {
        if (++spin > 1'000) {
          HTprintf("%s PHASE-IN AFTER %u WITH ONLY %u ONPHASE #%u tid%u\n",
                   tag.to_string().c_str(),
                   spin,
                   mOnPhase,
                   mShadowPHASER.getHeader().getPacketNonce(),
                   gettid());
          break;
        }
        sleepMsec(10);
      }
    }
#endif    
    PhaserBolt & pb = mShadowPHASER.payload();
    for (u32 i = 0; i < args.size(); ++i) {
      if (!pb.setBoltDataWordIfAny(i,args[i])) break; // too many args?
      HTprintf("%s stored PHASER arg %u 0x%08x\n",
               tag.to_string().c_str(),
               i,args[i]);
    }
    u32 oldnonce = mShadowPHASER.getHeader().getPacketNonce();
    mShadowPHASER.closeTC(PhaserBolt::MAX_BOLT_SIZE); // BANG THE PHASER DRUM (incrs nonce)
    HTprintf("PHASERBOLT <%u:%u=%s+%u> (was <%u:%u=%s>)\n",
             mShadowPHASER.getHeader().getPacketNonce(),
             c,PhaserBolt::phaserCmdName(c),
             args.size(),
             oldnonce,
             pb.getCmd(), // not updated til reinit
             PhaserBolt::phaserCmdName(pb.getCmd())
             );
    pb.reinit(c);
    writePhaserBlock();
    resetOnPhase(mShadowPHASER.getHeader().getPacketNonce());
    spin = 0;
    u32 nowOnPhase;

    while ((nowOnPhase = getOnPhase()) < 140) {
      if (++spin > 2'000) {
        HTprintf("%s PHASE-OUT AFTER %u WITH ONLY %u ONPHASE #%u\n",
                 tag.to_string().c_str(),
                 spin,
                 nowOnPhase,
                 mShadowPHASER.getHeader().getPacketNonce());
        break;
      }
      sleepMsec(20);
    }
    bool consensus = nowOnPhase == 140;
    HTprintf("%s shotshottie %s %u (%u) %u=%s+%u\n",
             tag.to_string().c_str(),
             consensus ? "  <<CONSENSUS!>>  " : "onPhase",
             nowOnPhase,
             updateOnPhaseCount(),
             c,
             PhaserBolt::phaserCmdName(c),
             args.size());
    if (!consensus) {
      HTprintf("%s LAMERS:%s\n",
               tag.to_string().c_str(),
               getNonPhaseTLBIs().c_str());
    }
    /*
    if (mOnPhase != 140) {
      HTprintf("%s %u BAD TLBIs:%s\n",
               tag.to_string().c_str(),
               mOnPhase,
               mOurTLBIs.c_str());
    }
    */
  }

  void OurTLBs::firePHASER(PhaserBolt::Cmd c, std::vector<s32> args) {
    // Non-blocking version of shootPHASER: write the PHASER block to L1 and
    // return immediately.  The transport thread keeps calling updateOnPhase(),
    // so the caller can poll onPhases() / getOnPhase() to track T6 acks without
    // blocking this thread.
    // Intended use: call before releasing T6s (before HAS_T6_CODE_RUNNING);
    // T6s read the HOLD_AT_BIRTH phase data as they init and ack it on their own.
    BHTag tag(TagType::HOSTCT,mDevChipNum);
    HTprintf("%s OurTLBs::firePHASER %u=%s+%u #%u\n",
             tag.to_string().c_str(),
             c,PhaserBolt::phaserCmdName(c),
             args.size(),
             mShadowPHASER.getHeader().getPacketNonce());
    PhaserBolt & pb = mShadowPHASER.payload();
    for (u32 i = 0; i < args.size(); ++i) {
      if (!pb.setBoltDataWordIfAny(i,args[i])) break;
      HTprintf("%s stored PHASER arg %u 0x%08x\n",
               tag.to_string().c_str(), i, args[i]);
    }
    u32 oldnonce = mShadowPHASER.getHeader().getPacketNonce();
    mShadowPHASER.closeTC(PhaserBolt::MAX_BOLT_SIZE); // bump nonce
    HTprintf("PHASERBOLT fire <%u:%u=%s+%u> (was <%u:%u=%s>)\n",
             mShadowPHASER.getHeader().getPacketNonce(),
             c,PhaserBolt::phaserCmdName(c),
             args.size(),
             oldnonce,
             pb.getCmd(),
             PhaserBolt::phaserCmdName(pb.getCmd()));
    pb.reinit(c);
    writePhaserBlock();
    resetOnPhase(mShadowPHASER.getHeader().getPacketNonce());
    // No spin loop: caller polls onPhases() / getOnPhase()
  }

  void OurTLBs::resetTheFleet() {
    // Everybody into soft reset
    write32(MFM::OurTLBs::AHAX_TLBI_DEBUG_MULTI,
            RISCV_DEBUG_REG_SOFT_RESET_0,
            SOFT_RESET_ALL_RISCV);

    // Set everybody's per-hart starting addresses
    const MFM::u32 data[][2] = {
      {RISCV_DEBUG_REG_TRISC0_RESET_PC, 4u},
      {RISCV_DEBUG_REG_TRISC1_RESET_PC, 8u},
      {RISCV_DEBUG_REG_TRISC2_RESET_PC, 12u},
      {RISCV_DEBUG_REG_NCRISC_RESET_PC, 16u},
      {RISCV_DEBUG_REG_TRISC_RESET_PC_OVERRIDE, 0x1|0x2|0x4}, // use custom start addrs for T0,T1,T2
      {RISCV_DEBUG_REG_NCRISC_RESET_PC_OVERRIDE, 0x1},        // use custom start addr for NCRISC
    };

    for (MFM::u32 i = 0u; i < sizeof(data)/sizeof(data[0]); ++i) {
      write32(MFM::OurTLBs::AHAX_TLBI_DEBUG_MULTI, data[i][0], data[i][1]);
    }

#if 0 // Can't read from RISCV_DEBUG addrs (0xffb1'0000+) using L1 TLBs (0x0..0x0020'0000)
    for (unsigned tlbi = AHAX_TLBI_L1_FIRST_UNI; tlbi <= AHAX_TLBI_L1_LAST_UNI; ++tlbi) {

      for (MFM::u32 i = 0u; i < sizeof(data)/sizeof(data[0]); ++i) {
        u32 readback = read32(tlbi,data[i][0]);
        if (readback != data[i][1])
          HTprintf("<Blackhole:%d> tlbi%u: readback failure @ 0x%08x: wanted 0x%08x, got 0x%08x\n",
                  mDevChipNum, tlbi, data[i][0],
                  data[i][1], readback);
      }
    }
#endif    
  }

  u32 OurTLBs::resetOnPhase(u8 seqnoToMatch) {
    AtomicScopeLock guard(mPhaseLock);
    mPhaseSeqnoToMatch = seqnoToMatch;
    
    for (unsigned i = 0; i < AHAX_TLB2M_COUNT; ++i) {
      TLBInfo & tinfo = getTLBInfo(i);
      tinfo.mLastPhaseSeqnoSeen = U32_MAX;
    }
    mOnPhase = 0;
    mUpdateOnPhaseCount = 0;
    return mOnPhase;
  }

  u32 OurTLBs::getOnPhase() {
    AtomicScopeLock guard(mPhaseLock);
    return mOnPhase;
  }

  u32 OurTLBs::updateOnPhaseCount() {
    AtomicScopeLock guard(mPhaseLock);
    return mUpdateOnPhaseCount;
  }

  std::string OurTLBs::getNonPhaseTLBIs() {
    AtomicScopeLock guard(mPhaseLock);
    std::string ret = "";
    for (unsigned tlbi = AHAX_TLBI_L1_FIRST_UNI; tlbi <= AHAX_TLBI_L1_LAST_UNI; ++tlbi) {
      TLBInfo & tinfo = getTLBInfo(tlbi);
      if (tinfo.mLastPhaseSeqnoSeen == mPhaseSeqnoToMatch) continue;
      BHTag t6tag(TagType::T6TADR,mDevChipNum,tlbi);
      ret.append(" ");
      ret.append(t6tag.to_string());
    }
    return ret;
  }

  std::vector<u32> OurTLBs::getNonPhaseTLBIList() {
    AtomicScopeLock guard(mPhaseLock);
    std::vector<u32> ret;
    for (unsigned tlbi = AHAX_TLBI_L1_FIRST_UNI; tlbi <= AHAX_TLBI_L1_LAST_UNI; ++tlbi) {
      TLBInfo & tinfo = getTLBInfo(tlbi);
      if (tinfo.mLastPhaseSeqnoSeen == mPhaseSeqnoToMatch) continue;
      ret.push_back(tlbi);
    }
    return ret;
  }

  std::string OurTLBs::describePhaserSlot(u32 tlbi) {
    AtomicScopeLock guard(mPhaseLock);
    if (tlbi > AHAX_TLBI_L1_LAST_UNI) return "bad tlbi"; // FIRST_UNI is 0

    // Snapshot the slot word by word (the tile may still write it)
    constexpr u32 WORDS = sizeof(PhaserBlock) / 4;
    const volatile u32 * slot = (const volatile u32 *)
      mHostCommsMap.getHostBlockAddress(tlbi, BlockCode::BC_PHASER);
    alignas(PhaserBlock) u32 snap[WORDS];
    for (u32 i = 0; i < WORDS; ++i) snap[i] = slot[i];
    const PhaserBlock & pb = *(const PhaserBlock *) snap;

    TLBInfo & tinfo = getTLBInfo(tlbi);
    const TCMarker h = pb.getHeader();
    bool complete = h.isValid() && pb.isComplete(); // header first:
                                                    // a junk size asserts
    char buf[64];
    std::string ret;
    if (tinfo.mLastPhaseSeqnoSeen == U32_MAX)
      snprintf(buf, sizeof buf, "seen - want %u", mPhaseSeqnoToMatch);
    else
      snprintf(buf, sizeof buf, "seen %u want %u",
               tinfo.mLastPhaseSeqnoSeen, mPhaseSeqnoToMatch);
    ret.append(buf);

    snprintf(buf, sizeof buf, " nonce %u %s",
             h.getPacketNonce(),
             complete ? "complete" : (h.isValid() ? "TORN" : "NOHEADER"));
    ret.append(buf);

    ret.append(" words");
    for (u32 i = 0; i < WORDS; ++i) {
      snprintf(buf, sizeof buf, " %08x", snap[i]);
      ret.append(buf);
    }
    return ret;
  }

  u32 OurTLBs::updateOnPhase() {
    AtomicScopeLock guard(mPhaseLock);
    ++mUpdateOnPhaseCount;
    for (unsigned tlbi = AHAX_TLBI_L1_FIRST_UNI; tlbi <= AHAX_TLBI_L1_LAST_UNI; ++tlbi) {
      TLBInfo & tinfo = getTLBInfo(tlbi);
      if (tinfo.mLastPhaseSeqnoSeen == mPhaseSeqnoToMatch) continue;

      BHTag t6tag(TagType::T6TADR,mDevChipNum,tlbi);
      PhaserBlock * rphase = (PhaserBlock*) mHostCommsMap.getHostBlockAddress(tlbi, BlockCode::BC_PHASER);
      if (!rphase->isComplete()) continue;
      PhaserBolt & pb = rphase->payload();
      tinfo.mLastPhaseSeqnoSeen = rphase->getHeader().getPacketNonce();
      if (tinfo.mLastPhaseSeqnoSeen == mPhaseSeqnoToMatch) ++mOnPhase;
    }
    return mOnPhase;
  }

}
