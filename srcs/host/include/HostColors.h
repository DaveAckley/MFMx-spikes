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
   most a handful per run). */
#include <atomic>
#include <string>
#include <vector>

#include "itype.h"
#include "P4Atom.h"

namespace MFM {

  class HostColors {
  public:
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

    void setSelector(u32 sel) { mSelector.store(sel); }
    u32 getSelector() const { return mSelector.load(); }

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
  };
}
