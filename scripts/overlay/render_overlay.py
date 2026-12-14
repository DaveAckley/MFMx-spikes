#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""render_overlay.py -- draw the video feed's overlays (RTMPFeed13
renderOverlay: logo block, info, AER, LIVE, the census) onto a fake
1920 x 1080 frame and write it as a PNG, so the overlay can be looked at
without a QuietBox, a stream or ffmpeg.  The frame is dark gray with a
patch of 'grass' behind the logo block, to judge readability.

Needs numpy, OpenCV and Pillow: run it with a Python that has them
(Claude: /data/claude/CLAUDES_PLACE/claude-venv/bin/python).  No RTMP
settings are read for real: a placeholder file is made; the feed's
ffmpeg is never started (restartSubProc is a no-op), so nothing is sent
anywhere.

  python render_overlay.py OUT.png [--lines N] [--max N] [--dim N]
                           [--hubs TEXT]
"""
import argparse
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
EWD = os.path.join(ROOT, "srcs", "host", "python", "EWD")
sys.path.insert(0, EWD)


class FakeEWD:
    """What RTMPFeed asks of its owner: where its fonts and logo are, and
    a log."""
    scriptDir = EWD

    def logkt(self, key, text):
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out", help="the PNG to write")
    ap.add_argument("--lines", type=int, default=6,
                    help="elements in the fake census (default 6)")
    ap.add_argument("--max", type=int, default=None,
                    help="census max (default: census.DEFAULT_MAX)")
    ap.add_argument("--dim", type=int, default=None,
                    help="overlay dim %% behind the logo block (default: "
                         "the feed's, RTMPFeed.DIM_DEFAULT)")
    ap.add_argument("--hubs", default="hub 140/140 ewc 271G",
                    help="the hub line above LIVE (default 'hubs 140/140'; "
                         "'' for none; e.g. 'hubs 37/140, 2 quiet')")
    a = ap.parse_args()

    conf = os.path.join(tempfile.mkdtemp(prefix="render-overlay-"),
                        "rtmp.toml")
    with open(conf, "w") as f:
        f.write('user = "placeholder"\npassword = "placeholder"\n')
    os.chmod(conf, 0o600)
    os.environ["MFMX_RTMP_CONF"] = conf

    try:
        import tomlikey  # noqa: F401  (the project's TOML package)
    except ImportError:
        # only the placeholder file above is read: the standard
        # library's tomllib (3.11+) does as well here
        import tomllib
        import types
        sys.modules["tomlikey"] = types.SimpleNamespace(loads=tomllib.loads)

    # Pillow's raqm (complex text) layout can fail where libraqm is
    # broken; the overlay is plain ASCII, so the basic layout draws it
    # the same
    from PIL import ImageFont
    _truetype = ImageFont.truetype

    def basic_truetype(*args, **kw):
        kw.setdefault("layout_engine", ImageFont.Layout.BASIC)
        return _truetype(*args, **kw)
    ImageFont.truetype = basic_truetype

    import numpy as np
    import census
    from RTMPFeed13 import RTMPFeed

    class StillFeed(RTMPFeed):
        """The real overlay code, no ffmpeg: never starts a stream."""

        def restartSubProc(self):
            pass

    feed = StillFeed(FakeEWD())
    feed.scyFn = lambda: 591
    if a.dim is not None:
        feed.dimPct = a.dim
    img = np.full((1080, 1920, 3), 20, np.uint8)
    # speckled 'grass' (greens and yellows by age) behind the text
    rng = np.random.default_rng(7)
    g = rng.integers(0, 4, (580, 1000))
    shades = np.array([(30, 140, 40), (40, 200, 90), (60, 220, 200),
                       (20, 90, 30)], np.uint8)          # BGR
    img[500:1080, 0:1000] = shades[g]

    c = census.Census()
    c.set_types([(7, "Gr", "Grass"), (8, None, "Dirt"), (9, "DR", "DReg"),
                 (10, "Res", "Res"), (11, None, "Wall"), (12, "Fo", "Fox")]
                + [(13 + i, None, f"Elem{i}") for i in range(60)])
    if a.max is not None:
        c.set_max(a.max)
    sites = 1918 * 1080
    counts, left = {}, sites
    for i in range(a.lines - 1):
        t = 7 + i
        n = max(left // 3, 5000 // (i + 1))     # every element has some
        counts[t] = n
        left -= n
    counts[0] = max(left, 1000)     # (a fake grid: may top 1918 x 1080)
    lines = c.lines(counts)
    # a LIVE line is drawn when the sim time mod 13.579 s > 1.234 s
    # the AER line as the overlay has it since 2026-12-09: no [140/140],
    # which the hub line says instead
    feed.renderOverlay(img, 5_000_000_000, "mfmxctl/9.9.9",
                       extra="sAER_HD: 5.43, 6.18, 15.3",
                       census=lines, hubs=a.hubs)
    import cv2
    cv2.imwrite(a.out, img)
    print(f"wrote {a.out}: {len(lines)} census lines")
    for line in lines:
        print("  " + line)


if __name__ == "__main__":
    main()
