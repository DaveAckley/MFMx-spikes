// SPDX-License-Identifier: GPL-3.0-or-later
#include "QuietBox.h"
#include "Blackhole.h"
#include "HostUtils.h"
#include "ImageCode.h"
#include "HostRandom.h"
#include "HostColors.h"
#include "ZHostDecompressor.h"
#include "BGRImage.h"

namespace MFM {
  BGRImageHD QuietBox::t6gridRenderBlock;
  std::atomic<u16> QuietBox::pixelEpochs[QuietBox::PIXEL_EPOCHS];
  std::atomic<u64> QuietBox::painters[QuietBox::PIXEL_EPOCHS];
  std::atomic<u32> QuietBox::pixelHistory[QuietBox::PIXEL_EPOCHS*QuietBox::PIXEL_HISTORY];
  std::atomic<u32> QuietBox::newestEpoch{0u};

  QuietBox theQuietBox;

  QuietBox::QuietBox() = default;

  QuietBox & QuietBox::get() {
    return theQuietBox;
  }

  void QuietBox::addBlackhole(Blackhole & bh) {
    u32 chipnum = bh.getChipNumber();
    MFM_API_ASSERT(chipnum < MAX_BLACKHOLES,OUT_OF_ROOM);
    MFM_API_ASSERT(mBHPtrs[chipnum] == 0,DUPLICATE_ENTRY);
    mBHPtrs[chipnum] = &bh;
  }

  Blackhole * QuietBox::getBlackholeIfPresent(u32 chipnum) const {
    MFM_API_ASSERT(chipnum < MAX_BLACKHOLES,OUT_OF_ROOM);
    return mBHPtrs[chipnum];
  }
    
  std::string QuietBox::to_repr() const {
    std::string ret = "<QuietBox";
    for (u32 i = 0; i < MAX_BLACKHOLES; ++i) {
      if (getBlackholeIfPresent(i))
        ret += " BH" + std::to_string(i);
      else
        ret += " _";
    }
    ret += ">";
    return ret;
  }

  std::string DG::to_string(const DG::Coord c) {
    std::string ret = "@(";
    ret += std::to_string(c.x);
    ret += "," + std::to_string(c.y);
    ret += ")";
    return ret;
  }

  std::string DG::to_string(const DG::Address a) {
    std::string ret = "@@(";
    if (!a.isValid()) {
      ret += "invalid)";
      return ret;
    }
    ret += "bh#" + std::to_string(a.mChipNum);
    ret += " c#" + std::to_string(a.mCellNum.x);
    ret += "," + std::to_string(a.mCellNum.y);
    ret += " s#" + std::to_string(a.mT6GridC.x);
    ret += "," + std::to_string(a.mT6GridC.y);
    ret += ")";
    return ret;
  }

  ImageBlockAddr * QuietBox::findBCInCell(ImageManager & im, const BlockCode bc, const CellBlock cb, U8C & cellp) {
    for (u8 y = 0u; y < cb.mCellSize.y; ++y) {
      for (u8 x = 0u; x < cb.mCellSize.x; ++x) {
        U8C atcp(x,y);
        u8 ic = cb.getImageAtCellPos(atcp);
        std::string ikey = im.getIKeyIfAny(ic);
        T6Image & img = im.getT6Image(ikey); // or bang
        ImageBlockAddr * ibap = img.getImageBlockAddrForBlockCodeIfAny(BC_T6GRID);
        if (ibap) {
          cellp = atcp;
          return ibap;
        }
        /*
        Eprintf("\n %s (%u,%u) ic %u %s = %p\n",
                __FUNCTION__,
                x,y,ic,ikey.c_str(),ibap);
        */
      }
    }

    return 0;               // blockcode not found
  }

  void QuietBox::loadMaps(ImageManager & im, u32 bhc) {
    Blackhole * bhp = getBlackholeIfPresent(bhc);
    MFM_API_ASSERT_NONNULL(bhp);
    Blackhole & bh = *bhp;
    OurTLBs & tlbs = bh.getOurTLBs();

    for (u32 tlbi = OurTLBs::AHAX_TLBI_L1_FIRST_UNI;
         tlbi <= OurTLBs::AHAX_TLBI_L1_LAST_UNI;
         ++tlbi) {
      OurTLBs::TLBInfo & info = tlbs.getTLBInfo(tlbi);
      const T6Image & image = info.getDeployedImageOrDie();
      u32 ic = image.getImageCode();
      if (ic != IC_HUB) continue;

      CellBlock cb = image.copyCellBlockOrDie();
      U8C stride = cb.mCellStride;
      U16C c = DG::getChipOrigin(bhc); 
      U16C o = c + DG::getTLBIOrigin(tlbi,stride); 
      
      const T6GridInfo & t6gi = getT6GridInfoFor(DG::Coord(o.x+13,o.y+11)); // not origin for test
      Eprintf("loadMaps(BH#%u,%u,%s) co(%u,%u) -> %u@0x%08x\n",
              bhc,
              tlbi,
              getNameFromImageCode((ImageCode) ic),
              t6gi.mT6GridOrigin.x,t6gi.mT6GridOrigin.y,
              t6gi.mTLBI, t6gi.mT6GridL1Base
              );
    }
  }

  const T6GridInfo & QuietBox::getT6GridInfoFor(const DG::Coord to) {
    const U16C t6siz = DG::getSingleT6GridBaseSize();
    const U16C gridoff = DG::getGlobalGridOffset(); //< b/c no cache at N and W
    const T6GridIndex t6grididx = T6GridIndex((to.x/* + t6siz.x - 1*/) / t6siz.x, (to.y/* + t6siz.y - 1*/) / t6siz.y);
    //    const DG::Coord t6origin = DG::Coord(t6grididx.x * t6siz.x - 4, t6grididx.y * t6siz.y - 4); // HACK4XXX
    const U16C hubo = DG::hubGridOrigin(t6grididx.x, t6grididx.y); // (DG.h, tested)
    const DG::Coord t6origin = DG::Coord(hubo.x, hubo.y);
    auto item = mT6GridInfoByCoordMap.find(t6grididx);
    if (item != mT6GridInfoByCoordMap.end()) return item->second; // Hit!

    // Need to do the lookup
    T6GridInfo value;
    
    do { // so we can break

      value.mT6GridOrigin = t6origin; // begin populating
      value.mDGAddress = DG::mapCoordToAddress(t6origin); // store t6grid origin, not 'to' directly

      if (false) {
        BHTag tag(TagType::HOSTCT,5);
        EACH(100'000,{
            KTprintf(tag,"GIDPIX t6siz = (%u,%u), to = (%u,%u), t6gidx = (%u,%u), t6org = (%u,%u), dg = (%u,%u), cn = (%u,%u), #%u\n",
                     t6siz.x, t6siz.y,
                     to.x, to.y,
                     t6grididx.x, t6grididx.y,
                     t6origin.x, t6origin.y,
                     value.mDGAddress.mT6GridC.x, value.mDGAddress.mT6GridC.y,
                     value.mDGAddress.mCellNum.x, value.mDGAddress.mCellNum.y,
                     value.mDGAddress.mChipNum
                     );});
      }

      
      if (!value.mDGAddress.isValid()) break;

      Blackhole * bhp = getBlackholeIfPresent(value.mDGAddress.mChipNum);
      if (!bhp) { value.mDGAddress.mValidAddr = false; break; }
      
      NSIM nsim;
      Blackhole & bh = *bhp;
      ImageManager & im = nsim.g();
      Layout & layout = nsim.getActiveLayout();
      std::string cellname = layout.getCellnameForChip(value.mDGAddress.mChipNum);
      Cell * cellp = im.getCells().getItemIfAny(cellname);
      MFM_API_ASSERT_NONNULL(cellp);
      CellBlock cb;
      if (!cellp->configureCellBlock(im,cb)) FAIL(INCOMPLETE_CODE);
      // find first cellp that supports BC_T6GRID
      // die if none
      U8C cellc;
      ImageBlockAddr * ibap = findBCInCell(im,BC_T6GRID,cb,cellc);
      MFM_API_ASSERT_NONNULL(ibap);
      
      // map cellp to (ct6 and then) tlbi
      U8C celloriginct6 = value.mDGAddress.mCellNum * cb.mCellStride;
      U8C gridct6 = celloriginct6 + cellc;
      u32 tlbi = U8C::makeTLBIFromCT6Coord(gridct6);

      // find actual l1 address
      u32 t6gridl1base = ibap->mBlockAddr;

      // load cache
      value.mTLBI = tlbi;
      value.mT6GridL1Base = t6gridl1base;
    } while (0);
    mT6GridInfoByCoordMap[t6origin] = value;
    ChipAndTLBI key(value.mDGAddress.mChipNum,value.mTLBI);
    mT6GridInfoByChipAndTLBIMap[key] = &mT6GridInfoByCoordMap[t6origin];
    return mT6GridInfoByCoordMap[t6origin];
  }

  bool QuietBox::storeP4Atom(const DG::Coord to, const P4Atom atom) {
    DG::Address a = DG::mapCoordToAddress(to);
    if (!a.isValid()) return false;
    if (a.mChipNum >= MAX_BLACKHOLES) return false;  // not a fatal draw
    Blackhole * bhp = getBlackholeIfPresent(a.mChipNum);
    if (!bhp) return false;
    NSIM nsim;
    Blackhole & bh = *bhp;
    ImageManager & im = nsim.g();
    Layout & layout = nsim.getActiveLayout();
    std::string cellname = layout.getCellnameForChip(a.mChipNum);
    Cell * cellp = im.getCells().getItemIfAny(cellname);
    MFM_API_ASSERT_NONNULL(cellp);
    CellBlock cb;
    if (!cellp->configureCellBlock(im,cb)) FAIL(INCOMPLETE_CODE);
    // find first cellp that supports BC_T6GRID
    // die if none
    U8C cellc;
    ImageBlockAddr * ibap = findBCInCell(im,BC_T6GRID,cb,cellc);
    MFM_API_ASSERT_NONNULL(ibap);

    // map cellp to (ct6 and then) tlbi
    U8C celloriginct6 = a.mCellNum * cb.mCellStride;
    U8C gridct6 = celloriginct6 + cellc;
    u32 tlbi = U8C::makeTLBIFromCT6Coord(gridct6);

    // find actual l1 address
    u32 t6gridl1base = ibap->mBlockAddr;
    u32 atomoffset = T6Grid::getByteOffsetToT6GridAtom(a.mT6GridC);
    u32 destbyteaddr = t6gridl1base + atomoffset;

    // INITIATE THE FUCKING WRITE!
    OurTLBs & ourtlbs = bh.getOurTLBs();
    ourtlbs.writeToWords(tlbi,destbyteaddr, (u32*) &atom, sizeof(P4Atom)/sizeof(u32));
    
    Eprintf("\nstoreP4Atom(%s aka %s, ..) cn:%s -> tlbi(%u) [0x%08x+%u]\n",
            DG::to_string(to).c_str(),
            DG::to_string(a).c_str(),
            cellname.c_str(),
            tlbi,
            t6gridl1base,
            atomoffset
            );
    return ibap!=0;
  }

  std::string QuietBox::phaseIndices() {
    std::string ret = "";
    for (u32 chip = 0; chip < MAX_BLACKHOLES; ++chip) {
      if (chip != 0) ret += "/";
      Blackhole *bhp = getBlackholeIfPresent(chip);
      if (!bhp)
        ret += "x";
      else 
        ret += std::to_string(bhp->getOurTLBs().phaseIndex());
    }
    return ret;
  }

  std::string QuietBox::onPhases() {
    std::string ret = "";
    for (u32 chip = 0; chip < MAX_BLACKHOLES; ++chip) {
      if (chip != 0) ret += "/";
      Blackhole *bhp = getBlackholeIfPresent(chip);
      if (!bhp)
        ret += "x";
      else 
        ret += std::to_string(bhp->getOurTLBs().getOnPhase());
    }
    return ret;
  }

  std::string QuietBox::loggingSummary() {
    OutputCount & oc = OutputCount::get();
    std::size_t count = oc.getTotalOutput();
    return size4(count);
  }

  void QuietBox::shootPHASER(PhaserBolt::Cmd cmd, std::vector<s32> args) {
    HTprintf("%u QuBo::shootPHASER %s \n",gettid(),PhaserBolt::phaserCmdName(cmd));
    std::shuffle(mBHNumbers.begin(),mBHNumbers.end(),hostPRNG);
    for (u32 i = 0; i < mBHNumbers.size(); ++i) {
      u32 chip = mBHNumbers[i];
      Blackhole *bhp = getBlackholeIfPresent(chip);
      if (!bhp) continue;
      Blackhole & bh = *bhp;
      bh.getOurTLBs().shootPHASER(cmd,args);
    }
  }

  void QuietBox::firePHASER(PhaserBolt::Cmd cmd, std::vector<s32> args) {
    HTprintf("%u QuBo::firePHASER %s \n",gettid(),PhaserBolt::phaserCmdName(cmd));
    std::shuffle(mBHNumbers.begin(),mBHNumbers.end(),hostPRNG);
    for (u32 i = 0; i < mBHNumbers.size(); ++i) {
      u32 chip = mBHNumbers[i];
      Blackhole *bhp = getBlackholeIfPresent(chip);
      if (!bhp) continue;
      Blackhole & bh = *bhp;
      bh.getOurTLBs().firePHASER(cmd,args);
    }
  }

  void QuietBox::initSimGrid() {
    Eprintf("QB::initSimGrid HARO\n");
    const P4Atom a = P4Atom::makeEmptyAtom(); 
    for (u32 x = 0; x < DG::ACTIVE_GRID_WIDTH; ++x) {
      for (u32 y = 0; y < DG::ACTIVE_GRID_HEIGHT; ++y) {
        mFullSimGrid[x][y] = a;
      }
    }
  }

  /* A new selector repaints the whole picture at once from the host's
     copy of the grid, as the reports would draw it, so a still atom
     changes color too. */
  u32 QuietBox::setColorSelector(u32 sel) {
    HostColors::get().setSelector(sel);
    BGRImageHD & bgr = getT6GridImage();
    u32 painted = 0u;
    for (u32 x = 0; x < DG::ACTIVE_GRID_WIDTH; ++x) {    // a site is its pixel
      for (u32 y = 0; y < DG::ACTIVE_GRID_HEIGHT; ++y) {
        bgr.setPixel(U16C(x, y),
                     ZHostDecompressor::atomColor(mFullSimGrid[x][y]));
        ++painted;
      }
    }
    return painted;
  }

  u32 QuietBox::getColorSelector() {
    return HostColors::get().getSelector();
  }

  std::string QuietBox::describeColors() {
    return HostColors::get().describe();
  }

  std::map<std::string,u64> QuietBox::colorStats() {
    const HostColors & hc = HostColors::get();
    const HostColors::Stats s = hc.stats();
    return {
      {"selector", hc.getSelector()},
      {"calls", s.mCalls},
      {"hits", s.mHits},
      {"runs", s.mRuns},
      {"run_ns", s.mRunNs},
      {"collisions", s.mCollisions},
      {"raced", s.mRaced},
      {"faults", hc.faults()},
    };
  }

  std::map<u32,u64> QuietBox::census() {
    u64 counts[P4Atom::INACCESSIBLE_TYPE + 1u] = { };
    // the occupied box rides along (Liv 2026-12-10: auto zoom by type):
    // a row's flag ORs in each of its sites, a column's is its own
    u8 rowOcc[DG::ACTIVE_GRID_HEIGHT] = { };
    u32 x0 = DG::ACTIVE_GRID_WIDTH;
    u32 x1 = 0u;
    for (u32 x = 0; x < DG::ACTIVE_GRID_WIDTH; ++x) {
      u32 colOcc = 0u;
      for (u32 y = 0; y < DG::ACTIVE_GRID_HEIGHT; ++y) {
        const u32 t = mFullSimGrid[x][y].getType();   // 9 bits: 0..511
        ++counts[t];
        const u32 occ = (u32) (t != P4Atom::EMPTY_TYPE) &
          (u32) (t != P4Atom::INACCESSIBLE_TYPE);
        colOcc |= occ;
        rowOcc[y] |= (u8) occ;
      }
      if (colOcc) {
        if (x < x0) x0 = x;
        x1 = x + 1u;
      }
    }
    u64 box = OCC_BOX_EMPTY;
    if (x0 < x1) {
      u32 y0 = 0u;
      while (!rowOcc[y0]) ++y0;
      u32 y1 = DG::ACTIVE_GRID_HEIGHT;
      while (!rowOcc[y1 - 1u]) --y1;
      box = (u64) x0 | (u64) y0 << 16 | (u64) x1 << 32 | (u64) y1 << 48;
    }
    mOccupiedBox.store(box, std::memory_order_relaxed);
    std::map<u32,u64> ret;
    for (u32 t = 0; t <= P4Atom::INACCESSIBLE_TYPE; ++t) {
      if (counts[t]) ret[t] = counts[t];
    }
    return ret;
  }

  std::vector<u32> QuietBox::occupiedBox() {
    const u64 b = mOccupiedBox.load(std::memory_order_relaxed);
    if (b == OCC_BOX_UNKNOWN) return {0u};              // no census yet
    if (b == OCC_BOX_EMPTY) return {1u};                // nothing occupied
    return {1u, (u32) (b & 0xffffu), (u32) (b >> 16 & 0xffffu),
            (u32) (b >> 32 & 0xffffu), (u32) (b >> 48)};
  }
}
