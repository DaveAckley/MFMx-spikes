# SPDX-License-Identifier: GPL-3.0-or-later
"""Mock of the MFMx pybind11 module -- just the surface mfmxctl needs.

Purpose: develop and test the Python side (REPL, bolt sequencing, timeouts)
with no Blackhole hardware and no tt-kmd.  Nothing here touches a device.

QuietBox flavours, chosen at import time by env var MFMX_MOCK_API:

  fire              what the REAL module binds (QuietBox.h): legacy's
                    blocking shootPHASER plus the non-blocking
                    firePHASER(cmd, args) and onPhases(); no phaserStatus().
                    The selftest's default (selftest.DEFAULT_API).
  async  (default here)  PROPOSED interface, never built in C++:
                      shootPHASER(cmd, args) -> nonce     (returns immediately)
                      phaserStatus() -> [(chip, nonce, onPhase, [lamer tlbis])]
                      shutdown()
  legacy            the real module before firePHASER (branch terminate-
                    textual-with-prejudice): shootPHASER(cmd, args) -> None and BLOCKS per
                    chip until all tiles ack or legacy_timeout elapses; no
                    phaserStatus(), no shutdown().

Simulated tiles: each chip has NTILES (140) T6s.  A bolt makes every tile ack
after a random per-command delay, except 'lamers' which never ack.  Tiles only
ack if the chip has reached HAS_T6_CODE_RUNNING.  Everything is computed from
time.monotonic() on demand -- the mock starts no threads.

Test knobs live on MFMx._mock (see class _Mock).
"""
import enum
import json
import os
import random
import tempfile
import time

import HubGeometry   # EWD/ is on the path when the mock is used

MAX_BLACKHOLES = 4
U32_MAX = 0xFFFFFFFF


class _Mock:
    """Test/control knobs.  Not part of the real module."""

    def __init__(self):
        self.ntiles = 140
        self.last_elide = None               # last setElideCaches() value
        self.last_every_event = None         # last setEveryEvent() value
        self.last_policy = None              # last setCachePolicy() value
        self.last_decay = None               # last setStartDecayType() value
        self.last_args = {}                  # cmd name -> its last bolt's args
        self.t_start = time.monotonic()      # liveAERSnapshot's clock
        self.rng = random.Random(1234)
        self.clock = time.monotonic
        self.sleep = time.sleep
        # per-tile ack delay ranges (seconds), by command name
        self.delays = {
            "HOLD_AT_BIRTH": (0.3, 1.0),
            "NEW_LEADER": (1.0, 3.0),   # tiles do real work before acking
            "RUN_EVENTS": (0.02, 0.3),  # tiles ack quickly
        }
        self.lamers = {}                # chip -> set(tlbi) that never ack
        self.cmd_lamers = {}            # (cmd name, chip) -> set(tlbi): never ack THAT command
        self.slow = {}                  # chip -> {tlbi: extra seconds before acking}
        self.legacy_timeout = 2.0       # real C++ is ~40s/chip; scaled down
        self.step_delay = 0.0     # seconds per phase step in changeStep
        self.simdir = None

    # -- convenience for tests / the 'mock' REPL command --
    def set_delay(self, cmd, lo, hi):
        if cmd not in self.delays:
            raise KeyError(cmd)
        self.delays[cmd] = (float(lo), float(hi))

    def set_lamers(self, chip, tlbis, cmd=None):
        """Tiles that never ack (any command, or only `cmd`)."""
        s = set(int(t) for t in tlbis)
        if cmd is None:
            self.lamers[int(chip)] = s
        else:
            if cmd not in self.delays:
                raise KeyError(cmd)
            self.cmd_lamers[(cmd, int(chip))] = s

    def set_slow(self, chip, tlbis, secs):
        """Tiles that ack `secs` later than everyone else (all commands)."""
        d = self.slow.setdefault(int(chip), {})
        for t in tlbis:
            d[int(t)] = float(secs)

    def clear_lamers(self):
        self.lamers.clear()
        self.cmd_lamers.clear()
        self.slow.clear()

    def summary(self):
        return (f"ntiles={self.ntiles} delays={self.delays} "
                f"lamers={ {c: sorted(s) for c, s in self.lamers.items()} } "
                f"cmd_lamers={ {k: sorted(s) for k, s in self.cmd_lamers.items()} } "
                f"slow={self.slow} legacy_timeout={self.legacy_timeout} api={API} "
                f"policy={self.last_policy} every_event={self.last_every_event} elide={self.last_elide} "
                f"decay={self.last_decay} bolt_args={self.last_args}")


_mock = _Mock()
API = os.environ.get("MFMX_MOCK_API", "async").lower()
if API not in ("async", "legacy", "fire"):
    raise RuntimeError(f"MFMX_MOCK_API must be async, legacy or fire, not {API!r}")


# ---------------------------------------------------------------- module funcs
def liveAERSnapshot():
    """Two fake hubs doing 1000 mAER (see host LiveAER.h); the first one
    also commits events (occupied), the second only draws empties."""
    t = time.monotonic() - _mock.t_start
    ms = int(t * 1000)
    ev = int(t * HubGeometry.SITES_PER_HUB)
    return (t > 2.0, [(0x80000203, ev, ms, ev // 2),
                      (0x80010203, ev, ms + 777, 0)])


def liveAERClear():
    pass


_zhd_restart = [True]


def zhdRestartEnable(on):
    _zhd_restart[0] = bool(on)


def zhdRestartEnabled():
    return _zhd_restart[0]


def zhdBreak(chip, tlbi):
    return chip == 0                    # the mock has one chip


def whoPainted(x, y):
    """(chip, tlbi, ring, epochKnown, epoch, atomType, newestEpoch[, gridX, gridY]) or None.
    The selftest sets $MFMX_MOCK_WHO to a JSON dict {"x,y": [..7 values..]}."""
    import json
    d = json.loads(os.environ.get("MFMX_MOCK_WHO", "{}"))
    r = d.get(f"{x},{y}")
    return tuple(r) if r is not None else None


def pixelHistory(x, y):
    """[(accepted, ring, atomType, changeEpoch[, phase]), ...] newest first; the selftest
    sets $MFMX_MOCK_HIST to a JSON dict {"x,y": [[...], ...]}."""
    import json
    r = json.loads(os.environ.get("MFMX_MOCK_HIST", "{}")).get(f"{x},{y}", [])
    return [tuple(e) for e in r]


def pixelOwner(x, y):
    """(chip, tlbi, gridX, gridY) of the hub owning pixel (x,y), or None.
    The selftest sets $MFMX_MOCK_OWNER to a JSON dict {"x,y": [chip,tlbi,gx,gy]}."""
    import json
    r = json.loads(os.environ.get("MFMX_MOCK_OWNER", "{}")).get(f"{x},{y}")
    return tuple(r) if r is not None else None


_refreshed = []


def refreshPixel(x, y):
    """Ask the hubs behind pixel (x,y) to re-report it; how many were asked (the
    mock records the pixel and says 1; $MFMX_MOCK_REFRESH_ASKED overrides)."""
    _refreshed.append((x, y))
    return int(os.environ.get("MFMX_MOCK_REFRESH_ASKED", "1"))


def refreshStats():
    """(asked, answered, caught); the mock: asked = pixels recorded."""
    return (len(_refreshed), len(_refreshed), 0)


def zhdSnapshot():
    """Report stream health rows (see host ZHostDecompressor.h):
    (chip, tlbi, reports, invalid, badAtoms, consecInvalid, desyncs,
     desynced, desyncAtReport, desyncAtCBytes, desyncAtPacket, kind,
     restarts, restartPending, staleDropped); older mocks may omit the
    last one.
    The selftest sets $MFMX_MOCK_ZHD to a JSON list of such rows."""
    import json
    return [tuple(r) for r in json.loads(os.environ.get("MFMX_MOCK_ZHD", "[]"))]


def getSimDir():
    if _mock.simdir is None:
        d = os.environ.get("MFMX_MOCK_SIMDIR") or tempfile.mkdtemp(prefix="mfmx-mock-")
        os.makedirs(os.path.join(d, "misc"), exist_ok=True)
        _mock.simdir = d.rstrip("/") + "/"
    return _mock.simdir


def getVersion():
    return "mock-0.1"


# ------------------------------------------------------------------- coords
class _Coord:
    def __init__(self, x=0, y=0):
        self.x, self.y = x, y

    def __str__(self):
        return f"({self.x},{self.y})"

    __repr__ = __str__


class U8C(_Coord):
    pass


class S32C(_Coord):
    pass


# --------------------------------------------------------------- image manager
class _IMState:   # ImageManager instances are facades over one global state
    def __init__(self):
        self.modules, self.images, self.cells, self.layouts = {}, {}, {}, {}
        self.active = None


_IM = _IMState()


class CommsModule:
    def __init__(self, name):
        self.name, self.blocks = name, []

    def requireCommBlockNamed(self, b):
        self.blocks.append(b)

    def getName(self):
        return self.name

    def __repr__(self):
        return f"<CommsModule {self.name} {self.blocks}>"


class T6Image:
    def __init__(self, name, code, path):
        self.name, self.code, self.path = name, code, path
        self.physics = None             # None, b"" (the marker) or a blob
        self.physics_path = ""

    # loadable physics: the real one runs BytePhys::verifyBCP; the mock
    # checks the header's magic, size and checksum only
    def attachPhysics(self, path):
        try:
            blob = open(path, "rb").read()
        except OSError:
            return f"cannot open {path}"
        size = int.from_bytes(blob[8:12], "little") if len(blob) >= 64 else 0
        if 64 <= size < len(blob):
            blob = blob[:size]          # the appendix stays on the host
        if len(blob) < 64 or len(blob) % 4:
            return f"{path}: {len(blob)} bytes, not a BCP blob"
        rd = lambda i: int.from_bytes(blob[i:i + 4], "little")
        h = 2166136261
        for i, b in enumerate(blob):
            h = ((h ^ (0 if 12 <= i < 16 else b)) * 16777619) & 0xffffffff
        if rd(0) != 0x31504342 or rd(8) != len(blob) or rd(12) != h:
            return f"{path}: verifyBCP refuses it (mock: header)"
        self.physics, self.physics_path = blob, path
        return ""

    def attachNoPhysics(self):
        self.physics, self.physics_path = b"", ""

    def takesPhysics(self):
        return self.physics is not None

    def describePhysics(self):
        if self.physics is None:
            return f"{self.name}: takes no physics"
        if not self.physics:
            return f"{self.name}: no physics loaded (mock)"
        return (f"{self.name}: physics {self.physics_path}, "
                f"{len(self.physics)} bytes (mock)")

    def getBinWord(self, i):
        try:
            with open(self.path, "rb") as f:
                f.seek(4 * i)
                b = f.read(4)
            return int.from_bytes(b.ljust(4, b"\0"), "little")
        except OSError:
            return 0

    def getImageCode(self):
        return self.code

    def getBinFileSize(self):
        try:
            return os.path.getsize(self.path)
        except OSError:
            return 0

    def getBinFilePath(self):
        return self.path

    def __repr__(self):
        return f"<T6Image {self.name} code={self.code}>"


class Cell:
    def __init__(self, name, size):
        self.name, self.size, self.images = name, size, []

    def addImage(self, pos, label):
        self.images.append((pos, label))

    def toString(self):
        return repr(self)

    def __repr__(self):
        return f"<Cell {self.name} {self.size} {self.images}>"


class Layout:
    def __init__(self, name, default_image):
        self.name, self.default_image = name, default_image
        self.chips, self.cells = [], []

    def addBlackholeChip(self, n):
        self.chips.append(int(n))

    def addCell(self, c, name):
        self.cells.append((c, name))

    def getActiveBHChips(self):
        return list(self.chips)

    def getName(self):
        return self.name

    def getDefaultImage(self):
        return self.default_image

    def __repr__(self):
        return f"<Layout {self.name} chips={self.chips}>"


def _bang(d, key, what):
    if key not in d:
        raise RuntimeError(f"{what} '{key}' not found")
    return d[key]


class ImageManager:
    def makeCommsModule(self, name):
        _IM.modules[name] = CommsModule(name)
        return _IM.modules[name]

    def getCommsModule(self, name):
        return _bang(_IM.modules, name, "CommsModule")

    def makeT6Image(self, name, code, path):
        _IM.images[name] = T6Image(name, code, path)
        return _IM.images[name]

    def getT6Image(self, name):
        return _bang(_IM.images, name, "T6Image")

    def makeCell(self, name, size):
        _IM.cells[name] = Cell(name, size)
        return _IM.cells[name]

    def getCell(self, name):
        return _bang(_IM.cells, name, "Cell")

    def makeLayout(self, name, default_image):
        _IM.layouts[name] = Layout(name, default_image)
        return _IM.layouts[name]

    def setActiveLayout(self, name):
        _bang(_IM.layouts, name, "Layout")
        _IM.active = name

    def getActiveLayout(self):
        if _IM.active is None:
            raise RuntimeError("no active layout")
        return _IM.layouts[_IM.active]


# ------------------------------------------------------------------ eth seams
class EthSeamHost:
    """Mock of the host-process eth-seam owner (host/include/EthSeamHost.h).
    Models only what machine.py relies on: declare before deploy, bring up
    between T6 code deploy and T6 release, tear down.  Knob:
    MFMx._mock.ethseam_fail = "text" makes bringUpSeams fail with that text;
    the env var MFMX_MOCK_SMOKE_RETRY="bh0 <-> bh1 eth7" gives bringUpNotes
    a smoke-retry note for that link."""
    _inst = None
    CABLING_EW = (6, 7, 10, 11)
    CABLING_NS = (3, 4, 12, 13)

    @staticmethod
    def get():
        if EthSeamHost._inst is None:
            EthSeamHost._inst = EthSeamHost()
        return EthSeamHost._inst

    def __init__(self):
        self.decls = []             # (chipA, dir4, chipB, [x])
        self.up = []                # (chipA, chipB, x)
        self.events = []            # call log, for the tests
        self.notes = []             # bringUpNotes()

    def clearSeams(self):
        self.events.append("clearSeams")
        self.decls = []

    def declareSeam(self, chipA, dir4, chipB, ethx):
        self.events.append(f"declare {chipA} {dir4} {chipB} {list(ethx)}")
        if not 0 <= dir4 <= 3:
            return "bad direction"
        if chipA == chipB:
            return "a seam needs two different chips"
        cab = self.CABLING_EW if dir4 in (1, 3) else self.CABLING_NS
        if not ethx or len(ethx) > 4 or len(set(ethx)) != len(ethx) \
           or any(x not in cab for x in ethx):
            return "a link is not in the cabling list for that direction"
        for a, d, b, _x in self.decls:
            if {a, b} == {chipA, chipB}:
                return "seam already declared that way"
        # a chip must not be deployed yet: CodeManager reads the mask at deploy
        for c in (chipA, chipB):
            bh = _QB.chips.get(c)
            if bh is not None and bh.step >= Step.HAS_T6_CODE_DEPLOYED:
                return f"MOCK: chip {c} already deployed; declare before deploy"
        self.decls.append((chipA, dir4, chipB, list(ethx)))
        return ""

    def bringUpNotes(self):
        return list(self.notes)

    def bringUpSeams(self, image, flags=2, ringCars=4, force=False, smoke=True):
        self.events.append(f"bringUp {image}")
        self.notes = []
        if not self.decls:
            return "no seams declared"
        retry = os.environ.get("MFMX_MOCK_SMOKE_RETRY", "")
        if retry:       # a link that came up on its one smoke retry
            self.notes.append(f"smoke retry: link {retry} came up on its "
                              "second try; the first: smoke packet never "
                              "arrived [MOCK]")
        fail = getattr(_mock, "ethseam_fail", "")
        if fail:
            return fail
        if not os.path.isfile(image):
            return f"cannot open E1 image {image}"
        for a, _d, b, xs in self.decls:
            for c in (a, b):
                bh = _QB.chips.get(c)
                if bh is None or bh.step < Step.HAS_T6_CODE_DEPLOYED:
                    return f"MOCK: chip {c} T6 images not deployed yet"
                if bh.step >= Step.HAS_T6_CODE_RUNNING:
                    return f"MOCK: chip {c} T6s already released"
            if len(xs) < 2:      # what the real planner/E1 does: > NCH_MAX channels
                return "bh%d:eth%d: channel number 11 >= NCH_MAX" % (a, xs[0])
        self.up = [(a, b, x) for a, _d, b, xs in self.decls for x in xs]
        return ""

    def tearDownAll(self):
        self.events.append("tearDownAll")
        self.up = []

    def chipClosing(self, chip):
        self.up = [u for u in self.up if chip not in (u[0], u[1])]

    def status(self):
        if not self.up:
            return "no eth-seam links"
        return "".join(f"link bh{a} <-> bh{b} eth{x} UP\n" for a, b, x in self.up)

    def channelsOf(self, chip, ethx):
        if not any(chip in (a, b) and ethx == x for a, b, x in self.up):
            return []
        return [0, 1, 2]

    def channelStat(self, chip, ethx, channel, word):
        """Fake counters that grow with each call, so tests can see them move:
        out/in/noc (words 8, 9, 20) count up, the failure words stay 0."""
        if not self.channelsOf(chip, ethx):
            return -1
        self.stat_calls = getattr(self, "stat_calls", 0) + 1
        return (10 * self.stat_calls + channel) if word in (8, 9, 20) else 0

    def portStatus(self, chip, ethx):
        """Preflight read.  Knob: the env var MFMX_MOCK_LINK_DOWN_POLLS=N
        makes the first N reads report port 2 (not Up)."""
        self.events.append(f"portStatus {chip} {ethx}")
        left = getattr(self, "down_polls", None)
        if left is None:
            left = int(os.environ.get("MFMX_MOCK_LINK_DOWN_POLLS", "0"))
        if left > 0:
            self.down_polls = left - 1
            return {"ok": 1, "port": 2}
        self.down_polls = 0
        return {"ok": 1, "port": 1}

    def releaseIdlePorts(self):
        self.events.append("releaseIdlePorts")
        return not self.up

    def health(self, chip, ethx):
        if not any(chip in (a, b) and ethx == x for a, b, x in self.up):
            return {"ok": 0}
        # MFMX_MOCK_FECU="CHIP:ETH:N": that end counts N uncorrectable
        # FEC errors, 7 more each time it is read (a sick link, as
        # bh2:eth11 in 20261211-041235)
        fecu = 0
        spec = os.environ.get("MFMX_MOCK_FECU", "")
        if spec:
            c, x, n = (int(v) for v in spec.split(":"))
            if (c, x) == (chip, ethx):
                self.fecu_reads = getattr(self, "fecu_reads", 0) + 1
                fecu = n + 7 * (self.fecu_reads - 1)
        return {"ok": 1, "port": 1, "heartbeat": 1000 + chip, "retrain": 0,
                "fecCorrected": 12345, "fecUncorrected": fecu}


# --------------------------------------------------------------------- phases
class Step(enum.IntEnum):
    UNINITTED = 0
    HAS_CHIP_NUM = 1
    HAS_OPEN_DEVICE = 2
    HAS_ALLOCATED_TLBS = 3
    HAS_CONFIGURED_TLBS = 4
    HAS_ALLOCATED_HOST_RAM = 5
    HAS_T6_TILES_RESET = 6
    HAS_T6_CODE_DEPLOYED = 7
    HAS_TRANSPORT_THREAD = 8
    HAS_T6_CODE_RUNNING = 9
    HAS_T6_EVENT_WINDOWS = 10


globals().update(Step.__members__)   # export_values()


class Blackhole:
    def __init__(self, chipnum):
        if chipnum >= MAX_BLACKHOLES:
            raise RuntimeError("OUT_OF_ROOM")
        if chipnum in _QB.chips:
            raise RuntimeError("DUPLICATE_ENTRY")
        self.chip = int(chipnum)
        self.step = Step.HAS_CHIP_NUM
        self.decay = None
        self.scans = 0
        self.modules = []
        _QB.chips[self.chip] = self

    # internal: C++ changeStep advances AND retreats to reach the target
    def _change(self, target):
        while self.step != target:
            if _mock.step_delay:
                _mock.sleep(_mock.step_delay)
            self.step = Step(self.step + (1 if self.step < target else -1))

    def __repr__(self):
        return f"<Blackhole:{self.chip} {self.step.name}>"

    def getTLBIImageName(self, tlbi):
        # the C2X2_EWP_HUB cell: the hub is at (1,1) of every 2x2 block
        col, row = tlbi % 14, tlbi // 14
        return "HUB" if col % 2 == 1 and row % 2 == 1 else "EWP"

    def getTLBITag(self, tlbi):
        row, col = divmod(tlbi, 14)
        x = col + 1 + (2 if col + 1 > 7 else 0)
        return f"at{self.chip}{'0123456789abcdefghijklmnopqrstuvwxyz'[x]}{'0123456789abcdefghijklmnopqrstuvwxyz'[row + 2]}"

    def getChipNumber(self):
        return self.chip

    def getStep(self):
        return self.step

    def setStartDecayType(self, t):
        self.decay = int(t)
        _mock.last_decay = self.decay

    def setElideCaches(self, on):
        self.elide_caches = bool(on)
        _mock.last_elide = bool(on)

    def setEveryEvent(self, on):
        self.every_event = bool(on)
        _mock.last_every_event = bool(on)

    def setCachePolicy(self, p):
        self.policy = int(p)
        _mock.last_policy = int(p)

    def getNonPhaseTLBIs(self):
        """TLBIs that have not acked the last bolt (Blackhole.h: a list of
        ints), from the same simulated acks onPhases counts."""
        if self.chip in _QB.phasers:
            return list(_QB._row(self.chip)[3])
        return sorted(_mock.lamers.get(self.chip, set()))

    def describePhaserSlots(self, tlbis):
        """What host RAM holds in each TLBI's PHASER slot (the real one
        snapshots 16 words); here: lamers hold the previous nonce (0)
        and the rest the wanted one (1)."""
        out = []
        for t in tlbis:
            n = 0 if t in _mock.lamers.get(self.chip, set()) else 1
            out.append(f"seen {n} want 1 nonce {n} complete words"
                       + " 00000000" * 16)
        return out

    def setStep(self, j):
        if Step.UNINITTED < j <= Step.HAS_T6_CODE_RUNNING:
            if j != self.step:
                self._change(Step(j))
                return True
            return False
        raise RuntimeError(f"Unknown or unhandled init step {j}")

    def addCommsModule(self, hm):
        self.modules.append(hm)

    def startEWProcessing(self):
        self._change(Step.HAS_T6_EVENT_WINDOWS)

    def stopEWProcessing(self):      # NB: advances if below CODE_RUNNING!
        self._change(Step.HAS_T6_CODE_RUNNING)

    def close(self):
        EthSeamHost.get().chipClosing(self.chip)
        self._change(Step.HAS_CHIP_NUM)

    def dumpTileL1(self, x, y, path):
        if self.step < Step.HAS_T6_CODE_DEPLOYED:
            return -1
        if not (2 <= y <= 11 and 1 <= x <= 16 and not 8 <= x <= 9):
            return 0                  # not a Tensix tile (as UxC::isNoC0CoordAT6)
        with open(path, "wb") as f:
            f.write(b"mock L1")
        return 1

    def monitorFleet(self):
        return U32_MAX if self.step < Step.HAS_T6_CODE_DEPLOYED else 0

    def runSlowScans(self, count):
        if self.step < Step.HAS_T6_CODE_DEPLOYED:
            return -1                 # C++ returns U32_MAX as s32
        self.scans += count
        return 0


# ------------------------------------------------------------------ PHASER
class PhaserBolt:
    class Cmd(enum.Enum):
        HOLD_AT_BIRTH = 1
        NEW_LEADER = 2
        RUN_EVENTS = 3


for _n, _m in PhaserBolt.Cmd.__members__.items():    # export_values()
    setattr(PhaserBolt, _n, _m)


class _ChipPhaser:
    def __init__(self):
        self.nonce = 0
        self.delay = {}               # tlbi -> seconds after base, or None (never)
        self.base = None              # when the T6s could first see the bolt

    def fire(self, chip, cmd_name):
        """A bolt written to L1.  T6s still in reset (before
        HAS_T6_CODE_RUNNING: start's firePHASER of HOLD_AT_BIRTH) see it
        when released, as on the QB, so their acks count from then."""
        self.nonce = (self.nonce + 1) & 0xFF
        lo, hi = _mock.delays[cmd_name]
        bad = (_mock.lamers.get(chip.chip, set())
               | _mock.cmd_lamers.get((cmd_name, chip.chip), set()))
        slow = _mock.slow.get(chip.chip, {})
        self.delay = {t: None if t in bad else
                      lo + (hi - lo) * _mock.rng.random() + slow.get(t, 0.0)
                      for t in range(_mock.ntiles)}
        self.base = (_mock.clock() if chip.step >= Step.HAS_T6_CODE_RUNNING
                     else None)

    def row(self, chipnum, chip=None):
        now = _mock.clock()
        if (self.base is None and chip is not None
                and chip.step >= Step.HAS_T6_CODE_RUNNING):
            self.base = now           # released since the fire
        lam = sorted(t for t in range(_mock.ntiles)
                     if self.base is None or self.delay.get(t) is None
                     or self.base + self.delay[t] > now)
        return (chipnum, self.nonce, _mock.ntiles - len(lam), lam)


# ----------------------------------------------------------------- QuietBox
class _QBCore:
    def __init__(self):
        self.chips = {}
        self.phasers = {}
        self.mDrawGrid = False
        self.mGridCross = 10            # QuietBox.h GRID_CROSS_FULL (not drawn here)
        self._inited = False
        self._ihh_suspended = True
        self._closed = False

    def get(self):
        return self

    # getColor's selector (HostColors.h); the mock has no picture
    _selector = 0

    def setColorSelector(self, sel):
        self._selector = sel
        return 0

    def getColorSelector(self):
        return self._selector

    def describeColors(self):
        return (f"colors: selector {self._selector}; no phys loaded (the "
                "renderer's own colors)")

    def colorStats(self):
        """No getColor runs in the mock: all zeros, unless
        MFMX_MOCK_COLORS=1 (selftest) asks for fixed figures."""
        st = {"selector": self._selector, "calls": 0, "hits": 0,
              "runs": 0, "run_ns": 0, "collisions": 0, "raced": 0,
              "faults": 0}
        if os.environ.get("MFMX_MOCK_COLORS") == "1":
            st.update(calls=1000, hits=950, runs=50, run_ns=75000,
                      collisions=10, raced=2)
        return st

    def census(self):
        """{type: sites} over the 1918 x 1080 sites (QuietBox::census).
        The mock grid holds no atoms: all Empty, unless MFMX_MOCK_CENSUS
        (JSON {type: count}, selftest) gives the counts."""
        spec = os.environ.get("MFMX_MOCK_CENSUS")
        if spec:
            return {int(t): int(n) for t, n in json.loads(spec).items()}
        return {0: 1918 * 1080}

    def occupiedBox(self):
        """Auto zoom's box by type (QuietBox::occupiedBox): [0] (no census
        pass yet, so zoom reads the pixels), unless MFMX_MOCK_OCCBOX
        ("x0,y0,x1,y1", or "none" for nothing occupied) gives one."""
        spec = os.environ.get("MFMX_MOCK_OCCBOX")
        if not spec:
            return [0]
        if spec == "none":
            return [1]
        return [1] + [int(v) for v in spec.split(",")]

    def init(self):
        if self._inited:
            raise RuntimeError("QB::IHHThread already running")
        self._inited = True

    def suspendIHH(self, suspend):
        self._ihh_suspended = bool(suspend)

    def getConstants(self):
        return "(mock constants)"

    def getRanges(self):
        return "(mock ranges)"

    def onPhases(self):
        return "/".join(
            str(self._row(c)[2]) if c in self.chips else "x"
            for c in range(MAX_BLACKHOLES))

    def phaseIndices(self):
        return "/".join("0" if c in self.chips else "x" for c in range(MAX_BLACKHOLES))

    def loggingSummary(self):
        return "0B"

    def __str__(self):
        return self.__repr__()

    def __repr__(self):
        return "<QuietBox " + " ".join(
            f"BH{c}" if c in self.chips else "_" for c in range(MAX_BLACKHOLES)) + ">"

    # -- shared internals --
    def _row(self, c):
        return self.phasers.setdefault(c, _ChipPhaser()).row(
            c, self.chips.get(c))

    def _check_args(self, cmd, args):
        if not isinstance(cmd, PhaserBolt.Cmd):
            raise TypeError("shootPHASER(): cmd must be a PhaserBolt.Cmd")
        args = list(args)
        if not all(isinstance(a, int) for a in args):
            raise TypeError("shootPHASER(): args must be ints")
        if len(args) > 9:               # PhaserBolt::BOLT_DATA_WORDS
            raise ValueError(f"shootPHASER(): {len(args)} args, a bolt holds 9")
        if not all(-2**31 <= a < 2**31 for a in args):
            raise ValueError("shootPHASER(): args must fit an s32")
        _mock.last_args[cmd.name] = args
        if self._closed:
            raise RuntimeError("QuietBox shut down")

    def _fire_chip(self, c, cmd):
        bh = self.chips[c]
        if bh.step < Step.HAS_CONFIGURED_TLBS:
            raise RuntimeError(f"chip {c} has no configured TLBs")
        self.phasers.setdefault(c, _ChipPhaser()).fire(bh, cmd.name)


class _QBAsync(_QBCore):
    def shootPHASER(self, cmd, args=()):
        self._check_args(cmd, args)
        for c in sorted(self.chips):
            self._fire_chip(c, cmd)
        return max((self.phasers[c].nonce for c in self.chips), default=0)

    def phaserStatus(self):
        return [self._row(c) for c in sorted(self.chips)]

    def shutdown(self):
        self._closed = True


class _QBLegacy(_QBCore):
    def shootPHASER(self, cmd, args=()):
        self._check_args(cmd, args)
        order = sorted(self.chips)
        _mock.rng.shuffle(order)
        for c in order:
            self._fire_chip(c, cmd)
            deadline = _mock.clock() + _mock.legacy_timeout
            while self._row(c)[2] < _mock.ntiles and _mock.clock() < deadline:
                _mock.sleep(0.02)
        return None


class _QBFire(_QBLegacy):
    """What the real QuietBox binds (QuietBox.h pybindings): the blocking
    shootPHASER, the non-blocking firePHASER and onPhases, and NO
    phaserStatus, so mfmxctl takes its firePHASER path for every bolt,
    and start's deploy / fire HOLD_AT_BIRTH / release path."""
    def firePHASER(self, cmd, args=()):
        self._check_args(cmd, args)
        for c in sorted(self.chips):
            self._fire_chip(c, cmd)
        return None

    def shutdown(self):
        self._closed = True


_QB = {"async": _QBAsync, "fire": _QBFire, "legacy": _QBLegacy}[API]()


class QuietBox:
    @staticmethod
    def get():
        return _QB


# ----------------------------------------------------------------- EWControl
class _Img:
    def __init__(self, n):
        self.n = n

    def asNP(self):
        try:
            import numpy as np
        except ImportError:             # mock only: real asNP() returns a numpy array
            return _FakeArr((108, 192, 3))
        notch = os.environ.get("MFMX_MOCK_NOTCH")
        if notch:
            # {"after": N, "x": X, "y": Y, "side": S}: a full 1920x1080
            # picture of atoms; from frame N on, the S x S square SE of
            # (X, Y) is empty (a corner notch for notchwatch.py)
            d = json.loads(notch)
            a = np.empty((1080, 1920, 3), np.uint8)
            a[:, :] = (200, 120, 40)
            if self.n >= d["after"]:
                x, y, s = d["x"], d["y"], d["side"]
                a[y:y + s, x:x + s] = (5, 10, 15)
            return a
        a = np.zeros((108, 192, 3), np.uint8)
        a[:, :, 0] = (self.n * 7) & 0xFF
        return a


class _FakeArr:
    """numpy stand-in (shape only) so the mock runs without numpy."""
    def __init__(self, shape):
        self.shape = shape


class _EWC:
    def __init__(self):
        self.active = False
        self.frames = 0

    def getGridSize(self):
        return S32C(256, 128)

    def renderGraphicsGridWindowToImage(self):
        self.frames += 1
        return _Img(self.frames)

    def renderGridWindow(self, pos, siz, zoom):
        return "(mock grid)"

    def statsLine(self):
        return f"mock frames={self.frames}"

    def setActive(self, v):
        self.active = bool(v)

    def isActive(self):
        return self.active

    def doSeed(self, t):
        return f"Seed@{_mock.rng.randrange(256)},{_mock.rng.randrange(128)}"

    def doSeedAt(self, t, x, y):
        ok = 0 <= x < 1918 and 0 <= y < 1080   # DG active grid
        return f"{'Seed' if ok else 'BadSeed'}@{x},{y}"

    def doNuke(self, big):
        return ("NUKE!" if big else "nuke!") + f"@{_mock.rng.randrange(256)},{_mock.rng.randrange(128)}"


_EWC_INST = _EWC()


class EWControl:
    @staticmethod
    def getEWControl():
        return _EWC_INST
