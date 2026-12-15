# SPDX-License-Identifier: GPL-3.0-or-later
"""machine_util.py -- small helpers for machine.py: integer-range text, the
mock feed, layout parsing (eth-seams, tile tags) and option parsers."""


def fmt_ints(xs):
    """[1,2,3,7,9,10] -> '1-3,7,9-10'"""
    xs = sorted(xs)
    out, i = [], 0
    while i < len(xs):
        j = i
        while j + 1 < len(xs) and xs[j + 1] == xs[j] + 1:
            j += 1
        out.append(str(xs[i]) if i == j else f"{xs[i]}-{xs[j]}")
        i = j + 1
    return ",".join(out)


class NullFeed:
    """Stands in for RTMPFeed when there is no video server (mock mode)."""

    def __init__(self):
        self.frames = 0
        self.shape = None

    def sendGraphicsFrame(self, frame, simnanos, info, extra="", census=(),
                          hubs=""):
        self.frames += 1
        self.shape = getattr(frame, "shape", None)
        self.last_info = info
        self.last_extra = extra
        self.last_census = list(census)

    def idle_image(self):
        class _Idle:
            shape = (1080, 1920, 3)
        return _Idle()


# ---- eth-seam layout keys ----------------------------------------------------
# A layout may carry
#   ethseams = [ "0:E:1:6,7,10,11", "0:S:2:3,4,12,13" ]
#   e1image  = "e1fwd16.bin"                                    (optional)
#   seedchips = [0]       only these chips autoseed (default: all)   (optional)
# Each ethseams string is "chipA:DIR:chipB:x,x,..": chipB lies DIR (N, W, S or
# E, or 0-3) of chipA, joined by the ETH tiles at those NoC0 x coordinates.
# The x values must come from the cabling lists in shared/include/EthSeam.h
# (SEAM_LINKS_EW / SEAM_LINKS_NS); EthSeamHost.declareSeam enforces that.
# e1image is a bare file name searched in the same bindirs as the T6 images
# (the cross build puts e1fwd16.bin in build_cross/bin), or a path (with
# $script_dir expanded).
ETH_DIRS = {"N": 0, "W": 1, "S": 2, "E": 3}
DEFAULT_E1IMAGE = "e1fwd16.bin"


def parse_ethseams(specs, chips):
    """Parse a layout's ethseams strings into (chipA, dir4, chipB, [x..]).
    Raises ValueError on bad syntax or on a chip not in 'chips'."""
    seams = []
    for spec in specs or []:
        parts = str(spec).split(":")
        if len(parts) != 4:
            raise ValueError(f"ethseams '{spec}': want chipA:DIR:chipB:x,x,..")
        try:
            a, b = int(parts[0]), int(parts[2])
            d = parts[1].strip()
            d4 = ETH_DIRS[d.upper()] if d.upper() in ETH_DIRS else int(d)
            xs = [int(x) for x in parts[3].split(",") if x.strip()]
        except ValueError:
            raise ValueError(f"ethseams '{spec}': bad number or direction")
        if not 0 <= d4 <= 3:
            raise ValueError(f"ethseams '{spec}': direction must be N, W, S, E or 0-3")
        if not xs:
            raise ValueError(f"ethseams '{spec}': no links listed")
        for c in (a, b):
            if c not in chips:
                raise ValueError(f"ethseams '{spec}': chip {c} is not in the layout's bhchips {list(chips)}")
        seams.append((a, d4, b, xs))
    return seams


# bigsnap was ewsnap10 until 2026-12-15 (Liv: a name that abbreviates;
# ewsnap is a prefix of ewsnap10, so it needed 'ewsnap1')
CACHE_POLICIES = ("supercell", "fourcorners", "ewsnap",
                  "bigsnap")        # CachePolicyId 0..3 (CachingPolicy.h)
CORNER_POLICIES = ("fourcorners", "ewsnap",
                   "bigsnap")       # NEW_LEADER argument is a Corner4
EW_TILE_RADIUS = {"ewsnap": 4, "bigsnap": 10}    # EWLattice.h tile radius
# COMPAT(ewsnap10): the old name, exact only, for old command files and
# habits (docs/COMPAT.md)
OLD_POLICY_NAMES = {"ewsnap10": "bigsnap"}


def leximit(n):
    """Leximited decimal: names sort in numeric order as plain text.  Up to
    8 digits it is <LEN><DIGITS>: 0..9 -> 10..19, 10..99 -> 210..299,
    100..999 -> 3100..3999.  Longer than that it is 9<LEX LEN><DIGITS>,
    the length itself leximited: 9 digits -> 919<DIGITS>, 10 digits ->
    9210<DIGITS>, 100 digits -> 93100<DIGITS>."""
    s = str(int(n))
    if len(s) <= 8:
        return f"{len(s)}{s}"
    return "9" + leximit(len(s)) + s


B36 = "0123456789abcdefghijklmnopqrstuvwxyz"


def b36(n):
    return B36[n]


def parse_tile_tag(text):
    """A log-style tile TAG: 'a' (address), a tile type letter ('t' is
    Tensix; 'e' ERISC may come later), the chip digit, then NoC0 x and y
    as base 36 digits, e.g. at023.  Returns (chip, x, y).  The prefix is
    required: tag format is tag format."""
    t = text.strip().lower()
    want = f"bad tile tag {text!r}: want atCXY (a, tile type t, chip digit, x and y base 36), e.g. at023"
    if len(t) != 5 or t[0] != "a" or t[2] not in B36[:10] or t[3] not in B36 or t[4] not in B36:
        raise ValueError(want)
    if t[1] != "t":
        raise ValueError(f"bad tile tag {text!r}: tile type {t[1]!r} is not supported (only t, Tensix)")
    return int(t[2]), B36.index(t[3]), B36.index(t[4])


def parse_tile_range(text):
    """TAG, or TAGLO-TAGHI meaning every chip, x and y from LO to HI
    (each coordinate independently).  Returns ((c0,c1),(x0,x1),(y0,y1))."""
    lo, sep, hi = text.partition("-")
    a = parse_tile_tag(lo)
    b = parse_tile_tag(hi) if sep else a
    for i, name in enumerate(("chip", "x", "y")):
        if a[i] > b[i]:
            raise ValueError(f"bad range {text!r}: {name} runs backwards")
    return (a[0], b[0]), (a[1], b[1]), (a[2], b[2])


def parse_policy(text):
    """'supercell' | 'fourcorners' | 'ewsnap' | 'bigsnap' (an exact name,
    or any unique prefix, nothing else; the old 'ewsnap10', exact, is
    bigsnap) -> name.  Raises ValueError."""
    t = str(text).strip().lower()
    if t in CACHE_POLICIES:
        return t
    if t in OLD_POLICY_NAMES:           # COMPAT(ewsnap10)
        return OLD_POLICY_NAMES[t]
    hits = [p for p in CACHE_POLICIES if t and p.startswith(t)]
    if len(hits) != 1:
        raise ValueError(f"cache policy '{text}': want one of "
                         f"{', '.join(CACHE_POLICIES)}")
    return hits[0]


EVENT_MODES = ("shortcut", "honest")

# The live AER's name (Liv 2026-12-06): AER_<grid>, the subscript naming
# the grid (AER_is indefinitely scalable, AER_16K over 16K sites, AER_HD
# over 1920x1080, the QB's target), and a prefix for the counting method:
# none = honest (empties shipped and run like any other event: the plain,
# comparable AER; was "AERre"), "s" = shortcut (empty draws credited as
# free events; was "AERse").
AER_PREFIXES = {"shortcut": "s", "honest": ""}

# The one default for how much the picture is darkened behind the logo
# block's text, in % (`overlay dim N`; RTMPFeed13 dimBehind).  Machine
# starts its overlay_dim here and the feed its dimPct (Liv 2026-12-14:
# one place; 50 until then).
OVERLAY_DIM_DEFAULT = 60


def aer_grid_tag(sites):
    """HD for the full 1920x1080, else the site count: 518K, 1.04M."""
    from HubGeometry import DEMO_GLOBAL_GRID_WIDTH, DEMO_GLOBAL_GRID_HEIGHT
    if sites == DEMO_GLOBAL_GRID_WIDTH * DEMO_GLOBAL_GRID_HEIGHT:
        return "HD"
    if sites >= 1000000:
        return "%.3gM" % (sites / 1e6)
    return "%dK" % round(sites / 1000.0)


def aer_name(events, sites):
    """'AER_HD', 'sAER_518K', ... (AER_PREFIXES, aer_grid_tag)."""
    return f"{AER_PREFIXES.get(events, '')}AER_{aer_grid_tag(sites)}"


def parse_events(text):
    """'shortcut' | 'honest' (any unique prefix, nothing else) -> name.
    shortcut: the hub credits every empty draw as a free event (cheating
    AER).  honest: every drawn center is shipped, empty or not."""
    t = str(text).strip().lower()
    hits = [e for e in EVENT_MODES if t and e.startswith(t)]
    if len(hits) != 1:
        raise ValueError(f"events mode '{text}': want one of "
                         f"{', '.join(EVENT_MODES)}")
    return hits[0]
