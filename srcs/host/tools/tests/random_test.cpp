// SPDX-License-Identifier: GPL-3.0-or-later
// random_test.cpp -- native test of Random::Create(maxval)
// (shared/include/Random.h): it draws just the bits that hold
// maxval-1, so a power of two never rejects (OPEN_ISSUES 2026-12-18:
// it took one bit too many and rejected half its tries), and every
// maxval stays uniform.
#include <cstdio>
#include <vector>

#include "Random.h"

namespace MFM {

  static u32 failures = 0;

  static void check(const char * what, bool ok) {
    std::printf("%s  %s\n", ok ? "PASS" : "FAIL", what);
    if (!ok) ++failures;
  }

  /* 32 / k draws of Create(2^k) use exactly one 32-bit MT word, its
     k-bit fields from the bottom up, and nothing more */
  static bool powerOfTwoUsesOneWord(u32 k) {
    const u32 maxval = 1u << k;
    Random a(12345u);
    Random b(12345u);
    const u32 word = b.Create();        //< the word a's draws should use
    for (u32 i = 0; i < 32u / k; ++i) {
      const u32 want = (word >> (i * k)) & (maxval - 1u);
      if (a.Create(maxval) != want) return false;
    }
    return a.Create() == b.Create();    //< the next word: no extra draws
  }

  /* n draws of Create(maxval): every value within 5% of n / maxval */
  static bool uniform(u32 maxval) {
    Random r(777u + maxval);
    const u32 per = 20000u;
    std::vector<u32> counts(maxval, 0u);
    for (u32 i = 0; i < per * maxval; ++i) {
      const u32 v = r.Create(maxval);
      if (v >= maxval) return false;
      ++counts[v];
    }
    for (u32 c : counts)
      if (c < per * 95u / 100u || c > per * 105u / 100u) return false;
    return true;
  }

}

int main() {
  using namespace MFM;
  for (u32 k = 1; k <= 5; ++k) {
    char what[80];
    std::snprintf(what, sizeof(what),
                  "Create(%u): %u bits a draw, no rejections", 1u << k, k);
    check(what, powerOfTwoUsesOneWord(k));
  }
  Random r(1u);
  bool zero = true;
  for (u32 i = 0; i < 100u; ++i) zero = zero && r.Create(1u) == 0u;
  check("Create(1) is always 0", zero);
  bool all = true;
  for (u32 m = 2; m <= 41u; ++m) all = all && uniform(m);
  check("Create(2..41) uniform within 5%", all);
  std::printf("%s\n", failures ? "FAILED" : "ALL PASS");
  return failures ? 1 : 0;
}
