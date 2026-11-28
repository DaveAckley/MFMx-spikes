/* -*- C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later

#include "NRIUtils.h"
#include "Fail.h"
#include "HostBlock.h"
#include "ImageBlock.h"
#include "nanoprintf.h"
#include "EthSeam.h"

namespace MFM {
  extern HostBlock theHostBlock;

  template <class SUBEP, class SUBTCBLOCKSTG, u8 BLOCK_COUNT, u8 FORHART>
  void T6EP<SUBEP,SUBTCBLOCKSTG,BLOCK_COUNT,FORHART>::setPublicEPState(EPState newstate) { 
    ASSERT_RIGHT_HART();
    EPState & pubstate = getPublicEPState();
    pubstate = newstate;
    //HBPVAL(getNameFromEPState(pubstate));
    //HBPVAL(this->getName());
    //HBPTAG(&ps,&pubstate);
  }

  template <class SUBEP, class SUBTCBLOCKSTG, u8 BLOCK_COUNT, u8 FORHART>
  void T6EP<SUBEP,SUBTCBLOCKSTG,BLOCK_COUNT,FORHART>::configureDest(U8C ournoc0, U8C destnoc0, EndPointAddress destEPA) {
    ASSERT_RIGHT_HART();
    mDestNoC0 = destnoc0;
    this->setDestEPA(destEPA);
    BlockCode destbc = destEPA.mBlockCode;
    u8 destblockindex = destEPA.mBlockCodeIndex;

    // Set up dest block address
    LOGPTAG(CFDS,this->getName());
    LOGPVAL(getNameFromBlockCode(destbc));
    LOGPTAG(sBlkIdx,this->getSrcBlockCodeIndex());
    ImageBlockAddr iba;
    if (destnoc0 == PCIeTILE_NOC0) { // targetting our PCIe tile means dest is host

      // (0) find our own ImageBlockAddr for getSrcEPA().mBlockCode else bang
      // (1) find owniba.mHostChunkOffsetOpt != 255 or bang
      // (2) find u64 hostbaseaddr from hostblock lo,hi
      // (3) mDestBlockAddr = hostbaseaddr + 64*owniba.mHostChunkOffsetOpt
      ImageBlockHeader & ib = T6ImageBlock::getOurImageBlock();
      MFM_API_ASSERT(ib.isValid(),ILLEGAL_STATE); // (0.0)
      ImageBlockAddr iba = ib.findIBAIfAny(this->getSrcEPA().mBlockCode);
      MFM_API_ASSERT(iba.isValid(),ILLEGAL_STATE); // (0.1)
      u8 hchunk = iba.getHostChunkOffsetOpt();
      MFM_API_ASSERT(hchunk!=255u,NO_MATCH); // (1)
      const HostBlock & hb = theHostBlock;
      u64 hostbaseaddr = hb.getOurHostNoCBaseAddress(); // (2)
      mDestBlockAddr = hostbaseaddr + 64u * hchunk; // (3)
      u32 ourtlbi = U8C::makeTLBIFromNoCCoord(ournoc0);
      HBXTAG64(hbAddr,hostbaseaddr);
      HBXTAG64(mDBAdr,mDestBlockAddr);
      //HBPTAG(oNoC0,ournoc0);
      HBXTAG(tlbi,ourtlbi);
    } else if (U8C::isNoC0CoordAnETH(destnoc0)) {
      // eth-seam: the dest is an ETH tile, the OUT ring of an E1
      // channel.  There is no ImageBlockHeader to read there, so the
      // channel number rides in destEPA.mBlockCodeIndex and the
      // address comes straight from the shared layout (EthSeam.h).
      u8 channel = destblockindex;
      HBASSERT_LT((u32) channel, (u32) EthSeam::NCH_MAX);
      HBASSERT_EQ((u32) getStorageSizeFromBlockCode(destbc),
                  (u32) EthSeam::RING_BYTES);
      mDestBlockAddr = EthSeam::outRingAddr(channel);
      LOGPTAG(ethCh,channel);
    } else {
      // dest is T6
      bool ret = NRI3::findBlockCodeInNoC0(ournoc0, destnoc0, destbc, iba);
      LOGPTAG(t6dest0,destnoc0);
      LOGPTAG(dBlkIdx,destblockindex);
      HBASSERT_EQ(ret,true);
      HBASSERT_LT(destblockindex, iba.mStorageCount);
      mDestBlockAddr = iba.mBlockAddr + destblockindex * getStorageSizeFromBlockCode(destbc);
    }

    LOGPTAG64(dBA,mDestBlockAddr);
  }

  template <class SUBEP, class SUBTCBLOCKSTG, u8 BLOCK_COUNT, u8 FORHART>
  char * T6EP<SUBEP,SUBTCBLOCKSTG,BLOCK_COUNT,FORHART>::report(u32 size, char * buf) const
  {
    typename L1Data::CarIdxRB & crbi = this->getCarIdxs().mTheIdxs[L1Data::CarIdxs::COMM2COMP];
    typename L1Data::CarIdxRB & crbo = this->getCarIdxs().mTheIdxs[L1Data::CarIdxs::COMP2COMM];
    
    u32 used =
      npf_snprintf(buf,size,"%s%s",
                   crbi.isFull() ? "+" : (crbi.isEmpty() ? "-" : "*"),
                   crbo.isFull() ? "+" : (crbo.isEmpty() ? "-" : "*"));
    this->reportEP(size-used,buf+used);
    return buf;
  }

  template <class SUBEP, class SUBTCBLOCKSTG, u8 BLOCK_COUNT, u8 FORHART>
  typename T6EP<SUBEP,SUBTCBLOCKSTG,BLOCK_COUNT,FORHART>::SUBTC * T6EP<SUBEP,SUBTCBLOCKSTG,BLOCK_COUNT,FORHART>::popClosedTCPtrIfAny() const 
  { 
    ASSERT_RIGHT_HART();
    using CarIdxs = typename L1Data::CarIdxs;
    CarIdxs & idxs = this->getCarIdxs();
    //SNAP(2,HBPVAL(&idxs));
    u8 carindex;
    if (idxs.mTheIdxs[CarIdxs::COMP2COMM].remove(carindex)) {
      if (false)
        EACH(100'000,{
          LOGPTAG(popClo,this->getName());
          LOGPTAG(HN<-EP,__EACHNUM__);
        });
      //EACH(10'000,HBPTAG(GCDEP,carindex));
      SUBTC* carp = this->getCarPtrIfAny(carindex);
      if (!carp) LOGNOTE("NULLGO?");
      else {
        if (carp->getTCState() != TCState::CLOSED) {
          HBPTAG(popCloBadSt,getCarStateName(carp->getTCState()));
          LOGPTAG(popCloBadSt,getCarStateName(carp->getTCState()));
          return nullptr; // XXX HACK
        }
        HBASSERT_EQ(carp->getTCState(), TCState::CLOSED);
      }
      //      LOGPTAG(pspew,hexDump(carp));
      return carp;
    }
    //    EACH(1'000'000,LOGPTAG(emp,this->getName()));
    return nullptr;
  }

  template <class SUBEP, class SUBTCBLOCKSTG, u8 BLOCK_COUNT, u8 FORHART>
  bool T6EP<SUBEP,SUBTCBLOCKSTG,BLOCK_COUNT,FORHART>::shipTC(SUBTC & car, u8 carindex) {
    ASSERT_RIGHT_HART();
    
    u64 destcaraddr = mDestBlockAddr + CAR_SIZE*carindex;

    U8C ournoc0 = fAll.mNoC0;
    U8C destnoc0 = mDestNoC0;
    return shipTCTo(car,ournoc0,destnoc0,destcaraddr);
  }

  template <class SUBEP, class SUBTCBLOCKSTG, u8 BLOCK_COUNT, u8 FORHART>
  bool T6EP<SUBEP,SUBTCBLOCKSTG,BLOCK_COUNT,FORHART>::shipTCTo(SUBTC & car, U8C ournoc0, U8C destnoc0, u64 destcaraddr) {
    ASSERT_RIGHT_HART();

    u32 wordCount = car.getHeader().getPacketWords();

    if (U8C::isNoC0CoordAT6(destnoc0)) {
      s32 status = NRI3::initiateWriteToT6(ournoc0,(u32*) &car, wordCount, destnoc0, (u32) destcaraddr);
      /*
      Buf32 b32;
      LOGPTAG(>>>,destnoc0);
      LOGPTAG(@,strTag4Buf32(b32,&car));
      */
      return status > 0;
    }

    if (U8C::isNoC0CoordAnETH(destnoc0)) { // eth-seam: dest is an ETH tile's L1 (the E1 router's OUT ring); E1 ships it over the link
      s32 status = NRI3::initiateWriteToEthL1(ournoc0,(u32*) &car, wordCount, destnoc0, (u32) destcaraddr);
      return status > 0;
    }

    if (destnoc0 == PCIeTILE_NOC0) { // host target
      SNAP(100,HBPTAG(TC->HS,car.getName()));
      SNAP(100,HBPTAG64(TC->HS,destcaraddr));
      SNAP(100,HBPTAG(carWC,wordCount));
      SNAP(100,HBPTAG(carPL,car.currentTCSize()));
      SNAP(100,HBPTAG(TCstat,getCarStateName(car.getHeader().getTCState())));
      SNAP(100,HBPTAG(TCcomp,car.isComplete()));
      s32 status = NRI3::initiateWriteToHost(ournoc0,(u32*) &car, wordCount, destcaraddr);
      if (status == 0) HBPTAG(FAILSHIPHOST,wordCount);
      else {
        EACH(1'000,{
            HBPTAG(FROMT6,this->getName());
            HBPTAG(TOHOST,wordCount);
          });
      }
      return status > 0;
    }

    HBNOTE("NO-DEST?");
    /// DEBUG PRETEND WE SHIPT TO LOCK UP THIS CAR
    return true;
  }
  

  template <class SUBEP, class SUBTCBLOCKSTG, u8 BLOCK_COUNT, u8 FORHART>
  void T6EP<SUBEP,SUBTCBLOCKSTG,BLOCK_COUNT,FORHART>:: initT6EP(EndPointAddress srcEPA, bool isin, L1Data & l1data) {
    ASSERT_RIGHT_HART();
    MFM_API_ASSERT_L1_ADDRESS(&l1data);
    mL1Data = &l1data;
    //    HBMARK;
    HBPX(hartName(FORHART));
    HBPTAG(srcBLOCK_COUNT,BLOCK_COUNT);
    mDestNoC0 = { U8_MAX, U8_MAX }; // init to illegal addr
    this->initEP(srcEPA, this->getAtomicLock(), isin, CAR_COUNT, false);
  }
}
