#pragma once   /* -*- C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later
#include "TCCommon.h"

namespace MFM {

  class EPBase; // FORWARD
  
  template <class SUBTC>
  struct TCBase {

    // self(): access this by subtype
    SUBTC& self() { return static_cast<SUBTC&>(*this); }
    SUBTC const & self() const { return static_cast<SUBTC const&>(*this); }

    // "API": SUBTC must implement all of these!

    const char * getName() const { return self().getName(); }
    const char * formatTC(EPBase& epb) { return self().formatTC(epb); }

    u32 getMaxPayloadSize() const { return self().getMaxPayloadSize(); }
    u32 getMaxPacketSize() const { return self().getMaxPacketSize(); }
    TCMarker getMarkerAt(u32 word) const { return self().getMarkerAt(word); }
    TCMarker & getMarkerAt(u32 word) { return self().getMarkerAt(word); }

    //TCWord getWordAt(u32 word) const { return self().getWordAt(word); }
    //TCWord & getWordAt(u32 word) { return self().getWordAt(word); }
    bool readyToClose(TCOpsData & tms, u32 msnow) const { return self().readyToClose(tms,msnow); }
    void reset() { return self().reset(); }

    // SERVICES
    TCState getTCState() const { return getHeader().getTCState(); }

    u32 currentTCSize() const {
      return TCMarker::getPacketBytesFromTCMSize(getHeader().getTCSizeCode());
    }

    void writeMarkers(TCMarker m) {
      getHeader() = m;                    // write header
      if (TCMarker::hasAnkle(m.mTCMSize)) // if this size has an ankle
        getAnkleOrDie() = m;              // write it too
      getFooter() = m;                    // finally, write footer
    }

    void resetTC() {
      FAIL(INCOMPLETE_CODE);
    }

    void openTC() {
      TCMarker & h = getHeader();
      h.mTCMState = TCState::OPEN; // no bump nonce, no write markers
    }

    void setDepartingTC(TCState departingState) {
      TCMarker h = getHeader();
      if (h.getTCState()!=TCState::CLOSED) {
        HBPTAG(PREFAIL,getName());
        HBPTAG(PREFAILsize,currentTCSize());
        HBPTAG(PREFAILnext,getCarStateName(departingState));
      }
      HBASSERT_EQ(h.getTCState(),TCState::CLOSED);
      // tcmSize was set at closing
      h.mTCMNonce++;
      h.mTCMState = departingState;
      writeMarkers(h);
    }

    void closeTC(u32 finalPayloadBytes) {
      if (finalPayloadBytes > getMaxPayloadSize()) {
        HBPTAG(COORF,finalPayloadBytes);
        HBPTAG(COORM,getMaxPayloadSize());
      }
      MFM_API_ASSERT(finalPayloadBytes <= getMaxPayloadSize(), OUT_OF_ROOM);

      TCMarker h = getHeader();
      // XXX SHOULD BE: HBASSERT_EQ(h.getTCState(),TCState::OPEN);
      if (h.getTCState() != TCState::OPEN) {
        // NO LOG DEBUG IN PATHS THAT CAN INCLUDE LOGGING! LOGPTAG(!OPNL,getCarStateName(h.getTCState()));
        HBPTAG(!OPNH,getCarStateName(h.getTCState()));
      }
      h.reinit(finalPayloadBytes, TCState::CLOSED); // sets tcmSize here
      writeMarkers(h);
    }

    u32 getMaxWordSize() const { return getMaxPacketSize()/4u; }

    TCMarker getHeader() const { return getMarkerAt(0); }
    TCMarker & getHeader() { return getMarkerAt(0); }

    TCMarker getAnkle() const {
      TCMarker h = getHeader();

      u32 ai = TCMarker::getAnkleWordIndex(h.mTCMSize); // will be 0u if no ankle
      if (ai == 0u) return h;                          // and then return header
      MFM_API_ASSERT(ai < getMaxWordSize(),ARRAY_INDEX_OUT_OF_BOUNDS);
      return getMarkerAt(ai);
    }

    TCMarker & getAnkleOrDie() {
      TCMarker h = getHeader();

      //      HBPTAG(gAODz,(u32) h.mTCMSize);
      //      HBPTAG(gAODw,TCMarker::getPacketWordsFromTCMSize(h.mTCMSize));
      u32 ai = TCMarker::getAnkleWordIndex(h.mTCMSize); 
      if (!(ai > 0u && ai < getMaxWordSize())) { // about to die: say why first
        HBPTAG(gAODh,h.getU32());          // header as read back
        HBPTAG(gAODz,(u32) h.mTCMSize);
        HBPTAG(gAODi,ai);
        HBPTAG(gAODx,getMaxWordSize());
      }
      MFM_API_ASSERT(ai > 0u && ai < getMaxWordSize(),ARRAY_INDEX_OUT_OF_BOUNDS); // die if no ankle
      //      HBXTAG(gAODh,h.getU32());
      //      HBPTAG(gAODi,ai);
      //      HBPTAG(gAODx,getMaxWordSize());
      return getMarkerAt(ai);
    }

    TCMarker getFooter() const {
      TCMarker h = getHeader();

      u32 fi = TCMarker::getFooterWordIndex(h.mTCMSize);
      MFM_API_ASSERT(fi > 0u && fi < getMaxWordSize(),ARRAY_INDEX_OUT_OF_BOUNDS);
      return getMarkerAt(fi);
    }

    TCMarker & getFooter() {
      TCMarker h = getHeader();

      u32 fi = TCMarker::getFooterWordIndex(h.mTCMSize);
        
      MFM_API_ASSERT(fi > 0u && fi < getMaxWordSize(),ARRAY_INDEX_OUT_OF_BOUNDS);
      return getMarkerAt(fi);
    }

    const char * packetStatus(const char * pre4) const {
      constexpr u8 PRE = 5;
      constexpr u8 BUF_SIZ = 8+PRE;
      static char buf[BUF_SIZ];
      memset_s(buf,'.',BUF_SIZ);
      buf[BUF_SIZ-1] = 0;

      if (pre4 != 0) {
        for (u32 i = 0; i < PRE; ++i) {
          if (pre4[i] == 0) break;
          buf[i] = pre4[i];
        }
        buf[4] = '/';
      }
      TCMarker h = getHeader();
      if (!h.isValid()) return buf;
      buf[PRE+0] = 'h';

      TCMarker f = getFooter();
      if (!f.isValid()) return buf;
      buf[PRE+1] = 'f';
      if (h != f) return buf;
      buf[PRE+2] = '=';
      if (TCMarker::hasAnkle(h.mTCMSize)) {
        buf[PRE+3] = 'a';
        TCMarker a = getAnkle();
        if (!a.isValid()) return buf;
        buf[PRE+4] = 'A';
        if (h != a) return buf;
        buf[PRE+5] = '=';
      }
      buf[PRE+6] = 'C';
      return buf;
    }

    bool isComplete() const {
      TCMarker h = getHeader();
      if (!h.isValid()) return false;
      TCMarker f = getFooter();
      if (!f.isValid()) return false;
      if (h != f) return false;
      if (TCMarker::hasAnkle(h.mTCMSize)) {
        TCMarker a = getAnkle();
        if (!a.isValid()) return false;
        if (h != a) return false;
      }
      return true;
    }
    
  protected:
    TCBase() = default; // don't make these
    ~TCBase() = default; 

  };
}
