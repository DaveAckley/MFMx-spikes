"""LiveAER -- a rough, live AER for the video overlay.

Source: MFMx.liveAERSnapshot(), the latest cumulative events (C+E of each
hub's '.ev' mark) and committed events (C: events at occupied centers)
with that mark's own hub clock in ms, kept by the host transport thread
(srcs/host/include/LiveAER.h).  Hub marks are lossy, so this is a
REFERENCE figure; scripts/aer/aer.py is the measurement.

Rates use each hub's OWN clock between two of its marks, so how stale the
latest mark is does not matter.  Per hub: events gained / seconds, over
  window  the last W seconds of that hub's clock (1 and 5 minutes),
  start   since the last `cycle start` (mark_start(); the snapshot after
          it is the baseline, a hub first heard from later starts at its
          first mark).
AER = mean over hubs of that rate, per site (SITES_PER_HUB), the same
wall-clock AER that aer.py calls 'wall' (aer.py prints it x1000, as mAER).
A hub that has not logged for a while is dropped from the mean.

Two means of the same rates (2026-11-28, Liv):
  all       every reporting hub.  An EMPTY hub burns cheap empty draws at
            50+ AER, so while most of the grid is empty this mostly
            measures empty space.
  occupied  only the hubs whose committed count grew over that span (they
            hold atoms and ran physics on them): the AER where the action
            is.  Shown as 'occ[N]' (N = occupied hubs, last minute); maybe
            the future default.  Needs the 4-field snapshot (a host built
            from 2026-11-28 on); an older host shows no occ figures.

Two lines from those figures: text() for the overlay, short enough for
the logo block, '[140/37] AERse: 1.52, 1.50, 1.49' (hubs reporting /
occupied, and the OCCUPIED figures; without committed counts, '[140]
AERse:' and the all-hub ones); text_full() for logs and status, both
groups.
"""
import collections
import time

from HubGeometry import SITES_PER_HUB   # T6GRID_BASE_WIDTH * T6GRID_BASE_HEIGHT
WINDOWS = (60, 300)             # seconds
STALE_SECS = 90.0               # host seconds without a new mark
BAD_RUN = 3                     # backwards samples in a row we believe
MAX_AER = 1000.0                # a hub rate above this is a torn mark
MIN_SPAN_FRAC = 0.5             # a window needs this much of itself filled


class LiveAER:
    def __init__(self, snapshot, clock=time.monotonic, windows=WINDOWS,
                 gap=1.0):
        self.snapshot = snapshot          # () -> (seeded, [(key, events, ms[, committed])])
        self.clock = clock
        self.windows = tuple(windows)
        self.gap = gap                    # min host secs between snapshots
        self.hist = {}                    # key -> deque of (events, ms, host_t, committed|None)
        self.start_base = None            # key -> (events, ms, committed) at cycle start
        self.start_pending = False        # mark_start() seen, baseline not taken yet
        self.bad = {}                     # key -> backwards samples in a row
        self.last = None

    def update(self):
        """Take a snapshot if it is time.  Returns True if one was taken."""
        now = self.clock()
        if self.last is not None and now - self.last < self.gap:
            return False
        self.last = now
        _seeded, hubs = self.snapshot()
        keep = max(self.windows) * 1000
        for row in hubs:
            key, ev, ms = row[0], row[1], row[2]
            com = row[3] if len(row) > 3 else None
            h = self.hist.setdefault(key, collections.deque())
            if h and ms == h[-1][1]:
                continue                  # no new mark from this hub
            if h and ms < h[-1][1]:
                h.clear()                 # hub restarted: its clock went back
                self.bad[key] = 0
            elif h and ev < h[-1][0]:
                # counters only grow: a torn mark.  Skip it, unless the next
                # few agree with it (then the earlier one was the torn one).
                self.bad[key] = self.bad.get(key, 0) + 1
                if self.bad[key] < BAD_RUN:
                    continue
                h.clear()
                self.bad[key] = 0
            else:
                self.bad[key] = 0
            h.append((ev, ms, now, com))
            while len(h) >= 2 and h[1][1] <= ms - keep:
                h.popleft()               # keep one anchor older than a window
        if self.start_pending:
            self.start_pending = False
            self.start_base = {k: (h[-1][0], h[-1][1], h[-1][3])
                               for k, h in self.hist.items() if h}
        return True

    def mark_start(self):
        """`cycle start`: the 'since start' figures count from the next
        snapshot."""
        self.start_pending = True
        self.last = None                  # take that snapshot soon

    def _fresh(self, now):
        return {k: h for k, h in self.hist.items()
                if h and now - h[-1][2] <= STALE_SECS}

    @staticmethod
    def _mean_maer(rates):
        """Mean of the per-hub rates (events/s), as aer.py sums every event.
        NOT trimmed: while the grid fills, hubs differ hugely (sparse hubs
        burn cheap empty draws at 50+ AER, full ones run near 1.5) and the
        high ones are real.  Only impossible rates (torn marks that slipped
        through) are dropped."""
        cap = MAX_AER * SITES_PER_HUB
        rates = [r for r in rates if 0 <= r <= cap]
        if not rates:
            return None
        return 1000.0 * sum(rates) / len(rates) / SITES_PER_HUB

    @staticmethod
    def _occupied(c0, c1):
        """Did the committed count grow (None if the host gives none)?"""
        if c0 is None or c1 is None:
            return None
        return c1 > c0

    def _window_rates(self, secs):
        """[(events/s, occupied)] over the last `secs` of each hub's clock."""
        out = []
        for h in self._fresh(self.clock()).values():
            ev1, ms1 = h[-1][0], h[-1][1]
            old = None
            for e in h:
                if e[1] <= ms1 - secs * 1000:
                    old = e               # latest entry at least W old
            if old is None:
                old = h[0]
            span = (ms1 - old[1]) / 1000.0
            if span < secs * MIN_SPAN_FRAC:
                continue
            out.append(((ev1 - old[0]) / span,
                        self._occupied(old[3], h[-1][3])))
        return out

    def _start_rates(self):
        """[(events/s, occupied)] since the last cycle start, or None."""
        if self.start_base is None:
            return None
        out = []
        for k, h in self._fresh(self.clock()).items():
            ev1, ms1 = h[-1][0], h[-1][1]
            ev0, ms0, c0 = self.start_base.get(k, (h[0][0], h[0][1], h[0][3]))
            if ms1 <= ms0:
                continue
            out.append(((ev1 - ev0) / ((ms1 - ms0) / 1000.0),
                        self._occupied(c0, h[-1][3])))
        return out

    def _pick(self, rows, occupied):
        """The rates to average: all, or the occupied hubs only (None if
        the host gives no committed counts)."""
        if rows is None:
            return None
        if not occupied:
            return [r for r, _ in rows]
        if rows and all(o is None for _, o in rows):
            return None
        return [r for r, o in rows if o]

    def window_maer(self, secs, occupied=False):
        """Mean mAER over the last `secs` of each hub's clock, or None."""
        rates = self._pick(self._window_rates(secs), occupied)
        return None if rates is None else self._mean_maer(rates)

    def start_maer(self, occupied=False):
        """Mean mAER since the last cycle start, or None before one."""
        rates = self._pick(self._start_rates(), occupied)
        return None if rates is None else self._mean_maer(rates)

    def occupied_hubs(self):
        """Hubs whose committed count grew in the shortest window, or None
        if the host gives no committed counts."""
        rows = self._window_rates(min(self.windows))
        if rows and all(o is None for _, o in rows):
            return None
        return sum(1 for _, o in rows if o)

    def hubs(self):
        return len(self._fresh(self.clock()))

    @staticmethod
    def fmt_aer(maer):
        """mAER -> AER with three significant digits: 123, 12.3, 1.23, 0.123."""
        if maer is None:
            return "--"
        v = maer / 1000.0
        if v >= 100:
            return "%d" % round(v)
        if v >= 10:
            return "%.1f" % v
        if v >= 1:
            return "%.2f" % v
        return "%.3f" % v

    def _figs(self, occupied):
        figs = [self.fmt_aer(self.window_maer(w, occupied))
                for w in self.windows]
        figs.append(self.fmt_aer(self.start_maer(occupied)))
        return ", ".join(figs)

    def text(self, label="AER"):
        """The overlay line, '' until any hub has reported:
        '[140/37] AERse: 1.52, 1.50, 1.49' = hubs reporting / occupied
        hubs, then the OCCUPIED-hub figures for the last 1 minute, the
        last 5 minutes and since the last cycle start (like top's load
        averages).  label names the event counting method
        (machine.AER_LABELS).  Without committed counts (an older host):
        '[140] AERse:' and the all-hub figures."""
        n = self.hubs()
        if n == 0:
            return ""
        occ = self.occupied_hubs()
        if occ is None:
            return "[%d] %s: %s" % (n, label, self._figs(False))
        return "[%d/%d] %s: %s" % (n, occ, label, self._figs(True))

    def text_full(self, label="AER"):
        """Both groups, for logs and status:
        '[140] AERse: 88.7, 95.0, 90.1  occ[37]: 1.52, 1.50, 1.49' (all
        hubs, then the occupied ones; the same three spans)."""
        n = self.hubs()
        if n == 0:
            return ""
        out = "[%d] %s: %s" % (n, label, self._figs(False))
        occ = self.occupied_hubs()
        if occ is not None:
            out += "  occ[%d]: %s" % (occ, self._figs(True))
        return out
