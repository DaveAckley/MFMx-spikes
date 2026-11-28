#pragma once    /* -*- C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later
#include "Grid.h"
#include "InterHub.h"

namespace MFM {
  struct FastB {
    GridManager mGridManager;
    InterHubPrivateControl mPIHControl;
  };
  extern FastB fB;
}
