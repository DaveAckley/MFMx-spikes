# SPDX-License-Identifier: GPL-3.0-or-later
"""machine_frames.py -- Machine methods that draw the video frame: the live AER
line, the real frame and the idle frame."""
import time

from machine_util import aer_name, b36


class FrameMixin:
    """Machine methods: video frames."""

    def _run_secs(self):
        return (time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) - self.t0_ns) / 1e9

    def aer_label(self):
        """AER_HD / sAER_HD (machine_util.aer_name) for the event counting
        method the hubs run now, over the grid of the layout's chips (each
        chip a quarter of 1920x1080; four chips = HD)."""
        from HubGeometry import (DEMO_GLOBAL_GRID_WIDTH,
                                 DEMO_GLOBAL_GRID_HEIGHT, CHIP_ARRAY_WIDTH,
                                 CHIP_ARRAY_HEIGHT)
        per_chip = (DEMO_GLOBAL_GRID_WIDTH * DEMO_GLOBAL_GRID_HEIGHT
                    // (CHIP_ARRAY_WIDTH * CHIP_ARRAY_HEIGHT))
        chips = len(self.bhs) or CHIP_ARRAY_WIDTH * CHIP_ARRAY_HEIGHT
        return aer_name(getattr(self, "events_running", self.events),
                        chips * per_chip)

    def total_hubs(self):
        """The layout's hubs: its chips times the hubs on a chip (35 each;
        a four-chip QuietBox has 140)."""
        from HubGeometry import ACTIVE_HUB_WIDTH, ACTIVE_HUB_HEIGHT
        chips = len(getattr(self, "bhs", ()) or ())
        return chips * ACTIVE_HUB_WIDTH * ACTIVE_HUB_HEIGHT

    def _hub_line(self):
        """The overlay's hub line ('37/140hubs 271Gewc', LiveAER.hub_line; '' until
        any hub has reported).  Never raises."""
        if self.liveaer is None:
            return ""
        try:
            return self.liveaer.hub_line(self.total_hubs())
        except Exception as e:
            self.say(f"hub line disabled: {type(e).__name__}: {e}")
            self.liveaer = None
            return ""

    def _live_line(self):
        """The live AER line for the overlay ('' until any hub has
        reported; see LiveAER.py), without the [hubs/occupied] bracket:
        the hub line says that (Liv 2026-12-09).  Never raises: the
        overlay must not cost a frame."""
        if self.liveaer is None:
            return ""
        try:
            self.liveaer.update()
            text = self.liveaer.text(self.aer_label(), counts=False)
            now = time.monotonic()
            if text and (self.live_logged is None
                         or now - self.live_logged >= self.live_log_secs):
                self.live_logged = now
                self.rec("LIVEAER", "LIVEAER",
                         ("t", f"{self._run_secs():.0f}s"),
                         *self.liveaer.fields(self.aer_label()))
            return text
        except Exception as e:
            self.liveaer = None
            self.say(f"live AER disabled: {e}")
            return ""

    def census_scan(self, force=False, log=True):
        """Count the grid's sites by type (QuietBox.census) once a
        census.EVERY_SECS, or now if force; a CENSUS record once a
        census.LOG_SECS (if log).  -> the counts, or None (no QuietBox).
        Raises nothing the frame would lose: the caller catches."""
        import census
        c = self.census
        qb = self.qb
        if qb is None or not hasattr(qb, "census"):
            return None
        now = time.monotonic()
        if force or c.when is None or now - c.when >= census.EVERY_SECS:
            t0 = time.perf_counter()
            raw = qb.census()
            ms = (time.perf_counter() - t0) * 1000.0
            self._census_take({int(t): int(n) for t, n in dict(raw).items()},
                              ms, now, log)
        return c.counts

    def _census_take(self, counts, ms, when, log=True):
        """A scan's result into the Census, and a CENSUS record once a
        census.LOG_SECS (if log).  The frame's thread only."""
        import census
        c = self.census
        c.scan_ms = ms
        c.scan_max_ms = max(c.scan_max_ms, ms)
        c.counts = counts
        c.when = when
        if log and counts and (c.logged is None
                               or when - c.logged >= census.LOG_SECS):
            c.logged = when
            self.rec("CENSUS", "CENSUS",
                     ("t", f"{self._run_secs():.0f}s"),
                     *c.record_fields())

    PRINT_LINES = 6                     #< on the console each time, at most

    def tick_prints(self):
        """What the phys printed since the last tick, on the console
        (`prints off` hides it; the tile logs have it all the same)."""
        if not self.prints_shown or self.prints_phys is None:
            return
        import prints
        if self.prints_follow is None:
            self.prints_follow = prints.Follower(self.simDir)
        new = self.prints_follow.new()
        for e in new[:self.PRINT_LINES]:
            self.say(f"[print] {e.line(self.prints_phys)[:200]}")
        if len(new) > self.PRINT_LINES:
            self.say(f"[print] ... and {len(new) - self.PRINT_LINES} more "
                     "events (`prints off` hides these)")

    def census_scanner_stop(self):
        """Stop the scan thread and wait out a scan in progress: before
        the QuietBox shuts down.  -> a word for the shutdown list."""
        self.census_stopped = True      # no frame starts another
        sc = getattr(self, "census_scanner", None)
        if sc is None:
            return "not running"
        self.census_scanner = None
        return (f"stopped after {sc.scans} scans" if sc.stop()
                else "still scanning after 5 s")

    def _census_lines(self):
        """The census's lines for the overlay ([] when `census hide`, or
        before boot).  `census off` stops the scan itself, and so the
        CENSUS records; `census hide` only the drawing (Liv 2026-12-09).
        The scan runs on its own thread (census.Scanner, started here the
        first time); this takes its newest result.  Never raises: a
        failure turns the census off."""
        import census
        c = self.census
        # auto zoom's box comes from the same pass (QuietBox.occupiedBox,
        # Liv 2026-12-10), so the scan runs while either wants it; only
        # `census on` takes the counts and writes CENSUS records
        if not c.on and (self.zoom.mode != "auto" or
                         getattr(self, "census_failed", False)):
            return []
        try:
            sc = getattr(self, "census_scanner", None)
            qb = self.qb
            if sc is None and qb is not None and hasattr(qb, "census") \
                    and not getattr(self, "census_stopped", False):
                sc = self.census_scanner = census.Scanner(
                    qb.census, enabled=lambda: self.census.on or
                    self.zoom.mode == "auto").start()
            if sc is not None:
                got = sc.take()
                if got is not None and c.on:
                    self._census_take(*got)
                if sc.error is not None:
                    self.census_scanner = None  # ended; `census on` starts anew
                    raise sc.error
            return c.lines() if c.on and c.shown else []
        except Exception as e:
            c.on = False
            self.census_failed = True   # (zoom alone does not restart it)
            self.say(f"census disabled: {type(e).__name__}: {e}")
            return []

    def frame(self):
        if self.feed is None:
            return "no feed"
        tf = time.perf_counter()
        img = self.ewc.renderGraphicsGridWindowToImage()
        ns = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) - self.t0_ns
        arr = img.asNP()
        if self.notch.on:
            self._notch_check(arr)
        # `grid edges on`: hub ownership edges painted on a COPY (show);
        # zoom still scans the unpainted image, so the lines never count
        # as occupied sites
        show = arr
        try:
            show = self.edges.apply(arr, getattr(self, "policy", None))
        except Exception as e:            # never lose the stream over it
            self.edges.on = False
            self.say(f"grid edges disabled: {type(e).__name__}: {e}")
        if self.zoom.mode == "off":
            arr = show
        if self.zoom.box_fn is None and self.qb is not None and \
                hasattr(self.qb, "occupiedBox"):
            self.zoom.box_fn = self.qb.occupiedBox  # occupancy by type
        if self.zoom.mode != "off":
            try:
                # one thread: notice a finished bolt between the zoom stages,
                # and skip the box scan while one is pending (its cost would
                # only delay seeing the bolt finish)
                b = self.bolt
                pending = b is not None and b.state == "pending"
                arr = self.zoom.apply(arr, between=self.poll_bolt,
                                      scan=not pending, show=show)
            except Exception as e:           # never lose the stream over zoom
                self.zoom.set_mode("off")
                self.say(f"zoom disabled: {type(e).__name__}: {e}")
        self.feed.scyFn = getattr(self, "scy_fn", None)
        self.feed.dimPct = self.overlay_dim
        live = self._live_line()            # updates liveaer first
        self.feed.sendGraphicsFrame(arr, ns,
                                    f"mfmxctl/{self.mfmxVersion}",
                                    live,
                                    self._census_lines(),
                                    self._hub_line())
        self.frames_real += 1
        if self.zoom.mode != "off":
            self.zoom.note_cost("frame", tf)

    def _notch_check(self, arr):
        """`notch on`: look for corner notches in the unpainted frame
        (notchwatch.py); log each (controls too), say corner ones of side
        >= SAY_SIDE, and pause the cycle at the first corner one if
        `notch hold on`.  Never costs the frame."""
        try:
            from notchwatch import describe, record_fields, SAY_SIDE
            found = self.notch.check(arr)
        except Exception as e:
            self.notch.on = False
            self.say(f"notch watch disabled: {type(e).__name__}: {e}")
            return
        if not found:
            return
        scy = None
        try:
            scy = self.scy_fn() if getattr(self, "scy_fn", None) else None
        except Exception:
            pass
        for n in found:
            t = ("t", f"{self._run_secs():.0f}s")
            if n.kind != "corner" and n.side < SAY_SIDE:
                # controls: counted and logged, never named or announced
                self.rec("NOTCH", "NOTCH", t, *record_fields(n, scy))
                continue
            tag = None
            try:
                fo = getattr(self.M, "pixelOwner", None)
                o = fo(n.px, n.py) if fo is not None else None
                if o is not None:
                    tx, ty = self.tlbi_to_noc(o[1])
                    tag = f"at{o[0]}{b36(tx)}{b36(ty)}"
            except Exception:
                pass
            if n.side >= SAY_SIDE:
                self.say("[notch] " + describe(
                    n, scy, f"owner {tag}" if tag else None))
            self.rec("NOTCH", "NOTCH", t, *record_fields(n, scy, tag))
        if (self.notch.hold and self.notch_hold_fn is not None
                and any(n.kind == "corner" for n in found)):
            self.notch.hold = False     # once; `notch hold on` re-arms
            try:
                self.say("[notch] " + str(self.notch_hold_fn()))
            except Exception as e:
                self.say(f"[notch] hold failed: {type(e).__name__}: {e}")

    def idle_frame(self):
        """Placeholder while there are no simulation frames (not booted yet).  The
        feed's own overlays (UTC clock, LIVE timer) tick on it, so a stream that
        shows this means ffmpeg + server are fine and only the sim is missing."""
        ns = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) - self.t0_ns
        self.feed.dimPct = self.overlay_dim
        self.feed.sendGraphicsFrame(self.feed.idle_image(), ns,
                                    f"mfmxctl/{self.mfmxVersion}  NO SIM FRAMES (not booted)")
        self.frames_idle += 1

    def tick_frame(self):
        if self.feed is None:
            return
        if self.inited:
            self.frame()
        elif hasattr(self.feed, "idle_image"):
            self.idle_frame()
