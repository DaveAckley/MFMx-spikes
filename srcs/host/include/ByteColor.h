#pragma once  /* -*- C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later
/* ByteColor.h -- run an atom's getColor on the host (2026-12-08).

   xulam/vm.h 'COLORS': a phys may give an element type a color function,
   xulam's `ARGB getColor(Unsigned selector)`, which the host runs to draw
   that type's atoms.  Here the machine sees ONLY the atom itself, as
   site 0, and a COPY of it: getColor may write self (xulam allows it
   since 2026-12-11, as in ulam) and the writes vanish with the call.
   Any other site, or a random draw (xulam refuses both in getColor
   where it can see them; the VM faults BF_CONTEXT on a draw, its
   runColor context, since VM 2 slice a), stops the run.  Host only: it throws to stop a run
   (Env::fault must not return).  The renderer (ZHostDecompressor.cpp,
   HostColors) and bytephys_test share it. */
#include "xulam/vm.h"

namespace xulam {
  namespace vm {

    enum : u32 {
      COLOR_FUEL = 2000,                //< instructions per getColor call
    };

    /* The machine's world during a getColor call: just the atom. */
    struct ColorEnv {
      struct Stop {                     //< thrown: the call failed
        u32 mFault;
      };
      P4Atom mSelf;
      P4Atom & atom(u32 sn) {
        if (sn != 0u) fault(BF_SITE);
        return mSelf;
      }
      bool live(u32 sn) {               //< only site 0 is here
        if (sn != 0u) fault(BF_SITE);
        return true;
      }
      // getColor's context: the VM faults BF_CONTEXT before any draw
      // (vm.h 'CONTEXTS'), so this is never reached
      u32 random32() { fault(BF_CONTEXT); }
      void emit(u32, u32) { }           //< dropped (no kinds yet)
      [[noreturn]] void fault(u32 f) { throw Stop{f}; }
    };

    /* Run type a.getType()'s getColor(selector) from img on vm: true and
       argb (0xAARRGGBB) if it ran; false if the type has no getColor
       (*why = 0) or the call failed (*why = the Fault). */
    inline bool runColor(Machine & vm, const BCPView & img, const P4Atom & a,
                         u32 selector, u32 & argb, u32 * why = nullptr) {
      if (why) *why = 0u;
      const u32 f = colorFor(img, a.getType());
      if (f == NO_FUNC) return false;
      ColorEnv env{a};
      // every run gets an arena (vm.h 'POOL AND ARENA'); one per thread,
      // so renderers on several threads never share one
      static thread_local u32 arena[Machine::ARENA_BYTES / 4u];
      vm.setArena(arena);
      try {
        vm.runColor(Program{&img, (u16) f}, env, COLOR_FUEL, selector);
      } catch (const ColorEnv::Stop & s) {
        if (why) *why = s.mFault;
        return false;
      }
      if (vm.mDepth == 0u) {
        if (why) *why = BF_STACK_UNDER;
        return false;
      }
      argb = vm.mStack[vm.mDepth - 1u];
      return true;
    }
  }
}
