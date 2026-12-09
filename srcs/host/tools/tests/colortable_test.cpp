// SPDX-License-Identifier: GPL-3.0-or-later
/* colortable_test.cpp -- SharedColorTable.h, the lock-free atom -> color
   table every decoder thread shares (2026-12-08).

   Single-threaded: hit, miss, generations, a set's fifth atom evicting
   one of four, stale entries reused.  Then the HAMMER: 16 threads on a
   table of 2 sets (8 entries) and 24 atoms, with a generation bump every
   4096 ops of thread 0, so readers and writers meet in the same entries
   all the time.  Every color is a fixed function of (atom, generation),
   so a read that pairs an atom with any other atom's (or generation's)
   color is caught.  The hammer must also see races, evictions and
   skipped stores, or it proved nothing.

   run_native_tests.sh builds it twice: -O2 (colortable_test) and with
   -fsanitize=thread (colortable_tsan, fewer ops), which reports any
   shared access that is not an atomic.  The QB host is x86 (Liv: no
   plans to port it); TSan, not the hammer, is what checks the memory
   orders on paper. */
#include <atomic>
#include <cstdio>
#include <cstring>
#include <thread>
#include <vector>

#include "SharedColorTable.h"

using namespace MFM;

#ifndef HAMMER_OPS
#define HAMMER_OPS 2000000u             // per thread
#endif

static u32 g_checks = 0u;
static u32 g_fails = 0u;

static void check(bool ok, const char * what) {
  ++g_checks;
  if (!ok) {
    ++g_fails;
    printf("FAIL: %s\n", what);
  }
}

/* Atom n: three words that differ in every word between atoms. */
static P4Atom atomOf(u32 n) {
  const u32 w[3] = {
    n * 2654435761u ^ 0x5a5a5a5au,
    n + 0x01000000u,
    ~n,
  };
  P4Atom a;
  memcpy(&a, w, sizeof(w));
  return a;
}

/* The one right color for atom n in generation gen. */
static u32 colorOf(u32 n, u32 gen) {
  u32 h = (n + 1u) * 0x9e3779b1u ^ gen * 0x85ebca77u;
  return h ^ (h >> 13);
}

static void singleThreaded() {
  SharedColorTable t(4u);
  u32 argb = 0u;
  const P4Atom a = atomOf(1u);
  check(t.find(a, 1u, argb) == SharedColorTable::ABSENT, "empty: absent");
  check(t.offer(a, 1u, colorOf(1u, 1u), 0u) == SharedColorTable::STORED,
        "first store");
  check(t.find(a, 1u, argb) == SharedColorTable::FOUND &&
        argb == colorOf(1u, 1u), "found, its color");
  check(t.offer(a, 1u, colorOf(1u, 1u), 0u) == SharedColorTable::SKIPPED,
        "stored again: skipped (there already)");
  check(t.find(a, 2u, argb) == SharedColorTable::ABSENT,
        "another generation: absent");
  check(t.find(atomOf(2u), 1u, argb) == SharedColorTable::ABSENT,
        "another atom: absent");

  // five atoms in one set: four fill it, the fifth evicts one
  SharedColorTable f(4u);
  std::vector<u32> same;
  const u32 want = f.setOf(atomOf(100u));
  for (u32 n = 100u; same.size() < 5u; ++n)
    if (f.setOf(atomOf(n)) == want) same.push_back(n);
  u32 stored = 0u;
  for (u32 i = 0; i < 4u; ++i)
    stored += f.offer(atomOf(same[i]), 1u, colorOf(same[i], 1u), i) ==
      SharedColorTable::STORED;
  check(stored == 4u, "four atoms fill a set");
  check(f.offer(atomOf(same[4]), 1u, colorOf(same[4], 1u), 1u) ==
        SharedColorTable::EVICTED, "the fifth evicts one");
  u32 found = 0u;
  bool right = true;
  for (u32 n : same)
    if (f.find(atomOf(n), 1u, argb) == SharedColorTable::FOUND) {
      ++found;
      right = right && argb == colorOf(n, 1u);
    }
  check(found == 4u && right, "then four of the five, right colors");
  check(f.find(atomOf(same[1]), 1u, argb) == SharedColorTable::ABSENT,
        "rotor 1 picked way 1's atom");

  // a new generation: the old entries are free, no eviction
  stored = 0u;
  for (u32 i = 0; i < 4u; ++i)
    stored += f.offer(atomOf(same[i]), 2u, colorOf(same[i], 2u), 0u) ==
      SharedColorTable::STORED;
  check(stored == 4u, "a new generation reuses stale entries");
}

struct Tally {
  u64 mHits = 0u;
  u64 mWrong = 0u;
  u64 mRaced = 0u;
  u64 mStored = 0u;
  u64 mEvicted = 0u;
  u64 mSkipped = 0u;
};

static void hammer() {
  enum : u32 {
    THREADS = 16u,
    ATOMS = 24u,
  };
  SharedColorTable t(2u);
  std::atomic<u32> gen{1u};
  std::vector<Tally> tally(THREADS);
  std::vector<std::thread> threads;
  for (u32 id = 0; id < THREADS; ++id) {
    threads.emplace_back([&, id]() {
      Tally & y = tally[id];
      u32 x = 0x2545f491u * (id + 1u);           // xorshift32
      for (u32 op = 0; op < HAMMER_OPS; ++op) {
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        if (id == 0u && (op & 4095u) == 4095u)
          gen.fetch_add(1u, std::memory_order_acq_rel);
        const u32 n = x % ATOMS;
        const u32 g = gen.load(std::memory_order_acquire);
        u32 argb = 0u;
        switch (t.find(atomOf(n), g, argb)) {
        case SharedColorTable::FOUND:
          ++y.mHits;
          if (argb != colorOf(n, g)) ++y.mWrong;
          break;
        case SharedColorTable::RACED:
          ++y.mRaced;
          break;
        case SharedColorTable::ABSENT:
          switch (t.offer(atomOf(n), g, colorOf(n, g), x >> 8)) {
          case SharedColorTable::STORED: ++y.mStored; break;
          case SharedColorTable::EVICTED: ++y.mEvicted; break;
          case SharedColorTable::SKIPPED: ++y.mSkipped; break;
          }
          break;
        }
      }
    });
  }
  for (std::thread & th : threads) th.join();
  Tally all;
  for (const Tally & y : tally) {
    all.mHits += y.mHits;
    all.mWrong += y.mWrong;
    all.mRaced += y.mRaced;
    all.mStored += y.mStored;
    all.mEvicted += y.mEvicted;
    all.mSkipped += y.mSkipped;
  }
  printf("hammer: %u threads x %u ops: hits %llu, wrong %llu, raced %llu, "
         "stored %llu, evicted %llu, skipped %llu\n",
         (u32) THREADS, (u32) HAMMER_OPS,
         (unsigned long long) all.mHits, (unsigned long long) all.mWrong,
         (unsigned long long) all.mRaced, (unsigned long long) all.mStored,
         (unsigned long long) all.mEvicted,
         (unsigned long long) all.mSkipped);
  check(all.mWrong == 0u, "hammer: no read ever got a wrong color");
  check(all.mHits > 0u, "hammer: hits");
  check(all.mRaced > 0u, "hammer: readers met writers (raced)");
  check(all.mEvicted > 0u, "hammer: evictions");
  check(all.mSkipped > 0u, "hammer: skipped stores");
}

int main() {
  singleThreaded();
  hammer();
  if (g_fails) {
    printf("colortable_test: %u of %u checks FAILED\n", g_fails, g_checks);
    return 1;
  }
  printf("colortable_test: all %u checks passed\n", g_checks);
  return 0;
}
