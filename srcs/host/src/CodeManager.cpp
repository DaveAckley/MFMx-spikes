// SPDX-License-Identifier: GPL-3.0-or-later
#include "CodeManager.h"
#include <unistd.h>
#include <fstream>
#include <vector>
#include <iostream>
#include <string>
#include <cstring>
#include <cstdlib>
#include <memory>

#include "FATAL.h"
#include "HostBlock.h"
#include "EthSeamHost.h"
#include "CachingPolicy.h" // cachePolicyToHostFlags
#include "FailStrings.h"
#include "Constants.h"
#include "HostUtils.h"
#include "BHLog.h"
#include "FileIDs.h" // for GET_PATH_FROM_FILE_ID
#include "UxC.h"
#include "dev_mem_map.h" // for MEM_L1_SIZE
#include "HostRandom.h" // for hostPRNG
#include "BytePhys.h"   // bytecode types are drawn darker

namespace MFM {

  /* Which chips autoseed their grid: all of them, unless the environment
     variable MFMX_AUTOSEED_CHIPS names a comma-separated list (mfmxctl
     sets it from a layout's seedchips key).  Used to check that atoms
     really cross the eth-seams. */
  static bool autoseedsOnChip(u32 chip) {
    const char * list = getenv("MFMX_AUTOSEED_CHIPS");
    if (!list) return true;
    std::string s(list);
    size_t pos = 0;
    while (pos <= s.size()) {
      size_t comma = s.find(',', pos);
      if (comma == std::string::npos) comma = s.size();
      std::string item = s.substr(pos, comma - pos);
      if (!item.empty() && (u32) atoi(item.c_str()) == chip) return true;
      pos = comma + 1;
    }
    return false;
  }

  /* The card's AI clock in Hz, for HostBlock mAIClockFrequency: tile
     milliseconds (FastT0::stepT0) are timestamper cycles over it.  It
     used to be a constant 800 MHz, so at 1350 (`arcclk --busy`, ERISC_NOTES
     9.23) tile time would run 1.69x fast.  Read from the kernel's sysfs
     tt_aiclk (MHz; chip N is /dev/tenstorrent/N, Blackhole.cpp), at code
     load; a clock change later in the run is not seen.  Unreadable or
     implausible: 800 MHz, the idle clock, as before. */
  static const u32 IDLE_AICLK_MHZ = 800u;

  static u32 aiClockHzOf(u32 chip, std::string & how) {
    const std::string path = "/sys/class/tenstorrent/tenstorrent!" +
      std::to_string(chip) + "/tt_aiclk";
    std::ifstream f(path);
    long mhz = 0;
    if (f >> mhz && mhz >= 200 && mhz <= 2000) {
      how = path;
      return (u32) mhz * 1'000'000u;
    }
    how = "DEFAULT (" + path + " unreadable or implausible)";
    return IDLE_AICLK_MHZ * 1'000'000u;
  }

  void CodeManager::dumpT6Image(const T6Image & image, u8 fromTLBI) {
    u32 rvsize = image.getBinFileSize();
    u8 * bytes = extractRISCVCodeFromTLBI(0, rvsize, fromTLBI);
    BHLog & bhl = BHLog::getTheBHLog();
    BHTag tag(TagType::T6TADR, mChipNum, fromTLBI);
    std::string path = getDumpPathForKey(tag);
    std::ofstream file(path,std::ios::binary);
    if (file) {
      file.write((const char*) bytes, rvsize);
      file.close();
      LOGprintf(mChipNum," Wrote %uB of '%s' to '%s'\n",
                rvsize, image.getName().c_str(),
                path.c_str());
    } else {
      LOGprintf(mChipNum," Couldn't write '%s'\n",path.c_str());
    }

    delete [] bytes;
    bytes = 0;
  }

  s32 CodeManager::dumpTileL1(u32 x, u32 y, const std::string & path) {
    if (x > 255u || y > 255u || !U8C::isNoC0CoordAT6(U8C((u8) x, (u8) y)))
      return 0;
    const u32 tlbi = U8C::makeTLBIFromNoCCoord(U8C((u8) x, (u8) y));
    std::ofstream file(path, std::ios::binary);
    if (!file) {
      LOGprintf(mChipNum," Couldn't write '%s'\n", path.c_str());
      return -1;
    }
    const u32 CHUNK = 64u * 1024u;      //< words need a 4 byte aligned buffer
    std::vector<u32> buf(CHUNK / 4u);
    for (u32 addr = 0u; addr < MEM_L1_SIZE; addr += CHUNK) {
      mOurTLBs.readFromBytes(tlbi, addr, (u8 *) buf.data(), CHUNK);
      file.write((const char *) buf.data(), CHUNK);
    }
    file.close();
    LOGprintf(mChipNum," Wrote %uB of L1 of noc(%u,%u) tlbi%u to '%s'\n",
              (u32) MEM_L1_SIZE, x, y, tlbi, path.c_str());
    return 1;
  }

  u8 * CodeManager::extractRISCVCodeFromTLBI(u32 baseaddress, u32 rvsize, u8 fromTLBI) {
    U8C fromnoc = U8C::makeUxCNoCCoordFromTLBI(fromTLBI);
    if (!U8C::isNoC0CoordAT6(fromnoc)) return 0;
    
    BHLog & bhl = BHLog::getTheBHLog();
    BHTag tag(TagType::T6TADR, mChipNum, fromTLBI);
    LOGprintf(mChipNum," Extracting %uB of L1 starting at address 0x%x of TLBI%u noc(%u,%u)\n",
              rvsize, baseaddress, fromTLBI, fromnoc.x,fromnoc.y);

    u8 * rvcode = new u8[rvsize];
    u32 * codewords = (u32*) rvcode;

    mOurTLBs.readFromBytes(fromTLBI, baseaddress, rvcode, rvsize);
    return rvcode;              // CALLER TAKES OWNERSHIP
  }

  void CodeManager::HubValue::init(HubTLBI tlbi, u32 chipnum) {
    mTLBI = tlbi;
    mChipNum = chipnum;
    mZHD.init(mTLBI,chipnum);

    ///XXX HARDCODING 2x2 SUPERCELL FOR NOW Sun Aug 30 17:12:45 2026 
    U8C c = U8C::makeCT6CoordFromTLBI(tlbi);
    U8C tt(2,2);
    
    mHubInGridCoord = c / tt;       // hub position within THIS chip
    // but supercells are counted over hubs globally, across chips, the
    // same way the T6 side does it (DemoGlobal.h)
    mSuperCellCoord = DG::getHubSuperCellCoord(chipnum,
                                               mHubInGridCoord.x,
                                               mHubInGridCoord.y);
    Eprintf("\n %s HUBVALUE tlbi%u -> ct6 (%u,%u) -> hig (%u,%u) + supercell (%u,%u)\n",
            BHTag::t6adt(chipnum,tlbi).c_str(),
            tlbi,
            c.x, c.y,
            mHubInGridCoord.x, mHubInGridCoord.y,
            mSuperCellCoord.x, mSuperCellCoord.y);
  }

  /* An image that takes a physics (T6Image::attachPhysics, layout
     config `physics = true`) gets its blob, or the empty marker, right
     after the code, at the end of the bin file rounded up to 16.  The
     blob was verified when attached; the EWP checks it again, once. */
  void CodeManager::deployPhysics(const T6Image & image, u32 tlbi) {
    const std::vector<u32> & w = image.getPhysicsWords();
    if (w.size() == 0u) return;
    mOurTLBs.writeToWords(tlbi, image.getPhysicsAddr(), (u32 *) w.data(),
                          (u32) w.size());
    LOGprintf(mChipNum," PHYSICS tlbi%u %s\n", tlbi,
              image.describePhysics().c_str());
  }

  s32 CodeManager::deployRISCVCodeFromImage(const T6Image & image, u8 toTLBI) {
    BHLog & bhl = BHLog::getTheBHLog();
    BHTag tag(TagType::T6TADR, mChipNum, toTLBI);
    u32 rvsize = image.getBinFileSize();
    const char * rvcode = image.getTheBinFile();
    u32 * codewords = (u32*) rvcode;
    u32 wordcount = rvsize >> 2u;
    LOGprintf(mChipNum," LENGTH=%d (0x%08x, 0x%08x, 0x%08x, 0x%08x)\n",
           rvsize,
           codewords[5],
           codewords[6],
           codewords[7],
           codewords[8]
           );

    if (rvsize%4 != 0u) HOST_FATAL(BAD_ALIGNMENT,"Bad code size %u",rvsize);
    ///// FIND/UPDATE HOSTBLOCK AT END OF CODE
    u32 hostblockt6addr = rvsize-sizeof(HostBlock);
    HostBlock *hb = (HostBlock*) (rvcode+hostblockt6addr);

    LOGprintf(mChipNum," HB0 %u/0x%x %lu T6HBA:0x%08x\n   hb %p hr %p hn 0x%lx MC 0x%x CM 0x%x\n",
           rvsize, rvsize, sizeof(HostBlock), hostblockt6addr,
           hb, mOurTLBs.hostRAMPtr(),
           mOurTLBs.hostRAMNoCAddr(),
           hb->mHBMagic, hb->mHBCigam);

    memset_s(hb,'\0',sizeof(*hb)); // Clear all
    u64 hostBufferBase = mOurTLBs.hostRAMNoCAddr();
    hb->mHostBaseAddrLo = (u32) (hostBufferBase & 0xffffffff);
    hb->mHostBaseAddrHi = (u32) ((hostBufferBase>>32) & 0xffffffff);
    {
      std::string how;
      hb->mAIClockFrequency = aiClockHzOf(mChipNum, how);
      Eprintf("\nchip %u AI clock %u MHz from %s\n", (u32) mChipNum,
              hb->mAIClockFrequency / 1'000'000u, how.c_str());
      LOGprintf(mChipNum," AICLK %u MHz from %s\n",
                hb->mAIClockFrequency / 1'000'000u, how.c_str());
    }
    hb->mChipNum = mChipNum < U8_MAX ? mChipNum : U8_MAX;
    hb->setEthSeamMask(EthSeamHost::get().seamMaskFor(mChipNum));
    if (!autoseedsOnChip(mChipNum)) {
      hb->mHostFlags |= HostFlags::HBF_NO_AUTOSEED;
    }
    {
      const char * sc = getenv("MFMX_AUTOSEED_CHIPS");
      Eprintf("\nchip %u autoseed %s (MFMX_AUTOSEED_CHIPS=%s)\n",
              (u32) mChipNum,
              autoseedsOnChip(mChipNum) ? "ON" : "OFF",
              sc ? sc : "<unset: all chips>");
    }
    hb->mHostFlags |= HostFlags::HBF_ASSERT_STOP_LOG; // XXX TRY STOP LOGGING
    hb->mHostFlags |= HostFlags::HBF_NO_UTAG; // XXX STOP RANDOM TAG LOGGING
    hb->mHostFlags |= HostFlags::HBF_STAG_PTRACE; // XXX TRY TO INCLUDE PACKET TRACE LOGGING
    hb->mHostFlags |= cachePolicyToHostFlags((CachePolicyId) mCachePolicy); // supercell or four corners
    if (mEveryEvent) hb->mHostFlags |= HostFlags::HBF_EVERY_EVENT; // honest AER
    if (mElideCaches) hb->mHostFlags |= HostFlags::HBF_ELIDE_CACHES; // keep shared bands
    hb->mCommonArgs[0] = time(0); // per-run nonce
    hb->mCommonArgs[1] = mStartDecayType; // optional start symbol behavior selection
    hb->mHBMagic = HostBlock::HBMAGIC;
    hb->mHBCigam = HostBlock::HBCIGAM;
    LOGprintf(mChipNum," HB1 0x%08x 0x%08x\n",
           hb->mHostBaseAddrHi,
           hb->mHostBaseAddrLo);

    if (toTLBI == U8_MAX) {
      // "Multicast all the code to the entire fleet"
      LOGprintf(mChipNum," Multicasting image '%s' to the fleet\n",
                image.getName().c_str());
      mOurTLBs.writeToWords(OurTLBs::AHAX_TLBI_L1_MULTI, 0u, codewords, wordcount);
      deployPhysics(image, OurTLBs::AHAX_TLBI_L1_MULTI);
      for (u32 i = OurTLBs::AHAX_TLBI_L1_FIRST_UNI;
           i <= OurTLBs::AHAX_TLBI_L1_LAST_UNI; ++i) 
        mOurTLBs.getTLBInfo(i).setDeployedImage(image);
    } else {
      U8C c = U8C::makeCT6CoordFromTLBI(toTLBI);
      U8C nocc = U8C::makeUxCNoCCoordFromTLBI(toTLBI);
      LOGprintf(mChipNum," Deploying '%s' to TLBI%u cell(%u,%u) noc(%u,%u)\n",
                image.getName().c_str(),toTLBI,c.x,c.y,nocc.x,nocc.y);
      mOurTLBs.writeToWords(toTLBI, 0u, codewords, wordcount);
      deployPhysics(image, toTLBI);
      mOurTLBs.getTLBInfo(toTLBI).setDeployedImage(image);

      //// >>FOR UNICAST ONLY<< REMEMBER TLBI IF IMAGE PROVIDES BC_T6GRID
      {
        u32 t6gridaddr = mOurTLBs.getTLBInfo(toTLBI).mT6GridStart;
        if (t6gridaddr!=0) {
          char * l1base = mOurTLBs.getL1HostAddressForTLBI(toTLBI);
          T6Grid * t6gp = (T6Grid*) (l1base + t6gridaddr);
          U8C noc0 = U8C::makeUxCNoCCoordFromTLBI(toTLBI);
          addHub(toTLBI,mChipNum);

          // XXXXX DEBUG
          if (!image.hasCellBlock()) Eprintf("\nNO CELL BLOCK FOR %u??\n", toTLBI);
          else {
            CellBlock cb = image.copyCellBlockOrDie();
            U8C stride = cb.mCellStride;
            U16C c = DG::getChipOrigin(mChipNum); 
            U16C o = c + DG::getTLBIOrigin(toTLBI,stride); 
            U16C s = DG::getSingleT6GridBaseSize();
            U16C e = o+s;
            std::string rep = s.to_string()+"@"+o.to_string()+"-"+e.to_string();
            Eprintf("\n %s,HUBADDED at %p from 0x%08x noc[%u,%u] %s\n",
                    BHTag::t6adt(mChipNum,toTLBI).c_str(),t6gp,t6gridaddr,noc0.x,noc0.y,rep.c_str());
          }
        }
      }
    }

    {
      bhl.printf(tag,"IBLI %s 24:0x%08x 32:0x%08x",
                 image.getName().c_str(),
                 codewords[6],codewords[8]);
    }    

    // Let's try some sanity read-backs..
    u32 hits = 0u, misses = 0u;
    u32 first, last, stride = 1u;
    if (toTLBI == U8_MAX) {
      first = OurTLBs::AHAX_TLBI_L1_FIRST_UNI;
      last = OurTLBs::AHAX_TLBI_L1_LAST_UNI;
    } else {
      first = last = toTLBI;
    }
    // The full-image word-by-word readback is one PCIe read per word per tile (the whole image, per tile): it
    // slows startup and has never found anything, so it is OFF unless MFMX_SPOTCHECK is set in the environment.
    // The HostBlock check below (magic, cigam, host base address; HOST_FATAL on a bad value) always runs.
    const char * fullcheck = getenv("MFMX_SPOTCHECK");
    const bool doFullReadback = fullcheck != 0 && fullcheck[0] != '\0' && fullcheck[0] != '0';
    for (u32 tlbi = first; tlbi <= last; tlbi += stride) {
      for (u32 word = 0u; doFullReadback && word < wordcount; word += 1) {
        u32 byteaddr = word<<2u; // 4 bytes/word
        u32 data = mOurTLBs.read32(tlbi, byteaddr);
        const u32 MINWORD = 4u;
        const u32 MAXWORD = 9u;
        if (false && word >= MINWORD && word <= MAXWORD)
          LOGprintf(mChipNum,"IMGBLOCKREREAD 0x%x:0x%08x\n",word<<2u,data);
        if (codewords[word] != data) {
          ++misses;
          LOGprintf(mChipNum,"{%d},%3d.   MISS#%d @ 0x%x: got 0x%08x need 0x%08x\n",
                    mChipNum, tlbi, misses, word<<2, data, codewords[word]);
        } else {
          ++hits;
          if (false && word >= MINWORD && word <= MAXWORD)
            LOGprintf(mChipNum,"%3d. Hit %2d on 0x%x:0x%08x\n",tlbi, hits, word<<2, data);
        }
      }
        
      // confirm certain addresses are in 'prerun' state
      u32 hostblockaddr = rvsize - sizeof(HostBlock); // ASSUMES HOSTBLOCK IS LAST IN IMAGE!
      //LOGprintf(mChipNum,"SPOTCHECKING HB AT %u/%x\n",hostblockaddr,hostblockaddr);
      {
        HostBlock rbhb;
        memset_s(&rbhb,0,sizeof(rbhb));
        mOurTLBs.readFromWords(tlbi, hostblockaddr, (u32*) & rbhb, sizeof(HostBlock)>>2u);
        u32 hbmagicpre = rbhb.mHBMagic;
        //printf("HostBlock magic %x\n", hbmagicpre);
        //printf("HostBlock x %u y %u\n", rbhb.mNoC0.x, rbhb.mNoC0.y);
        if (hbmagicpre != HostBlock::HBMAGIC)
          HOST_FATAL(BAD_VALUE,"Bad HBMAGIC 0x%0x\n",hbmagicpre);
        if (rbhb.mHBCigam != HostBlock::HBCIGAM)
          HOST_FATAL(BAD_VALUE,"Bad HBCIGAM 0x%0x\n",rbhb.mHBCigam);
        //printf("HostBlock HBA 0x%08x:%08x\n", rbhb.mHostBaseAddrHi, rbhb.mHostBaseAddrLo);
        if (rbhb.mHostBaseAddrHi != hb->mHostBaseAddrHi ||
            rbhb.mHostBaseAddrLo != hb->mHostBaseAddrLo)
          HOST_FATAL(BAD_VALUE,"Corrupt HBA Hi 0x%08x:0x%08x wanted 0x%08x:0x%08x\n",
                     rbhb.mHostBaseAddrHi,rbhb.mHostBaseAddrLo,
                     hb->mHostBaseAddrHi,hb->mHostBaseAddrLo);
        else
          ++hits;
      }
    }
    LOGprintf(mChipNum," REIMLENGTH=%d (0x%08x, 0x%08x, 0x%08x, 0x%08x)\n",
              rvsize,
              codewords[5],
              codewords[6],
              codewords[7],
              codewords[8]
              );
        
    if (doFullReadback)
      LOGprintf(mChipNum,"SPOT CHECK READBACK: hits=%d misses=%d\n", hits, misses);
    else
      LOGprintf(mChipNum,"SPOT CHECK READBACK: full image readback skipped (MFMX_SPOTCHECK=1 enables it); HostBlock checks=%d\n", hits);
    return 0;
  }

  void CodeManager::releaseTheHounds() {
    LOGprintf(mChipNum,"PHASE-------RELEASE THE HOUNDS\n");
    mOurTLBs.write32(MFM::OurTLBs::AHAX_TLBI_DEBUG_MULTI,
                     RISCV_DEBUG_REG_SOFT_RESET_0,
                     SOFT_RESET_ALL_RISCV_EXCEPT_B);
    sleepUsec(1'000'000);
    LOGprintf(mChipNum,"PHASE-------Check magic\n");
    assertGoodMagic();
  }

  u32 CodeManager::newFails(T6FailCallback cb) {
    // The scan below is disabled (#if 0), so there is nothing to report.
    // This used to FAIL(INCOMPLETE_CODE), but Blackhole::stepRetreat calls
    // monitorFleet() -> newFails() on EVERY retreat from a step at or past
    // HAS_T6_CODE_DEPLOYED, so 'stop' and 'close' aborted the process.
    u32 ret = 0u;
#if 0
XXX    u32 hostblockaddr = mRVCodeSiez - sizeof(HostBlock);
    for (u32 tlbi = OurTLBs::AHAX_TLBI_L1_FIRST_UNI;
         tlbi <= OurTLBs::AHAX_TLBI_L1_LAST_UNI;
         tlbi++) {
      u32 failsOffset = offsetof(HostBlock,mFails)/4u*4u; 
      HostBlock hb;
      mOurTLBs.readFromBytes(tlbi,
                             hostblockaddr+failsOffset,
                             ((u8*) &hb)+failsOffset,
                             4u);
      OurTLBs::TLBInfo & tlbinfo = mOurTLBs.getTLBInfo(tlbi);
      if (tlbinfo.mFailStatus != hb.mFails) {
        // if new fails, read whole thing
        mOurTLBs.readFromBytes(tlbi, hostblockaddr, (u8*) &hb, sizeof(hb)); 
        U16C noc = U16C::makeNoCCoordFromTLBI(tlbi);
        BHTag tag(TagType::T6TADR, mChipNum, noc.x, noc.y);
        cb(tag, hb, tlbinfo.mFailStatus, hb.mFails);
        tlbinfo.mFailStatus = hb.mFails;
        ++ret;
      }
    }

#endif
    return ret;
  }

  void CodeManager::assertGoodMagic() {
    sleepUsec(1'000'000);
    u32 tiles = 0u, chars = 0u;       // rings written to tiles/ (below)
    for (u32 tlbi = OurTLBs::AHAX_TLBI_L1_FIRST_UNI;
         tlbi <= OurTLBs::AHAX_TLBI_L1_LAST_UNI; ++tlbi) {
      OurTLBs::TLBInfo & tinfo = mOurTLBs.getTLBInfo(tlbi);
      const T6Image * t6ip = tinfo.getDeployedImageIfAny();
      if (!t6ip) {
        LOGprintf(mChipNum,"No image deployed to tlbi %u, skipping\n",tlbi);
        continue;
      }
      const T6Image & t6i = *t6ip;

      u32 hostblockaddr = t6i.getBinFileSize() - sizeof(HostBlock);
      HostBlock hb;
      memset_s(&hb,0u,sizeof(hb)); //<< memset_s(,0,) uses explicit_bzero host side

      mOurTLBs.readFromWords(tlbi, hostblockaddr, (u32*) &hb, sizeof(hb)>>2u);
      if (false) {
        LOGprintf(mChipNum,"HBMAGIC 0x%08x @ %u vs %u (%u,%u)[%d,%d,%d,%d,%d]\n",
               hb.mHBMagic,tlbi,hb.mTLBI,
               hb.mNoC0.x,hb.mNoC0.y,
               hb.mPerHartStatus[0],
               hb.mPerHartStatus[1],
               hb.mPerHartStatus[2],
               hb.mPerHartStatus[3],
               hb.mPerHartStatus[4]);
      }
      if (hb.mHBMagic != HostBlock::HBMAGIC)
        HOST_FATAL(BAD_VALUE,"Bad HBMAGIC 0x%08x @ %u\n",hb.mHBMagic,tlbi);
      if (hb.mHBCigam != HostBlock::HBCIGAM)
        HOST_FATAL(BAD_VALUE,"Bad HBCIGAM 0x%08x @ %u\n",hb.mHBCigam,tlbi);
      U16C nocc = U16C::makeNoCCoordFromTLBI(tlbi);
      if (true && (hb.mNoC0.x != nocc.x || hb.mNoC0.y != nocc.y || hb.mTLBI != tlbi))
        HOST_FATAL(BAD_VALUE,"Bad NOC0 COORD (%u,%u) wanted (%u,%u) @ %u vs %u\n",
                   hb.mNoC0.x,hb.mNoC0.y,
                   nocc.x, nocc.y,
                   tlbi, hb.mTLBI
                   );
      if (true) {
        // The tile's whole HostBlock ring, as text: two chars a word,
        // low byte first (HostBlock::addBytes); at most the ring's size
        // (its indices came from the tile).  Its lines are HB marks
        // ({FID:LINE ...}) and the single bytes the tile writes as its
        // logging comes up.  Until 2026-12-07 this went to the console
        // and kept only the OLDEST 2000 chars (Liv); now all of it goes
        // to the tile's own log, tiles/atCXY.mfmk, between --- lines.
        typedef HostBlock::LogBuffer LB;
        LB & lb = hb.mLogBuffer;
        std::string text;
        u16 w;
        for (u32 i = 0u; i < LB::RING_BUFFER_SIZE && lb.remove(w); ++i) {
          text += (char) (w & 0xff);
          text += (char) (w >> 8);
        }
        if (!text.empty()) {
          writeHostBlockRing(tlbi, hostblockaddr, text);
          ++tiles;
          chars += (u32) text.size();
        }
      }
    }
    LOGprintf(mChipNum,"  ALL HBMAGIC+ IS GOOD; HostBlock rings of %u "
              "tiles (%u chars) in tiles/*.mfmk\n", tiles, chars);
  }

  void CodeManager::writeHostBlockRing(u32 tlbi, u32 hostblockaddr,
                                       const std::string & text) {
    // The transport thread appends this tile's log marks to the same
    // file meanwhile (OurTLBs, its own open).  Both open it to append
    // (O_APPEND), so nothing is overwritten; line buffering makes each
    // line here one write(), so a line of ours is never split by one
    // of theirs.
    BHTag tag(TagType::T6TADR, mChipNum, tlbi);
    FILE * f = getHostLogForKey(tag);
    if (!f) return;
    setvbuf(f, nullptr, _IOLBF, 0);
    fprintf(f, "---HostBlock ring at start: HB at %u/%x, %u chars---\n",
            hostblockaddr, hostblockaddr, (u32) text.size());
    size_t at = 0u;
    while (at < text.size()) {
      size_t nl = text.find('\n', at);
      if (nl == std::string::npos) nl = text.size();
      std::string line = text.substr(at, nl - at);
      for (char & c : line)                       // no NUL or controls
        if ((unsigned char) c < ' ') c = '_';
      if (line.find_first_not_of(" ") != std::string::npos)
        fprintf(f, "%s\n", line.c_str());
      at = nl + 1u;
    }
    fprintf(f, "---HostBlock ring end---\n");
    fclose(f);
  }

  s32 CodeManager::awaitResults() {
    FAIL(INCOMPLETE_CODE);
#if 0
XXX    u32 hostblockaddr = mRVCodeSize - sizeof(HostBlock);
    for (u32 tries = 0u; tries < 100u; ++tries) {
      u32 stats[140] = { 0u };
      u32 living[140] = { 0u };
      u32 allDone = 0u;
      LOGprintf(mChipNum,"PASS %d ",tries);
      for (u32 tlbi = OurTLBs::AHAX_TLBI_L1_FIRST_UNI;
           tlbi <= OurTLBs::AHAX_TLBI_L1_LAST_UNI; ++tlbi) {
        HostBlock hb;
        memset_s(&hb,0,sizeof(hb));
        mOurTLBs.readFromBytes(tlbi, hostblockaddr, (u8*) &hb, sizeof(hb));
        if (hb.mHBMagic != HostBlock::HBMAGIC)
          HOST_FATAL(BAD_VALUE,"Bad HBMAGIC 0x%08x @ %u\n",hb.mHBMagic,tlbi);
        if (hb.mHBCigam != HostBlock::HBCIGAM)
          HOST_FATAL(BAD_VALUE,"Bad HBCIGAM 0x%08x @ %u\n",hb.mHBCigam,tlbi);

        if (false) {
            bool first = true;
            s32 ch;
            while ((ch = hb.removeByte()) >= 0) {
              if (first) Eprintf("%d HOSTBUFvvvvv\n",tlbi);
              first = false;
              Eprintf("%c",(u8) ch);
            }
            if (!first) Eprintf("%d HOSTBUF^^^^^\n",tlbi);
        }

        U16C nocc = U16C::makeNoCCoordFromTLBI(tlbi);
        if (hb.mNoC0.x != nocc.x || hb.mNoC0.y != nocc.y)
          LOGprintf(mChipNum,"CROOD MIMSATCH %u (%u,%u) vs (%u,%u)\n",
                 tlbi, nocc.x, nocc.y,
                 hb.mNoC0.x, hb.mNoC0.y);
        if (true && tries<3 && tlbi<10u)
          LOGprintf(mChipNum,"\n[%u] %d,%d,%d,%d,%d\n",
                 tlbi,
                 hb.mPerHartStatus[0],
                 hb.mPerHartStatus[1],
                 hb.mPerHartStatus[2],
                 hb.mPerHartStatus[3],
                 hb.mPerHartStatus[4]);
        for (u32 i = 0u; i < 5u; ++i) {
          if (hb.mPerHartStatus[i] == i+1u ||
              hb.mPerHartStatus[i] == FAILCode::LIVING) {
            ++stats[tlbi];
            if (hb.mPerHartStatus[i] == FAILCode::LIVING)
              ++living[tlbi];
          } else if (hb.mPerHartStatus[i] != 0)
            LOGprintf(mChipNum,"TLBI %u %s FAIL%d: %s\n",
                      tlbi,hartName(i),hb.mPerHartStatus[i],
                      getFailCodeString((FAILCode) hb.mPerHartStatus[i]));
        }
        if (stats[tlbi] == 5u) {
          ++allDone;
          if (true) {
            bool stuff = !hb.mLogBuffer.isEmpty(); 
            if (stuff) {
              Eprintf("%d HOSTBUFvvvvv\n",tlbi);
              s32 ch;
              while ((ch = hb.removeByte()) >= 0) {
                Eprintf("%c",(u8) ch);
              }
              Eprintf("%d HOSTBUF^^^^^\n",tlbi);
            }
          }
        }
        if (tlbi & 1) {
          Eprintf("%x",living[tlbi-1]+living[tlbi]);
        }
      }
      Eprintf(" %d\n",allDone);
      if (allDone == 140u) return 0;
    }
#endif
    return -1;
  }

  u32 CodeManager::readT6GridTotalChanges(T6Grid& t6g, u32 tlbi) {
    OurTLBs::TLBInfo & info = mOurTLBs.getTLBInfo(tlbi);
    u32 t6gridaddr = info.mT6GridStart;

    if (t6gridaddr == 0u) return 0; // no t6grid in this one??

    u32 readaddr = t6gridaddr + offsetof(T6Grid,mTotalChanges);
    u32 count;
    mOurTLBs.readFromWords(tlbi, readaddr, &count, sizeof(u32)>>2);
    return count;
  }

  BGRImageHD & CodeManager::renderT6GridToImage(const T6Grid& t6g, const T6GridInfo & t6i) {
    BGRImageHD & bgr = QuietBox::getT6GridImage();
    U16C t6origin(t6i.mT6GridOrigin.x,t6i.mT6GridOrigin.y);
    if (false)
      Eprintf("RND6OR(%u,%u) aval %u BH#%u GC(%u,%u)\n",
              t6origin.x,t6origin.y,
              t6i.mDGAddress.isValid(),
              t6i.mDGAddress.mChipNum,
              t6i.mDGAddress.mT6GridC.x,t6i.mDGAddress.mT6GridC.y
              );
    RGBPix c;
    U16C size = T6Grid::getGridSize();
    for (u32 x = 0u; x < size.x; ++x) {
      for (u32 y = 0u; y < size.y; ++y) {
        U16C atomc(x,y);
        c.set(15u,10u,5u); // assume blackish (empty)
        //        c.set(0xee,0xaa,0x66); // DEBUG: something VISIBLE

        P4Atom a = t6g.getAtom(atomc);
        u16 t = a.getType();
        switch (t) {
        case P4Atom::EMPTY_TYPE:
          break; // render all sites including empties, since we're not resetting the img..

        case 2u: // (DReg)
        case 9u: // DReg as bytecode (dreg.phys)
          c.set(250u,20u,30u);
          break;

        case 3u: // (Res)
        case 10u: // Res as bytecode (dreg.phys)
          c.set(220u,220u,20u);
          break;

        case 4u: // MINFB and
        case 5u: // MAXFB
        case 7u: // MINFB and MAXFB as bytecode (BytePhys spike)
        case 8u:
          {
            constexpr u32 slowBits = 1u;
            u32 val = a.mStg[1]; // get hidden counter
            u8 rd = (val>>0+slowBits)&0xf; rd = (rd-8)*(rd-8); // underflow
            u8 gd = (val>>4+slowBits)&0xf; gd = (gd-8)*(gd-8); // overflow
            u8 bd = (val>>8+slowBits)&0xf; bd = (bd-8)*(bd-8); // whatever
            c.set(50u+3u*rd,50u+3u*gd,50+3u*bd);
            if (false)
              Eprintf("(%u,%u) fbrgb(%u,%u,%u)\n",
                      atomc.x,atomc.y,
                      c.mRGB[0],c.mRGB[1],c.mRGB[2]);
            break;
          }
        case P4Atom::INACCESSIBLE_TYPE: c.set(0x30,0x40,0x50);
          break;
        default:
          c.set((u8) (t*50), 20u, (u8) (255-(t*50)));
        }
        if (BytePhys::isBytecodeType(t))  // darker twin of the native color
          for (u32 i = 0u; i < 3u; ++i)
            c.mRGB[i] = BytePhys::tintBytecode(c.mRGB[i]);
        {
          U16C pixc;
          if (!DG::gridCoordToPixel(t6origin+atomc, pixc)) continue; // N/W rings cropped
          bgr.setPixel(pixc, c);
          EACH(10'000'000,Eprintf("RITE2@%u(%u,%u) = #%02x%02x%02x\n", __EACHNUM__, pixc.x,pixc.y, c.mRGB[0],c.mRGB[1],c.mRGB[2]));
          //RGBPix reread = bgr.getPixel(pixc);
          if (false)
            Eprintf("RITE2(%u,%u) = 0x%02x%02x%02x\n",
                    pixc.x,pixc.y,
                    c.mRGB[0],c.mRGB[1],c.mRGB[2]);
        }
      }
    }
    return bgr;
  }

  void CodeManager::readAndDisplayT6Grid(T6Grid &t6g, u32 tlbi) {
    OurTLBs::TLBInfo & info = mOurTLBs.getTLBInfo(tlbi);
    u32 t6gridaddr = info.mT6GridStart;

    MFM_API_ASSERT(t6gridaddr != 0, ILLEGAL_STATE);
    // Reread whole t6grid
    T6Grid tmp;
    mOurTLBs.readFromWords(tlbi, t6gridaddr, (u32*)&tmp, sizeof(t6g)>>2);
    //    mOurTLBs.readFromWords(tlbi, t6gridaddr, (u32*)&t6g, sizeof(t6g)>>2);
    QuietBox & qb = QuietBox::get();
    const T6GridInfo & t6i = qb.getT6GridInfoByChipAndTLBI(mChipNum,tlbi);
    Eprintf("BH#%u totalchanges %u %u HD(%u,%u) dga(%u,%u)\n",
            mChipNum, tmp.mTotalChanges, t6i.mTLBI,
            t6i.mT6GridOrigin.x, t6i.mT6GridOrigin.y,
            t6i.mDGAddress.mT6GridC.x, t6i.mDGAddress.mT6GridC.y);
    renderT6GridToImage(tmp,t6i);
  }

  void CodeManager::writeCacheSites(QuietBox& qb, u32 currentLeader, bool tofollowers) {
    HTprintf("QuBo::CoMa::writeCacheSites BH#%u cL%u tF%u\n", mChipNum, currentLeader, tofollowers);
    /*
      Iterate over the hub tlbis, consider the ones whose position
      matches currentLeader. 

      If !tofollowers (easier case?), iterate over the cache sites of
      the currentLeader T6Grid, and push the corresponding atoms from
      the qb global grid to the cache sites.

      If tofollowers, iterate over the hub (Moore) neighbors of the
      currentLeader hub, and for each one, push atoms (at the coords
      of the currentLeader caches) from the global grid to the
      follower owned sites.

     */
    U8C superc = U8C::makeSuperCellCoordFromLeaderCode(currentLeader);
    u32 count = 0;
    for (auto & item : mHubTLBIToHubValue) {
      HubValue & hv = item.second;
      if (hv.mSuperCellCoord == superc) {
        ++count;
        U8C noc0 = U8C::makeUxCNoCCoordFromTLBI(hv.mTLBI);
        HTprintf("QuBo::CoMa::superCellLeader %u BH#%u  t%u (%u,%u) @(%u,%u)\n",
                 count,
                 mChipNum, hv.mTLBI,
                 superc.x, superc.y,
                 noc0.x, noc0.y);
        if (!tofollowers)
          pushGlobalSitesToIHLeaderCaches(hv);
        else
          pushGlobalSitesToIHFollowerSites(hv);
      }
    }
    HTprintf("QuBo::CoMa::writeCacheSites DONE BH#%u cL%u tF%u\n", mChipNum, currentLeader, tofollowers);
  }

  void CodeManager::pushGlobalSitesToIHLeaderCaches(HubValue & hv) {
    /* iterate over the (cache portions of the) coords of hv.mTLBI's
       grid. for each coord, determine the global coord of that cache
       site. push the global grid atom at that coord to that cace
       site.

     */
    // First let's get some constants
    QuietBox & qb = QuietBox::get();
    const U16C c = DG::getChipOrigin(hv.mChipNum); // sitec of chip origin
    const U16C h(hv.mHubInGridCoord.x,hv.mHubInGridCoord.y); // hubc of leader
    const U16C o = c + h * DG::getSingleT6GridBaseSize();    // sitec of hub origin
    const T6GridInfo & t6i = qb.getT6GridInfoByChipAndTLBI(hv.mChipNum,hv.mTLBI);
    const U16C ho(t6i.mT6GridOrigin.x,t6i.mT6GridOrigin.y); // sitec of hub origin

    HTprintf("QuBo::CoMa::pushGStoLC #%u c=(%u,%u) h=(%u,%u) o=(%u,%u) ho=(%u,%u)\n",
             hv.mChipNum,
             c.x, c.y,
             h.x, h.y,
             o.x, o.y,
             ho.x, ho.y
             );
    
    // OK, now we need the full T6Grid size, and the owned sites inside
    const U16CRange selfSites(T6Grid::SELF_ORIGIN,T6Grid::SELF_MAX);
    for (u32 x = 0; x < T6Grid::FULL_WIDTH; ++x) {
      for (u32 y = 0; y < T6Grid::FULL_HEIGHT; ++y) {
        U16C t6c(x,y);
        if (selfSites.contains(t6c)) continue; 
        // t6c is a cache site
        U16C bc(ho+t6c);
        if (bc >= selfSites.start) {
          U16C gc(bc/*-selfSites.start OR NO?? */); // offset back for cache?
          EACH(500,HTprintf("QuBo::CoMa::cache site (%u,%u) :: (%u,%u) grid site?\n",
                            t6c.x,t6c.y,
                            gc.x,gc.y
                            ));
          //^^^^ those numbers are wrong but let's try using them to see how ^^^^

          // So now we want to copy the global grid site to the
          // leader's cache site, which we are pretty sure is t6c. But
          // we still have to map that to a physical address. Or no:
          // We're going to do a separate NoC transaction for each
          // atom? We have BH# & NoC0 addr & L1 base addr..
          // something like:

          /*
            u32 l1addr = t6i.mT6GridL1Base + CACHEATOMPOS;
            P4Atom & atom = qb.getSimAtomOrDie(gc); // or bc? or whotfk?
            mOurTLBs.writeToWords(hv.mTLBI, l1addr, (u32*) &atom, sizeof(P4Atom)>>2u);
          */

          /* And how do we compute CACHEATOMPOS? It must be.. well, we
             just made T6Grid::byteOffsetToAtomOrDie(U16C); like that.
           */
          {
            u32 bytesToAtom = T6Grid::byteOffsetToAtomOrDie(t6c);
            u32 l1addr = t6i.mT6GridL1Base + bytesToAtom;
            U16C ac = gc;        // or bc? or whotfk?
            if (DG::isValidDGC(ac)) { // could be off grid? how, exactly?
              P4Atom & atom = qb.getSimAtomOrDie(ac);

              EACH(1'000,HTprintf("QuBo::CoMa::W2W! t6c=(%u,%u) bTA=%u B l1a=%u ac=(%u,%u) p4p=%p\n",
                               t6c.x, t6c.y,
                               bytesToAtom,
                               l1addr,
                               ac.x,ac.y,
                               &atom));
              mOurTLBs.writeToWords(hv.mTLBI, l1addr, (u32*) &atom, sizeof(P4Atom)>>2u);
            } else
              EACH(500,HTprintf("QuBo::CoMa::OFFGRID ac=(%u,%u)\n",ac.x,ac.y));
          }
          
        } else {
          EACH(500,HTprintf("QuBo::CoMa::base site bc (%u,%u) < sss (%u,%u) XXX?\n",
                           bc.x,bc.y,
                           selfSites.start.x, selfSites.start.y));
        }
      }
    }
    //FAIL(INCOMPLETE_CODE);
  }
  
  void CodeManager::pushGlobalSitesToIHFollowerSites(HubValue & hv) {
    if (false)    { //PASTE AND HACK OF pushGlobalSitesToIHLeaderCaches

    /* iterate over the (cache portions of the) coords of hv.mTLBI's
       grid. for each coord, determine the global coord of that cache
       site. 

       THEN figure the hub that owns that global coord site. 

       THEN push the global grid atom at that coord to that hub site.

     */
    // First let's get some constants
    QuietBox & qb = QuietBox::get();
    const U16C c = DG::getChipOrigin(hv.mChipNum); // sitec of chip origin
    const U16C h(hv.mHubInGridCoord.x,hv.mHubInGridCoord.y); // hubc of leader
    const U16C o = c + h * DG::getSingleT6GridBaseSize();    // sitec of hub origin
    const T6GridInfo & t6i = qb.getT6GridInfoByChipAndTLBI(hv.mChipNum,hv.mTLBI);
    const U16C ho(t6i.mT6GridOrigin.x,t6i.mT6GridOrigin.y); // sitec of hub origin

    HTprintf("QuBo::CoMa::pushGS2FS #%u c=(%u,%u) h=(%u,%u) o=(%u,%u) ho=(%u,%u)\n",
             hv.mChipNum,
             c.x, c.y,
             h.x, h.y,
             o.x, o.y,
             ho.x, ho.y
             );
    
    // OK, now we need the full T6Grid size, and the owned sites inside
    const U16CRange selfSites(T6Grid::SELF_ORIGIN,T6Grid::SELF_MAX);
    for (u32 x = 0; x < T6Grid::FULL_WIDTH; ++x) {
      for (u32 y = 0; y < T6Grid::FULL_HEIGHT; ++y) {
        U16C t6c(x,y);
        if (selfSites.contains(t6c)) continue; 
        // t6c is a cache site
        U16C bc(ho+t6c);
        if (bc >= selfSites.start) {
          U16C gc(bc-selfSites.start); // offset back for cache?
          EACH(500,HTprintf("QuBo::CoMa::cache site (%u,%u) :: (%u,%u) grid site?\n",
                            t6c.x,t6c.y,
                            gc.x,gc.y
                            ));
          //^^^^ those numbers are wrong but let's try using them to see how ^^^^

          // So now we want to copy the global grid site to the
          // leader's cache site, which we are pretty sure is t6c. But
          // we still have to map that to a physical address. Or no:
          // We're going to do a separate NoC transaction for each
          // atom? We have BH# & NoC0 addr & L1 base addr..
          // something like:

          /*
            u32 l1addr = t6i.mT6GridL1Base + CACHEATOMPOS;
            P4Atom & atom = qb.getSimAtomOrDie(gc); // or bc? or whotfk?
            mOurTLBs.writeToWords(hv.mTLBI, l1addr, (u32*) &atom, sizeof(P4Atom)>>2u);
          */

          /* And how do we compute CACHEATOMPOS? It must be.. well, we
             just made T6Grid::byteOffsetToAtomOrDie(U16C); like that.
           */
          {
            u32 bytesToAtom = T6Grid::byteOffsetToAtomOrDie(t6c);
            u32 l1addr = t6i.mT6GridL1Base + bytesToAtom;
            U16C ac = gc;        // or bc? or whotfk?
            if (DG::isValidDGC(ac)) { // could be off grid? how, exactly?
              P4Atom & atom = qb.getSimAtomOrDie(ac);

              EACH(1'000,HTprintf("QuBo::CoMa::W2W! t6c=(%u,%u) bTA=%u B l1a=%u ac=(%u,%u) p4p=%p\n",
                               t6c.x, t6c.y,
                               bytesToAtom,
                               l1addr,
                               ac.x,ac.y,
                               &atom));
              mOurTLBs.writeToWords(hv.mTLBI, l1addr, (u32*) &atom, sizeof(P4Atom)>>2u);
            } else
              EACH(500,HTprintf("QuBo::CoMa::OFFGRID ac=(%u,%u)\n",ac.x,ac.y));
          }
          
        } else {
          EACH(500,HTprintf("QuBo::CoMa::base site bc (%u,%u) < sss (%u,%u) XXX?\n",
                           bc.x,bc.y,
                           selfSites.start.x, selfSites.start.y));
        }
      }
    }
    //FAIL(INCOMPLETE_CODE);
  }
/*
    QuietBox & qb = QuietBox::get();
    const T6GridInfo & t6i = qb.getT6GridInfoByChipAndTLBI(hv.mChipNum,hv.mTLBI);
    const U16C ho(t6i.mT6GridOrigin.x,t6i.mT6GridOrigin.y); // sitec of hub origin

    EACH(1,HTprintf("QuBo::CoMa::pushGStoFS #%u (%u,%u)\n", __EACHNUM__, ho.x,ho.y));
    //FAIL(INCOMPLETE_CODE);
    */
  }

  s32 CodeManager::scanHubGrid() {
    FAIL(DEIMPLEMENTED_CODE);
    /*
    s32 ret = 0;
    for (auto & item : mHubTLBIToHubValue) {
      HubTLBI tlbi = item.second.mTLBI;
      ChangeCount ccnt = item.second.mChangeCount;
      T6Grid * tgp = item.second.mT6GridPtr;

      u32 tcnt = readT6GridTotalChanges(*tgp,tlbi);
      if (ccnt != tcnt) {
        item.second.mChangeCount = tcnt;
        readAndDisplayT6Grid(*tgp,tlbi);
        ret++;
      }
    }
    return ret;
    */
  }

#if 0 // OLD  
  s32 CodeManager::scanHubGrids() {
    s32 ret = 0;
    for (auto & item : mHubTLBIToHubValue) {
      HubTLBI tlbi = item.first;
      ChangeCount ccnt = item.second.first;
      T6Grid * tgp = item.second.second;
      u32 tcnt = tgp->mTotalChanges;
      if (ccnt != tcnt) {
        item.second.first = tcnt;
        HNprintf(1000,"SHGD %u %u->%u %p\n",tlbi, ccnt, tcnt, tgp);
      }
    }
    for (u32 tlbi = OurTLBs::AHAX_TLBI_L1_FIRST_UNI;
         tlbi <= OurTLBs::AHAX_TLBI_L1_LAST_UNI;
         ++tlbi) {

      OurTLBs::TLBInfo & info = mOurTLBs.getTLBInfo(tlbi);
      u32 t6gridaddr = info.mT6GridStart;

      if (t6gridaddr == 0u) continue; // no t6grid in this one

      T6Grid t6g;
      mOurTLBs.readFromWords(tlbi, t6gridaddr, (u32*) &t6g, sizeof(t6g)>>2);
      HNprintf(200,"SCANHUB %u %p (0x%x)\n", tlbi, &t6g, t6gridaddr);
      ++ret;
    }
    return ret;
  }
#endif

  std::string CodeManager::getFIDLIfAny(const char * imageName, u32 codeByteAddr, std::string * optfuncptr) {
    const std::string script_path = std::string(SPIKE_DIR)+"/scripts/pc3FIDLs.pl";
    char buf[11];
    std::snprintf(buf,sizeof(buf),"0x%06x",codeByteAddr);
    std::string cmd = script_path
      + " " + imageName
      + " " + buf;
    std::string fidlfunc = execShellCmd(cmd);
    size_t eol = fidlfunc.find('\n',0);
    size_t splitat = (eol==std::string::npos ? fidlfunc.size() : eol);
    std::string fidl = fidlfunc.substr(0,splitat);
    std::string func = splitat < fidlfunc.size() ? fidlfunc.substr(splitat+1,std::string::npos) : "";

    if (fidl=="" || fidl[0]=='?') return "";
    if (optfuncptr) *optfuncptr = func;
    return fidl;
  }

  s32 CodeManager::slowScanHostBlocks() {
    if (mLastTLBISlowScanned >= OurTLBs::AHAX_TLBI_L1_LAST_UNI)
      mLastTLBISlowScanned = OurTLBs::AHAX_TLBI_L1_FIRST_UNI;
    else
      ++mLastTLBISlowScanned;

    u32 tlbi = mLastTLBISlowScanned;
    if (false) {
      //// vvvvv XXXX HACK ONLY SLOWSCAN at023
      if (tlbi == 15) tlbi = 16; // one ewp
      else tlbi = 15;            // and one hub
      //// ^^^^^ XXXX HACK ONLY SLOWSCAN at023
    }
    U8C nocc = U8C::makeUxCNoCCoordFromTLBI(tlbi);
    OurTLBs::TLBInfo & info = mOurTLBs.getTLBInfo(tlbi);
    const T6Image * t6ip = info.getDeployedImageIfAny();
    if (!t6ip) {
      LOGprintf(mChipNum,"No image deployed to tlbi %u, skipping\n",tlbi);
      return 0;
    }
    const T6Image & t6i = *t6ip;
    u32 hostblockaddr = t6i.getHostBlockAddr();

    BHLog & bhl = BHLog::getTheBHLog();
    BHTag tag(TagType::T6TADR, mChipNum, tlbi);

    Eprintf("%.03f <<%s>> %u %u,%u [%s] SLOWSCAN REGION SELECTED\n",
            runTimeSeconds(),
            tag.to_string().c_str(),
            tag.mChip, tag.mNoC0.x, tag.mNoC0.y,
            t6i.getName().c_str());

    //bhl.printf(tag,"IMCO %s sz%d hb0x%08x\n",
    if (false)
      Eprintf("%s[%s] IMCO sz%d hb0x%08x\n",
              BHTag::t6adc(mChipNum,nocc.x,nocc.y).c_str(),
              t6i.getName().c_str(),
              t6i.getBinFileSize(),
              hostblockaddr);
    {
      const char * rvcode = t6i.getTheBinFile();
      u32 * codewords = (u32*) rvcode;
      u32 word[4]; // peek at imageblock
      char flag[4];
      bool anyfail = false;
      mOurTLBs.readFromWords(tlbi, T6_IMAGE_BLOCK_ADDR, word, sizeof(word)>>2);
      for (u32 i = 0u; i < 4u; ++i) {
        flag[i] = word[i] == codewords[(T6_IMAGE_BLOCK_ADDR>>2)+i] ? ' ' : '>';
        if (flag[i] == '>') anyfail = true;
      }
      if (false) Eprintf("BH%d:(%u,%u) %s %s"
              "%c0x%x:0x%08x"
              "%c0x%x:0x%08x"
              "%c0x%x:0x%08x"
              "%c0x%x:0x%08x"
              "\n",
              mChipNum,nocc.x,nocc.y,
              anyfail ? "IXFAIL" : "IXGOOD",
              t6i.getName().c_str(),
              flag[0], (0<<2)+T6_IMAGE_BLOCK_ADDR, word[0],
              flag[1], (1<<2)+T6_IMAGE_BLOCK_ADDR, word[1],
              flag[2], (2<<2)+T6_IMAGE_BLOCK_ADDR, word[2],
              flag[3], (3<<2)+T6_IMAGE_BLOCK_ADDR, word[3]
              );

    }

    HostBlock hb;
    memset_s(&hb,0,sizeof(hb));
    mOurTLBs.readFromWords(tlbi, hostblockaddr, (u32*) &hb, sizeof(hb)>>2u);

    if (hb.mHBMagic != HostBlock::HBMAGIC) {
      bhl.printf(tag,"  BAD MAGIC 0x%08x @ 0x%08x\n",hb.mHBMagic, hostblockaddr);
      return -1;
    }
    if (hb.mHBCigam != HostBlock::HBCIGAM) {
      bhl.printf(tag,"  BAD CIGAM 0x%08x\n",hb.mHBCigam);
      return -2;
    }

    Eprintf("%.03f <<%s>> %u %u,%u [%s] SLOWSCAN GOOD MAGIC\n",
            runTimeSeconds(),
            tag.to_string().c_str(),
            tag.mChip, tag.mNoC0.x, tag.mNoC0.y,
            t6i.getName().c_str());

    static constexpr u32 SNAPSHOTS=3;
    u32 pcSnapshots[SNAPSHOTS][5];
    for (u32 i = 0;i < SNAPSHOTS; ++i) 
      mOurTLBs.readPCSnapshots(nocc, pcSnapshots[i]);
    std::string script_path = std::string(SPIKE_DIR)+"/scripts/pc3FIDLs.pl";
    std::string image_name = t6i.getName();
    for (u32 hart = HARTNUM_B; hart <= HARTNUM_NC; ++hart) {
      for (u32 i = 0; i < SNAPSHOTS; ++i) {
        char buf[11];
        std::snprintf(buf,sizeof(buf),"0x%06x",pcSnapshots[i][hart]);
        std::string cmd = script_path
          + " " + image_name
          + " " + buf;
        std::string fidlfunc = execShellCmd(cmd);
        size_t eol = fidlfunc.find('\n',0);
        size_t splitat = (eol==std::string::npos ? fidlfunc.size() : eol);
        std::string fidl = fidlfunc.substr(0,splitat);
        std::string func = splitat < fidlfunc.size() ? fidlfunc.substr(splitat+1,std::string::npos) : "";
        
        if (false)
          Eprintf("%.03f FIDL[%s] FUNC [%s]\n",
                  runTimeSeconds(),
                  fidl.c_str(),
                  func.c_str());
        std::string flag = info.mStuckDog[hart] ? "NOFID" : "LIVE";
        if (fidl == "") {
          Eprintf("%.03f %s[%s] %s %s PCs %s\n",
                  runTimeSeconds(),
                  BHTag::t6adc(mChipNum,hb.mNoC0.x,hb.mNoC0.y).c_str(),
                  t6i.getName().c_str(),
                  flag.c_str(),
                  hartName(hart),
                  buf);
        } else {
          std::string mark = makeMark(fidl, mChipNum, hb.mNoC0, hartName(hart), ((func=="")?std::string("PCs"):func)+" "+buf);
          Eprintf("%.03f %s[%s] %s %s\n",
                  runTimeSeconds(),
                  BHTag::t6adc(mChipNum,hb.mNoC0.x,hb.mNoC0.y).c_str(),
                  t6i.getName().c_str(),
                  flag.c_str(),
                  mark.c_str());
        }
      }
    }
    Eprintf("%.03f <<%s>> %u %u,%u [%s] SLOWSCAN PC SAMPLING COMPLETE\n",
            runTimeSeconds(),
            tag.to_string().c_str(),
            tag.mChip, tag.mNoC0.x, tag.mNoC0.y,
            t6i.getName().c_str());
    
    bool anystuck = false;
    for (u32 hart = 0u; hart < 5u; ++hart) {
      if (info.mLastWatchdog[hart] == hb.mPerHartWatchdog[hart]) {
        if (/*xxx*/ true || info.mStuckDog[hart]) {
          anystuck = true;
          if (/*XXX*/ true || hb.mPerHartFailFileID[hart] != 0) {
            const char * path = GET_PATH_FROM_FILE_ID(hb.mPerHartFailFileID[hart]);
            while (*path) if (*path++ == '/') break; // hack: eat / prefix
            std::string mark = makeMark(hb.mPerHartFailFileID[hart],
                                        hb.mPerHartFailFileLine[hart],
                                        mChipNum, hb.mNoC0, hartName(hart),
                                        getFailCodeString((FAILCode) hb.mPerHartStatus[hart]));
            Eprintf("%.03f %s[%s] STUCK? %s\n",
                    runTimeSeconds(),
                    BHTag::t6adc(mChipNum,hb.mNoC0.x,hb.mNoC0.y).c_str(),
                    t6i.getName().c_str(),
                    mark.c_str());
            if (true) {
              OurTLBs::StackBlock sb;
              Eprintf("%.03f %s %s REGZ sp: 0x%08x, ra: 0x%08x, fp: 0x%08x\n",
                      runTimeSeconds(),
                      BHTag::t6adc(mChipNum,hb.mNoC0.x,hb.mNoC0.y).c_str(),
                      t6i.getName().c_str(),
                      hb.mAtFailRegSP,
                      hb.mAtFailRegRA,
                      hb.mAtFailRegFP);

              u32 stackBaseAddr;
              u32 fpAddr = hb.mAtFailRegFP;
              u32 words = mOurTLBs.readHartStackAfterFail(nocc,hart,sb,hb.mAtFailRegSP,&stackBaseAddr);
              for (u32 w = 0; w < words; ++w) {
                u32 maybeaddr = sb[w];
                u32 thisAddr = stackBaseAddr + (w<<2);
                u8 frameFlag = ' ';
                bool pccheck = true;
                if (thisAddr  == fpAddr) {
                  frameFlag = '>';
                  pccheck = false;           // don't lookup fp values
                  if (w>1) fpAddr = sb[w-2]; // but link on
                } else if (thisAddr == fpAddr-4) {
                  frameFlag = '!';
                }
                if (frameFlag == ' ') continue; // drop args/locals?
                std::string maybefidl = "";
                std::string maybefunc;
                if (pccheck && maybeaddr >= 500)  //HACK
                  maybefidl = getFIDLIfAny(t6i.getName().c_str(),maybeaddr-4,&maybefunc); // -4 => hope for caller addr, not ret addr
                if (maybefidl != "") {
                  std::string mark = makeMark(maybefidl, mChipNum, hb.mNoC0, hartName(hart), maybefunc);

                  Eprintf("%.03f %s %s %s 0x%08x%csp[%u] = 0x%08x %s %s\n",
                          runTimeSeconds(),
                          BHTag::t6adc(mChipNum,hb.mNoC0.x,hb.mNoC0.y).c_str(),
                          t6i.getName().c_str(),
                          hartName(hart),
                          thisAddr,
                          frameFlag,
                          w, sb[w],
                          mark.c_str(),
                          tryASCIIParse(sb[w]).c_str());
                } else {
                  Eprintf("%.03f %s %s %s 0x%08x%csp[%u] = 0x%08x %s\n",
                          runTimeSeconds(),
                          BHTag::t6adc(mChipNum,hb.mNoC0.x,hb.mNoC0.y).c_str(),
                          t6i.getName().c_str(),
                          hartName(hart),
                          thisAddr,
                          frameFlag,
                          w, sb[w],
                          tryASCIIParse(sb[w]).c_str());
                }
              }
            }
          } 
        } else info.mStuckDog[hart] = true;
      } else {
        EACH(127,Eprintf("UNSTUK@%u %s %s wd%u\n",
                               __EACHNUM__,
                               BHTag::t6adc(mChipNum,hb.mNoC0.x,hb.mNoC0.y).c_str(),
                               hartName(hart),
                               hb.mPerHartWatchdog[hart]));
        info.mLastWatchdog[hart] = hb.mPerHartWatchdog[hart];
        info.mStuckDog[hart] = false;
      }
    }

    if (anystuck && !info.mHasBeenDumped) {
      dumpT6Image(t6i,tlbi);
      info.mHasBeenDumped = true;
    }

    Eprintf("%.03f <<%s>> %u %u,%u [%s] SLOWSCAN LIVENESS CHECKING COMPLETE\n",
            runTimeSeconds(),
            tag.to_string().c_str(),
            tag.mChip, tag.mNoC0.x, tag.mNoC0.y,
            t6i.getName().c_str());
    

    {
      HostBlock::LogBuffer & lb = hb.mLogBuffer;
      const u32 BUF_SIZE = sizeof(HostBlock::LogBuffer);
      u16 buf[BUF_SIZE+1u];
      u32 idx = 0u;
      while (!lb.isEmpty()) {
        lb.remove(buf[idx]);
        if (++idx >= BUF_SIZE)
          break;
      }
      Eprintf("%.03f <<%s>> %u %u,%u [%s] HOST SLOWSCAN DUMP %u\n",
              runTimeSeconds(),
              tag.to_string().c_str(),
              tag.mChip, tag.mNoC0.x, tag.mNoC0.y,
              t6i.getName().c_str(),
              idx);

      if (idx != 0u) {
        // UPDATE FLUSHED HostBlock!
        mOurTLBs.writeToWords(tlbi, hostblockaddr, (u32*) &hb, sizeof(hb)>>2u);

        buf[idx] = 0;
        Eprintf("%.03f %s[%s]<<<%s>>>%s[%s]\n",
                runTimeSeconds(),
                BHTag::t6adc(mChipNum,hb.mNoC0.x,hb.mNoC0.y).c_str(),
                t6i.getName().c_str(),
                buf,
                BHTag::t6adc(mChipNum,hb.mNoC0.x,hb.mNoC0.y).c_str(),
                t6i.getName().c_str());
      }
    }
    return 0;
  }  

}

