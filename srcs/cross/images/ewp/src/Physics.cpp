// SPDX-License-Identifier: GPL-3.0-or-later
#include "Physics.h"
#include "FastT2.h" // for oneIn, between, etc
#include "HostBlock.h"
#include "FastLocal.h" // for fAll
#include "NativeFB.h"  // native FB1/FB4, shared with the host test
#include "BytePrograms.h" // bytecode FB1/FB4 (physics/phys/bfb)
#include "ByteBench.h"    // per-opcode microbenchmark (benchgen.py)
#include "Printf.h"    // for snprintf

namespace MFM {

  extern HostBlock theHostBlock;

  static constexpr u32 PHY_DREG = 2u;
  static constexpr u32 PHY_RES = 3u;
  static constexpr u32 PHY_FB1 = 4u;
  static constexpr u32 PHY_FB4 = 5u;

  static constexpr u32 PHY_BOOM = 6u;   // self-test: scribble, then FAIL

  // BytePhys per-opcode microbenchmark (physics/bcpasm/benchgen.py,
  // BYTEPHYS.md section 10): `seed 3 7` puts Bench atoms down; each
  // event on one runs the next bench program (runBench, `.pb` marks),
  // BENCH_ROUNDS times through the list, then the atom erases itself.
  // Type 31 until 2026-12-18, inside the range xulam gives elements.
  static constexpr u32 PHY_BENCH = 7u;
  static constexpr u32 BENCH_ROUNDS = 4u;
  static constexpr u32 BENCH_PROBE_LOADS = 64u;
  static_assert(PHY_BENCH == xulam::vm::Bench::BP_TYPE_Bench,
                "benchgen.py BENCH_TYPE and PHY_BENCH disagree");

  // The EWP's INTERNAL types (Liv 2026-12-18): everything this switch
  // runs itself, 0 Empty, 1 start, 2..6 natives, 7 Bench, 8..15 free
  // for more.  xulam numbers every phys's elements from 16
  // (BP_FIRST_TYPE in a header), so a loaded phys never lands on one;
  // every compiled type runs from the default case (entryFor in mBCP).
  static constexpr u32 PHY_LAST_INTERNAL = 15u;
  static_assert(PHY_BOOM <= PHY_LAST_INTERNAL &&
                PHY_BENCH <= PHY_LAST_INTERNAL,
                "an internal type outside 0..15");
  static_assert(xulam::vm::BP_FIRST_TYPE > PHY_LAST_INTERNAL,
                "compiled types must start above the internal ones");

  static constexpr u32 BP_FUEL = 500'000u; // instructions per event (~20 ms;
                                          // 10'000 until 2027-01-01)

  // The tile's wall clock, AI clock cycles (as FastT0.cpp reads it); the
  // low word is enough for one event.
  static const volatile u32 * PT_WALL_CLOCK_LO =
    (volatile u32 *) 0xffb1'21f0u;
  /* Small enough that a sparse phase still logs often (and see
     OPEN_ISSUES 'Log car dies after 65.5 s of silence': a quiet EWP's
     log path dies, so these marks may then reach the host only through
     slowscan's HostBlock ring dump). */
  static constexpr u32 PT_EVENTS_PER_MARK = 1u << 12;

  /* PRINTS (2027-01-01, Liv): a phys's emits (vm.h EmitWhat), kept here, in
     L1, while the event runs (the VM's run is deep in hart B's stack, and
     most events print nothing) and logged once it has ended, a failed one's
     too, its last words:

       `.em:TYPE:END:I:N:KIND:VALUE[:KIND:VALUE[:KIND:VALUE]].`  (hex)
         emits I.. of the N this event of a TYPE made; END its
         GuardedResult
       `.ed:EVENTS.`  events whose emits were not logged since the last `.em`

     The host makes text of them (EWD/prints.py).  A LIMIT, or a phys that
     prints at every event would fill the disk: each EWP may log
     PRINT_BURST emits at once, and gains one back every
     PRINT_REFILL_EVENTS events.  An event is logged whole or not at all.
     (Liv's Ancestor211: ~0.7 ms an event, so ~1.4 emits a second.) */
  enum : u32 {
    PRINT_MOST = 128,                   //< emits kept of one event
    PRINT_BURST = 512,
    PRINT_REFILL_EVENTS = 1024,
    PRINT_A_MARK = 3,                   //< emits (a mark holds 63 characters)
  };
  struct PhysPrints {
    struct Emit {
      u32 mKind;
      u32 mValue;
    };
    Emit mEmits[PRINT_MOST];
    u32 mCount;                         //< this event's; may pass PRINT_MOST
    u32 mSpent;                         //< of PRINT_BURST
    u32 mRefilled;                      //< mEWsAttempted when last refilled
    u32 mDropped;                       //< events not logged

    void log(u32 type, u32 end, u32 attempted) {
      const u32 back = (attempted - mRefilled) / PRINT_REFILL_EVENTS;
      mRefilled += back * PRINT_REFILL_EVENTS;
      mSpent = mSpent > back ? mSpent - back : 0u;
      const u32 n = mCount < PRINT_MOST ? mCount : (u32) PRINT_MOST;
      mCount = 0u;
      if (mSpent + n > PRINT_BURST) {
        ++mDropped;
        return;
      }
      mSpent += n;
      char buf[60];
      if (mDropped != 0u) {
        snprintf(buf, sizeof(buf), "%x.", (unsigned) mDropped);
        LOGPTAG(.ed,buf);
        mDropped = 0u;
      }
      for (u32 i = 0u; i < n; i += PRINT_A_MARK) {
        u32 at = (u32) snprintf(buf, sizeof(buf), "%x:%x:%x:%x",
                                (unsigned) type, (unsigned) end, (unsigned) i,
                                (unsigned) n);
        for (u32 k = i; k < n && k < i + PRINT_A_MARK; ++k)
          at += (u32) snprintf(buf + at, sizeof(buf) - at, ":%x:%x",
                               (unsigned) mEmits[k].mKind,
                               (unsigned) mEmits[k].mValue);
        snprintf(buf + at, sizeof(buf) - at, ".");
        LOGPTAG(.em,buf);
      }
    }
  };
  // (L1 .bss: hart B zeroes it at start)
  static PhysPrints thePrints;
  static_assert(4u + 15u + PRINT_A_MARK * 13u + 2u <= 64u,
                "an .em mark fits a mark's buffer");

  /* What NativeFB.h and xulam/vm.h need from the EWP.  xulam/vm.h's
     ENGINE INTERFACE (VM 2 slice a, 2026-12-18): atom, live, random32,
     emit, fault; the VM draws between and oneIn itself from random32
     (vm.h 'DRAWS', the same arithmetic as FastT2.h create).  between
     and oneIn here are NativeFB.h's (MFM's own draws). */
  struct EwpPhysEnv {
    EventWindow & mEW;

    P4Atom & atom(u32 sn) { return mEW.mAtoms[sn]; }
    // off the array (permanent edges, HubEdges.h) the window holds
    // INACCESSIBLE atoms: those sites are not part of the world
    bool live(u32 sn) {
      return mEW.mAtoms[sn].getType() != P4Atom::INACCESSIBLE_TYPE;
    }
    u32 random32() { return createByMail(); }
    void emit(u32 kind, u32 value) {    // ('PRINTS')
      PhysPrints & p = thePrints;
      if (p.mCount < PRINT_MOST) p.mEmits[p.mCount] = {kind, value};
      ++p.mCount;
    }
    u32 between(u32 lo, u32 hi) { return MFM::between(lo, hi); }
    bool oneIn(u32 n) { return MFM::oneIn(n); }
    void splat() { EACH(1,LOGPTAG(SPLAT!,__EACHNUM__)); }

    /* A bytecode machine fault: FAIL into the physics RecoverPoint (one
       FAIL line per kind, so the `.pw` mark's line number names it). */
    [[noreturn]] void fault(u32 f) {
      switch (f) {
      case xulam::vm::BF_STACK_OVER: FAIL(OUT_OF_ROOM);
      case xulam::vm::BF_STACK_UNDER: FAIL(ILLEGAL_STATE);
      case xulam::vm::BF_CALL_OVER: FAIL(OUT_OF_RESOURCES);
      case xulam::vm::BF_CALL_UNDER: FAIL(INCONSISTENT_STATE);
      case xulam::vm::BF_OPCODE: FAIL(UNSUPPORTED_OPERATION);
      case xulam::vm::BF_PC: FAIL(OUT_OF_BOUNDS);
      case xulam::vm::BF_SITE: FAIL(ARRAY_INDEX_OUT_OF_BOUNDS);
      case xulam::vm::BF_FIELD: FAIL(BAD_VALUE);
      case xulam::vm::BF_FUEL: FAIL(OUT_OF_RESOURCES);
      case xulam::vm::BF_MEMBER: FAIL(NOT_FOUND);
      case xulam::vm::BF_TYPE: FAIL(BAD_CAST);
      case xulam::vm::BF_FRAME: FAIL(OUT_OF_ROOM);
      case xulam::vm::BF_LOCAL: FAIL(ARRAY_INDEX_OUT_OF_BOUNDS);
      case xulam::vm::BF_INDEX: FAIL(ARRAY_INDEX_OUT_OF_BOUNDS);
      case xulam::vm::BF_DIVZERO: FAIL(ZERO);
      case xulam::vm::BF_REF: FAIL(OUT_OF_BOUNDS);
      case xulam::vm::BF_CONTEXT: FAIL(UNSUPPORTED_OPERATION);
      case xulam::vm::BF_ALLOC: FAIL(OUT_OF_ROOM);
      case xulam::vm::BF_CLASS: FAIL(BAD_VIRTUAL_CALL);
      case xulam::vm::BF_PURE: FAIL(PURE_VIRTUAL_CALLED);
      case xulam::vm::BF_AMBIGUOUS: FAIL(BAD_VIRTUAL_CALL);
      default: FAIL(ILLEGAL_ARGUMENT);
      }
    }
  };

  /* `.pt:TYPE:EVENTS:TICKS:INSNS.` (hex) per EWP and timed type:
     TICKS = AI clock cycles spent in guardedPhysics, INSNS = bytecode
     instructions (0 for native).  runsum.py sums them over all tiles:
     mean cycles per event per type.

     Every type but Empty and Bench (which has its own `.pb` marks) can
     be timed.  PT_SLOTS slots: an event of a type with no slot takes a
     free one if there is one, else it goes untimed.  A slot reports and
     is freed after PT_EVENTS_PER_MARK events of its type (or before
     TICKS could overflow), and every PT_FLUSH_EVENTS timed-type events
     all slots report what they have and are freed, so a type that
     stopped running does not hold a slot, and which types are timed
     follows the event mix (Liv 2026-12-07; before, the slots were
     fixed to types 4, 5, 7, 8).  With PT_SLOTS or fewer types every
     event is timed; with more, `.pt` EVENTS are a sample. */
  static constexpr u32 PT_FLUSH_EVENTS = 1u << 15;
  static_assert(P4Atom::EMPTY_TYPE == 0u,
                "mPtType uses 0 (Empty, never timed) for a free slot");

  void Physics::reportPhysicsTime(u32 s) {
    if (mPtEvents[s] != 0u) {
      char buf[48];
      snprintf(buf, sizeof(buf), "%x:%x:%x:%x.", (unsigned) mPtType[s],
               (unsigned) mPtEvents[s], (unsigned) mPtTicks[s],
               (unsigned) mPtInsns[s]);
      LOGPTAG(.pt,buf);
      HBPTAG(.pt,buf);
    }
    mPtType[s] = 0u;                  // free
    mPtEvents[s] = 0u;
    mPtTicks[s] = 0u;
    mPtInsns[s] = 0u;
  }

  void Physics::notePhysicsTime(u32 type, u32 ticks) {
    if (type == P4Atom::EMPTY_TYPE || type == PHY_BENCH) return;
    u32 s = PT_SLOTS, free = PT_SLOTS;
    for (u32 i = 0u; i < PT_SLOTS; ++i) {
      if (mPtType[i] == type) { s = i; break; }
      if (mPtType[i] == 0u && free == PT_SLOTS) free = i;
    }
    if (s == PT_SLOTS && free != PT_SLOTS) {
      s = free;
      mPtType[s] = type;
    }
    if (s != PT_SLOTS) {
      ++mPtEvents[s];
      mPtTicks[s] += ticks;
      mPtInsns[s] += mVM.mExecuted;   // zeroed before each event
      if (mPtEvents[s] >= PT_EVENTS_PER_MARK || mPtTicks[s] >= (1u << 31))
        reportPhysicsTime(s);
    }
    if (++mPtSinceFlush >= PT_FLUSH_EVENTS) {
      for (u32 i = 0u; i < PT_SLOTS; ++i)
        reportPhysicsTime(i);
      mPtSinceFlush = 0u;
    }
  }

  /* Every 100,000 events (hex, LOG and HB):
       `.bc:MISSES:SCANS:REFRESHES:BYTES.`  the chunk cache since the
         last mark (ByteCache.h; SCANS = hits the hint missed, found
         by scanning the tags; a hint hit counts nothing, so there is no
         hit count: read misses and scans per 100,000 events); compiled
         types and the bench's F runs use it
       `.sw:USED:HEADROOM.`  hart B's stack high-water mark and the
         untouched canary left above the fast-RAM data, in bytes (the
         whole free stack is canary-filled at boot, _BUD.S; a scan of
         up to ~7 KB, so not every event).  For sizing the cache. */
  void Physics::noteCacheAndStack() {
    char buf[64];
    snprintf(buf, sizeof(buf), "%x:%x:%x:%x.",
             (unsigned) mCodeCache.mMisses,
             (unsigned) mCodeCache.mScans,
             (unsigned) mCodeCache.mRefreshes,
             (unsigned) mCodeCache.mBytesCopied);
    LOGPTAG(.bc,buf);
    HBPTAG(.bc,buf);
    mCodeCache.clearCounts();
    snprintf(buf, sizeof(buf), "%x:%x.", (unsigned) estimateStackUsage(),
             (unsigned) estimateStackHeadroom());
    LOGPTAG(.sw,buf);
    HBPTAG(.sw,buf);
    // `.bv:TRIED:OPEN:BENCH:TYPES:LOADED:SUM.` the BCP opens: 1 once
    // openImages ran, its openBCP answers (0 = ok), the physics view's
    // type count (xulam/vm.h 'BCP'), 1 if the physics came from the
    // host (0 = compiled in), and that blob's checksum word
    snprintf(buf, sizeof(buf), "%x:%x:%x:%x:%x:%x.",
             (unsigned) mBCPTried,
             (unsigned) mBCPOpen,
             (unsigned) mBenchOpen,
             (unsigned) mBCP.mTypeCount,
             (unsigned) mBCPLoaded,
             (unsigned) mBCPSum);
    LOGPTAG(.bv,buf);
    HBPTAG(.bv,buf);
  }

  /* `.pb:NAME:V:TICKS:INSNS.` (TICKS, INSNS hex): one timed run of a
     bench program, V = L (code in L1, as the real physics runs) or F
     (code copied into fast RAM), or a native probe (V = N, INSNS = the
     number of loads).  runsum.py's 'bytecode microbenchmark' section. */
  static void benchMarkOut(const char * name, char v, u32 ticks, u32 n) {
    char buf[48];
    snprintf(buf, sizeof(buf), "%s:%c:%x:%x.", name, v, (unsigned) ticks,
             (unsigned) n);
    LOGPTAG(.pb,buf);
    HBPTAG(.pb,buf);
  }

  /* Open the BCP blobs, once, at the first event that needs one
     (nothing calls initB, so no init hook: run 20261128-014339 ran no
     bytecode because the open sat there).

     The physics: the host writes, after this image in L1 at
     __hostblock_end rounded up to 16, either a BCP blob it verified
     (mfmxctl --physics) or an empty marker (zero words).  A blob is
     verified again here, against the room left up to __l1_image_limit;
     the marker means the compiled-in BP_BCP runs (it passed verifyBCP
     at compile time).  The bench is always compiled in.  A failure
     means a bad file got past the host or L1 is corrupt: mark it and
     run no bytecode (an unopened view has no types, so entryFor finds
     none and those atoms are erased like any unknown type).  Cold:
     runs once per EWP.

     The ARENA (xulam/vm.h 'POOL AND ARENA', VM 2 slice c): the top
     ARENA_BYTES of that room, so a blob must end below it (the host's
     T6Image::attachPhysics checks the same limit).  The VM zeroes what
     it allocates there: nothing to clear at boot. */
  extern "C" {
    extern char __hostblock_end[];
    extern char __l1_image_limit[];
  }

  __attribute__((noinline, cold))
  void Physics::openImages() {
    mBCPTried = 1u;
    mBCP = xulam::vm::BCPView{};
    mBenchBCP = xulam::vm::BCPView{};
    const u32 at = ((u32) (uptr) __hostblock_end + 15u) & ~15u;
    const u32 lim = ((u32) (uptr) __l1_image_limit -
                     xulam::vm::Machine::ARENA_BYTES) & ~15u;
    mVM.setArena((u32 *) (uptr) lim);
    const u8 * loaded = (const u8 *) (uptr) at;
    if (at + xulam::vm::BCP_HEADER_BYTES <= lim &&
        xulam::vm::bcpRd32(loaded, xulam::vm::BCPH_MAGIC) != 0u) {
      mBCPLoaded = 1u;
      mBCPSum = xulam::vm::bcpRd32(loaded, xulam::vm::BCPH_CHECKSUM);
      mBCPOpen = xulam::vm::openBCP(loaded, lim - at, mBCP);
    } else {
      mBCPLoaded = 0u;
      mBCPSum = xulam::vm::bcpRd32(xulam::vm::BP_BCP,
                                  xulam::vm::BCPH_CHECKSUM);
      mBCPOpen = xulam::vm::openBCP(xulam::vm::BP_BCP,
                                   sizeof(xulam::vm::BP_BCP), mBCP);
    }
    if (mBCPOpen != 0u) {
      LOGPTAG(BCPBAD,mBCPOpen);
      HBPTAG(BCPBAD,mBCPOpen);
    }
    namespace BB = xulam::vm::Bench;
    mBenchOpen = xulam::vm::openBCP(BB::BP_BCP, sizeof(BB::BP_BCP), mBenchBCP);
    if (mBenchOpen != 0u) {
      LOGPTAG(BCPBAD,mBenchOpen);
      HBPTAG(BCPBAD,mBenchOpen);
    }
  }

  template <class Env, class Res>
  __attribute__((noinline))
  static void benchRun(xulam::vm::Machine & vm, const char * name, char v,
                       const xulam::vm::Program & p, Env & env, Res & res) {
    const u32 t0 = *PT_WALL_CLOCK_LO;
    vm.run(p, env, BP_FUEL, res);
    const u32 ticks = *PT_WALL_CLOCK_LO - t0;
    benchMarkOut(name, v, ticks, vm.mExecuted);
  }

  /* BENCH_PROBE_LOADS byte loads from p (16 bytes, round and round):
     the raw cost of a load from wherever p points, loop included. */
  __attribute__((noinline))
  static u32 benchProbe(const volatile u8 * p) {
    u32 s = 0u;
    for (u32 k = 0u; k < BENCH_PROBE_LOADS; ++k) s += p[k & 15u];
    return s;
  }

  static void benchProbeRun(const char * name, const volatile u8 * p) {
    const u32 t0 = *PT_WALL_CLOCK_LO;
    (void) benchProbe(p);
    const u32 ticks = *PT_WALL_CLOCK_LO - t0;
    benchMarkOut(name, 'N', ticks, BENCH_PROBE_LOADS);
  }

  __attribute__((noinline))
  bool Physics::runBench() {
    namespace BB = xulam::vm::Bench;
    P4Atom & ca = mFastEW.mAtoms[0];
    const u32 idx = ca.mData0;          // Bench.idx (bits 64..79)
    if (idx >= BENCH_ROUNDS * BB::BP_PROG_COUNT) {
      ca = P4Atom::makeEmptyAtom();     // done: leave no trace
      return true;
    }
    const u32 i = idx % BB::BP_PROG_COUNT;
    if (__builtin_expect(mBCPTried == 0u, 0)) openImages();
    if (mBenchBCP.mFuncCount == 0u) {   // not opened: nothing to time
      ca = P4Atom::makeEmptyAtom();
      return true;
    }
    const xulam::vm::Program p = {&mBenchBCP, BB::BP_PROG_FUNCS[i]};
    const char * name = BB::BP_PROG_NAMES[i] + 4; // drop the "bNN_"
    EwpPhysEnv env{mFastEW};
    xulam::vm::InPlace inPlace;
    benchRun(mVM, name, 'L', p, env, inPlace);  // code in L1
    // F: through the code cache (fast RAM), as compiled physics runs; one
    // untimed run first so the timed one starts with its chunks resident
    mVM.run(p, env, BP_FUEL, mCodeCache);
    benchRun(mVM, name, 'F', p, env, mCodeCache);
    if (i == 0u) {
      const xulam::vm::BCPView & img = *p.mImage;
      const u32 c = img.mFuncChunk[p.mFunc];
      if (xulam::vm::chunkLength(img, c) >= 16u) {
        benchProbeRun("ldL1", xulam::vm::chunkCode(img, c));
        mCodeCache.bind(img);
        benchProbeRun("ldfast", mCodeCache.chunk(c));
      }
    }
    ca.mData0 = (u16) (idx + 1u);       // the programs never touch it
    return true;
  }

  bool Physics::doTransition(EwpPayload & ewt) {
    bool ret = false;
    if (ewt.mPayloadState.mPayloadCode == EwpPayloadCode::EWPC_SOURCE_ONLY) {
      ++mEWsAttempted;
      ewL1ToFast(ewt.mOld);
      const u32 ptType = mFastEW.mAtoms[0].getType();
      mVM.mExecuted = 0u;               // native and faulted events: 0
      const u32 ptStart = *PT_WALL_CLOCK_LO;
      GuardedResult gr = guardedPhysics();
      notePhysicsTime(ptType, *PT_WALL_CLOCK_LO - ptStart);
      if (__builtin_expect(thePrints.mCount != 0u, 0))
        thePrints.log(ptType, gr, mEWsAttempted);
      if (gr == GR_TRUE) {
        ret = true;
        ewFastToL1(ewt.mNew);
        ++mEWsSucceeded;
      } else {
        // Physics said no, or failed part way: commit the PRE-event window
        // (mOld is never written), so a half-modified mFastEW never lands.
        memcpy((void*) &ewt.mNew, (const void*) &ewt.mOld, sizeof(EventWindow));
        ++mEWsFailed;
        if (gr == GR_JUMPED) {
          u32 cat = ewt.mOld.mAtoms[0].getType();
          // The MFM response to a failing event: erase the center and leave
          // the rest of the window as it was.
          ewt.mNew.mAtoms[0] = P4Atom::makeEmptyAtom();
          ++mEWsPhysFailed;
          // A failure with the stack at (or within 64 bytes of) its limit may
          // be a symptom of stack corruption, not a physics bug: do not
          // recover from that.  (Checked on recovery only: rare.)
          if (estimateStackHeadroom() < 64u) ENGINE_FAIL(OUT_OF_ROOM);
          if (mEWsPhysFailed <= 8u || (mEWsPhysFailed & 1023u) == 0u) {
            // (code+100) is FailCodes' enum value counted from DUMMY, then
            // the center type in the low 9 bits.
            u32 pf = (((u32) (mRecover.mCode + 100)) << 9) | cat;
            u32 pw = (((u32) mRecover.mFileId) << 16) | mRecover.mLine;
            LOGPTAG(.pf,pf);
            HBPTAG(.pf,pf);
            LOGPTAG(.pw,pw);    // where: (file id << 16) | line
            HBPTAG(.pw,pw);
            // Stack high-water mark (bytes) and headroom left above the
            // data (the whole free stack is canary-filled at boot, _BUD.S).
            u32 sk = estimateStackUsage();
            u32 sh = estimateStackHeadroom();
            LOGPTAG(.sk,sk);
            HBPTAG(.sk,sk);
            LOGPTAG(.sh,sh);
            HBPTAG(.sh,sh);
            HBPTAG(PHYSFAIL,mEWsPhysFailed);
          }
        }
      }
      ewt.mPayloadState.mPayloadCode = EwpPayloadCode::EWPC_SOURCE_AND_DEST;

      // between events (no run() active): re-copy one code cache slot
      // from L1 now and then (ByteCache.h refreshOne; flaky memory)
      if ((mEWsSincePew & (CODE_REFRESH_EVENTS - 1u)) == 0u)
        mCodeCache.refreshOne();

      if (++mEWsSincePew == 100'000u) { // every 100,000th attempt, as
        mEWsSincePew = 0u;                // mEWsAttempted % 100'000 was
        HBPTAG(pewAt,mEWsAttempted);
        HBPTAG(pewSu,mEWsSucceeded);
        HBPTAG(pewPF,mEWsPhysFailed);
        noteCacheAndStack();
      }
    } else if (ewt.mPayloadState.mPayloadCode != EwpPayloadCode::EWPC_EMPTY) {
      HBPTAG(wotwot?,ewt.mPayloadState.mPayloadCode);
      ewt.mPayloadState.mPayloadCode = EwpPayloadCode::EWPC_EMPTY;
    } 
    return ret;
  }

  /* The one setjmp per event.  Small and noinline on purpose: HB stack is
     precious, and this frame is all the guard costs.  Nothing here is read
     after the jump except `this` (unmodified, so it survives in a callee-saved
     register) and members. */
  __attribute__((noinline))
  Physics::GuardedResult Physics::guardedPhysics() {
    if (RECOVER_SETJMP(mRecover.mJB) == 0) {
      fAll.mRecover = &mRecover;        // FAILs on THIS hart now land here
      bool r = doFastPhysics();
      fAll.mRecover = 0;
      return r ? GR_TRUE : GR_FALSE;
    }
    return GR_JUMPED;           // PrepareToDie cleared fAll.mRecover, set mCode
  }

  bool Physics::doFastPhysics() {
    HostBlock & hb = theHostBlock;
    EventWindow & ew = mFastEW;
    P4Atom & ca = ew.mAtoms[0];
    u32 cat = ca.getType();

    SNAP(50,HBXTAG(FIZIX,cat));

    ////// BEGIN "PHYSICS" //////
    switch (cat) {
    default: {
      // a compiled (bytecode) type?  xulam assigns these
      // numbers; the BCP's type table maps them to entry functions
      if (__builtin_expect(mBCPTried == 0u, 0)) openImages();
      const u32 f = xulam::vm::entryFor(mBCP, cat);
      if (f != xulam::vm::NO_FUNC) {
        EwpPhysEnv env{ew};
        const xulam::vm::Program p = {&mBCP, (u16) f};
        return mVM.run(p, env, BP_FUEL, mCodeCache); // chunks in fast RAM
      }
      // wth are you? 
      ca = P4Atom::makeEmptyAtom(); // buhbye now
      return true;
    }
    case P4Atom::EMPTY_TYPE: return true;
    case PHY_BENCH: return runBench();
    case P4Atom::INACCESSIBLE_TYPE:
      // The hub must never dispatch an event centered on a site that does
      // not exist: the engine is broken, so ENGINE_FAIL (never recoverable).
      ENGINE_FAIL(ILLEGAL_STATE);

    case P4Atom::START_TYPE: {
      //DP.printf("IAMI P4Atom::START_TYPE@0x%x\n",(u32) &ca);
      if (hb.mCommonArgs[1] != U16_MAX)
        ca = P4Atom::makeAtom((u16) hb.mCommonArgs[1]);
      else 
        ca = P4Atom::makeAtom(PHY_DREG);
      HBXTAG(STARTZO,ca.getType());
      return true;
    }

    case PHY_FB1: {             // native (NativeFB.h)
      EwpPhysEnv env{ew};
      return nativeFB1(env);
    }

    case PHY_FB4: {             // native (NativeFB.h)
      EwpPhysEnv env{ew};
      const bool r = nativeFB4(env);
      EACH(1'000'000,HBPTAG(FB4,ca.mStg[1]));
      return r;
    }

    case PHY_DREG: {
      u32 ngbsn = between(1u, 4u);
      P4Atom & na = ew.mAtoms[ngbsn];
      u32 natype = na.getType();
      if (natype == P4Atom::INACCESSIBLE_TYPE) {
        // DO NOTHING! DON'T GO THERE!
      } else if (natype == P4Atom::EMPTY_TYPE) {
        if (oneIn(250u)) na = ca; // New me!
        else if (oneIn(25u)) na = P4Atom::makeAtom(PHY_RES);
        else ew.swap(0u,ngbsn);
      } else if (natype == PHY_DREG) { // dreg on dreg battle
        if (oneIn(20u)) na = P4Atom::makeEmptyAtom();
      } else if (oneIn(40u)) { // general destruction
        na = P4Atom::makeEmptyAtom();
        if (!ew.swap(0u,ngbsn))
          FAIL(USER_REQUESTED_FAILURE); // XXX use swap retval
      } 
      return true;
    }
      
    case PHY_BOOM: {
      // Self-test for physics-failure recovery (seed with 'decay 6'): spread
      // over the neighbors, then fail.  Recovery must commit the OLD window
      // with this center erased, so the neighbors show no trace of it.
      for (u32 ngbsn = 1u; ngbsn <= 4u; ++ngbsn) ew.mAtoms[ngbsn] = ca;
      FAIL(USER_REQUESTED_FAILURE);
    }

    case PHY_RES: {
      u32 ngbsn = between(1u, 4u);
      P4Atom & na = ew.mAtoms[ngbsn];
      if (na.getType() == P4Atom::EMPTY_TYPE)
        ew.swap(0u,ngbsn);
      return true;
    }
    }
    //// END OF "PHYSICS" ////
    
    return false; // NOT REACHED
  }
}
