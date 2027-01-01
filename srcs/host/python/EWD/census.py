# SPDX-License-Identifier: GPL-3.0-or-later
"""census.py -- the live census (Liv 2026-12-09, after MFMs' own): how
many of the grid's sites each element holds, Empty included, from the
host's copy of the grid (QuietBox.census: {type: sites}), drawn as lines
stacked above the logo block, in the logo block's pink.

One line per element, '999 CCCC EEE':
  999   the % of all sites, truncated: ' 9%' (0..9%), '99%' (10..99%),
        'all' only when every site is that element (Liv: not '100')
  CCCC  the count in 4 characters, truncated, never rounded: '999 ' up
        to 999, then '1.2K' .. '9.9K', ' 10K' .. '999K', and so on through
        M G T P E (a u64 tops out at ' 18E')
  EEE   the element's symbol, else the first 3 characters of its name;
        Empty is '___' (xulam keeps that symbol for it)
Sorted by occupancy (the default, descending), name or type number,
either way.  At most `max` lines: if there are more elements, the first
max - 1 are drawn and the last line is the rest, 'EEE' = '+N' for the
N elements it sums.  Pure logic, no hardware: census_test.py."""

SORTS = ("occupancy", "name", "type")
ORDERS = ("down", "up")
DEFAULT_ORDER = {"occupancy": "down", "name": "up", "type": "up"}
EMPTY_SYMBOL = "___"
# lines that fit above the logo block's LIVE line at 1080 high (RTMPFeed13:
# LIVE sits 94 + 2 lines of 20 px up, so ~46 lines remain; keep a margin)
MAX_LINES = 44
# all that fit (Liv 2027-01-01, for Ancestor211's ~20 elements; was 12)
DEFAULT_MAX = MAX_LINES
EVERY_SECS = 1.0                # the live census: one scan a second
LOG_SECS = 60.0                 # a CENSUS record this often (and at the end)

UNITS = "KMGTPE"


def fmt_count(v):
    """A count in 4 characters, truncated (see the module doc)."""
    v = int(v)
    if v < 1000:
        return f"{v:3d} "
    scale = 1000
    for u in UNITS:
        if v < scale * 1000 or u == UNITS[-1]:
            tenths = v * 10 // scale
            if tenths < 100:
                return f"{tenths // 10}.{tenths % 10}{u}"
            return f"{v // scale:3d}{u}"
        scale *= 1000
    raise AssertionError("unreachable")


def fmt_pct(count, sites):
    """count's share of sites in 3 characters, truncated: ' 9%', '99%',
    'all' (only when count is every site)."""
    if sites <= 0:
        return " 0%"
    if count >= sites:
        return "all"
    return f"{count * 100 // sites:2d}%"


class Census:
    """The census's settings, the element names, the last counts, and
    the lines they make."""

    def __init__(self):
        # Liv 2026-12-09: on/off is the scan itself (and its CENSUS
        # records); show/hide only whether it is drawn, so a clean screen
        # can still log
        self.on = True                  # scanned once a second, logged
        self.shown = True               # drawn on the picture (when on)
        self.sort = "occupancy"
        self.order = "down"
        self.max = DEFAULT_MAX
        self.names = {}                 # type -> (symbol or None, name or None)
        self.counts = None              # the last {type: sites}, or None
        self.when = None                # time.monotonic() of that scan
        self.logged = None              # time.monotonic() of the last record
        self.scan_ms = None             # the last scan's cost (QuietBox census)
        self.scan_max_ms = 0.0          # the worst so far

    # -- the phys's names

    def set_types(self, types):
        """types: (type, symbol, name) of the phys's elements (bcpfile)."""
        self.names = {int(t): (s or None, n or None) for t, s, n in types}

    def symbol(self, t):
        if t == 0:
            return EMPTY_SYMBOL
        s, n = self.names.get(t, (None, None))
        return s or (n[:3] if n else str(t)[:3])

    def name(self, t):
        if t == 0:
            return "Empty"
        s, n = self.names.get(t, (None, None))
        return n or s or f"type {t}"

    # -- settings

    def set_sort(self, key, order=None):
        if key not in SORTS:
            raise ValueError(f"census sort: {key}? ({', '.join(SORTS)})")
        if order is not None and order not in ORDERS:
            raise ValueError(f"census sort: {order}? (down, up)")
        self.sort = key
        self.order = order or DEFAULT_ORDER[key]

    def set_max(self, n):
        n = int(n)
        if not 1 <= n <= MAX_LINES:
            raise ValueError(f"census max: 1 .. {MAX_LINES} lines")
        self.max = n

    def settings(self):
        return (f"census {'on' if self.on else 'off (no scan, no records)'}"
                f", {'shown' if self.shown else 'hidden'}, sorted by "
                f"{self.sort} {self.order}, at most {self.max} lines "
                f"(of {MAX_LINES}), every {EVERY_SECS:g} s")

    # -- the table

    def rows(self, counts):
        """[(type, count)] in display order."""
        items = [(int(t), int(c)) for t, c in counts.items() if c]
        down = self.order == "down"
        if self.sort == "occupancy":
            items.sort(key=lambda r: (-r[1] if down else r[1], r[0]))
        elif self.sort == "type":
            items.sort(key=lambda r: r[0], reverse=down)
        else:
            items.sort(key=lambda r: (self.name(r[0]), r[0]), reverse=down)
        return items

    def lines(self, counts=None, limit=None):
        """The '999 CCCC EEE' lines, at most limit (default self.max): the
        last one sums what does not fit."""
        counts = self.counts if counts is None else counts
        if not counts:
            return []
        limit = self.max if limit is None else limit
        sites = sum(int(c) for c in counts.values())
        rows = self.rows(counts)
        out = []
        if len(rows) > limit:
            rest = rows[limit - 1:]
            rows = rows[:limit - 1]
        else:
            rest = []
        for t, c in rows:
            out.append(f"{fmt_pct(c, sites)} {fmt_count(c)} {self.symbol(t)}")
        if rest:
            c = sum(r[1] for r in rest)
            more = f"+{len(rest)}" if len(rest) < 100 else "+99"
            out.append(f"{fmt_pct(c, sites)} {fmt_count(c)} {more}")
        return out

    def report(self, counts=None):
        """The whole census for the command: every element, exact."""
        counts = self.counts if counts is None else counts
        if not counts:
            return self.settings() + "\nno census yet (after boot)"
        sites = sum(int(c) for c in counts.values())
        empty = int(counts.get(0, 0))
        out = [self.settings(),
               f"{sites} sites, {sites - empty} occupied "
               f"({100.0 * (sites - empty) / sites:.2f}%)"]
        for t, c in self.rows(counts):
            out.append(f"  {fmt_pct(c, sites)} {fmt_count(c)} "
                       f"{self.symbol(t):3s}  {c:>9d}  {self.name(t)} "
                       f"(type {t})")
        return "\n".join(out)

    def record_fields(self, counts=None):
        """(key, value) pairs of a CENSUS record (docs/MARKS.md sec 5):
        sites, occupied, every type's exact count as TYPE:COUNT, and the
        last scan's cost and the worst so far (ms), when known."""
        counts = self.counts if counts is None else counts
        sites = sum(int(c) for c in counts.values())
        empty = int(counts.get(0, 0))
        types = ",".join(f"{t}:{int(c)}"
                         for t, c in sorted((int(t), c) for t, c in
                                            counts.items()) if c)
        out = [("sites", sites), ("occupied", sites - empty),
               ("types", types)]
        if self.scan_ms is not None:
            out += [("scan", f"{self.scan_ms:.2f}ms"),
                    ("scanmax", f"{self.scan_max_ms:.2f}ms")]
        return out


def parse_types(text):
    """A CENSUS record's types field 'T:N,...' -> {type: count}."""
    out = {}
    for item in (text or "").split(","):
        if ":" in item:
            t, n = item.split(":", 1)
            out[int(t)] = int(n)
    return out


class Scanner:
    """The census scan on a thread of its own (2026-12-09).  On the QB a
    scan takes ~56 ms; on the frame's thread that cost ~8 of the 150
    frames a 30 s window (run 20261209-092506, the `census off`
    control).  QuietBox.census releases the GIL, so here it runs
    alongside the frames; the frame thread take()s the newest result
    and does everything else (the Census's counts, the CENSUS records).

    scan() -> {type: sites}; enabled() -> whether to scan this time
    round (`census on`).  An exception from scan() stops the thread and
    waits in .error for the frame thread to report."""

    def __init__(self, scan, enabled=lambda: True, every=EVERY_SECS):
        import threading
        self._scan = scan
        self._enabled = enabled
        self.every = every
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._fresh = None              # (counts, ms, monotonic) not yet taken
        self.error = None
        self.scans = 0
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="census-scan")

    def start(self):
        self._thread.start()
        return self

    def running(self):
        return self._thread.is_alive()

    def stop(self, timeout=5.0):
        """Stop and wait for a scan in progress (call before the
        QuietBox shuts down).  -> True if the thread has ended."""
        self._stop.set()
        if self._thread.ident is not None:
            self._thread.join(timeout)
        return not self._thread.is_alive()

    def take(self):
        """The newest (counts, ms, monotonic) since the last take, or
        None."""
        with self._lock:
            got, self._fresh = self._fresh, None
        return got

    def _run(self):
        import time
        while not self._stop.is_set():
            if self._enabled():
                try:
                    t0 = time.perf_counter()
                    raw = self._scan()
                    ms = (time.perf_counter() - t0) * 1000.0
                    counts = {int(t): int(n) for t, n in dict(raw).items()}
                except Exception as e:
                    self.error = e
                    return
                with self._lock:
                    self._fresh = (counts, ms, time.monotonic())
                self.scans += 1
            self._stop.wait(self.every)
