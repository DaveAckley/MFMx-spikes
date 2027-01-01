#pragma once  /* -*- C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later
/* ByteCache.h -- a cache of bytecode CHUNKS in fast RAM (2026-11-27).

   Manual: BYTEPHYS.md section 12 ('Code cache').

   Every BytePhys dispatch loads its opcode byte from wherever the code
   lives.  The generated images (BytePrograms.h) are constexpr arrays in
   L1, where a load costs 8+ cycles (the L0 data cache is off in every
   MFMx image) against 2 in the hart's local fast RAM; whole programs
   copied to fast RAM made FB4 22% faster (run 20261127-200923).  All of
   a real physics will not fit, so the unit cached is the CHUNK
   (xulam/vm.h 'IMAGES, FUNCTIONS, CHUNKS'): a function, or a piece of
   one, of at most CHUNK_MAX bytes, whose jumps are all relative to
   itself.  Machine::run binds the cache to its image once, then asks
   for a chunk only at its entry and at cross-chunk jumps, calls and
   returns:

     bind(img)  the image the chunks come from; a different image than
                last time empties the cache (one physics at a time:
                which one may be chosen at start, BYTEPHYS.md)
     chunk(c)   the address of chunk c's bytes in fast RAM

   The cache is a ring of UNITS of 64 bytes, and a chunk takes as many
   units in a row as it needs, so small functions do not waste room
   (2027-01-01; until then every chunk took a 256-byte slot, and XVirt's
   20 small functions, ~1 KB, missed 27.7 times an event in 12 of them:
   run 20270101-081133).  A chunk's first unit is tagged with its
   number, its other units with NO_CHUNK.  A HIT is two loads and a
   compare: mUnitOf, a hint table indexed by the chunk number's low bits,
   names the unit that chunk was last put at, and that unit's tag
   confirms it.  A hit writes nothing (no counters, no use stamps).
   Otherwise (the hint was overwritten by another chunk with the same low
   bits, or the units were reused) the tags are scanned, out of line; a
   chunk found nowhere is a MISS, copied from L1 into the next units of
   the ring, over whatever was there (FIFO: hits leave no record to
   choose by).  The copy goes by words, which chunks are made of since
   2027-01-01 (XULAM's BCP version 10; by bytes a miss cost ~13 cycles a
   byte).  A chunk does not wrap: one too long for the units left at
   the end goes to the start.  A copy of a verified chunk is the same
   verified chunk (xulam/vm.h 'VERIFY ONCE'), and run() uses only the last
   address it was given, so an evicted caller is fetched again on return.

   Belt and suspenders for flaky memory: refreshOne() re-copies one chunk
   from L1, those held in turn.  The EWP calls it every REFRESH_EVENTS
   events, between events (no run() active), so it costs the hit path
   nothing.  And run()'s dispatch masks each opcode to its table, so even
   a corrupt byte reaches a handler or BF_OPCODE, never a wild jump.

   On the EWP the cache is Physics::mCodeCache (hart B fast RAM; budget
   ~3 KB, BYTEPHYS.md); it starts zeroed (fast RAM at reset) and its first
   bind() empties it. */

#include "itype.h"
#include "xulam/vm.h"

namespace xulam {
  namespace vm {

    template <u32 BYTES, u32 HINTS = 64>
    struct CodeCache {
      enum : u32 {
        UNIT_BYTES = 64,
        UNITS = BYTES / UNIT_BYTES,
        HINT_COUNT = HINTS,
        NO_CHUNK = 0xffffu,             //< the tag of a unit no chunk starts
      };
      static_assert(BYTES % UNIT_BYTES == 0u, "whole units");
      static_assert(BYTES >= CHUNK_MAX, "any chunk fits");
      static_assert(UNITS <= 256u, "unit numbers are u8");
      static_assert(HINTS > 0u && (HINTS & (HINTS - 1u)) == 0u,
                    "the hint index is a mask");
      // (a chunk number is < mChunkCount <= 0xffff, never NO_CHUNK)

      u8 mCode[UNITS][UNIT_BYTES] __attribute__((aligned(4)));
      u16 mTag[UNITS];                  //< the chunk starting here, or NO_CHUNK
      u8 mUnitOf[HINTS];                //< chunk & (HINTS-1) -> its first unit
      const BCPView * mImage;           //< bound image, or null
      u32 mNext;                        //< the unit the next miss fills first
      u32 mNextRefresh;                 //< where refreshOne looks next
      u32 mMisses;
      u32 mScans;                       //< hits found by a scan
      u32 mRefreshes;                   //< chunks re-copied (refreshOne)
      u32 mBytesCopied;

      /* Empty every unit, unbind, zero the counters.  A host cache must be
         value-initialized or reset; the EWP's starts zeroed. */
      void reset() {
        mImage = nullptr;
        empty();
        for (u32 i = 0u; i < HINTS; ++i) mUnitOf[i] = 0u;
        mNextRefresh = 0u;
        clearCounts();
      }

      void clearCounts() {
        mMisses = 0u;
        mScans = 0u;
        mRefreshes = 0u;
        mBytesCopied = 0u;
      }

      /* Machine::run's resolver, part 1: once per run. */
      void bind(const BCPView & img) {
        if (__builtin_expect(&img != mImage, 0)) {
          empty();
          mImage = &img;
        }
      }

      /* Part 2: where chunk c of the bound image is now. */
      const u8 * chunk(u32 c) {
        const u32 u = mUnitOf[c & (HINTS - 1u)];
        if (__builtin_expect(mTag[u] == c, 1)) return mCode[u];
        return findOrLoad(c);
      }

      /* Re-copy the next chunk held, in turn, from the bound image
         (nothing held: nothing done).  Never during a run(). */
      void refreshOne() {
        if (mImage == nullptr) return;
        for (u32 i = 0u; i < UNITS; ++i) {
          const u32 u = mNextRefresh;
          mNextRefresh = u + 1u == UNITS ? 0u : u + 1u;
          if (mTag[u] == NO_CHUNK) continue;
          copyInto(u, mTag[u]);
          ++mRefreshes;
          return;
        }
      }

    private:
      void empty() {
        for (u32 i = 0u; i < UNITS; ++i) mTag[i] = (u16) NO_CHUNK;
        mNext = 0u;
      }

      __attribute__((noinline, cold))
      const u8 * findOrLoad(u32 c) {
        for (u32 i = 0u; i < UNITS; ++i) {
          if (mTag[i] == c) {
            mUnitOf[c & (HINTS - 1u)] = (u8) i;
            ++mScans;
            return mCode[i];
          }
        }
        const u32 n = (chunkLength(*mImage, c) + UNIT_BYTES - 1u) / UNIT_BYTES;
        const u32 u = mNext + n <= UNITS ? mNext : 0u;
        mNext = u + n == UNITS ? 0u : u + n;
        // whatever started in these units is gone.  (Nothing starting
        // before u reaches into them: this lap put it there, ending by u)
        for (u32 i = u; i < u + n; ++i) mTag[i] = (u16) NO_CHUNK;
        mTag[u] = (u16) c;
        copyInto(u, c);
        mUnitOf[c & (HINTS - 1u)] = (u8) u;
        ++mMisses;
        return mCode[u];
      }

      void copyInto(u32 u, u32 c) {
        const BCPView & img = *mImage;
        const u32 n = chunkLength(img, c);
        copyWords(&mCode[0][0] + u * UNIT_BYTES, chunkCode(img, c), n);
        mBytesCopied += n;
      }

      /* n bytes, a multiple of 4, between 4-aligned places.  Four loads,
         then four stores, so that the loads (from L1 on the EWP) can
         overlap. */
      __attribute__((noinline, optimize("O2")))     // (the EWP builds -Os)
      static void copyWords(u8 * to, const u8 * from, u32 n) {
        typedef u32 __attribute__((may_alias)) U32A;
        U32A * d = (U32A *) to;
        const U32A * s = (const U32A *) from;
        for (; n >= 16u; n -= 16u) {
          const u32 a = s[0];
          const u32 b = s[1];
          const u32 c = s[2];
          const u32 e = s[3];
          d[0] = a;
          d[1] = b;
          d[2] = c;
          d[3] = e;
          s += 4;
          d += 4;
        }
        for (; n > 0u; n -= 4u) *d++ = *s++;
      }
    };

  }
}
