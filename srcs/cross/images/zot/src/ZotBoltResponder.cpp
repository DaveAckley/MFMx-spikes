// SPDX-License-Identifier: GPL-3.0-or-later
#include "T6PhaseLockedLoop.h"

namespace MFM {
  /// ZOT BOLT RESPONDERS

  // XXX FOR STARTERS WE DON'T CARE ABOUT ANY BOLTS
  bool imageDoneRespondingToBoltB(PhaserBolt & pb) { return true; }
  bool imageDoneRespondingToBoltT0(PhaserBolt & pb) { return true; }
  bool imageDoneRespondingToBoltT1(PhaserBolt & pb) { return true; }
  bool imageDoneRespondingToBoltT2(PhaserBolt & pb) { return true; }
  bool imageDoneRespondingToBoltNC(PhaserBolt & pb) { return true; }
}
