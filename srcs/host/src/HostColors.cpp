// SPDX-License-Identifier: GPL-3.0-or-later
#include "HostColors.h"

#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <sstream>

#include "BytePhys.h"
#include "ByteColor.h"

namespace MFM {

  /* One loaded phys: its blob (kept here, so the view's pointers stay
     good), the view, and the appendix colors by type. */
  struct HostColors::Phys {
    std::vector<u32> mWords;
    BytePhys::BCPView mView{};
    std::vector<u32> mRGB;              //< per type from mFirst; 0 = none
    u32 mFirst = 0u;
  };

  HostColors & HostColors::get() {
    static HostColors theColors;
    return theColors;
  }

  namespace {

  /* One thread's getColor cache: whole atom -> color, for one
     generation (phys and selector). */
  struct ColorCache {
    struct Entry {
      P4Atom mAtom;
      u32 mARGB;
      u32 mGen;                         //< 0: never filled
    };
    Entry mE[HostColors::CACHE_SIZE];
  };
  static_assert(sizeof(P4Atom) == 12u, "the cache compares whole atoms");

  /* One thread's counters, not yet added to the shared ones. */
  struct ColorCounts {
    u64 mCalls = 0u;
    u64 mHits = 0u;
    u64 mRuns = 0u;
    u64 mRunNs = 0u;
    u64 mCollisions = 0u;
  };
  thread_local ColorCounts tCounts;

  }  // namespace

  static u32 atomHash(const P4Atom & a) {
    u32 w[3];
    memcpy(w, &a, sizeof(w));
    u32 h = w[0] * 0x9e3779b1u;
    h = (h ^ (h >> 15) ^ w[1]) * 0x85ebca77u;
    h = (h ^ (h >> 13) ^ w[2]) * 0xc2b2ae3du;
    return h ^ (h >> 16);
  }

  u32 HostColors::slotOf(const P4Atom & a) {
    return atomHash(a) & (CACHE_SIZE - 1u);
  }

  void HostColors::flushCounts() {
    ColorCounts & c = tCounts;
    mCalls.fetch_add(c.mCalls, std::memory_order_relaxed);
    mHits.fetch_add(c.mHits, std::memory_order_relaxed);
    mRuns.fetch_add(c.mRuns, std::memory_order_relaxed);
    mRunNs.fetch_add(c.mRunNs, std::memory_order_relaxed);
    mCollisions.fetch_add(c.mCollisions, std::memory_order_relaxed);
    c = ColorCounts{};
  }

  void HostColors::resetStats() {
    mFaults.store(0u);
    mCalls.store(0u);
    mHits.store(0u);
    mRuns.store(0u);
    mRunNs.store(0u);
    mCollisions.store(0u);
  }

  HostColors::Stats HostColors::stats() const {
    return Stats{mCalls.load(), mHits.load(), mRuns.load(), mRunNs.load(),
                 mCollisions.load()};
  }

  /* `type N name=NAME color=0xRRGGBB ...` lines of a .phys appendix
     (bcpasm.py's appendix()) -> rgb | 0x01000000 (so black is not 0). */
  static void appendixColors(const std::string & text, u32 first,
                             std::vector<u32> & rgb) {
    std::istringstream in(text);
    std::string line;
    while (std::getline(in, line)) {
      if (line.compare(0, 5, "type ") != 0) continue;
      const u32 t = (u32) strtoul(line.c_str() + 5, nullptr, 10);
      const size_t at = line.find(" color=");
      if (at == std::string::npos || t < first) continue;
      const u32 c = (u32) strtoul(line.c_str() + at + 7, nullptr, 0);
      if (t - first < rgb.size()) rgb[t - first] = (c & 0xffffffu) | 0x01000000u;
    }
  }

  void HostColors::load(const std::vector<u32> & words,
                        const std::string & appendix) {
    const Phys * old = mPhys.load();
    if (old && old->mWords == words) return;
    Phys * p = new Phys;
    p->mWords = words;
    const u8 * b = (const u8 *) p->mWords.data();
    if (BytePhys::openBCP(b, (u32) (p->mWords.size() * 4u), p->mView) != 0u) {
      delete p;                         // (attachPhysics verified it)
      return;
    }
    p->mFirst = p->mView.mFirstType;
    p->mRGB.assign(p->mView.mTypeCount, 0u);
    appendixColors(appendix, p->mFirst, p->mRGB);
    resetStats();
    mPhys.store(p);                     // the old one stays (see the .h)
    mGeneration.fetch_add(1u);
  }

  void HostColors::clear() {
    mPhys.store(nullptr);
    mGeneration.fetch_add(1u);
  }

  bool HostColors::colorOf(const P4Atom & a, u32 & argb) {
    const Phys * p = mPhys.load(std::memory_order_acquire);
    if (!p) return false;
    if (BytePhys::colorFor(p->mView, a.getType()) != BytePhys::NO_FUNC) {
      // getColor: this thread's cache, else the interpreter
      thread_local std::unique_ptr<ColorCache> cache;
      thread_local BytePhys::Machine vm{};
      ColorCounts & c = tCounts;
      if (++c.mCalls >= FLUSH_EVERY) flushCounts();
      if (!cache) cache.reset(new ColorCache());   // zeroed: mGen 0
      const u32 gen = mGeneration.load(std::memory_order_relaxed);
      ColorCache::Entry & e = cache->mE[slotOf(a)];
      if (e.mGen == gen && memcmp(&e.mAtom, &a, sizeof(a)) == 0) {
        ++c.mHits;
        argb = e.mARGB;
        return true;
      }
      if (e.mGen == gen) ++c.mCollisions;          // evicts a current atom
      u32 why = 0u;
      const auto t0 = std::chrono::steady_clock::now();
      const bool ran = BytePhys::runColor(vm, p->mView, a, mSelector.load(
                                            std::memory_order_relaxed),
                                          argb, &why);
      c.mRunNs += (u64) std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now() - t0).count();
      ++c.mRuns;
      if (ran) {
        e.mAtom = a;
        e.mARGB = argb;
        e.mGen = gen;
        return true;
      }
      if (why != 0u) mFaults.fetch_add(1u, std::memory_order_relaxed);
    }
    const u32 i = (u32) a.getType() - p->mFirst;     // wraps below
    if (i < p->mRGB.size() && p->mRGB[i] != 0u) {
      argb = 0xff000000u | (p->mRGB[i] & 0xffffffu);
      return true;
    }
    return false;
  }

  std::string HostColors::describe() const {
    const Phys * p = mPhys.load();
    std::ostringstream out;
    out << "colors: selector " << mSelector.load();
    if (!p) {
      out << "; no phys loaded (the renderer's own colors)";
      return out.str();
    }
    std::string getc, app;
    for (u32 i = 0; i < p->mView.mTypeCount; ++i) {
      const u32 t = p->mFirst + i;
      if (BytePhys::colorFor(p->mView, t) != BytePhys::NO_FUNC)
        getc += " " + std::to_string(t);
      else if (p->mRGB[i] != 0u) {
        char buf[32];
        snprintf(buf, sizeof(buf), " %u=0x%06x", t, p->mRGB[i] & 0xffffffu);
        app += buf;
      }
    }
    out << "; getColor:" << (getc.empty() ? " none" : getc)
        << "; appendix colors:" << (app.empty() ? " none" : app)
        << "; getColor faults " << mFaults.load();
    const Stats s = stats();
    if (s.mCalls > 0u) {
      char buf[240];
      snprintf(buf, sizeof(buf), "; getColor calls %llu, cache hits "
               "%.1f%%, runs %llu (cold %llu, collision %llu), %.0f ns "
               "per run, %.2f s in runs",
               (unsigned long long) s.mCalls,
               100.0 * (double) s.mHits / (double) s.mCalls,
               (unsigned long long) s.mRuns,
               (unsigned long long) (s.mRuns - s.mCollisions),
               (unsigned long long) s.mCollisions,
               s.mRuns ? (double) s.mRunNs / (double) s.mRuns : 0.0,
               (double) s.mRunNs * 1e-9);
      out << buf;
    }
    return out.str();
  }
}
