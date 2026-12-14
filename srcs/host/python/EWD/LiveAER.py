# SPDX-License-Identifier: GPL-3.0-or-later
"""LiveAER -- a rough, live AER for the video overlay.

Source: MFMx.liveAERSnapshot(), the latest cumulative events (C+E of each
hub's '.ev' mark) and committed events (C: events at occupied centers)
with that mark's own hub clock in ms, kept by the host transport thread
(srcs/host/include/LiveAER.h).  Hub marks are lossy, so this is a
REFERENCE figure; scripts/aer/aer.py is the measurement.

Every INTERVAL between two consecutive marks of one hub gives events and
hub seconds (that hub's own clock, so how stale a mark is does not
matter).  Each interval goes into POOLED totals, AER = total events /
total hub-seconds, per site (SITES_PER_HUB; the wall-clock AER that
aer.py calls 'wall', which it prints x1000, as mAER):
  TAUS    exponential averages (Liv 2026-12-06, like top's load
          averages): both totals decay by exp(-dt/tau) in host time, so
          an interval's weight halves every tau*ln2 seconds.  The figure
          moves smoothly and at once, never jumps when old data falls
          out of a window (the boxcar windows they replaced held a nuke
          at full weight for exactly 5 minutes, then dropped it).  A
          ratio of two decayed totals has no start-up bias: it is right
          from the first interval.  TAUS = (60, 300) now; add 900, 3600
          there for 15 minute and 1 hour figures (one more number on the
          live line each).
  start   since the last `cycle start` (Liv 2026-12-06): the same totals
          with no decay.

OCCUPIED (Liv 2026-11-28): the figures shown pool only the intervals in
which that hub's committed count grew -- it held atoms and ran physics on
them, the AER where the action is.  An EMPTY hub burns cheap empty draws
at 50+ AER (run 20261128-145139: all hubs 50.5 while the 90 occupied ran
18.8).  Deciding it per interval means a hub a nuke empties stops
counting at once and counts again when it commits; the boxcar windows
decided it per hub over the whole window, so a hub nuked empty mid-window
kept its empty draws in for up to 5 minutes (run 20261206-035735: 5
minutes 88 while the 1 minute figures over it averaged 59).  Occupied
needs the 4-field snapshot (a host built from 2026-11-28 on); an older
host gets the figures over every interval, marked by the missing '/N'.
avg_maer() and start_maer() give the every-interval figure by default
(occupied=True for the other).

text() is the one line, on the overlay, in status and in the logs:
'[140/37] sAER_HD: 1.52, 1.50, 1.49' (hubs reporting / occupied hubs,
then the occupied figures for each tau and since start).
"""
import math
import time

from HubGeometry import SITES_PER_HUB   # T6GRID_BASE_WIDTH * T6GRID_BASE_HEIGHT
TAUS = (60, 300)                # exponential time constants, seconds
STALE_SECS = 90.0               # host seconds without a new mark
BAD_RUN = 3                     # backwards samples in a row we believe
MAX_AER = 1000.0                # a hub rate above this is a torn mark


class Pool:
    """Pooled events and hub-seconds, all intervals and occupied ones,
    decaying with time constant tau (None: no decay)."""

    def __init__(self, tau=None):
        self.tau = tau
        self.ev = self.secs = self.oev = self.osecs = 0.0
        self.has_com = False              # any interval had committed counts

    def decay(self, dt):
        if self.tau is None or dt <= 0:
            return
        f = math.exp(-dt / self.tau)
        self.ev *= f
        self.secs *= f
        self.oev *= f
        self.osecs *= f

    def add(self, dev, dsec, occ):
        """occ: True/False, or None without committed counts."""
        self.ev += dev
        self.secs += dsec
        if occ is not None:
            self.has_com = True
            if occ:
                self.oev += dev
                self.osecs += dsec

    def maer(self, occupied):
        if occupied:
            if not self.has_com:
                return None               # no committed counts (old host)
            ev, secs = self.oev, self.osecs
        else:
            ev, secs = self.ev, self.secs
        # a fully decayed total (a long quiet spell) says nothing
        if secs <= 1e-9:
            return None
        return 1000.0 * ev / secs / SITES_PER_HUB


class LiveAER:
    def __init__(self, snapshot, clock=time.monotonic, taus=TAUS, gap=1.0):
        self.snapshot = snapshot          # () -> (seeded, [(key, events, ms[, committed])])
        self.clock = clock
        self.taus = tuple(taus)
        self.gap = gap                    # min host secs between snapshots
        self.pools = {t: Pool(t) for t in self.taus}
        self.tdecay = None                # host time the pools were decayed to
        self.start = None                 # Pool since cycle start, or None
        self.start_pending = False        # mark_start() seen, baseline not taken yet
        self.hub = {}                     # key -> (events, ms, host_t, committed|None)
        self.occ_t = {}                   # key -> host time of its last occupied interval
        self.com = set()                  # keys that give committed counts
        self.bad = {}                     # key -> backwards samples in a row
        self.carried = {}                 # key -> committed before a restart
        self.last = None

    def update(self):
        """Take a snapshot if it is time.  Returns True if one was taken."""
        now = self.clock()
        if self.last is not None and now - self.last < self.gap:
            return False
        self.last = now
        if self.tdecay is not None:
            for p in self.pools.values():
                p.decay(now - self.tdecay)
        self.tdecay = now
        _seeded, hubs = self.snapshot()
        for row in hubs:
            key, ev, ms = row[0], row[1], row[2]
            com = row[3] if len(row) > 3 else None
            prev = self.hub.get(key)
            if prev is not None and ms == prev[1]:
                continue                  # no new mark from this hub
            if prev is not None and ms < prev[1]:
                self._carry(key, prev)    # hub restarted: its clock went back
                prev = None
                self.bad[key] = 0
            elif prev is not None and ev < prev[0]:
                # counters only grow: a torn mark.  Skip it, unless the next
                # few agree with it (then the earlier one was the torn one).
                self.bad[key] = self.bad.get(key, 0) + 1
                if self.bad[key] < BAD_RUN:
                    continue
                self._carry(key, prev)    # believed: the counters restarted
                prev = None
                self.bad[key] = 0
            else:
                self.bad[key] = 0
            cur = (ev, ms, now, com)
            self.hub[key] = cur
            if com is not None:
                self.com.add(key)
            if prev is not None:
                self._add(key, prev, cur, now)
        if self.start_pending:            # intervals from the next snapshot on
            self.start_pending = False
            self.start = Pool()
        return True

    def _carry(self, key, prev):
        """A hub's counters started over (its tiles were restarted within
        this mfmxctl, or a backwards run was believed): keep what it had
        committed, so the running total never goes back."""
        if prev[3] is not None:
            self.carried[key] = self.carried.get(key, 0) + prev[3]

    def committed_total(self):
        """Events committed (at occupied centers: the physics events) by
        every hub heard from, since its tiles booted: the sum of each hub's
        latest cumulative count (64-bit on the hub) plus what it carried
        over restarts.  Stale hubs keep their last count.  None without
        committed counts (an older host).  Lags by about one cycle; a
        dropped mark only delays it, the counts being cumulative."""
        if not self.com:
            return None
        return (sum(h[3] for h in self.hub.values() if h[3] is not None)
                + sum(self.carried.values()))

    @staticmethod
    def fmt_count(n):
        """A big count in four significant digits: 999, 1.234K, 12.34M,
        271.4G, 1.234T."""
        if n < 1000:
            return "%d" % n
        for unit in "KMGTPE":
            n /= 1000.0
            if n < 1000 or unit == "E":
                break
        if n >= 100:
            return "%.1f%s" % (n, unit)
        if n >= 10:
            return "%.2f%s" % (n, unit)
        return "%.3f%s" % (n, unit)

    def _add(self, key, a, b, now):
        """One hub's interval between marks a and b into every pool.  A
        rate a torn mark made impossible is left out."""
        dev = b[0] - a[0]
        dsec = (b[1] - a[1]) / 1000.0
        if dsec <= 0 or not 0 <= dev <= MAX_AER * SITES_PER_HUB * dsec:
            return
        occ = None
        if a[3] is not None and b[3] is not None:
            occ = b[3] > a[3]             # it committed: an occupied interval
            if occ:
                self.occ_t[key] = now
        for p in self.pools.values():
            p.add(dev, dsec, occ)
        if self.start is not None:
            self.start.add(dev, dsec, occ)

    def mark_start(self):
        """`cycle start`: the 'since start' figures count from the next
        snapshot."""
        self.start_pending = True
        self.last = None                  # take that snapshot soon

    def _fresh(self, now):
        return [k for k, h in self.hub.items() if now - h[2] <= STALE_SECS]

    def avg_maer(self, tau, occupied=False):
        """Exponentially averaged mAER, time constant tau (one of taus),
        or None without data."""
        return self.pools[tau].maer(occupied)

    def start_maer(self, occupied=False):
        """Pooled mAER since the last cycle start (all intervals, or only
        the occupied ones), or None before a start or without data."""
        return None if self.start is None else self.start.maer(occupied)

    def occupied_hubs(self):
        """Fresh hubs with an occupied interval in the last min(taus) host
        seconds, or None if the host gives no committed counts."""
        now = self.clock()
        fresh = self._fresh(now)
        if fresh and not any(k in self.com for k in fresh):
            return None
        span = min(self.taus) if self.taus else STALE_SECS
        return sum(1 for k in fresh
                   if k in self.occ_t and now - self.occ_t[k] <= span)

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
        figs = [self.fmt_aer(self.avg_maer(t, occupied)) for t in self.taus]
        figs.append(self.fmt_aer(self.start_maer(occupied)))
        return ", ".join(figs)

    def fields(self, label="AER"):
        """The live line's numbers as LIVEAER record fields (docs/MARKS.md):
        hubs, occupied (left out without committed counts), name, pool
        (occupied|all), one avg_<tau>s per time constant and start, as on
        the live line ('--' = no data yet), then events (committed_total,
        exact; left out without committed counts).  [] until any hub has
        reported."""
        n = self.hubs()
        if n == 0:
            return []
        occ = self.occupied_hubs()
        o = occ is not None
        out = [("hubs", n), ("occupied", occ), ("name", label),
               ("pool", "occupied" if o else "all")]
        figs = [(f"avg_{t}s", self.avg_maer(t, o)) for t in self.taus]
        figs.append(("start", self.start_maer(o)))
        out += [(k, self.fmt_aer(v)) for k, v in figs]
        ev = self.committed_total()
        if ev is not None:
            out.append(("events", ev))    # committed, exact (2026-12-13)
        return out

    def text(self, label="AER", counts=True):
        """The live AER line, '' until any hub has reported:
        '[140/37] sAER_HD: 1.52, 1.50, 1.49' = hubs reporting / occupied
        hubs, then the OCCUPIED figures averaged with each time constant
        (1 and 5 minutes) and since the last cycle start (like top's load
        averages).  label names the event counting method and grid
        (machine_util.aer_name: AER_HD, sAER_HD, ...).  Without committed
        counts (an older host): '[140] sAER_HD:' and the every-interval
        figures.  counts=False leaves the bracket out (the overlay, where
        hub_line() says it instead; Liv 2026-12-09)."""
        n = self.hubs()
        if n == 0:
            return ""
        occ = self.occupied_hubs()
        if occ is None:
            head = "[%d] " % n
        else:
            head = "[%d/%d] " % (n, occ)
        return "%s%s: %s" % (head if counts else "", label,
                             self._figs(occ is not None))

    def status_text(self, label, total):
        """Status, the console and /state (Liv 2026-12-09: match the
        overlay): 'hubs 37/140  sAER_HD: 1.52, 1.50, 1.49', the hub line
        and the AER line without its bracket; '' until any hub has
        reported."""
        hubs = self.hub_line(total)
        return f"{hubs}  {self.text(label, counts=False)}" if hubs else ""

    def hub_line(self, total):
        """The overlay's hub line, just above LIVE (Liv 2026-12-09):
        'hubs 37/140' = occupied hubs / the layout's hubs, then ', 2 quiet'
        if fewer than total are reporting, then the running total of
        committed events (Liv 2026-12-13: '  271.4G events',
        committed_total); 'hubs ?/140' and no total without committed
        counts; '' until any hub has reported.  total None or 0: the
        reporting hubs stand in."""
        n = self.hubs()
        if n == 0:
            return ""
        total = total or n
        occ = self.occupied_hubs()
        s = "hubs %s/%d" % ("?" if occ is None else occ, total)
        if n < total:
            s += ", %d quiet" % (total - n)
        ev = self.committed_total()
        if ev is not None:
            s += "  %s events" % self.fmt_count(ev)
        return s
