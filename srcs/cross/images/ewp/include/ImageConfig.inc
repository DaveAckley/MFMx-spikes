// -*- C++ -*- THIS FILE IS INCLUDED (MULTIPLE TIMES) BY ImageConfig.h AND ImageConfig.cpp
// SPDX-License-Identifier: GPL-3.0-or-later

#ifdef DO_IMAGECONFIG_INCLUDES
#include "EwpBlock.h"
#include "EP_LogBlock.h" // for theLogBlockL1Data
#include "PHASER.h"
#else

extern PhaserBlock lastPHASER[1];

XIC_START_IMAGE_BLOCK(EWP)
  XIC_BLOCKADDR(BC_PHASER, 1, lastPHASER, u32)
  XIC_BLOCKADDR(BC_EWPCARS,1,theEwpL1Data.mTheTCStorages, EwpBlockStg)
  XIC_BLOCKADDR(BC_CELLBLOCK,1,theCellBlock,CellBlock)
  XIC_BLOCKADDR(BC_LOGBLOCK,1,theLogBlockL1Data.mTheTCStorages,LogBlockStg)
XIC_END_IMAGE_BLOCK(EWP)

#endif /* !DO_IMAGECONFIG_INCLUDES */
