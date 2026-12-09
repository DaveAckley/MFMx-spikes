#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""overlay_dim_test.py -- the logo block's dimmed backing (RTMPFeed13
dimBehind, 2026-12-09), with the feed's real renderOverlay on a flat
gray frame: at dim 50 the backing is half as bright, in an L (a bar
under the bottom lines, a column under the census); beside the census,
above it and right of the bar nothing changes; dim 0 changes nothing
anywhere; and drawing twice on fresh copies gives the same frame.  The hub line
(2026-12-09) sits just above LIVE with the census a line higher, and
shows alone, backed, when the census is off.
No ffmpeg is started.  Needs numpy, OpenCV and Pillow (else SKIP).
Run: python3 overlay_dim_test.py
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
EWD = os.path.join(ROOT, "srcs", "host", "python", "EWD")
sys.path.insert(0, EWD)

try:
    import numpy as np
    import cv2  # noqa: F401
    import PIL  # noqa: F401
except ImportError as e:
    print(f"SKIP: {e.name} missing (run with a Python that has numpy, "
          "OpenCV and Pillow)")
    sys.exit(0)

conf = os.path.join(tempfile.mkdtemp(prefix="overlay-dim-"), "rtmp.toml")
with open(conf, "w") as f:
    f.write('user = "placeholder"\npassword = "placeholder"\n')
os.chmod(conf, 0o600)
os.environ["MFMX_RTMP_CONF"] = conf
try:
    import tomlikey  # noqa: F401
except ImportError:                 # only the placeholder file is read
    import tomllib
    import types
    sys.modules["tomlikey"] = types.SimpleNamespace(loads=tomllib.loads)
from PIL import ImageFont             # noqa: E402
_truetype = ImageFont.truetype


def basic_truetype(*args, **kw):      # libraqm can be broken; ASCII is the same
    kw.setdefault("layout_engine", ImageFont.Layout.BASIC)
    return _truetype(*args, **kw)


ImageFont.truetype = basic_truetype
from RTMPFeed13 import RTMPFeed       # noqa: E402


class FakeEWD:
    scriptDir = EWD

    def logkt(self, key, text):
        pass


class StillFeed(RTMPFeed):
    def restartSubProc(self):         # never an ffmpeg
        pass


bad = 0
checks = 0


def check(ok, what):
    global bad, checks
    checks += 1
    if not ok:
        bad += 1
        print(f"FAIL {what}")


feed = StillFeed(FakeEWD())
census = ["33% 690K Gr", "22% 460K Dir", "14% 306K DR", "13% 272K ___",
          " 9% 204K Res", " 6% 136K Wal"]
GRAY = 200


def render(dim, hubs="", cen=None):
    feed.dimPct = dim
    feed.magicNum = 99              # no mantra when LIVE is not drawn
    img = np.full((1080, 1920, 3), GRAY, np.uint8)
    # 5 s of sim time: 5000 % 13579 > 1234, so the LIVE line is drawn
    feed.renderOverlay(img, 5_000_000_000, "mfmxctl/9.9.9",
                       extra="LIVEAER [140/140] sAER_HD: 5.43, 6.18, 15.3",
                       census=census if cen is None else cen, hubs=hubs)
    return img


half = round(GRAY * 0.5)
plain, dimmed = render(0), render(50)
check(np.array_equal(dimmed, render(50)), "the same frame twice")


def at(img, x, y):
    return int(img[y, x, 0])


# points clear of any glyph: the margins and the gaps between lines
H, lineh, m = 1080, feed.fontCodeLiveSize + 4, feed.DIM_MARGIN
w = feed.fontCache.getCachedFont(feed.fontCodeLive).renderBox[1]
liveY = H - 94 - 2 * lineh              # the LIVE line's top (AER drawn)
colTop = liveY - len(census) * lineh
colRight = 6 + 12 * w + m               # census lines are 12 cells
aer = "LIVEAER [140/140] sAER_HD: 5.43, 6.18, 15.3"
barRight = 6 + len(aer) * w + m
for name, x, y, want in (
        ("in the bar, right of the AER line", barRight - 3, H - 2, half),
        ("in the bar, its top margin", 300, liveY - 3, half),
        ("in the column, its top margin", 40, colTop - 3, half),
        ("in the column, its right margin", colRight - 2, colTop + 30,
         half),
        ("right of the bar", barRight + 4, H - 2, GRAY),
        ("above the bar, beside the census", colRight + 40, liveY - 30,
         GRAY),
        ("above the column", 40, colTop - m - 4, GRAY)):
    check(at(dimmed, x, y) == want,
          f"dim 50, {name} ({x},{y}): {at(dimmed, x, y)}, want {want}")
    check(at(plain, x, y) == GRAY,
          f"dim 0, {name} ({x},{y}): {at(plain, x, y)}, want {GRAY}")

# the hub line (Liv 2026-12-09): the column's bottom line, just above
# LIVE, the census one line higher; alone when the census is off
HUBS = "hubs 140/140"
withHubs = render(50, HUBS)
band = (slice(liveY - lineh, liveY), slice(6, 6 + len(HUBS) * w))
check(not np.array_equal(withHubs[band], dimmed[band]),
      "the hub line is drawn just above LIVE")
y = colTop - lineh - 3
check(at(withHubs, 40, y) == half and at(dimmed, 40, y) == GRAY,
      f"the census moved up a line: ({40},{y}) {at(withHubs, 40, y)} "
      f"with the hub line, {at(dimmed, 40, y)} without")
alone = render(50, HUBS, cen=[])
check(at(alone, 40, liveY - lineh - 3) == half
      and at(alone, 40, liveY - lineh - m - 4) == GRAY,
      "census off: the hub line alone, with its own backing")
check(not np.array_equal(alone[band], render(50, "", cen=[])[band]),
      "census off: the hub line still drawn")
print(f"overlay_dim_test: {checks - bad}/{checks} checks passed "
      f"(an L at 50%: {half} on {GRAY})")
sys.exit(1 if bad else 0)
