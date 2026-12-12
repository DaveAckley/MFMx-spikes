#pragma once  /* -*- C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later

#include "itype.h"
#include "Fail.h"
#include "TC.h"

#ifdef BUILD_HOST
#include <stdio.h>
#else
#include "Printf.h"
#endif

namespace MFM {

  struct PhaserBolt {
    static constexpr u32 MAX_BOLT_SIZE = 40; //< for 64B packet size

    static constexpr u32 MAX_PHASER_COMMANDS = 8*sizeof(u32); //< mask limits

#define ALL_PHASER_COMMANDS() \
    XX(HOLD_AT_BIRTH,1)       \
    XX(NEW_LEADER,5)          \
    XX(RUN_EVENTS,1)          \

#define ALL_PHASER_MASK_COMBOS()                                         \
    XX(NONE,0)                                                           \

    enum class Cmd : u8 {

      NOT_A_CMD = 0,

#define XX(name,argc) name,      
      ALL_PHASER_COMMANDS()
#undef XX

      CMD_COUNT,
    };
    static constexpr u8 CMD_COUNT = (u8) Cmd::CMD_COUNT;
    static_assert(CMD_COUNT <= MAX_PHASER_COMMANDS, "ALL_PHASER_COMMANDS too big");

    static constexpr const char * allPhaserCommandNames[CMD_COUNT+1] = {
      "!NC",
#define XX(name,argc) #name,
      ALL_PHASER_COMMANDS()
#undef XX
      "?"
    };

    static constexpr const char * phaserCmdName(Cmd cmd) {
      if (cmd >= Cmd::CMD_COUNT) return "?ILLEGAL CMD";
      return allPhaserCommandNames[(u8) cmd];
    }

    // One entry per Cmd value: NOT_A_CMD (0) first, then the commands in
    // order, then the clamp slot for CMD_COUNT.  (Before this was fixed the
    // NOT_A_CMD slot was missing and every command read its neighbor's count.)
    static constexpr const u32 allPhaserArgCounts[CMD_COUNT+1] = {
      0,
#define XX(name,argc) argc,
      ALL_PHASER_COMMANDS()
#undef XX
      0
    };

    static constexpr u32 phaserArgCount(Cmd cmd) {
      if (cmd > Cmd::CMD_COUNT) cmd = Cmd::CMD_COUNT;
      return allPhaserArgCounts[(u8) cmd];
    }

    enum class CmdMask : u32 {
      // First do single flag per cmd
#define XX(name,argc) name = 1u<<(u8)Cmd::name,      
      ALL_PHASER_COMMANDS()
#undef XX

      // Now do predefined combos
#define XX(name,val) name = val,            
      ALL_PHASER_MASK_COMBOS()
#undef XX
    };

    friend constexpr bool operator!(CmdMask a) {
      return 0 == (u32) a;
    }

    friend constexpr CmdMask operator|(CmdMask a, CmdMask b) {
      return (CmdMask) (((u32) a) | ((u32) b));
    }

    friend constexpr CmdMask operator&(CmdMask a, CmdMask b) {
      return (CmdMask) (((u32) a) & ((u32) b));
    }

    friend constexpr bool any(CmdMask a) { return a != CmdMask::NONE; }

    enum Done : u8 {
      NONE_DONE = 0x00,
      DONE_HB =   0x01,
      DONE_H0 =   0x02,
      DONE_H1 =   0x04,
      DONE_H2 =   0x08,
      DONE_HN =   0x10,
      ALL_DONE =  0x1f,
    };

    struct PhaserHeader {
      u8 mSeqNo;
      Cmd mCmd;
      Done mDone;
      u8 mSeqNo1;

      void init() { memset_s(this,0,sizeof(*this)); }

      void reinit(Cmd c) {
        ++mSeqNo;
        mCmd = c;
        mDone = NONE_DONE;
        mSeqNo1 = mSeqNo + 1;
      }

      bool isValid() const { return (u8) (mSeqNo + 1) == mSeqNo1; }

      bool isHandled() const { return mDone == ALL_DONE; }

      Cmd getCmd() const { return mCmd; }

      void setDone(Done d) { mDone = (Done) (mDone | d); }

      Done getDone() const { return mDone; }

      u8 getSeqNo() const { return mSeqNo; }
    };

    void init() { memset_s(this,0,sizeof(*this)); }
    void reinit(Cmd c) { mPhaserHeader.reinit(c); }
    bool isValid() const { return mPhaserHeader.isValid(); }
    bool isHandled() const { return mPhaserHeader.isHandled(); }
    Cmd getCmd() const { return mPhaserHeader.getCmd(); }
    CmdMask getCmdAsMask() const { return getCmdAsMask(getCmd()); }

    static CmdMask getCmdAsMask(Cmd cmd) { return (CmdMask) (1u<<(u8) cmd); };

    void setDone(Done d) { mPhaserHeader.setDone(d); }
    Done getDone() const { return mPhaserHeader.getDone(); }
    u8 getSeqNo() const { return mPhaserHeader.getSeqNo(); }

    PhaserHeader mPhaserHeader;
    static constexpr u32 BOLT_DATA_BYTES = MAX_BOLT_SIZE - sizeof mPhaserHeader;
    static_assert(BOLT_DATA_BYTES%4 == 0,"bad bolt size");
    static constexpr u32 BOLT_DATA_WORDS = BOLT_DATA_BYTES/4;

    s32 getBoltDataWordOrDie(u32 idx) const {
      MFM_API_ASSERT(idx < BOLT_DATA_WORDS,ILLEGAL_ARGUMENT);
      return mBoltWords[idx];
    }

    bool getBoltDataWordIfAny(u32 idx, s32 & dest) const {
      if (idx >= BOLT_DATA_WORDS) return false;
      dest = mBoltWords[idx];
      return true;
    }
    bool setBoltDataWordIfAny(u32 idx, s32 source) {
      if (idx >= BOLT_DATA_WORDS) return false;
      mBoltWords[idx] = source;
      return true;
    }
    s32 mBoltWords[BOLT_DATA_WORDS];

    // HB mark mute table (Liv 2026-12-07): HOLD_AT_BIRTH and RUN_EVENTS
    // carry, after their one argument, HB_MUTE_WORDS words = 256 bits,
    // one per T6 file id (FileIDs.h: T6 files are ids 1..FILE_ID_T6_LAST,
    // under 256).  A set bit mutes that file's HB marks.  Bit 0 (id 0 is
    // never a file) = ditto: keep the table already loaded.  All zero =
    // every file marks, as before the table (and as an older host's
    // leftover zero words say).
    static constexpr u32 HB_MUTE_FIRST_WORD = 1;
    static constexpr u32 HB_MUTE_WORDS = 8;
    static constexpr u32 HB_MUTE_DITTO = 1u;     //< bit 0 of the first word
    static_assert(HB_MUTE_FIRST_WORD + HB_MUTE_WORDS <= BOLT_DATA_WORDS,
                  "the HB mute table does not fit in a bolt");
    static constexpr bool carriesHBMute(Cmd c) {
      return c == Cmd::HOLD_AT_BIRTH || c == Cmd::RUN_EVENTS;
    }
    const s32 * hbMuteWords() const { return &mBoltWords[HB_MUTE_FIRST_WORD]; }
    bool hbMuteIsDitto() const {
      return (hbMuteWords()[0] & HB_MUTE_DITTO) != 0;
    }

#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wformat"
    const char * formatPhaserBolt() {
      static constexpr u32 BOLT_BUFSIZ = 56;
      static char buf[BOLT_BUFSIZ];
      u8 pseq = getSeqNo();
      Cmd cmd = getCmd();
      const char * cmdname = phaserCmdName(cmd);
      u32 args = phaserArgCount(cmd);
      switch (args) {
      case 0:
        snprintf(buf,BOLT_BUFSIZ,"%u.%s!",pseq,cmdname);
        break;
      case 1:
        snprintf(buf,BOLT_BUFSIZ,"%u.%s %d!",pseq,cmdname
                 ,getBoltDataWordOrDie(0));
        break;
      case 2:
        snprintf(buf,BOLT_BUFSIZ,"%u.%s %d,%d!",pseq,cmdname
                 ,getBoltDataWordOrDie(0)
                 ,getBoltDataWordOrDie(1)
                 );
        break;
      case 5:                   // NEW_LEADER: leader, scy, blast x, y, r2
        snprintf(buf,BOLT_BUFSIZ,"%u.%s %d,%d,%d,%d,%d!",pseq,cmdname
                 ,getBoltDataWordOrDie(0)
                 ,getBoltDataWordOrDie(1)
                 ,getBoltDataWordOrDie(2)
                 ,getBoltDataWordOrDie(3)
                 ,getBoltDataWordOrDie(4)
                 );
        break;
      default:
        snprintf(buf,BOLT_BUFSIZ,"%u.%s#%u? you lie",pseq,cmdname,args
                 );
        break;
      }
      return buf;
    }
#pragma GCC diagnostic pop
    
  };

  class PhaserBlock : public TC<PhaserBlock,sizeof(PhaserBolt)> {
  public:
    const char * getName() const { return "PhaserBlock"; }
    const char * formatTC(EPBase & epb) {
      return getName(); // MAKE ME BETTER
    }

    bool readyToClose(TCOpsData & tms,u32 msnow) const { 
      FAIL(INCOMPLETE_CODE);
    }
    PhaserBolt & payload() { return *(PhaserBolt*) getDataStart(); }

    // BODY CHECKSUM (Liv 2026-12-12).  The host's write order does not
    // hold all the way to L1 (20261212-011521: all of bh1's hubs read
    // bolt #922's args under #923's markers, though the host fenced the
    // body before the markers), so complete markers do not prove a
    // complete body.  The bolt's 40 B fill the TC payload, so the sum
    // lives in the TC's padding: word CHECK_WORD, between the ankle and
    // the footer, which isComplete() never reads.  It covers the whole
    // PhaserBolt (its header word with seq and cmd, and its args), so an
    // all-old body passes (the T6 sees an old seq and ignores it), an
    // all-new one passes, and a mix fails.  Host: setCheck() after the
    // payload is final.  T6: isIntact() once per new arrival.
    static constexpr u32 BODY_FIRST_WORD = 1u;    //< PhaserBolt's first word
    static constexpr u32 BODY_WORDS = PhaserBolt::MAX_BOLT_SIZE / 4u;
    static constexpr u32 CHECK_WORD = BODY_FIRST_WORD + BODY_WORDS + 1u;

    static_assert(TCMarker::getAnkleWordIndex(2u) == CHECK_WORD - 1u,
                  "the check word must follow the ankle");
    static_assert(TCMarker::getFooterWordIndex(2u) > CHECK_WORD,
                  "the check word must precede the footer");

    // Rotate, xor, multiply over the body: order matters, so a word moved
    // or swapped changes the sum.  Same code on host and T6.
    static u32 bodySum(const u32 * body) {
      u32 h = 0x9e3779b9u;
      for (u32 i = 0; i < BODY_WORDS; ++i) {
        h = (h << 5) | (h >> 27);
        h ^= body[i];
        h *= 0x01000193u;
      }
      return h;
    }

    const u32 * words() const { return (const u32 *) this; }
    u32 * words() { return (u32 *) this; }

    void setCheck() {
      words()[CHECK_WORD] = bodySum(words() + BODY_FIRST_WORD);
    }

    bool isIntact() const {
      return words()[CHECK_WORD] == bodySum(words() + BODY_FIRST_WORD);
    }

    void init() {
      TC::reset(); // sets state 0==UNUSED
      openTC();    // set state open
      payload().init();
      closeTC(sizeof(payload())); // and then close it, with a full load
      setDepartingTC(TCState::OUTBOUND_DEPARTED); // init state is 'departed in'/'arrived out'
    }
  };

  static_assert(sizeof(PhaserBlock)==64,"bad size");
  static_assert(PhaserBolt::phaserArgCount(PhaserBolt::Cmd::NOT_A_CMD)==0,
                "arg count table misaligned");
  static_assert(PhaserBolt::phaserArgCount(PhaserBolt::Cmd::NEW_LEADER)==5,
                "arg count table misaligned");
  static_assert(PhaserBolt::phaserArgCount(PhaserBolt::Cmd::HOLD_AT_BIRTH)==1,
                "arg count table misaligned");
  static_assert(PhaserBolt::phaserArgCount(PhaserBolt::Cmd::RUN_EVENTS)==1,
                "arg count table misaligned");
  // the mute table follows the one argument of the bolts that carry it
  static_assert(PhaserBolt::phaserArgCount(PhaserBolt::Cmd::HOLD_AT_BIRTH)
                <= PhaserBolt::HB_MUTE_FIRST_WORD &&
                PhaserBolt::phaserArgCount(PhaserBolt::Cmd::RUN_EVENTS)
                <= PhaserBolt::HB_MUTE_FIRST_WORD,
                "a bolt's arguments overlap the HB mute table");
}



