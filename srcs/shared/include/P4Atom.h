#pragma once /* -*- C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later
/* P4Atom.h -- MFMx's atom IS xulam's (XULAM src/vm/include/xulam/
   P4Atom.h: 96 bits, a 16-bit parity-and-type word, then 80 bits of
   state), so the grid, the caches and the VM share one type (slice g,
   2026-12-17).  It was MFMx's own until then, the same but for an
   init() nothing called. */
#include "xulam/P4Atom.h"

namespace MFM {
  using xulam::P4Atom;
}
