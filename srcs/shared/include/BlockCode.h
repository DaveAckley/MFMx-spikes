#pragma once  /* -*- C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later

/* USES 'strcmp_s'
   HOST:   #include "HostUtils.h"
   CROSS:  #include "CrossUtils.h"

   before: #include "BlockCode.h"
*/

#include "itype.h"
#include "PHASER.h" // everybody needs PHASER
#include "CellBlock.h" // everybody needs CellBlock

namespace MFM {

/* T6GRID's size is 12*T6GRID_WIDTH*T6GRID_HEIGHT+4 (379828 at 193 x 164),
   a literal on purpose: the hub image static_asserts it against the real
   sizeof, so a hub size change fails the build until this is updated. */
#define BLOCKCODE_LIST()                                \
  XX(CELLBLOCK,CLBK,sizeof(CellBlock),CellBlock,1u)     \
  XX(PHASER,PHSR,sizeof(PhaserBlock),PhaserBlock,1u)    \
  XX(LOGBLOCK,LGBK,9792,LogBlockStg,1u)                 \
  XX(ZOTBLOCK,ZTBK,256,ZotBlockStg,2u)                  \
  XX(EWHUB,EWHB,2048,EwpBlockStg,8u)                    \
  XX(EWPCARS,EWCR,2048,EwpBlockStg,1u)                  \
  XX(INTERHUB,IHUB,16640,InterHubStorage,8u)            \
  XX(CORNERHUB,CHUB,16640,InterHubStorage,4u)           \
  XX(T6GRID,T6G,379828,T6Grid,1u)                       \
  XX(ACACHEBLOCK,ACB,5120,ACacheBlockStg,1u)            \
  //END OF BLOCK_CODE_LIST

#define XX(NAME,ABBR,STORAGE_SIZE,TYPE,STORAGE_COUNT)                   \
  static constexpr u32 STORAGE_SIZE_BC_##NAME = (STORAGE_SIZE);         \
  static constexpr u32 STORAGE_COUNT_BC_##NAME = (STORAGE_COUNT);       \
  static constexpr u32 TOTAL_SIZE_BC_##NAME = STORAGE_SIZE_BC_##NAME * STORAGE_COUNT_BC_##NAME;
    BLOCKCODE_LIST()
#undef XX

#define XX(NAME,ABBR,STORAGE_SIZE,TYPE,STORAGE_COUNT)   \
  BC_##NAME,
  
  enum BlockCode : u8 {
    BC_RSRV_ILL = 0,
    BLOCKCODE_LIST()
    BC_BLOCKCODE_COUNT
  };

#undef XX

  u32 getStorageSizeFromBlockCode(BlockCode b) ;
  u32 getStorageCountFromBlockCode(BlockCode b) ;
  const char * getNameFromBlockCode(BlockCode b) ;
  const char * getAbbrFromBlockCode(BlockCode b) ;
  BlockCode getBlockCodeFromName(const char * n) ;
}

