# SPDX-License-Identifier: GPL-3.0-or-later
"""machine.py -- the MFMx-facing side of mfmxctl.

Ports what the old Textual apps (nu1010-nu1012, removed; see git history)
did in EWD.configureImageManager/run/start/stop/slowScan, minus Textual,
and adds bolt tracking.

BOLTS.  QuietBox.firePHASER() writes a bolt and returns; onPhases() says
how many tiles of each chip have acked.  We poll it from a tick and own
the timeouts (machine_bolts.py).  The async (phaserStatus) and legacy
(blocking shootPHASER) APIs went 2026-12-11.  Per-command timeouts are
DEFAULT GUESSES (HOLD/NEW_LEADER slow, RUN_EVENTS fast); tune with the
'bolt timeout' command.
"""
import collections
import os
import time

import LiveAER
import Records
from hbmute import HBMute
from zoomview import ZoomView

# Re-exported here: the commands, the sequencer and the selftest take these
# from `machine`, wherever they now live.
from machine_util import (AER_PREFIXES, CACHE_POLICIES, DEFAULT_E1IMAGE,
                          ETH_DIRS, EVENT_MODES, NullFeed,
                          OVERLAY_DIM_DEFAULT, b36, fmt_ints,
                          leximit, parse_ethseams, parse_events, parse_policy,
                          parse_tile_range, parse_tile_tag)
from machine_bolts import (Bolt, BoltMixin, DEFAULT_TIMEOUTS,
                           FALLBACK_TIMEOUT)
from machine_boot import BootMixin
from machine_clock import ClockMixin
from machine_seams import SeamMixin
from machine_watch import WatchMixin
from machine_frames import FrameMixin


class Machine(BootMixin, ClockMixin, SeamMixin, WatchMixin, FrameMixin,
              BoltMixin):
    """The MFMx-facing machine: state, boot, bolts, monitoring and frames
    (the methods live in the machine_*.py mixins)."""

    def __init__(self, mfmx, config, say, *, script_dir, logprefix="mfmxctl",
                 t6s_per_chip=140, verbose=False, decay=None,
                 tt_smi="/opt/tenstorrent/pipx/bin/tt-smi", reset_chips=True,
                 extra_bindirs=(), slowscan_gap=0.2, layout=None,
                 link_wait=6.0, link_resets=10, link_linger=0.0, policy="fourcorners",
                 events="shortcut", elide=False, physics="default"):
        self.M = mfmx
        self.config = config
        self.say = say
        self.scriptDir = script_dir          # RTMPFeed reads ewd.scriptDir
        self.logprefix = logprefix
        self.t6s = t6s_per_chip
        self.verbose = verbose
        self.decay = decay
        self.policy = parse_policy(policy)   # caching policy, applied at next 'start'
        self.events = parse_events(events)   # shortcut|honest AER, applied at next 'start'
        self.elide = bool(elide)             # keep bands shared by consecutive corners (hub flag)
        # the per-packet trace marks (.ps .pr .pcs .pcr) in the tile logs,
        # applied at next 'start'; off by default (2026-12-18: on, they
        # were ~90% of the hub logs, ~2.8 GiB an hour)
        self.ptrace = False
        self.autoseed = "layout"             # on|off|layout, applied at next 'start'
        # the phys for physics images, at next 'start': a NAME or PATH,
        # "default" unless chosen (Liv 2026-12-09), None = the images'
        # compiled-in one (`physics none`)
        self.physics = physics
        self.layout_seed_env = None          # the layout's MFMX_AUTOSEED_CHIPS (None: all)
        self.tt_smi, self.do_reset = tt_smi, reset_chips
        self.extra_bindirs = list(extra_bindirs)
        self.slowscan_gap = slowscan_gap
        self.layout = layout                 # overrides [Config] activeLayout
        self.link_wait = link_wait           # preflight: secs to wait for Up
        self.link_resets = link_resets       # preflight: extra tt-smi -r tries
        self.link_linger = link_linger       # preflight: extra secs a round keeps polling
        self.link_poll = 0.5                 # preflight: secs between polls
        self.simDir = mfmx.getSimDir()
        # the build's file ids for records, and the run's own copy of
        # them in build/ (docs/MARKS.md)
        self.fileids = Records.load_fileids(Records.fileids_beside(mfmx))
        self.fileids_kept = Records.keep_fileids(self.simDir)
        self.dump_count = 0                   # dumpl1 commands that wrote files
        self.last_dump_dir = None             # newest dumpl1 directory
        self.mfmxVersion = mfmx.getVersion()
        snap = getattr(mfmx, "liveAERSnapshot", None)   # absent in old/mock MFMx
        self.liveaer = LiveAER.LiveAER(snap) if snap else None
        self.live_log_secs = 60.0            # misc/*-LIVEAER.txt: one line this often
        self.live_logged = None              # host monotonic time of the last one
        self.bhs, self.qb, self.ewc, self.im = [], None, None, None
        self.seams = []                      # parsed ethseams of the active layout
        self.e1image = ""                    # E1 router image for the seams
        self.configured = self.inited = False
        self.hold_settled = False      # True when start() pre-settled HOLD_AT_BIRTH
        self.feed = None
        self.zoom = ZoomView()
        from ewoverlay import EdgeOverlay
        self.edges = EdgeOverlay()      # `grid edges on`: hub boundaries
        from notchwatch import NotchWatch
        self.notch = NotchWatch()       # `notch on`: corner notch detector
        from census import Census
        self.census = Census()          # `census`: the live census (census.py)
        self.prints_shown = True        # `prints on|off`: on the console
        self.prints_follow = None       # prints.Follower, from `start` on
        self.prints_phys = None         # prints.Phys of the phys it loaded
        self.overlay_dim = OVERLAY_DIM_DEFAULT  # `overlay dim N`: % the
                                        # logo block's backing darkens
        self.notch_hold_fn = None       # callback: pause the cycle (mfmxctl)
        self.frames_real = self.frames_idle = 0
        self.t0_ns = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
        # the first TROUBLE record says this run writes them, so runsum
        # knows an empty list means no trouble (docs/MARKS.md sec 5)
        self.trouble("open", "TROUBLE records are written in this run")
        self.timeouts = dict(DEFAULT_TIMEOUTS)
        self.hbmute = HBMute()               # HB mark mute table (hbmute.py)
        self.diagnose = True                 # slowscan right after a bolt timeout
        self.dump_on_timeout = "chip"        # dumpl1 on a timeout: off|lamers|chip
        self.start_scan_ticks = None         # callback: turn the periodic slowscan on
        self.bolt = None
        self.bolt_history = collections.deque(maxlen=20)
        self.bolt_seq = 0
        self.scan_count = 0
        self.last_scan = None
        self.clock_busy = set()              # chips mfmxctl made busy (`clock`)
        self.clock_at_start = "idle"         # 'start' makes it busy if "busy" (mfmxctl: busy)
        self.sensor_due = None               # monotonic time of the start+30s sample
        self.clock_mock = False              # arcclk --mock (mfmxctl --mock)
        self.arcclk_bin = None               # None: build/find it (machine_clock)
        self.clock_atexit = False            # atexit release registered

    # ---- logging ---------------------------------------------------------------
    # misc/ logs that hold records are .mfmk, so mfmx-log-jumpr-12.el
    # opens them in its mode; their text lines (KEY:text) go there too.
    # Every other key stays .txt.  (docs/MARKS.md sec 4)
    MARK_KEYS = frozenset(("SENSORS", "CLOCK", "BOLT", "CYCLE", "NUKE",
                           "SEED", "LIVEAER", "FEEDSTAT", "NOTCH",
                           "TROUBLE", "ELEMENT", "COLORS", "CENSUS",
                           "LINKFEC"))

    # what= of a TROUBLE record (`open` is the run's first, not trouble)
    TROUBLE_WHATS = frozenset(("open", "timeout", "frozen", "desync",
                               "pipe", "tick", "command", "link"))

    def logpath(self, key):
        ext = ".mfmk" if key in self.MARK_KEYS else ".txt"
        return f"{self.simDir}misc/{self.logprefix}-{key}{ext}"

    def logkt(self, key, text):              # RTMPFeed/FontCache call this
        path = self.logpath(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as f:
            f.write(f"{key}:{text}\n")

    def logrec(self, key, lines):
        """Records (Records.record lines) to misc/<prefix>-KEY.mfmk as
        they are: no KEY: prefix, so each line is a whole mark.  `key`
        must be in MARK_KEYS."""
        if key not in self.MARK_KEYS:
            raise ValueError(f"records under {key}: add it to MARK_KEYS")
        path = self.logpath(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as f:
            f.writelines(l + "\n" for l in lines)

    def rec(self, key, kind, *fields):
        """One record to misc/<prefix>-KEY.mfmk, its FID:LINE the CALLER's
        (Records.record up=1).  Returns the line."""
        line = Records.record(kind, *fields, up=1)
        self.logrec(key, [line])
        return line

    def trouble(self, what, note, *fields):
        """A TROUBLE record to misc/<prefix>-TROUBLE.mfmk, its FID:LINE
        the CALLER's: runsum's trouble list.  The console line stays the
        caller's job.  what: one of TROUBLE_WHATS; fields: (key, value)
        pairs between what= and note=."""
        if what not in self.TROUBLE_WHATS:
            raise ValueError(f"TROUBLE what={what}: add it to TROUBLE_WHATS")
        t = Records.num(self._run_secs(), "s", 1)
        line = Records.record("TROUBLE", ("t", t),
                              ("what", what), *fields, ("note", note), up=1)
        self.logrec("TROUBLE", [line])
        return line

    def trace(self, *a):
        if self.verbose:
            print(*a)

    # ---- status ---------------------------------------------------------------------
    def status(self):
        lines = []
        lines.append(f"cache policy: {self.policy}")
        lines.append(f"events mode: {self.events}")
        lines.append(f"cache elision: {'on' if self.elide else 'off'}")
        lines.append(f"packet trace: {'on' if self.ptrace else 'off'}")
        lines.append(f"autoseed: {self.autoseed_report()}")
        lines.append(f"physics: {self.physics_report()}")
        lines.append(f"AI clock: {self.clock_report()}")
        lines.append(f"booted: configured={self.configured} inited={self.inited} "
                     f"api={'firePHASER' if self.inited else '-'}")
        if self.bhs:
            lines.append("steps: " + "  ".join(f"bh{c}={self.pname(p)}" for c, p in self.steps()))
        if self.inited:
            qb = self.qb
            lines.append(f"quietbox: onPhases {qb.onPhases()}  indices {qb.phaseIndices()}  "
                         f"log {qb.loggingSummary()}")
            lines.append(f"ewc: {self.ewc.statsLine()}")
        b = self.bolt
        lines.append("bolt: " + (b.describe(time.monotonic()) if b else "none yet"))
        lines.append("bolt timeouts: " + " ".join(f"{k}={v:g}s" for k, v in self.timeouts.items())
                     + f"  diagnose-on-timeout={self.diagnose}"
                     + f"  dump-on-timeout={self.dump_on_timeout}")
        lines.append(f"slowscans run: {self.scan_count}  last: {self.last_scan}")
        if self.seams:
            lines.append(f"eth-seams: {self._seam_text()}")
        if self.feed is not None:
            lines.append(f"feed: {type(self.feed).__name__}  frames sent: "
                         f"{self.frames_real} sim, {self.frames_idle} placeholder")
        if self.liveaer is not None:
            self.liveaer.update()
            lines.append(f"live: {self.liveaer.status_text(self.aer_label(), self.total_hubs()) or 'AER: no hub has reported'}")
        return "\n".join(lines)
