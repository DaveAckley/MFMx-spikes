#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""feed_bitrate_test.py -- the feed's encoded-bitrate figures (FEEDSTAT
kbps, kbpsmax; RTMPFeed13 sampleSize, 2026-12-09) with a REAL ffmpeg.
The feed's own restartSubProc starts ffmpeg with both tee outputs
pointed at local files in a temp dir (never a network address), and
its own writeFrame writes frames at 5 a second: first flat ones, then
noise, which x264 cannot squeeze, so the noise windows' kbps must be
far higher.  Windows are 4 s here, not 30.
Needs numpy, OpenCV, Pillow and ffmpeg; without them it says SKIP.
Run: python3 feed_bitrate_test.py
"""
import os
import shutil
import sys
import tempfile
import time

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
if shutil.which("ffmpeg") is None:
    print("SKIP: no ffmpeg")
    sys.exit(0)

TMP = tempfile.mkdtemp(prefix="feed-bitrate-")
conf = os.path.join(TMP, "rtmp.toml")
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

recs = []


class FakeEWD:
    scriptDir = EWD

    def logkt(self, key, text):
        if key == "FFMPEG":             # ffmpeg's own complaints, if any
            print(f"  ffmpeg: {text}")

    def rec(self, key, kind, *fields):
        recs.append(dict((k, v) for k, v in fields if v is not None))


class LocalFeed(RTMPFeed):
    """The real feed, but its ffmpeg writes both tee outputs locally.
    ffmpeg 6.1+ refuses the feed's '-vsync 2' with '-r' ('contradictory'),
    so it is dropped here (the QB's older ffmpeg takes it)."""
    starting = True

    def restartSubProc(self):
        if self.starting:       # __init__'s call: the paths are not set yet
            return
        p = self.ffmpegCommandBaseParms
        if "-vsync" in p:
            i = p.index("-vsync")
            del p[i:i + 2]
        RTMPFeed.restartSubProc(self)


feed = LocalFeed(FakeEWD())
feed.localStreamPath = os.path.join(TMP, "streams")
feed.rtmp_url = os.path.join(TMP, "stream-as-file.flv")
feed.starting = False
feed.restartSubProc()

WINDOW = 4.0
rng = np.random.default_rng(1)
flat = np.full((1080, 1920, 3), 40, np.uint8)
feed.statNextReport = time.monotonic() + WINDOW
for phase, n in (("flat", 3), ("noise", 3)):
    want = len(recs) + n
    while len(recs) < want:
        img = (flat if phase == "flat" else
               rng.integers(0, 256, (1080, 1920, 3), dtype=np.uint8))
        feed.writeFrame(np.ascontiguousarray(img).tobytes(), True)
        if feed.statNextReport > time.monotonic() + WINDOW:
            feed.statNextReport = time.monotonic() + WINDOW
        time.sleep(0.2)
    for r in recs[-n:]:
        r["phase"] = phase
feed.subproc.stdin.close()
feed.subproc.wait(timeout=30)

bad = 0
checks = 0


def check(ok, what):
    global bad, checks
    checks += 1
    if not ok:
        bad += 1
        print(f"FAIL {what}")


for r in recs:
    print(f"  {r['phase']:5s} real {r['real']} kbps {r.get('kbps')} "
          f"kbpsmax {r.get('kbpsmax')}")
fl = [float(r["kbps"]) for r in recs if r["phase"] == "flat" and "kbps" in r]
no = [float(r["kbps"]) for r in recs[1:] if r["phase"] == "noise"
      and "kbps" in r]
check(len(fl) >= 2 and len(no) >= 2, "kbps in the windows once the .flv grew")
check(fl and no and min(no[1:] or no) > 10 * max(fl[1:] or fl),
      "noise windows' kbps far above the flat ones'")
check(all(float(r["kbpsmax"]) >= float(r["kbps"]) for r in recs
          if "kbps" in r), "the worst second is at least the mean")
check(not any("sendq" in r for r in recs),
      "both outputs are files: no RTMP socket, so no sendq")
shutil.rmtree(TMP, ignore_errors=True)
print(f"feed_bitrate_test: {checks - bad}/{checks} checks passed "
      f"(flat ~{max(fl or [0]):.0f}, noise ~{min(no or [0]):.0f} kbit/s)")
sys.exit(1 if bad else 0)
