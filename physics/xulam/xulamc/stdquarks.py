# SPDX-License-Identifier: GPL-3.0-or-later
"""Built-in quarks, written in xulam and compiled like any other (only
the methods a phys calls are emitted).

ColorUtils: ulam's quark (ULAM share/ulam/stdlib/ColorUtils.ulam), built
in since 2026-12-08 and used as in ulam: `ColorUtils cu;` (a member or
a local, no bits) and then cu.color(0xAARRGGBB), cu.color(r, g, b)
(alpha 0xff), cu.between(a, b, pctOfA) (alpha a's), cu.modify(c, pct)
(pct toward white), cu.brighter(c), cu.dimmer(c).  Since references'
slice 3 (2026-12-10) it is a real quark; until then each call was
rewritten into a copy in the element.  Its stores saturate, as ulam's
narrowing casts of an Unsigned do (brighter(0xff..) stays 0xff);
color(r, g, b) keeps each one's low 8 bits, as ulam's Bits(8) do."""

COLORUTILS_SRC = """
quark ColorUtils {
  ARGB color(Unsigned hex) { return hex; }
  ARGB color(Unsigned r, Unsigned g, Unsigned b) {
    ARGB c = 0xff000000;              // ulam's Byte (Bits(8)) params: the
    c[1] = r % 256;                   // low 8 bits, as ulam's & 0xff
    c[2] = g % 256;
    c[3] = b % 256;
    return c;
  }
  ARGB between(ARGB a, ARGB b, Unsigned pct) {
    if (pct > 100) pct = 100;
    Unsigned rest = 100 - pct;
    a[1] = (a[1] * pct + b[1] * rest) / 100;
    a[2] = (a[2] * pct + b[2] * rest) / 100;
    a[3] = (a[3] * pct + b[3] * rest) / 100;
    return a;
  }
  ARGB modify(ARGB c, Unsigned pct) {
    return between(0xffffffff, c, pct);
  }
  ARGB brighter(ARGB c) {
    if (c[1] == 0 && c[2] == 0 && c[3] == 0) return 0xff030303;
    c[0] = 0xff;
    c[1] = brighten1(c[1]);
    c[2] = brighten1(c[2]);
    c[3] = brighten1(c[3]);
    return c;
  }
  Unsigned brighten1(Unsigned v) {
    if (v < 3) v = 3;
    return v * 100 / 70;
  }
  ARGB dimmer(ARGB c) {
    c[0] = 0xff;
    c[1] = c[1] * 70 / 100;
    c[2] = c[2] * 70 / 100;
    c[3] = c[3] * 70 / 100;
    return c;
  }
}
"""
COLORUTILS_PATH = "<built-in ColorUtils>"
