#pragma once        /* -*- C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later

#include "DefinedConstants.h" // for T6_IMAGE_BLOCK_ADDR
#include "itype.h"
#include "utils.h"
#include "TTKMDStuff.h"
#include "OurTLBs.h"
#include "HostBlock.h"
#include "T6Image.h"
#include "BGRImage.h"

#include "T6Grid.h" // HACK TO ACCESS HUB T6Grids
#include "QuietBox.h"
#include "ZHostDecompressor.h"

namespace MFM {
  class CodeManager {
  public:
    CodeManager(u32 chipNum, OurTLBs & tlbs)
      : mChipNum(chipNum)
      , mOurTLBs(tlbs)
      , mLastTLBISlowScanned(U32_MAX)
      , mStartDecayType(U16_MAX)
      , mCachePolicy(0)
      , mEveryEvent(false)
      , mElideCaches(false)
    {
    }
    void setStartDecayType(u16 val) { mStartDecayType = val; }
    void setCachePolicy(u8 val) { mCachePolicy = val; } //< CachePolicyId, applied at deploy
    void setEveryEvent(bool on) { mEveryEvent = on; }   //< HBF_EVERY_EVENT, applied at deploy
    void setElideCaches(bool on) { mElideCaches = on; } //< HBF_ELIDE_CACHES, applied at deploy
    s32 deployRISCVCodeFromImage(const T6Image & image, u8 toTLBI) ;
    void deployPhysics(const T6Image & image, u32 tlbi) ; //< after the code

    u8 * extractRISCVCodeFromTLBI(u32 baseaddress, u32 rvsize, u8 toTLBI) ;
    void dumpT6Image(const T6Image & image, u8 fromTLBI) ;

    /** Write the whole L1 (MEM_L1_SIZE bytes) of the tile at NoC0
        coordinates (x,y) of this chip to 'path'.  Returns 1 if written,
        0 if (x,y) is not a Tensix tile (nothing done), -1 if the file
        could not be written.  Reads only: safe while the tile runs. */
    s32 dumpTileL1(u32 x, u32 y, const std::string & path) ;

    void releaseTheHounds() ;

    void assertGoodMagic() ;

    // a tile's HostBlock ring text to tiles/atCXY.mfmk (assertGoodMagic)
    void writeHostBlockRing(u32 tlbi, u32 hostblockaddr,
                            const std::string & text) ;
    s32 awaitResults() ;

    s32 scanHubGrid() ;
    BGRImageHD & clearT6GridImage() ;
    BGRImageHD & renderT6GridToImage(const T6Grid& t6g, const T6GridInfo & t6i) ;

    u32 readT6GridTotalChanges(T6Grid& t6g, u32 tlbi) ;
    void readAndDisplayT6Grid(T6Grid& t6g, u32 tlbi) ;

    std::string getFIDLIfAny(const char * imageName, u32 codeByteAddr, std::string * optfuncptr) ;

    s32 slowScanHostBlocks() ;

    typedef std::function< void(BHTag t6, HostBlock & hb, u8 oldfail, u8 newfail) > T6FailCallback;
    u32 newFails(T6FailCallback cb) ;

    typedef u32 HubTLBI;
    typedef u32 ChangeCount;
    struct HubValue {
      HubValue()
        : mChangeCount(0)
        , mTLBI(U32_MAX)
      { }

      void init(HubTLBI tlbi, u32 chipnum ) ;

      ZHostDecompressor mZHD;
      ChangeCount mChangeCount;
      HubTLBI mTLBI;
      u32 mChipNum;
      U8C mHubInGridCoord;
      U8C mSuperCellCoord;
    };

    void writeCacheSites(QuietBox& qb, u32 currentLeader, bool tofollowers) ;
    void pushGlobalSitesToIHLeaderCaches(HubValue & hv) ;
    void pushGlobalSitesToIHFollowerSites(HubValue & hv) ;

    void addHub(u32 tlbi,u32 chipNum) {
      MFM_API_ASSERT(!definedHubTLBI(tlbi),DUPLICATE_ENTRY);
      mHubTLBIToHubValue.try_emplace(tlbi);
      mHubTLBIToHubValue[tlbi].init(tlbi,chipNum);
    }

    HubValue& getHubValue(u32 tlbi) {
      MFM_API_ASSERT(definedHubTLBI(tlbi),ILLEGAL_ARGUMENT);
      return mHubTLBIToHubValue[tlbi];
    }

  private:
    typedef std::unordered_map<HubTLBI,HubValue> HubTLBIToHubValue;
    HubTLBIToHubValue mHubTLBIToHubValue;
    bool definedHubTLBI(u32 tlbi) {
      return mHubTLBIToHubValue.find(tlbi) != mHubTLBIToHubValue.end();
    }

    u32 mChipNum;
    OurTLBs & mOurTLBs;
    u32 mLastTLBISlowScanned;
    u16 mStartDecayType;
    u8 mCachePolicy;             //< CachePolicyId for the hubs' HostFlags
    bool mEveryEvent;            //< honest AER: HBF_EVERY_EVENT for the hubs
    bool mElideCaches;           //< keep shared bands: HBF_ELIDE_CACHES for the hubs
  };
}


