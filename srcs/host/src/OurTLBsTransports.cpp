// SPDX-License-Identifier: GPL-3.0-or-later
// OurTLBs: the T6 -> host transports.  Each tile ships log cars and (hubs)
// acache cars into pinned host RAM; the transport thread
// (Blackhole::startTransportThread) calls updateTransports, which takes
// every complete car, hands it on (the tile's log; the hub's ZHD), and
// sends an empty car back to the tile (shipCarToT6, ordered).
#include <atomic>
#include "OurTLBs.h"
#include <cstring>
#include "TC.h"
#include "BHLog.h"
#include "XMark.h"
#include "LiveAER.h" // live mAER tap in updateLogBlocks
#include "Constants.h"
#include "HostUtils.h"
#include "BlockCode.h"
#include "Blackhole.h"
#include "ZHostDecompressor.h"

namespace MFM {

  // An emptied car goes back like every TC block the host writes: body
  // first, header and footer last (writeToWordsOrdered), so the tile
  // never takes a car whose markers say "empty, yours" while old words
  // are still on their way.  The acache cars have gone this way since
  // 4573687; the log cars since 2026-12-11 (were writeToWords).
  void OurTLBs::shipCarToT6(u32 tlbi, u32 destByteAddr, void * car,
                            u32 bytes) {
    writeToWordsOrdered(tlbi, destByteAddr, (u32*) car, bytes >> 2);
  }

  void OurTLBs::updateTransports() {
    for (u32 tlbi = TLBI_FIRST_TILE; tlbi <= TLBI_LAST_TILE; ++tlbi) {
      updateLogBlocks(tlbi);
      updateACacheBlocks(tlbi);
    }
  }

  void OurTLBs::updateLogBlocks(u32 tlbi) {
    TLBInfo & tin = getTLBInfo(tlbi);
    const T6Image * image = tin.getDeployedImageIfAny();

    if (!image || tin.mLogTransportBlockStart == 0) { // no image? no log block?
      HTprintf("BH%u NOLOGBLOCK? tlbi=%u\n",mDevChipNum,tlbi);
      return;
    }

    LogBlockStg & stg = getLogBlockStgHost(tlbi);

    for (u32 tries = 0u; tries < LogBlockStg::CAR_COUNT; ++tries) {
      u32 car = tin.getLogBlockIndex();
      LogBlockStg::CAR_TYPE & lc = stg.getTC(car);

      U16C addr = U16C::makeNoCCoordFromTLBI(tlbi);
      if (!lc.isComplete() || lc.getTCState() != TCState::INBOUND_DEPARTED)
        break;

      EACH(1'000'000,HTprintf("upLBKTK (%u,%u) COMPL\n",addr.x,addr.y));
      LogBlockPayload & lb = lc.payload();
      BHTag tag(TagType::T6TADR,mDevChipNum,addr.x,addr.y);

      EACH(1,KTprintf(tag,"LOGBLK%u\n",__EACHNUM__));
      {                     // deal with the passengers
        membuf ibuf((char*) lb.mData, lb.mDataUsed);

        std::istream is(&ibuf);
        std::ofstream log = getOStreamLogForKey(tag);
        XMark xm(log);
        EACH(1'000'000,HTprintf("upLBKTK (%u,%u) PARS\n",addr.x,addr.y));
        U8C noc = U8C::makeNoCCoordFromTLBI(tlbi);
        while (xm.parseFromIStream(is,noc,mDevChipNum,lb.mTicksBase)) {
          LiveAER::get().noteMark(mDevChipNum, noc.x, noc.y,
                                  xm.mTickStamp, xm.mMsg); //< live mAER
          xm.formatToOStream();
        }
      }

      lc.reset();           // clean the car
      lc.openTC();          // set state open
      lb.init();            // init the payload
      lc.closeTC(lb.getCurrentPayloadSize());
      lc.setDepartingTC(TCState::OUTBOUND_DEPARTED);
      shipCarToT6(tlbi, tin.mLogTransportBlockStart + car * sizeof(lc),
                  &lc, lc.currentTCSize());
      tin.advanceLogBlockIndex(); // check next car
    }
  }

  void OurTLBs::updateACacheBlocks(u32 tlbi) {
    TLBInfo & tin = getTLBInfo(tlbi);
    const T6Image * image = tin.getDeployedImageIfAny();

    if (!image || tin.mACacheTransportBlockStart == 0) // no image? no acache block?
      return;

    ACacheBlockStg & stg = getACacheBlockStgHost(tlbi);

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

      if (!ac.isComplete() || ac.getTCState() != TCState::INBOUND_DEPARTED)
        break;

      tin.mACBPacketsReceived++;
      if (!prbi.add(ZHostDecompressor::CarACB(car,&ac)))
        break;

      tin.mCarsOutMask |= (1u << car);
      tin.advanceACacheBlockIndex(); // check next car
    }

    // RETURN ANY CARS BACK FROM ZHD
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
      shipCarToT6(tlbi, tin.mACacheTransportBlockStart + car * sizeof(oc),
                  &oc, oc.currentTCSize());
    }
  }

}
