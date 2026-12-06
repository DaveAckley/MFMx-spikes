# SPDX-License-Identifier: GPL-3.0-or-later
"""LiveAER -- a rough, live AER for the video overlay.

Source: MFMx.liveAERSnapshot(), the latest cumulative events (C+E of each
hub's '.ev' mark) and committed events (C: events at occupied centers)
with that mark's own hub clock in ms, kept by the host transport thread
(srcs/host/include/LiveAER.h).  Hub marks are lossy, so this is a
REFERENCE figure; scripts/aer/aer.py is the measurement.

Rates use each hub's OWN clock between two of its marks, so how stale the
latest mark is does not matter.
  window  per hub: events gained / seconds over the last W seconds of
          that hub's clock (1 and 5 minutes); AER = the mean over hubs.
  start   POOLED since the last `cycle start` (Liv 2026-12-06): every
          interval between two consecutive marks of a hub, after the
          baseline snapshot, adds its events and its hub seconds to a
          running total; AER = total events / total hub-seconds.  The
          occupied figure pools only the intervals in which that hub's
          committed count grew, so a hub that went empty (a big nuke, a
          die-off) stops counting until it commits again, instead of
          its free empty draws pulling the figure up for the rest of
          the run (the old per-hub mean since start counted a hub once
          it had ever committed, with everything since the start).
Both are per site (SITES_PER_HUB), the wall-clock AER that aer.py calls
'wall' (aer.py prints it x1000, as mAER).  A hub that has not logged for
a while is dropped from the window means.

The mean is over OCCUPIED hubs only (Liv 2026-11-28): the hubs whose
committed count grew over that span (they hold atoms and ran physics on
them), the AER where the action is.  An EMPTY hub burns cheap empty
draws at 50+ AER, so a mean over every hub mostly measured empty space
(run 20261128-145139: all hubs 50.5 while the 90 occupied ran 18.8).
Occupied needs the 4-field snapshot (a host built from 2026-11-28 on);
an older host gets the mean over every hub, marked by the missing '/N'.
window_maer() and start_maer() still give the every-hub mean by default
(occupied=True for the other).

text() is the one line, on the overlay, in status and in the logs:
'[140/37] sAER_HD: 1.52, 1.50, 1.49' (hubs reporting / occupied hubs, then
the occupied figures).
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
        # since cycle start, pooled: [events, hub secs, occupied events,
        # occupied hub secs, committed counts seen]; None before a start
        self.pool = None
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
            prev = h[-1] if h else None
            h.append((ev, ms, now, com))
            if self.pool is not None and prev is not None:
                self._pool_add(prev, h[-1])
            while len(h) >= 2 and h[1][1] <= ms - keep:
                h.popleft()               # keep one anchor older than a window
        if self.start_pending:            # intervals from the next snapshot on
            self.start_pending = False
            self.pool = [0, 0.0, 0, 0.0, False]
        return True

    def _pool_add(self, a, b):
        """One hub's interval between marks a and b into the since-start
        totals.  A rate a torn mark made impossible is left out."""
        dev = b[0] - a[0]
        dsec = (b[1] - a[1]) / 1000.0
        if dsec <= 0 or not 0 <= dev <= MAX_AER * SITES_PER_HUB * dsec:
            return
        p = self.pool
        p[0] += dev
        p[1] += dsec
        if a[3] is not None and b[3] is not None:
            p[4] = True
            if b[3] > a[3]:               # it committed: an occupied interval
                p[2] += dev
                p[3] += dsec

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
        """Pooled mAER since the last cycle start (all intervals, or only
        the occupied ones), or None before a start or without data."""
        p = self.pool
        if p is None:
            return None
        if occupied:
            if not p[4]:
                return None               # no committed counts (old host)
            ev, secs = p[2], p[3]
        else:
            ev, secs = p[0], p[1]
        if secs <= 0:
            return None
        return 1000.0 * ev / secs / SITES_PER_HUB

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
        """The live AER line, '' until any hub has reported:
        '[140/37] sAER_HD: 1.52, 1.50, 1.49' = hubs reporting / occupied
        hubs, then the OCCUPIED-hub figures for the last 1 minute, the
        last 5 minutes and since the last cycle start (like top's load
        averages).  label names the event counting method
        and grid (machine_util.aer_name: AER_HD, sAER_HD, ...).  Without
        committed counts (an older host): '[140] sAER_HD:' and the
        all-hub figures."""
        n = self.hubs()
        if n == 0:
            return ""
        occ = self.occupied_hubs()
        if occ is None:
            return "[%d] %s: %s" % (n, label, self._figs(False))
        return "[%d/%d] %s: %s" % (n, occ, label, self._figs(True))
