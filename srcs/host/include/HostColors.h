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

   Thread safety: the decompressor threads call colorOf all the time
   (colorOf reads mGeneration BEFORE mPhys and the selector, so a
   thread that sees a new generation sees what changed with it); a
   load swaps in a whole new Phys (each thread keeps its own Machine),
   and the old one is never freed (kept in mLoaded; a few KB per
   physics change, at most a handful per run).

   THE CACHE.  getColor is a function of (atom, selector) alone: it
   runs on a copy of the atom (its writes to self vanish), and xulam
   keeps ew[...] and random draws out of it, so whole atoms ->
   colors are cached; a hit skips the interpreter.  Since 2026-12-08
   (second try, Liv: one table, chess-engine style) every decoder
   thread shares ONE lock-free table, SharedColorTable.h (TABLE_SETS
   sets of 4, 8 MB), so an atom runs once for the whole grid, not once
   per hub (the first try was a direct-mapped cache per thread, 140 x
   1.3 MB; on a seeded all-hubs Grass run 27.2M of its 28.3M runs
   were collisions).  A load, clear or new selector bumps mGeneration,
   which empties the table at once.  The counters (calls, hits,
   interpreter runs and their time; runs that evicted a current atom,
   and runs because a writer was in the entry) are kept per thread
   and added to the shared ones every FLUSH_EVERY calls, so describe()
   lags a little. */
#include <atomic>
#include <memory>
#include <string>
#include <vector>

#include "itype.h"
#include "P4Atom.h"
#include "SharedColorTable.h"

namespace MFM {

  class HostColors {
  public:
    enum : u32 {
      TABLE_SETS = 1u << 16,            //< sets of 4: 256K atoms, 8 MB
      FLUSH_EVERY = 1024u,              //< calls between counter flushes
    };

    static HostColors & get();
    ~HostColors();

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
      u64 mHits;                        //< answered by the table
      u64 mRuns;                        //< interpreter runs (misses)
      u64 mRunNs;                       //< their time, nanoseconds
      // runs whose store evicted ANOTHER current atom (its set was
      // full), and runs because a writer was in the entry; the rest
      // of mRuns are cold (the grid's first sight of the atom, since
      // the last load or selector).  Liv 2026-12-08: new tiles vs.
      // collisions?
      u64 mCollisions;
      u64 mRaced;
    };
    Stats stats() const;

    /* TEST: send this thread's unflushed counts now. */
    void flushCounts();

    /* TEST: a's set in the table (to fill one). */
    static u32 setOf(const P4Atom & a) {
      return SharedColorTable::hashOf(a) & (TABLE_SETS - 1u);
    }

    /* getColor calls that failed (a fault, or out of fuel) since the
       last load; those atoms got their appendix or own colors. */
    u64 faults() const { return mFaults.load(); }

    /* "colors: ..." for mfmxctl: the phys's types with getColor or an
       appendix color, the selector, the faults. */
    std::string describe() const;

  private:
    struct Phys;
    std::atomic<const Phys *> mPhys{nullptr};
    // every Phys ever loaded, never freed (get() never destroys the
    // singleton); load's caller thread only
    std::vector<std::unique_ptr<Phys>> mLoaded;
    std::atomic<u32> mSelector{0u};
    std::atomic<u64> mFaults{0u};
    std::atomic<u32> mGeneration{1u};   //< a table entry of another is stale
    SharedColorTable mTable{TABLE_SETS};
    std::atomic<u64> mCalls{0u};
    std::atomic<u64> mHits{0u};
    std::atomic<u64> mRuns{0u};
    std::atomic<u64> mRunNs{0u};
    std::atomic<u64> mCollisions{0u};
    std::atomic<u64> mRaced{0u};

    void resetStats();
  };
}
