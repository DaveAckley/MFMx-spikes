#pragma once  /* -*- C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later
/* HostColors.h -- the colors the host draws atoms in (2026-12-08).

   The phys a run loads (T6Image::attachPhysics) may say how to draw its
   element types: a type's getColor (xulam `ARGB getColor(Unsigned
   selector)`, BytePhys.h 'COLORS'), run here on the host for each atom
   drawn (ByteColor.h), or else its appendix `color=0xRRGGBB`.  A type
   the phys says nothing about, or a native type, gets the renderer's own
   colors (ZHostDecompressor::atomColor).  The selector picks among a
   getColor's color schemes (mfmxctl `colors N`, QuietBox
   setColorSelector, which also repaints the picture).

   Thread safety: the decompressor threads call colorOf all the time; a
   load swaps in a whole new Phys (each thread keeps its own Machine),
   and the old one is never freed (a few KB per physics change, at
   most a handful per run).

   THE CACHE (2026-12-08).  xulam makes getColor a pure function of
   (atom, selector) (it sees only self, read-only, no random draws), so
   each thread keeps a direct-mapped cache of CACHE_SIZE whole atoms ->
   colors (about 1.3 MB, allocated at the thread's first getColor);
   a hit skips the interpreter.  A load, clear or new selector bumps
   mGeneration, which empties every thread's cache at once.  The
   counters (calls, hits, interpreter runs and their time, and how many
   runs were collisions rather than cold misses) are kept
   per thread and added to the shared ones every FLUSH_EVERY calls, so
   describe() lags a little. */
#include <atomic>
#include <string>
#include <vector>

#include "itype.h"
#include "P4Atom.h"

namespace MFM {

  class HostColors {
  public:
    enum : u32 {
      CACHE_SIZE = 1u << 16,            //< entries per thread, a power of 2
      FLUSH_EVERY = 1024u,              //< calls between counter flushes
    };

    static HostColors & get();

    /* The phys about to run: its blob's words (verified by the caller)
       and its file's appendix text.  The same blob again: nothing. */
    void load(const std::vector<u32> & words, const std::string & appendix);

    /* No phys (the image's compiled-in one runs): the renderer's own
       colors for everything. */
    void clear();

    /* a's color as 0xAARRGGBB, if the phys gives one (its getColor, else
       its appendix color); false: the renderer's own. */
    bool colorOf(const P4Atom & a, u32 & argb);

    void setSelector(u32 sel) {
      mSelector.store(sel);
      mGeneration.fetch_add(1u);        // the caches hold the old colors
    }
    u32 getSelector() const { return mSelector.load(); }

    /* getColor's counters since the last load (flushed ones only). */
    struct Stats {
      u64 mCalls;                       //< atoms of types with getColor
      u64 mHits;                        //< answered by a thread's cache
      u64 mRuns;                        //< interpreter runs (misses)
      u64 mRunNs;                       //< their time, nanoseconds
      // misses whose slot held ANOTHER current atom (evicted); the rest
      // of mRuns are cold (an empty slot, or one from an older load or
      // selector).  Liv 2026-12-08: new tiles vs. collisions?
      u64 mCollisions;
    };
    Stats stats() const;

    /* TEST: send this thread's unflushed counts now. */
    void flushCounts();

    /* TEST: a's cache slot, 0..CACHE_SIZE-1 (to make a collision). */
    static u32 slotOf(const P4Atom & a);

    /* getColor calls that failed (a fault, or out of fuel) since the
       last load; those atoms got their appendix or own colors. */
    u64 faults() const { return mFaults.load(); }

    /* "colors: ..." for mfmxctl: the phys's types with getColor or an
       appendix color, the selector, the faults. */
    std::string describe() const;

  private:
    struct Phys;
    std::atomic<const Phys *> mPhys{nullptr};
    std::atomic<u32> mSelector{0u};
    std::atomic<u64> mFaults{0u};
    std::atomic<u32> mGeneration{1u};   //< a cache entry of another is stale
    std::atomic<u64> mCalls{0u};
    std::atomic<u64> mHits{0u};
    std::atomic<u64> mRuns{0u};
    std::atomic<u64> mRunNs{0u};
    std::atomic<u64> mCollisions{0u};

    void resetStats();
  };
}
