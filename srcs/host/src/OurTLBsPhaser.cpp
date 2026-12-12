// SPDX-License-Identifier: GPL-3.0-or-later
// OurTLBs: the PHASER bolt.  firePHASER writes mShadowPHASER to every
// tile at once (the L1 multicast window); each tile acks by writing its
// PHASER block into its host RAM slot, and the transport thread counts
// the acks (updateOnPhase) for Python to poll (QuietBox::onPhases).
#include <atomic>
#include "OurTLBs.h"
#include <cstring>
#include "TC.h"
#include "BHLog.h"
#include "PHASER.h"
#include "Constants.h"
#include "HostUtils.h"
#include "BlockCode.h"

namespace MFM {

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
  // header; flushPhaserWrite then pushes those out at once.  That order
  // did not hold to L1 (20261212-011521), so the T6 also checks the
  // body's checksum (PhaserBlock::isIntact, set in firePHASER).
  void OurTLBs::writePhaserBlock() {
    writeToWordsOrdered(TLBI_L1_MULTICAST, T6_PHASER_ADDR,
                        (u32*) &mShadowPHASER, sizeof(mShadowPHASER)/4);
    flushPhaserWrite();
  }

  void OurTLBs::firePHASER(PhaserBolt::Cmd c, std::vector<s32> args) {
    // The only way to fire a bolt (the blocking shootPHASER went
    // 2026-12-11): write the PHASER block to L1 and return at once.  The
    // transport thread keeps calling updateOnPhase(), so the caller polls
    // onPhases() / getOnPhase() for the T6 acks.  HOLD_AT_BIRTH goes out
    // this way before the T6s are released (before HAS_T6_CODE_RUNNING);
    // they read it as they init and ack it on their own.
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
    mShadowPHASER.setCheck();     // last: the sum covers the final body
    writePhaserBlock();
    resetOnPhase(mShadowPHASER.getHeader().getPacketNonce());
    // No spin loop: caller polls onPhases() / getOnPhase()
  }

  u32 OurTLBs::resetOnPhase(u8 seqnoToMatch) {
    AtomicScopeLock guard(mPhaseLock);
    mPhaseSeqnoToMatch = seqnoToMatch;

    for (u32 i = 0; i < TLB_COUNT; ++i) {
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
    for (u32 tlbi = TLBI_FIRST_TILE; tlbi <= TLBI_LAST_TILE; ++tlbi) {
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
    for (u32 tlbi = TLBI_FIRST_TILE; tlbi <= TLBI_LAST_TILE; ++tlbi) {
      TLBInfo & tinfo = getTLBInfo(tlbi);
      if (tinfo.mLastPhaseSeqnoSeen == mPhaseSeqnoToMatch) continue;
      ret.push_back(tlbi);
    }
    return ret;
  }

  std::string OurTLBs::describePhaserSlot(u32 tlbi) {
    AtomicScopeLock guard(mPhaseLock);
    if (tlbi > TLBI_LAST_TILE) return "bad tlbi"; // FIRST_TILE is 0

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
    for (u32 tlbi = TLBI_FIRST_TILE; tlbi <= TLBI_LAST_TILE; ++tlbi) {
      TLBInfo & tinfo = getTLBInfo(tlbi);
      if (tinfo.mLastPhaseSeqnoSeen == mPhaseSeqnoToMatch) continue;

      PhaserBlock * rphase = (PhaserBlock*) mHostCommsMap.getHostBlockAddress(tlbi, BlockCode::BC_PHASER);
      if (!rphase->isComplete()) continue;
      tinfo.mLastPhaseSeqnoSeen = rphase->getHeader().getPacketNonce();
      if (tinfo.mLastPhaseSeqnoSeen == mPhaseSeqnoToMatch) ++mOnPhase;
    }
    return mOnPhase;
  }

}
