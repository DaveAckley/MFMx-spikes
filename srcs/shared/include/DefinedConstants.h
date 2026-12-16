// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef DEFINED_CONSTANTS_H
#define DEFINED_CONSTANTS_H

// Each hart's entry point in Tensix L1 (_BUD.S's jump table; the host
// sets T0-T2 and NC there in OurTLBs::resetTheFleet).  B always starts
// at 0x0.  0x10..0x1F stays EMPTY: on Blackhole, ARC firmware 19.3.0+
// writes a counter at 0x10..0x13 (Tenstorrent tt-isa-documentation,
// TensixTile/L1.md; tt-metal reserves 0x10..0x1F).  _BUD.ld.in checks.
#define T6_ENTRY_T0 (0x04)
#define T6_ENTRY_T1 (0x08)
#define T6_ENTRY_T2 (0x0c)
#define T6_ARC_HOLE_START (0x10)  //< first byte ARC may write
#define T6_ARC_HOLE_END (0x20)    //< first byte after the hole
#define T6_ENTRY_NC (0x20)        //< was 0x10 until 2026-12-16

#define T6_PHASER_ADDR (0x40)   // 64B aligned gah
#define T6_IMAGE_BLOCK_ADDR (0xb0)
#define STACK_CANARY (0x11a2b30d)

#endif // DEFINED_CONSTANTS_H
