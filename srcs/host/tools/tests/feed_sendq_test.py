#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""feed_sendq_test.py -- the RTMP leg's backlog (FEEDSTAT sendq,
sendqmax; tcpq.py and RTMPFeed13 sampleSendq, 2026-12-09):
  1. tcpq's parser on a canned /proc/net/tcp table (established rows
     only, by inode, tx_queue in hex);
  2. a real backlog: a loopback connection whose far end never reads,
     filled until the kernel refuses more, then tcp_sendq of this very
     process must see a send queue of at least what the receiver could
     not take;
  3. the feed's own sampleSendq and FEEDSTAT record, pointed at this
     process instead of an ffmpeg (no ffmpeg is started): sendq and
     sendqmax in bytes; and a window with no socket writes neither;
  4. runsum's feed section on FEEDSTAT records with and without sendq.
Linux only (/proc).  Needs numpy, OpenCV and Pillow (else SKIP).
Run: python3 feed_sendq_test.py
"""
import io
import os
import socket
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
EWD = os.path.join(ROOT, "srcs", "host", "python", "EWD")
sys.path.insert(0, EWD)

if not os.path.isdir(f"/proc/{os.getpid()}/fd"):
    print("SKIP: no /proc")
    sys.exit(0)
try:
    import numpy  # noqa: F401
    import cv2  # noqa: F401
    import PIL  # noqa: F401
except ImportError as e:
    print(f"SKIP: {e.name} missing (run with a Python that has numpy, "
          "OpenCV and Pillow)")
    sys.exit(0)

import tcpq                           # noqa: E402
import runsum                         # noqa: E402

bad = 0
checks = 0


def check(ok, what):
    global bad, checks
    checks += 1
    if not ok:
        bad += 1
        print(f"FAIL {what}")


# 1. the parser
TABLE = """\
  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   0: 00000000:0016 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 111 1 0 100 0 0 10 0
   1: 0100007F:9C40 0100007F:078F 01 00001000:00000000 01:00000014 00000000  1001        0 222 1 0 20 4 30 10 -1
   2: 0100007F:9C41 0100007F:078F 01 000000FF:00000000 00:00000000 00000000  1001        0 333 1 0 20 4 30 10 -1
   3: 0100007F:9C42 0100007F:078F 06 00000500:00000000 00:00000000 00000000  1001        0 444 1 0 20 4 30 10 -1
"""
check(tcpq.parse_tcp_table(TABLE, {"222"}) == (1, 0x1000),
      "one established socket by inode")
check(tcpq.parse_tcp_table(TABLE, {"222", "333"}) == (2, 0x10ff),
      "two sockets summed")
check(tcpq.parse_tcp_table(TABLE, {"111", "444"}) == (0, 0),
      "listening and TIME_WAIT rows are not counted")
check(tcpq.parse_tcp_table(TABLE, set()) == (0, 0), "no inodes, no rows")
check(tcpq.tcp_sendq(2 ** 22 + 12345) is None, "a pid that is not there")

# 2. a real backlog on loopback
before = tcpq.tcp_sendq(os.getpid())
check(before is not None, "this process's fds can be read")
lis = socket.socket()
lis.bind(("127.0.0.1", 0))
lis.listen(1)
cli = socket.create_connection(lis.getsockname())
srv, _ = lis.accept()                 # never reads
cli.setblocking(False)
sent = 0
chunk = b"x" * 65536
while True:
    try:
        sent += cli.send(chunk)
    except BlockingIOError:
        break
rcvq = 0                              # what the receiver did take
for line in open(f"/proc/{os.getpid()}/net/tcp").read().splitlines()[1:]:
    p = line.split()
    if p[3] == "01" and p[1].endswith(f":{srv.getsockname()[1]:04X}"):
        rcvq = max(rcvq, int(p[4].split(":")[1], 16))
got = tcpq.tcp_sendq(os.getpid())
print(f"  sent {sent} B, receiver holds {rcvq} B, sendq {got}")
check(got is not None and got[0] >= 2,
      "both ends of the connection are established sockets of ours")
check(got is not None and got[1] >= (sent - rcvq) * 0.9 and got[1] > 0,
      f"sendq {got} covers what the receiver could not take "
      f"({sent} - {rcvq})")

# 3. the feed's record
conf = os.path.join(tempfile.mkdtemp(prefix="feed-sendq-"), "rtmp.toml")
with open(conf, "w") as f:
    f.write('user = "placeholder"\npassword = "placeholder"\n')
os.chmod(conf, 0o600)
os.environ["MFMX_RTMP_CONF"] = conf
try:
    import tomlikey  # noqa: F401
except ImportError:                 # only the placeholder file is read
    import tomllib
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
        pass

    def rec(self, key, kind, *fields):
        recs.append(dict((k, v) for k, v in fields if v is not None))


class StillFeed(RTMPFeed):
    def restartSubProc(self):         # never an ffmpeg
        pass


feed = StillFeed(FakeEWD())


def window(pid):
    """One frame write that samples and reports, as if `pid` were the
    feed's ffmpeg."""
    feed.subproc = types.SimpleNamespace(pid=pid, stdin=io.BytesIO())
    feed.sizePrev = None
    feed.statNextReport = 0.0
    feed.writeFrame(b"frame", True)
    return recs[-1]


r = window(os.getpid())
print(f"  record with a socket: sendq {r.get('sendq')} "
      f"sendqmax {r.get('sendqmax')}")
check(r.get("sendq", "").endswith("B") and r.get("sendqmax", "").endswith("B"),
      "sendq and sendqmax in bytes")
check(int(r.get("sendqmax", "0B")[:-1]) >= got[1] * 0.5,
      "the record's sendqmax is the backlog tcpq saw (loopback may "
      "drain a little meanwhile)")
check(int(r["sendq"][:-1]) <= int(r["sendqmax"][:-1]), "mean <= max")
r = window(2 ** 22 + 12345)
check("sendq" not in r and "sendqmax" not in r,
      "no socket (no such process): no sendq in the window")
feed.subproc = None                   # before any ffmpeg: no sample, no crash
n = feed.statSendqN
feed.sampleSendq()
check(feed.statSendqN == n, "no subproc: no sample")
cli.close()
srv.close()
lis.close()

# 4. runsum
misc = tempfile.mkdtemp(prefix="feed-sendq-misc-")
with open(os.path.join(misc, "mfmxctl-FEEDSTAT.mfmk"), "w") as f:
    for i in range(7):
        q = "" if i == 6 else f" sendq={(i + 1) * 100000}B " \
            f"sendqmax={(i + 1) * 150000}B"
        f.write(f"{{222:362 1 5 73,2b hp FEEDSTAT window=30s real=140 "
                f"dup=10 maxgap=0.40s maxwrite=0.10s drop=5 resync=0 "
                f"owed=0.2 kbps=8000 kbpsmax=9000{q}}}\n")
out = "\n".join(runsum.feed(misc))
print("  " + out.replace("\n", "\n  "))
check("RTMP send queue (ffmpeg's socket): mean 350 KB" in out,
      "runsum: the mean send queue")
check("largest 900 KB (window #6, ~0.9 s of stream" in out,
      "runsum: the largest, in seconds of stream")
check("windows with no RTMP socket (the leg down or reconnecting): 1"
      in out, "runsum: the window with kbps but no sendq")
check("  sendq    100 200 300 400 500 600 KB" in out,
      "runsum: the by-sixths trend")
print(f"feed_sendq_test: {checks - bad}/{checks} checks passed")
sys.exit(1 if bad else 0)
