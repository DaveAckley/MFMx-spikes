# SPDX-License-Identifier: GPL-3.0-or-later
"""Machine lifecycle, configuration and inspection commands.

Each command is a module-level function taking (ctx, args); register(ctx)
adds them to the shell.  ctx is the cmdutil.Ctx built by mfmxctl.main."""
import os
import re
from functools import partial

import bcpfile
from cmdutil import kw
from machine_boot import COMPILED_IN_PHYS, PHYS_EXT
from machine_util import EW_TILE_RADIUS, OVERLAY_DIM_DEFAULT


def c_step(ctx, a):
    m, MFMx = ctx.m, ctx.MFMx
    m.need_booted()
    if not a:
        cur = "  ".join(f"bh{c}={m.pname(p)}" for c, p in m.steps())
        return (cur + "\nstep names, in order (setStep goes up to HAS_T6_CODE_RUNNING):\n  "
                + "\n  ".join(n for n in MFMx.Step.__members__ if n != "STEP_COUNT"))
    want = a[0]
    P = MFMx.Step
    names = [n for n in P.__members__ if n != "STEP_COUNT"]
    if want.isdigit():
        ph = P(int(want))
    elif want.upper() in names:     # exact on purpose: setStep is not a place for guessing
        ph = getattr(P, want.upper())
    else:
        raise ValueError(f"unknown step {want!r}; exact names are:\n  " + "\n  ".join(names))
    return "\n".join(f"bh{bh.getChipNumber()}: setStep -> {bh.setStep(ph)}"
                     for bh in m.bhs)


def c_decay(ctx, a):
    """decay [TYPE]: a number, or a symbol or element name of the phys
    (looked up now to check it, and again at 'start' in the phys loaded
    then)."""
    m = ctx.m
    if len(a) > 1:
        return DECAY_USAGE
    if a:
        try:
            m.atom_type(a[0])
        except (OSError, ValueError) as e:
            return f"decay: {e}\n{DECAY_USAGE}"
        m.decay = a[0]
    t = m.decay
    if t is None:                       # what 'start' will seed instead
        try:
            return (f"start decay type: not set; at 'start': "
                    f"{m.seeding_type()[1]}")
        except (OSError, ValueError) as e:
            return f"start decay type: not set ({e})"
    if not str(t).isdigit():
        try:
            t = f"{t} = {m.atom_type(t)} in {m.physics or COMPILED_IN_PHYS}"
        except (OSError, ValueError) as e:
            t = f"{t} ({e})"
    return f"start decay type: {t} (applied at next 'start')"


DECAY_USAGE = ("usage: decay [TYPE]  (TYPE: a number, or a symbol or "
               "element name of the phys, as `elements` lists them)")


def c_autoseed(ctx, a):
    m = ctx.m
    if a:
        if m.inited and m.steps() and any(p >= m.M.Step.HAS_T6_CODE_DEPLOYED
                                          for _c, p in m.steps()):
            return ("autoseeding is set when the code is deployed "
                    "(at 'start'): set it before 'start'")
        m.autoseed = kw(a[0], ("on", "off", "layout"), "autoseed option")
    return (f"autoseed: {m.autoseed_report()} (applied at next 'start'; "
            "the autoseed type is 'decay')")


PHYSICS_USAGE = ("usage: physics NAME|PATH|none (before 'start'); "
                 "elements [NAME|PATH] lists a phys's elements (any time)")


def c_physics(ctx, a):
    """physics [NAME|PATH|none].  The argument is only ever a VALUE, so
    it never abbreviates and no keyword competes with a phys's name
    (Liv 2026-12-07); `none` is the one reserved word, exact.  The
    listing that was `physics types` is the `elements` command."""
    m = ctx.m
    deployed = bool(m.inited and m.steps() and
                    any(p >= m.M.Step.HAS_T6_CODE_DEPLOYED
                        for _c, p in m.steps()))
    if len(a) > 1:
        return PHYSICS_USAGE
    if a:
        if deployed:
            return ("physics: the phys is written with the code at 'start': "
                    "choose it before 'start'\n" + PHYSICS_USAGE)
        want = a[0]
        if want == "none":
            m.physics = None
            return (f"physics: none chosen: the images' compiled-in "
                    f"{COMPILED_IN_PHYS} runs")
        path = m.find_physics(want)
        if not os.path.isfile(path):
            moved = (" (the listing is the `elements` command now)"
                     if want in ("types", "type") else "")
            return (f"physics: no file {path}{old_bcp_note(want)}{moved}"
                    f"\n{PHYSICS_USAGE}")
        try:
            what = bcpfile.summary(path)
        except (OSError, ValueError) as e:
            return f"physics: {e}\n{PHYSICS_USAGE}"
        m.physics = want
        # the one-line answer to a choice (Liv 2026-12-07: the old reply,
        # usage and all, was hard to read as a success)
        return f"physics: {want} ({what}), loaded at 'start': {path}"
    when = "loaded at 'start'" if deployed else "applied at next 'start'"
    out = [f"physics: {m.physics_report()} ({when})"]
    if m.physics:
        out.append(f"  file {m.find_physics(m.physics)}")
    out.append(PHYSICS_USAGE)
    return "\n".join(out)


def old_bcp_note(word):
    """A bare NAME.bcp, or an old phys name, that was not found: say what
    it is called now."""
    if word == "bfbdreg":
        return " (bfbdreg is called default since 2026-12-09)"
    if os.sep in word or not word.endswith(".bcp"):
        return ""
    return (f" (a phys is NAME{PHYS_EXT} since 2026-12-07: "
            f"try {word[:-4]})")


def c_elements(ctx, a):
    """`elements [NAME|PATH]` (`physics types` until 2026-12-07): the
    element types of NAME, else of the chosen phys, else of the
    compiled-in one (its .phys from the same build).  Any time."""
    m = ctx.m
    if len(a) > 1:
        return "usage: elements [NAME|PATH]"
    name = a[0] if a else None
    note = ""
    if not name:
        name = m.physics or COMPILED_IN_PHYS
        if not m.physics:
            note = (f"(physics none: the compiled-in one, as "
                    f"{COMPILED_IN_PHYS}{PHYS_EXT})\n")
    path = m.find_physics(name)
    if not os.path.isfile(path):
        return f"elements: no file {path}{old_bcp_note(name)}"
    try:
        return note + bcpfile.elements_report(path)
    except (OSError, ValueError) as e:
        return f"elements: {e}"


def c_clock(ctx, a):
    """clock [busy|idle]: the AI clock (machine_clock.py)."""
    m = ctx.m
    if not a:
        return m.clock_read() + f"\nAI clock: {m.clock_report()}"
    what = kw(a[0], ("busy", "idle"), "clock option")
    m.clock_at_start = what              # what 'start' will do (default busy)
    if what == "idle":                   # safe any time: the clock only goes down
        return (m.clock_idle_all() + "\nclock: idle; 'start' leaves it "
                "there") if m.bhs else "clock: 'start' will leave it idle"
    if not m.inited:
        return "clock: 'start' will make it busy (after boot)"
    return m.clock_busy_all()


def c_events(ctx, a):
    m = ctx.m
    from machine import EVENT_MODES, parse_events
    if a:
        if m.inited and m.steps() and any(p >= m.M.Step.HAS_T6_CODE_DEPLOYED
                                          for _c, p in m.steps()):
            return ("the events mode is applied when the code is deployed "
                    "(at 'start'): set it before 'start'")
        m.events = parse_events(a[0])
    return (f"events mode: {m.events} (applied at next 'start'; "
            f"one of {', '.join(EVENT_MODES)})")


def c_elide(ctx, a):
    m = ctx.m
    if a:
        if m.inited and m.steps() and any(p >= m.M.Step.HAS_T6_CODE_DEPLOYED
                                          for _c, p in m.steps()):
            return ("cache elision is applied when the code is deployed "
                    "(at 'start'): set it before 'start'")
        m.elide = kw(a[0], ("on", "off"), "elide option") == "on"
    return (f"cache elision: {'on' if m.elide else 'off'} (applied at next 'start'; "
            "four corners only)")


def c_ptrace(ctx, a):
    m = ctx.m
    if a:
        if m.inited and m.steps() and any(p >= m.M.Step.HAS_T6_CODE_DEPLOYED
                                          for _c, p in m.steps()):
            return ("the packet trace is applied when the code is deployed "
                    "(at 'start'): set it before 'start'")
        m.ptrace = kw(a[0], ("on", "off"), "ptrace option") == "on"
    return (f"packet trace: {'on' if m.ptrace else 'off'} (applied at next "
            "'start'; .ps .pr .pcs .pcr marks in the hub logs)")


def c_policy(ctx, a):
    m = ctx.m
    from machine import CACHE_POLICIES, parse_policy
    if a:
        if m.inited and m.steps() and any(p >= m.M.Step.HAS_T6_CODE_DEPLOYED
                                          for _c, p in m.steps()):
            return ("cache policy is applied when the code is deployed "
                    "(at 'start'): set it before 'start'")
        m.policy = parse_policy(a[0])
    return (f"cache policy: {m.policy} (applied at next 'start'; "
            f"one of {', '.join(CACHE_POLICIES)})")


def c_where(ctx, a):
    m = ctx.m
    return (f"sim dir: {m.simDir}\nlog files: {m.simDir}misc/"
            f"{m.logprefix}-<KEY>.mfmk (records) or .txt (text only)")


def c_quit(ctx, a):
    sh, state = ctx.sh, ctx.state
    state["close"] = bool(a) and kw(a[0], ("close",), "quit option") == "close"
    sh.stop()


# grid crosses STYLE -> QuietBox.mGridCross, the arm length in pixels (0
# a single pixel, -1 none; QuietBox.h GRID_CROSS_*)
GRID_CROSSES = {"full": 10, "tiny": 2, "dot": 0, "none": -1}


def grid_crosses_name(arm):
    """QuietBox.mGridCross -> its style name (or the raw number)."""
    for name, v in GRID_CROSSES.items():
        if v == arm:
            return name
    return str(arm)


def c_grid(ctx, a):
    m = ctx.m
    sub = kw(a[0], ("on", "off", "edges", "crosses", "labels"),
             "grid") if a else None
    if sub == "crosses":
        # the crosses drawn into the picture at the hub origins (Liv
        # 2026-12-11): full as always, tiny, a single dot, or none
        m.need_booted()
        if len(a) > 1:
            style = kw(a[1], tuple(GRID_CROSSES), "grid crosses")
            m.qb.mGridCross = GRID_CROSSES[style]
        return (f"grid crosses {grid_crosses_name(m.qb.mGridCross)} (at the "
                f"hub origins, {'light: grid on' if m.qb.mDrawGrid else 'black: grid off'})")
    if sub == "labels":
        # the hub tags `grid on` draws; off leaves its crosses alone (Liv
        # 2027-01-01).  One already drawn stays until its sites change.
        m.need_booted()
        if len(a) > 1:
            m.qb.mGridLabels = kw(a[1], ("on", "off"), "grid labels") == "on"
        return (f"grid labels {'on' if m.qb.mGridLabels else 'off'}"
                f"{'' if m.qb.mDrawGrid else ' (not drawn: grid off)'}")
    if sub == "edges":
        # display overlay only (ewoverlay.py): no chips needed
        if len(a) > 1:
            m.edges.on = kw(a[1], ("on", "off"), "grid edges") == "on"
        pol = getattr(m, "policy", None)
        kind = (f"zig-zag T={EW_TILE_RADIUS[pol]}" if pol in EW_TILE_RADIUS
                else "rectangle")
        return (f"grid edges {'on' if m.edges.on else 'off'} "
                f"({kind} hub boundaries for policy {pol}, white, display "
                f"only)")
    m.need_booted()
    if a:
        m.qb.mDrawGrid = sub == "on"
    return (f"mDrawGrid {m.qb.mDrawGrid}, grid crosses "
            f"{grid_crosses_name(m.qb.mGridCross)}")


def c_colors(ctx, a):
    """colors [N]: getColor's selector (HostColors.h): show it and what
    the phys colors; N sets it and repaints the picture now (before
    boot: kept for the boot)."""
    m = ctx.m
    if a:
        try:
            m.color_selector = int(a[0], 0)
        except ValueError:
            return f"colors: {a[0]!r} is not a number"
        if m.color_selector < 0 or m.color_selector >= 1 << 32:
            m.color_selector = 0
            return "colors: the selector is 0 .. 2^32-1"
    sel = getattr(m, "color_selector", 0)
    qb = getattr(m, "qb", None)
    if not (m.inited and qb is not None and hasattr(qb, "describeColors")):
        return f"colors: selector {sel} (applied at boot)"
    note = ""
    if a:
        note = f"; repainted {qb.setColorSelector(sel)} pixels"
    return qb.describeColors() + note


def c_census(ctx, a):
    """census: the whole census now, exact (census.py); census on|off:
    scan once a second and write CENSUS records, or not at all (Liv
    2026-12-09); census show|hide: draw it above the logo block or not,
    scanned and logged either way; census sort occupancy|name|type
    [down|up]; census max N: at most N lines (default all that fit), the
    last one the rest."""
    import census
    m = ctx.m
    c = m.census
    if a:
        sub = kw(a[0], ("on", "off", "show", "hide", "sort", "max"),
                 "census option")
        try:
            if sub in ("on", "off", "show", "hide"):
                if len(a) > 1:
                    return f"usage: census {sub}"
                if sub in ("on", "off"):
                    c.on = sub == "on"
                else:
                    c.shown = sub == "show"
            elif sub == "sort":
                if len(a) < 2:
                    return "usage: census sort occupancy|name|type [down|up]"
                key = kw(a[1], census.SORTS, "census sort")
                order = (kw(a[2], census.ORDERS, "census sort order")
                         if len(a) > 2 else None)
                c.set_sort(key, order)
            else:
                if len(a) != 2:
                    return f"usage: census max N (1 .. {census.MAX_LINES})"
                c.set_max(a[1])
        except ValueError as e:
            return str(e)
        return c.settings()
    try:
        m.census_scan(force=True, log=False)
    except Exception as e:
        return f"census: {type(e).__name__}: {e}"
    return c.report()


def c_overlay(ctx, a):
    """overlay dim [N]: how much the picture is darkened behind the logo
    block's text, an L sized to the lines drawn (RTMPFeed13 dimBehind):
    N percent, 0 = not at all, 100 = black."""
    m = ctx.m
    if not a:
        return f"overlay dim {m.overlay_dim}"
    kw(a[0], ("dim",), "overlay option")
    if len(a) > 1:
        try:
            n = int(a[1])
        except ValueError:
            return f"overlay dim: {a[1]!r} is not a number (0 .. 100)"
        if not 0 <= n <= 100:
            return "overlay dim: 0 .. 100 (percent; 0 = no backing)"
        m.overlay_dim = n
    return (f"overlay dim {m.overlay_dim} (the picture behind the logo "
            f"block's text at {100 - m.overlay_dim}% brightness)")


def c_scan(ctx, a):
    m = ctx.m
    return f"slowscan -> {m.slowscan(int(a[0]) if a else 1)}"


def c_dumpl1(ctx, a):
    m = ctx.m
    items = [t for w in a for t in w.split(",") if t]
    if not items:
        return ("usage: dumpl1 TAG[,TAG..] | TAGLO-TAGHI ...   (TAG like at023: "
                "a, t for Tensix, chip digit, NoC0 x and y base 36)")
    try:
        return m.dumpl1(items)
    except ValueError as e:
        return f"dumpl1: {e}"


def c_tlbi(ctx, a):
    """Show tag and image name for one or more TLBIs."""
    m = ctx.m
    m.need_booted()
    if not a:
        return ("usage: tlbi [CHIP:]TLBI[,TLBI...] | lamers\n"
                "  tlbi 15          -- all chips, TLBI 15\n"
                "  tlbi 0:15,19     -- chip 0, TLBIs 15 and 19\n"
                "  tlbi lamers      -- TLBIs from last bolt's lamer set")
    bh_by_chip = {bh.getChipNumber(): bh for bh in m.bhs}
    pairs = []  # list of (chip, tlbi)
    if a[0][:1].isalpha() and kw(a[0], ("lamers",), "tlbi option") == "lamers":
        b = m.bolt
        if b is None:
            return "no bolt yet"
        for (c, _nonce, _n, lamers) in b.rows:
            if lamers:
                for tlbi in lamers:
                    if isinstance(tlbi, int):
                        pairs.append((c, tlbi))
        if not pairs:
            return "last bolt had no lamers (or lamers were '?')"
    else:
        spec = a[0]
        chip_filter = None
        if ':' in spec:
            chip_str, tlbi_str = spec.split(':', 1)
            chip_filter = int(chip_str)
        else:
            tlbi_str = spec
        tlbis = [int(t) for t in tlbi_str.split(',')]
        if chip_filter is not None:
            pairs = [(chip_filter, tlbi) for tlbi in tlbis]
        else:
            for bh in m.bhs:
                for tlbi in tlbis:
                    pairs.append((bh.getChipNumber(), tlbi))
    lines = []
    for chip, tlbi in pairs:
        bh = bh_by_chip.get(chip)
        if bh is None:
            lines.append(f"bh{chip}:{tlbi}  (chip not present)")
            continue
        tag = bh.getTLBITag(tlbi)
        img = bh.getTLBIImageName(tlbi) or "(no image)"
        lines.append(f"bh{chip}:{tlbi}  {tag}  {img}")
    return "\n".join(lines)


SEED_USAGE = ("usage: seed [COUNT [TYPE]] | seed at X Y [TYPE] | "
              "seed hub TAG [COUNT [TYPE]]")


def _seed_cell(m, chip):
    """The active layout's cell size (tiles) on chip, from the config."""
    h = m.config.hash
    lay = h["layout"][h["Config"]["activeLayout"]]
    cells = lay.get("cell") or {}
    name = cells.get(str(chip), cells.get(chip, cells.get("all", lay.get("fill"))))
    return tuple(h["cell"][name]["size"])


def _hidden_rects(m):
    """Every HUB tile's hidden sites (never in cache traffic, whatever the
    policy), as (x0, y0, w, h)."""
    import HubGeometry as HG
    return [HG.hub_uncached_rect(bh.getChipNumber(), t,
                                 _seed_cell(m, bh.getChipNumber()))
            for bh in m.bhs
            for t in range(HG.QUIETBOX_T6_WIDTH * HG.QUIETBOX_T6_HEIGHT)
            if bh.getTLBIImageName(t) == "HUB"]


def _hidden_sites(m, n):
    """n random hidden sites, on any hub; None without hubs."""
    import random
    rects = _hidden_rects(m)
    if not rects:
        return None
    return [(random.randrange(x0, x0 + w), random.randrange(y0, y0 + h))
            for x0, y0, w, h in (random.choice(rects) for _ in range(n))]


def _seed_risk(m, x, y):
    """'' if (x, y) is a hidden site; else a warning, and the nearest one.  The host writes a seed into its own hub's grid only, and a
    neighbor that has the site cached saves its old atom over it (Liv's
    20270101-135555: 12 of 12 such seeds never grew)."""
    near = [(max(x0, min(x, x0 + w - 1)), max(y0, min(y, y0 + h - 1)))
            for x0, y0, w, h in _hidden_rects(m)]
    if not near or (x, y) in near:
        return ""
    nx, ny = min(near, key=lambda p: max(abs(p[0] - x), abs(p[1] - y)))
    return (f"\n  WARNING: not a hidden site: a neighbor hub may have it "
            f"cached and wipe the seed out; the nearest hidden one: seed at {nx} {ny}")


def _seed_hub_sites(m, tag, n):
    """n random hidden sites on the hub tile named by tag (log
    style, at023); refuses a tile that does not run the HUB image."""
    import random
    import HubGeometry as HG
    from machine_util import parse_tile_tag
    chip, x, y = parse_tile_tag(tag)
    tlbi = m.noc_to_tlbi(x, y)
    if tlbi is None:
        raise ValueError(f"{tag} is not a Tensix tile")
    bh = {b.getChipNumber(): b for b in m.bhs}.get(chip)
    if bh is None:
        raise ValueError(f"{tag}: chip {chip} is not in this layout")
    img = bh.getTLBIImageName(tlbi) or "(no image)"
    if img != "HUB":
        raise ValueError(f"{tag} runs {img}, not HUB")
    x0, y0, w, h = HG.hub_uncached_rect(chip, tlbi, _seed_cell(m, chip))
    return [(random.randrange(x0, x0 + w), random.randrange(y0, y0 + h))
            for _ in range(n)]


def c_seed(ctx, a):
    m = ctx.m
    m.need_booted()
    # TYPE (a number, or a symbol or element name of the phys: atom_type)
    # defaults to the 'decay' start type, else the chosen phys's start
    # element (seeding_type); with neither, it must be given
    where = None                        # None: anywhere; else [(x, y)]
    if a and a[0][:1].isalpha():
        sub = kw(a[0], ("at", "hub"), "seed option")
        rest = a[1:]
        try:
            if sub == "at":
                if not 2 <= len(rest) <= 3 or \
                   not all(w.isdigit() for w in rest[:2]):
                    return SEED_USAGE
                where = [(int(rest[0]), int(rest[1]))]
                a = ["1"] + rest[2:]
            else:
                if not 1 <= len(rest) <= 3 or \
                   not all(w.isdigit() for w in rest[1:2]):
                    return SEED_USAGE
                a = rest[1:]
                n = int(a[0]) if a else 1
                if not 1 <= n <= 1000:
                    return "seed count must be 1..1000"
                where = _seed_hub_sites(m, rest[0], n)
        except ValueError as e:
            return f"seed {sub}: {e}"
    if len(a) > 2 or not all(w.isdigit() for w in a[:1]):
        return SEED_USAGE
    n = int(a[0]) if a else 1
    if not 1 <= n <= 1000:
        return "seed count must be 1..1000"
    try:
        if len(a) > 1:
            t = m.atom_type(a[1])
        else:                           # decay, else the phys's start
            t, why = m.seeding_type()   # element; else ask (no default)
            if t is None:
                return ("seed: no TYPE given, and " + why.split(": ", 1)[1]
                        .split(", so")[0] + ": give one (seed N TYPE)")
    except (OSError, ValueError) as e:
        return f"seed: {e}"
    if not 0 < t < 511:
        return "seed type must be 1..510"
    if where is None:
        where = _hidden_sites(m, n)
    res = []
    for i in range(n):
        r = m.ewc.doSeed(t) if where is None else m.ewc.doSeedAt(t, *where[i])
        at = re.match(r"Seed@(\d+),(\d+)$", r)
        m.rec("SEED", "SEED", ("type", t), ("ok", "yes" if at else "no"),
              ("x", at and at.group(1)), ("y", at and at.group(2)),
              ("why", None if at else r))
        res.append(r)
    if n == 1:
        return res[0] + (_seed_risk(m, *where[0]) if where and
                         res[0].startswith("Seed@") else "")
    bad = [r for r in res if r.startswith("Bad")]
    return f"seeded {n - len(bad)}/{n} type {t}" + (f"; failed: {bad[:3]}" if bad else "")


def c_prints(ctx, a):
    """prints [on|off]: show what the phys prints on the console."""
    m = ctx.m
    if a:
        m.prints_shown = kw(a[0], ("on", "off"), "prints option") == "on"
    f = m.prints_follow
    got = "" if f is None else (
        f"; {f.count} events have printed"
        + (f", {f.dropped()} more were not logged (each EWP's limit)"
           if f.dropped() else ""))
    return (f"prints: {'on' if m.prints_shown else 'off'} the console"
            if m.prints_shown else "prints: off the console (the tile logs "
            "and runsum have them)") + got


def register(ctx):
    m, sh, cyc = ctx.m, ctx.sh, ctx.cyc
    sh.command("boot", lambda a: m.boot(),
               "boot: configure + chip reset + QuietBox init (as the old Textual app did at startup)")
    sh.command("configure", lambda a: m.configure(), "configure: build layout/images/Blackholes from the dtoml")
    sh.command("chipreset", lambda a: m.reset_chips(), "chipreset: run 'tt-smi -r'")
    sh.command("init", lambda a: m.init_box(), "init: QuietBox.init() (clears the host's grid copy)")
    sh.command("start", lambda a: m.start(), "start: startEWProcessing on every chip (walks all phases; can be slow)")
    sh.command("seams", lambda a: m.seams_report(),
               "seams: eth-seam declarations, link status and health counters")
    sh.command("stop", lambda a: m.stop(), "stop: stopEWProcessing (only on chips at event windows)")
    sh.command("close", lambda a: m.close(), "close: full retreat of every chip (careful)")
    sh.command("step", partial(c_step, ctx),
        "step [NAME|N]: show chip init steps and all step names, or setStep to "
        "NAME (exact, e.g. HAS_T6_CODE_RUNNING; settable up to that one)")
    sh.command("decay", partial(c_decay, ctx), "decay [TYPE]: show/set the start decay type: a number, or a "
               "symbol or element name of the phys ('decay DR')")
    sh.command("autoseed", partial(c_autoseed, ctx),
        "autoseed [off|on|layout]: whether hubs drop a 'decay' atom of their "
        "own a while after start (layout: its seedchips; before 'start')")
    sh.command("physics", partial(c_physics, ctx),
        "physics [NAME|PATH|none]: the phys to load (NAME.phys in the "
        "current directory, else in the bindirs, as the cross build "
        "writes it; or a path) for images whose "
        "config says physics = true; default unless chosen: `default` "
        "(BFB1 BFB4 DReg Res, no start element); none (exact) = their "
        "compiled-in bfb "
        "(before 'start'); bare: what is chosen.  The argument is a name, "
        "never abbreviated.  Its elements: the `elements` command")
    sh.command("prints", partial(c_prints, ctx),
        "prints [on|off]: show what the phys prints (DebugUtils, a Fail's "
        "last words) on the console as it comes; off or on, the tile logs "
        "keep it and runsum lists it")
    sh.command("elements", partial(c_elements, ctx),
        "elements [NAME|PATH]: a phys's element types: number, symbol, name "
        "(and color, doc), read from its .phys file, any time (default: the "
        "chosen phys, `default` unless chosen; with `physics none` the "
        "compiled-in bfb).  Was `physics types`")
    sh.command("clock", partial(c_clock, ctx),
        "clock [busy|idle]: show each chip's AI clock (sysfs); busy = every "
        "chip to the firmware fmax (arcclk --busy, firmware limits stay, "
        "never forced; after boot, before 'start'); idle = back to 800, "
        "and 'start' leaves it there.  'start' makes it busy unless told "
        "idle (default since 2026-12-06; --clock).  The shutdown always "
        "idles (ERISC_NOTES 9.23)")
    sh.command("events", partial(c_events, ctx),
        "events [shortcut|honest]: show/set the AER mode (before 'start')")
    sh.command("elide", partial(c_elide, ctx),
        "elide [on|off]: keep bands shared by consecutive corners (before "
        "'start')")
    sh.command("ptrace", partial(c_ptrace, ctx),
        "ptrace [on|off]: log every inter-hub packet sent and received "
        "(.ps .pr .pcs .pcr marks, for scripts/ptrace/ptrace.py; ~2.8 GiB "
        "an hour for the box); default off (before 'start')")
    sh.command("policy", partial(c_policy, ctx),
        "policy [fourcorners|supercell|ewsnap|bigsnap]: show/set the "
        "cache policy (before 'start'; any unique prefix; bigsnap was "
        "ewsnap10, still taken)")
    sh.command("status", lambda a: m.status() + "\n" + cyc.status(),
               "status: phases, quietbox, bolt, timeouts, scans, cycle")
    sh.command("where", partial(c_where, ctx), "where: sim dir and log file locations")
    sh.command("quit", partial(c_quit, ctx), "quit [close]: stop events, shut down, exit ('close' retreats chips fully)",
               aliases=("exit",))
    sh.command("grid", partial(c_grid, ctx),
               "grid [on|off]: QuietBox.mDrawGrid (crosses, labels); "
               "grid crosses [full|tiny|dot|none]: the crosses drawn into "
               "the picture at every hub origin, light with grid on, black "
               "with it off (full: arms of 10 pixels, as always; tiny: 2; "
               "dot: one pixel; none: not drawn); "
               "grid labels [on|off]: with grid on, the hubs' tags too "
               "(just dots: grid labels off, grid crosses dot, grid on); "
               "grid edges [on|off]: white single-pixel hub ownership "
               "edges over the picture (zig-zag under policy ewsnap/bigsnap)")
    sh.command("colors", partial(c_colors, ctx),
               "colors [N]: show the phys's colors (getColor, appendix "
               "color=) and getColor's selector; N sets the selector "
               "(ulam's getColor(N)) and repaints the picture")
    sh.command("census", partial(c_census, ctx),
               "census: every element's share of the grid's sites now "
               "(Empty too); census on|off: count once a second and log "
               "a CENSUS record once a minute, or neither; census "
               "show|hide: draw it above the logo block or not (counted "
               "and logged either way); census sort occupancy|name|type "
               "[down|up] (default occupancy down); census max N: at most "
               "N lines, the last one the rest")
    sh.command("overlay", partial(c_overlay, ctx),
               "overlay dim [N]: darken the picture N% behind the logo "
               "block's text (an L: a bar under the bottom lines, a "
               "column under the census), 0 = none; default "
               f"{OVERLAY_DIM_DEFAULT}")
    sh.command("scan", partial(c_scan, ctx), "scan [N]: run slowscans now")
    sh.command("dumpl1", partial(c_dumpl1, ctx),
               "dumpl1 TAG[,TAG..] | TAGLO-TAGHI: whole L1 (1.5MB) of each Tensix tile to dumps/N/TAG.l1")
    sh.command("frame", lambda a: m.frame() or "frame sent", "frame: render+send one graphics frame now")
    sh.command("tlbi", partial(c_tlbi, ctx),
        "tlbi [CHIP:]N[,N...] | lamers: show tag+image for TLBIs (e.g. tlbi "
        "lamers, tlbi 15, tlbi 0:15,19)")
    sh.command("seed", partial(c_seed, ctx),
        "seed [COUNT [TYPE]]: COUNT random seeds (1..1000) of TYPE (a "
        "number, or a symbol or element name of the phys; default: the "
        "decay type) anywhere; seed at X Y [TYPE]: one at global grid site "
        "X,Y (as Seed@X,Y reports); seed hub TAG [COUNT [TYPE]]: at random "
        "sites of hub tile TAG (at023 style; must run HUB) that no caching "
        "policy touches")
    sh.set_maxargs(MAXARGS)


# the most arguments each command takes (Shell.set_maxargs; a line with
# more is refused); None: any number
MAXARGS = {
    "boot": 0, "configure": 0, "chipreset": 0, "init": 0, "start": 0,
    "seams": 0, "stop": 0, "close": 0, "status": 0, "where": 0, "frame": 0,
    "step": 1, "decay": 1, "autoseed": 1, "physics": 1, "elements": 1,
    "clock": 1, "events": 1, "elide": 1, "ptrace": 1, "policy": 1,
    "quit": 1, "scan": 1, "prints": 1,
    "tlbi": 1, "colors": 1,
    "grid": 2,                          # grid edges on|off
    "census": 3,                        # census sort KEY ORDER
    "overlay": 2,                       # overlay dim N
    "seed": 4,                          # seed hub TAG COUNT TYPE
    "dumpl1": None,                     # any number of tags
}
