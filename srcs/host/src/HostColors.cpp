// SPDX-License-Identifier: GPL-3.0-or-later
#include "HostColors.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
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
    mFaults.store(0u);
    mPhys.store(p);                     // the old one stays (see the .h)
  }

  void HostColors::clear() {
    mPhys.store(nullptr);
  }

  bool HostColors::colorOf(const P4Atom & a, u32 & argb) {
    const Phys * p = mPhys.load(std::memory_order_acquire);
    if (!p) return false;
    thread_local BytePhys::Machine vm{};
    u32 why = 0u;
    if (BytePhys::runColor(vm, p->mView, a, mSelector.load(
                             std::memory_order_relaxed), argb, &why))
      return true;
    if (why != 0u) mFaults.fetch_add(1u, std::memory_order_relaxed);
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
    return out.str();
  }
}
