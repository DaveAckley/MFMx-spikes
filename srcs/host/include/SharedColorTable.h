#pragma once  /* -*- C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later
/* SharedColorTable.h -- ONE atom -> color table that every decoder
   thread reads and writes at once, with no locks (2026-12-08, Liv: one
   table, chess-engine style, instead of 140 per-thread caches).

   THIS FILE IS THE FRAGILE PART.  It knows nothing about phys,
   selectors or counters: HostColors (its only user) owns those.  Its
   own test, srcs/host/tools/tests/colortable_test.cpp, hammers it from
   16 threads and runs again under ThreadSanitizer.  Change it only
   with that test.

   What makes it safe to be sloppy: the value for a key never changes
   within a generation (getColor is a pure function of atom and
   selector), so a lost store only costs a rerun.  What must NEVER
   happen is a read that pairs one atom with another atom's color; the
   per-entry sequence number below rules that out.

   LAYOUT.  SETS sets of WAYS entries; an atom's set is its hash's low
   bits.  An entry is four 64-bit atomics (32 bytes; a set, 128 bytes,
   is two whole cache lines):
     mCtl   low 32: sequence, odd while a writer is in the entry;
            high 32: the generation the entry belongs to (0: never
            filled)
     mKey   atom words 0 and 1
     mRest  atom word 2 (low) and the ARGB (high)

   READ (find): ctl with acquire, then mKey and mRest with acquire,
   then ctl again.  An odd or changed ctl is RACED (a miss); a gen or
   atom that differs is ABSENT.  The acquire loads keep the second ctl
   load after the payload, so a payload word from a write that began
   after the first ctl load always shows as a changed ctl.

   WRITE (offer): pick an entry (one of this atom, else one stale or
   never filled, else the caller's rotor picks the victim), CAS its
   ctl from even to odd (failing that, another writer is in it: skip),
   store the payload with release (so neither word is seen before the
   odd ctl), then the new ctl (gen, sequence + 2) with release.

   Every shared word is a std::atomic and there are no fences, so
   ThreadSanitizer sees all of it.  On x86 the acquire loads and
   release stores are plain moves; only the CAS locks the bus. */
#include <atomic>
#include <cstring>
#include <memory>

#include "itype.h"
#include "P4Atom.h"

namespace MFM {

  class SharedColorTable {
  public:
    enum : u32 {
      WAYS = 4u,                        //< entries per set
    };

    enum Found : u8 {
      FOUND,                            //< argb is the atom's color
      ABSENT,                           //< not in the table (this gen)
      RACED,                            //< a writer was in an entry: miss
    };

    enum Stored : u8 {
      STORED,                           //< into a free or stale entry
      EVICTED,                          //< over another current atom
      SKIPPED,                          //< busy, or there already
    };

    /* sets: a power of 2. */
    explicit SharedColorTable(u32 sets)
      : mSets(sets)
      , mSet(new Set[sets]) { }

    u32 sets() const { return mSets; }

    static u32 hashOf(const P4Atom & a) {
      u32 w[3];
      memcpy(w, &a, sizeof(w));
      u32 h = w[0] * 0x9e3779b1u;
      h = (h ^ (h >> 15) ^ w[1]) * 0x85ebca77u;
      h = (h ^ (h >> 13) ^ w[2]) * 0xc2b2ae3du;
      return h ^ (h >> 16);
    }

    u32 setOf(const P4Atom & a) const { return hashOf(a) & (mSets - 1u); }

    /* a's color for generation gen (never 0). */
    Found find(const P4Atom & a, u32 gen, u32 & argb) const {
      const Key k = keyOf(a);
      bool raced = false;
      const Set & s = mSet[setOf(a)];
      for (u32 i = 0; i < WAYS; ++i) {
        const Entry & e = s.mWay[i];
        const u64 c1 = e.mCtl.load(std::memory_order_acquire);
        if ((u32) (c1 >> 32) != gen) continue;      // stale or empty
        if (c1 & 1u) {
          raced = true;
          continue;
        }
        const u64 key = e.mKey.load(std::memory_order_acquire);
        const u64 rest = e.mRest.load(std::memory_order_acquire);
        const u64 c2 = e.mCtl.load(std::memory_order_relaxed);
        if (c2 != c1) {
          raced = true;
          continue;
        }
        if (key == k.mKey && (u32) rest == k.mWord2) {
          argb = (u32) (rest >> 32);
          return FOUND;
        }
      }
      return raced ? RACED : ABSENT;
    }

    /* Store a's color for gen.  rotor (any value, e.g. a per-thread
       counter) picks the victim when the set is full of current atoms. */
    Stored offer(const P4Atom & a, u32 gen, u32 argb, u32 rotor) {
      const Key k = keyOf(a);
      Set & s = mSet[setOf(a)];
      u32 victim = WAYS;
      u64 seen = 0u;
      for (u32 i = 0; i < WAYS; ++i) {
        const Entry & e = s.mWay[i];
        const u64 c = e.mCtl.load(std::memory_order_acquire);
        if (c & 1u) continue;                         // a writer is in it
        if ((u32) (c >> 32) != gen) {                 // stale or empty
          if (victim == WAYS) {
            victim = i;
            seen = c;
          }
          continue;
        }
        if (e.mKey.load(std::memory_order_relaxed) == k.mKey &&
            (u32) e.mRest.load(std::memory_order_relaxed) == k.mWord2)
          return SKIPPED;                             // there already
      }
      Stored how = STORED;
      if (victim == WAYS) {
        victim = rotor & (WAYS - 1u);
        seen = s.mWay[victim].mCtl.load(std::memory_order_acquire);
        if (seen & 1u) return SKIPPED;
        if ((u32) (seen >> 32) == gen) how = EVICTED;
      }
      Entry & e = s.mWay[victim];
      if (!e.mCtl.compare_exchange_strong(seen, seen + 1u,
                                          std::memory_order_acquire,
                                          std::memory_order_relaxed))
        return SKIPPED;                               // lost to a writer
      e.mKey.store(k.mKey, std::memory_order_release);
      e.mRest.store(((u64) argb << 32) | k.mWord2,
                    std::memory_order_release);
      const u32 seq = (u32) seen + 2u;
      e.mCtl.store(((u64) gen << 32) | seq, std::memory_order_release);
      return how;
    }

  private:
    struct Entry {
      std::atomic<u64> mCtl{0u};        //< seq (odd: writing) | gen << 32
      std::atomic<u64> mKey{0u};        //< atom words 0 | 1 << 32
      std::atomic<u64> mRest{0u};       //< atom word 2 | argb << 32
      std::atomic<u64> mPad{0u};        //< (32-byte entries)
    };

    struct alignas(64) Set {
      Entry mWay[WAYS];
    };
    static_assert(sizeof(Entry) == 32u, "four words an entry");
    static_assert(sizeof(Set) == 128u, "a set is two cache lines");
    static_assert(sizeof(P4Atom) == 12u, "the table keys whole atoms");

    struct Key {
      u64 mKey;
      u32 mWord2;
    };

    static Key keyOf(const P4Atom & a) {
      u32 w[3];
      memcpy(w, &a, sizeof(w));
      return Key{((u64) w[1] << 32) | w[0], w[2]};
    }

    const u32 mSets;
    std::unique_ptr<Set[]> mSet;
  };
}
