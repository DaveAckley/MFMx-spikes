#pragma once       /* -*- C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later

namespace MFM {

  enum HostFlags : u8 {
    HBF_ASSERT_STOP_LOG = 0x01, //< block further hblogging if any HBASSERT blows
    HBF_NO_UTAG =         0x02, //< exclude unstructured tags from LOG
    HBF_STAG_PTRACE =     0x04, //< log .ps .pr .pcs .pcr (mfmxctl 'ptrace on')
    HBF_NO_AUTOSEED =     0x08, //< this chip does not autoseed its grid
    HBF_CACHEPOL0 =       0x10, //< cache policy id, bit 0 (CachingPolicy.h)
    HBF_CACHEPOL1 =       0x20, //< cache policy id, bit 1 (0 = supercell)
    HBF_EVERY_EVENT =     0x40, //< no AER cheating: ship every drawn center (mfmxctl 'events honest')
    HBF_ELIDE_CACHES =    0x80  //< keep bands shared by consecutive corners (mfmxctl 'elide on')
  };
}
