#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""bh_t6_roles.py -- an SVG of one Blackhole chip in NoC 0 coordinates
(17 x 12 tiles, x right, y down, as in Tenstorrent's tt-isa-documentation
NoC diagrams) showing which T6s run the HUB image and which the EWP
image under the C2X2_EWP_HUB cell, and the 2x2 cells themselves (Liv
2026-12-09).  One chip, so no card or seam links: the ETH tiles are
plain (Liv 2026-12-10; a four-card figure is where they would star).

Everything MFMx-specific is computed, not typed in:
  - the T6 array (14 x 10) from HubGeometry.py (DemoGlobal.h's mirror);
  - TLBI -> CT6 -> NoC0 as UxC.h does it (TLBI = 14 cy + cx; NoC0
    x = cx + 1, plus 2 more past x = 7; y = cy + 2);
  - the cell (2 x 2, HUB at (1,1)) as config/default10.dtoml's
    [cell.C2X2_EWP_HUB] says.
The non-T6 tiles (DRAM, PCIe, ARC, SEC, CPU, ETH row) are the
Blackhole's fixed floor plan, drawn plainly so the T6s stand out.  The
LCF logo (lcf-logo-160.png beside this script, made from
srcs/host/python/EWD/logo/'s with ImageMagick, -resize 160x160) sits
in the SE corner, embedded; the time the SVG was made, small, in the
SW.

Two themes (Liv 2026-12-10): light (white) and dark (pure black, gold
text, for slides in front of a black backdrop).  No borders on T6s or
cells: fills against their backgrounds separate them (--cell-edges
outlines the cells).  A cell split by the ARC/CPU and DRAM columns
(NoC x = 7 and 10) is by default filled right across, behind x = 8, 9
(--split fill), so it reads as one cell and its label sits on it; or
(--split dashed|solid) filled over x = 7 and x = 10 only, its top and
bottom edges crossing the gap.  Each cell is labeled x,y (cells
across, down) where its tiles' gutters cross, unless --no-coords.

Plain Python, no packages.
  python3 bh_t6_roles.py [--dark] [--split fill|dashed|solid]
                         [--cell-edges] [--no-coords] [--tile PX]
                         [OUT.svg]
  (default docs/figures/bh_t6_roles.svg, or bh_t6_roles_dark.svg)
"""
import argparse
import base64
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "srcs", "host", "python", "EWD"))
from HubGeometry import QUIETBOX_T6_WIDTH, QUIETBOX_T6_HEIGHT  # noqa: E402

NOC_W, NOC_H = 17, 12           # NoC 0 tile grid
CELL_W, CELL_H = 2, 2           # [cell.C2X2_EWP_HUB] size = [2,2]
HUB_AT = (1, 1)                 # image.1.1 = HUB
ETH_Y = 1                       # ETH_NOC0_Y
LOGO = os.path.join(HERE, "lcf-logo-160.png")
LOGO_PX = 56                    # drawn size

# the fixed floor plan: (x, y) -> label for the non-T6, non-ETH tiles
FIXED = {(2, 0): "PCIe", (11, 0): "PCIe", (8, 0): "ARC", (8, 2): "SEC",
         (8, 3): "CPU", (8, 5): "CPU", (8, 7): "CPU", (8, 9): "CPU"}
DRAM_X = (0, 9)

PITCH, SIZE, R = 60, 46, 5      # tile pitch, tile size, corner radius
                                # (SIZE was 50; Liv 2026-12-10: smaller
                                # tiles, wider gutters; --tile PX)
PAD, CELL_R = 4, 9              # a cell's margin around its tiles; corners
LEFT, TOP = 70, 92              # room for row labels; title + col labels
FONT = "DejaVu Sans, Helvetica, Arial, sans-serif"

# a theme: page colors, then each tile kind as (fill, text, stroke)
LIGHT = {
    "bg": "#ffffff",
    "title": "#222222",
    "subtitle": "#444444",
    "axes": "#3b2a5c",
    "legend": "#333333",
    "stamp": "#a0a0a0",
    # each level of structure its own subtle hue (Liv 2026-12-10): T6s
    # orange, cells a pale teal; a cell's coordinates are its fill,
    # intensified
    "cell_fill": "#d9eeec",
    "cell_line": "#8cc4bf",         # only the dashes over x = 8, 9
    "cell_coord": "#23807a",
    "hub": ("#f08a24", "#4a2400", None),
    "ewp": ("#f6c78a", "#6a3c0c", None),
    # ETH too; fill and text both shifted toward the background (Liv
    # 2026-12-10: readable, but not in the way at a glance)
    "fixed": ("#f5f5f5", "#bababa", "#e0e0e0"),
    "empty": ("#ffffff", "#bbbbbb", "#e6e6e6"),
}
DARK = {
    "bg": "#000000",
    "title": "#f5c542",
    "subtitle": "#d4b04c",
    "axes": "#c9a23a",
    "legend": "#e6c35a",
    # T6 text stays light on both images (Liv: hue shifts, not an
    # inversion): HUB a hot dark orange under bright yellow, EWP a dull
    # dark amber under gold
    "stamp": "#6a5a30",
    "cell_fill": "#0f2627",
    "cell_line": "#2c6764",         # only the dashes over x = 8, 9
    "cell_coord": "#3a8a84",        # a bit under the light's punch
    "hub": ("#9a4a06", "#ffd84a", None),
    "ewp": ("#553a15", "#e8c060", None),
    "fixed": ("#151515", "#4a4a4a", "#222222"),   # ETH too; as LIGHT's
    "empty": ("#000000", "#000000", "#181818"),
}


def noc0_of_ct6(cx, cy):
    """UxC::makeNoC0CoordFromCT6Coord."""
    x = cx + 1
    if x > 7:
        x += 2
    return x, cy + 2


def role_of_ct6(cx, cy):
    return "hub" if (cx % CELL_W, cy % CELL_H) == HUB_AT else "ewp"


def tile_xy(x, y):
    """A tile's top left corner: centered in its PITCH square, so a
    smaller SIZE widens the gutters around it."""
    m = (PITCH - SIZE) / 2
    return LEFT + m + PITCH * x, TOP + m + PITCH * y


def text(x, y, s, size, fill, weight="normal", anchor="middle"):
    return (f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" '
            f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}" '
            f'dominant-baseline="middle">{s}</text>')


def tile(th, x, y, kind, lines, stroke=None):
    fill, ink, line = th[kind]
    line = stroke or line
    edge = (f'stroke="{line}" stroke-width="1"' if line else
            'stroke="none"')            # T6s: no border, the fill says it
    px, py = tile_xy(x, y)
    out = [f'<rect x="{px}" y="{py}" width="{SIZE}" height="{SIZE}" '
           f'rx="{R}" ry="{R}" fill="{fill}" {edge}/>']
    cx, cy = px + SIZE / 2, py + SIZE / 2
    if len(lines) == 1:
        out.append(text(cx, cy + 1, lines[0][0], lines[0][1], ink,
                        lines[0][2]))
    else:
        for i, (s, size, weight) in enumerate(lines):
            out.append(text(cx, cy + (i - 0.5) * 17 + 1, s, size, ink,
                            weight))
    return out


def side(x0, y0, x1, y1, r, rounded_left):
    """A closed path for x0..x1 by y0..y1, rounded only on one side (the
    other, where a split cell's gap starts, square)."""
    if rounded_left:
        return (f"M {x1} {y0} H {x0 + r} A {r} {r} 0 0 0 {x0} {y0 + r} "
                f"V {y1 - r} A {r} {r} 0 0 0 {x0 + r} {y1} H {x1} Z")
    return (f"M {x0} {y0} H {x1 - r} A {r} {r} 0 0 1 {x1} {y0 + r} "
            f"V {y1 - r} A {r} {r} 0 0 1 {x1 - r} {y1} H {x0} Z")


def cell_box(xs, y0):
    """A cell's outer box X0 Y0 X1 Y1, and for a split cell the gap
    G0..G1 (else None, None)."""
    px0, py0 = tile_xy(xs[0], y0)
    px1, py1 = tile_xy(xs[-1], y0 + CELL_H - 1)
    box = (px0 - PAD, py0 - PAD, px1 + SIZE + PAD, py1 + SIZE + PAD)
    if xs[-1] - xs[0] == len(xs) - 1:
        return box, (None, None)
    return box, (tile_xy(xs[0], y0)[0] + SIZE + PAD,
                 tile_xy(xs[-1], y0)[0] - PAD)


def gap_line(th, g0, g1, y, split):
    dash = ' stroke-dasharray="5 4"' if split == "dashed" else ""
    return (f'<line x1="{g0}" y1="{y}" x2="{g1}" y2="{y}" '
            f'stroke="{th["cell_line"]}" stroke-width="1"{dash}/>')


def cell(th, xs, y0, split, edges):
    """One 2x2 cell's fill, behind its tiles, with an outline only if
    edges (Liv 2026-12-10: borderless by default).  xs are its NoC
    columns: adjacent, or (7, 10) across the ARC/CPU and DRAM columns.
    A split cell is filled only over its own columns, square on the
    gap's side, and its top and bottom edges always cross the gap
    (dashed or solid); stacked split cells each keep their own pair,
    so two lines run between them (Liv preferred that to one merged
    line)."""
    fill, line = th["cell_fill"], th["cell_line"]
    (X0, Y0, X1, Y1), (G0, G1) = cell_box(xs, y0)
    stroke = (f'stroke="{line}" stroke-width="1"' if edges else
              'stroke="none"')
    if G0 is None or split == "fill":
        # whole (or, split == fill, Liv 2026-12-10: the fill runs on
        # behind x = 8, 9, so the cell holds together and its label sits
        # on it)
        return [f'<rect x="{X0}" y="{Y0}" width="{X1 - X0}" '
                f'height="{Y1 - Y0}" rx="{CELL_R}" ry="{CELL_R}" '
                f'fill="{fill}" {stroke}/>']
    out = [f'<path d="{side(X0, Y0, G0, Y1, CELL_R, True)}" '
           f'fill="{fill}" stroke="none"/>',
           f'<path d="{side(G1, Y0, X1, Y1, CELL_R, False)}" '
           f'fill="{fill}" stroke="none"/>']
    if edges:
        r = CELL_R
        out.append(f'<path d="M {G0} {Y0} H {X0 + r} '
                   f'A {r} {r} 0 0 0 {X0} {Y0 + r} V {Y1 - r} '
                   f'A {r} {r} 0 0 0 {X0 + r} {Y1} H {G0}" fill="none" '
                   f'{stroke}/>')
        out.append(f'<path d="M {G1} {Y0} H {X1 - r} '
                   f'A {r} {r} 0 0 1 {X1} {Y0 + r} V {Y1 - r} '
                   f'A {r} {r} 0 0 1 {X1 - r} {Y1} H {G1}" fill="none" '
                   f'{stroke}/>')
    # half a stroke inside, so the dashes' outer edge is the fill's edge
    # (Liv: centered on it they stuck out above and below)
    out.append(gap_line(th, G0, G1, Y0 + 0.5, split))
    out.append(gap_line(th, G0, G1, Y1 - 0.5, split))
    return out


def logo(x, y):
    """The LCF logo as an embedded PNG, LOGO_PX square at x, y."""
    with open(LOGO, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    return (f'<image x="{x}" y="{y}" width="{LOGO_PX}" height="{LOGO_PX}" '
            f'xlink:href="data:image/png;base64,{b64}"/>')


def build(th, split, edges, coords):
    body = []
    roles = {}
    for cy in range(QUIETBOX_T6_HEIGHT):
        for cx in range(QUIETBOX_T6_WIDTH):
            roles[noc0_of_ct6(cx, cy)] = (role_of_ct6(cx, cy),
                                          cy * QUIETBOX_T6_WIDTH + cx)
    hubs = sum(1 for r, _ in roles.values() if r == "hub")
    ewps = len(roles) - hubs

    # the cells, behind the tiles
    for cy0 in range(0, QUIETBOX_T6_HEIGHT, CELL_H):
        for cx0 in range(0, QUIETBOX_T6_WIDTH, CELL_W):
            xs = [noc0_of_ct6(cx0 + i, cy0)[0] for i in range(CELL_W)]
            body += cell(th, xs, noc0_of_ct6(cx0, cy0)[1], split, edges)

    for y in range(NOC_H):
        for x in range(NOC_W):
            if (x, y) in roles:
                r, tlbi = roles[(x, y)]
                if r == "hub":
                    body += tile(th, x, y, "hub",
                                 [("HUB", 13, "normal"),
                                  (f"T{tlbi}", 11, "normal")])
                else:
                    body += tile(th, x, y, "ewp",
                                 [("EWP", 12, "normal"),
                                  (f"T{tlbi}", 11, "normal")])
            elif y == ETH_Y and x not in DRAM_X and x != 8:
                body += tile(th, x, y, "fixed", [("ETH", 12, "normal")])
            elif x in DRAM_X:
                body += tile(th, x, y, "fixed", [("DRAM", 11, "normal")])
            elif (x, y) in FIXED:
                body += tile(th, x, y, "fixed",
                             [(FIXED[(x, y)], 12, "normal")])
            else:
                body += tile(th, x, y, "empty", [("", 1, "normal")])

    # each cell's coordinates (cells across, cells down), where its four
    # tiles' gutters cross (a split cell's: midway over x = 8, 9)
    if coords:
        for cy0 in range(0, QUIETBOX_T6_HEIGHT, CELL_H):
            for cx0 in range(0, QUIETBOX_T6_WIDTH, CELL_W):
                xs = [noc0_of_ct6(cx0 + i, cy0)[0] for i in range(CELL_W)]
                (X0, Y0, X1, Y1), _ = cell_box(xs, noc0_of_ct6(cx0, cy0)[1])
                body.append(text((X0 + X1) / 2, (Y0 + Y1) / 2 + 1,
                                 f"{cx0 // CELL_W},{cy0 // CELL_H}", 11,
                                 th["cell_coord"], "bold"))

    # axes, as in the TT diagrams: x along the top, y down the left
    ink = th["axes"]
    gx0, gy0 = LEFT + 5, TOP + 5
    gx1, gy1 = gx0 + PITCH * NOC_W - 10, gy0 + PITCH * NOC_H - 10
    axes = [f'<path d="M {gx0} {TOP - 3} L {gx1 + 3} {TOP - 3}" '
            f'stroke="{ink}" stroke-width="3"/>',
            f'<path d="M {gx1 + 3} {TOP - 9} L {gx1 + 11} {TOP - 3} '
            f'L {gx1 + 3} {TOP + 3} Z" fill="{ink}"/>',
            f'<path d="M {LEFT - 3} {gy0} L {LEFT - 3} {gy1 + 3}" '
            f'stroke="{ink}" stroke-width="3"/>',
            f'<path d="M {LEFT - 9} {gy1 + 3} L {LEFT - 3} {gy1 + 11} '
            f'L {LEFT + 3} {gy1 + 3} Z" fill="{ink}"/>']
    for x in range(NOC_W):
        px, _ = tile_xy(x, 0)
        axes.append(text(px + SIZE / 2, TOP - 16, f"x={x}", 12, ink))
    for y in range(NOC_H):
        _, py = tile_xy(0, y)
        axes.append(text(LEFT - 12, py + SIZE / 2, f"y={y}", 12, ink,
                         anchor="end"))

    width = LEFT + PITCH * NOC_W + 30
    title = [text(LEFT, 26, "Blackhole chip, NoC 0 coordinates: MFMx T6 "
                  "roles", 26, th["title"], "bold", "start"),
             text(LEFT, 54, f"cell C2X2_EWP_HUB: {hubs} HUBs, {ewps} EWPs",
                  14, th["subtitle"], anchor="start")]

    # the legend, under the grid
    ly = TOP + PITCH * NOC_H + 24
    sw = []
    items = [("hub", "HUB: owns its grid sites, runs the cache exchange"),
             ("ewp", "EWP: runs physics on event windows from its cell's "
              "HUB")]
    for i, (kind, label) in enumerate(items):
        x = LEFT + 5 + i * 520
        sw.append(f'<rect x="{x}" y="{ly}" width="20" height="20" rx="3" '
                  f'fill="{th[kind][0]}" stroke="none"/>')
        sw.append(text(x + 30, ly + 11, label, 13, th["legend"],
                       anchor="start"))
    ny = ly + 30
    sw.append(f'<rect x="{LEFT + 5}" y="{ny}" width="34" height="20" '
              f'rx="6" fill="{th["cell_fill"]}" stroke="none"/>')
    sw.append(text(LEFT + 50, ny + 11, "2x2 cell" +
                   (" (x,y)" if coords else "") + ": 1 HUB + 3 EWPs", 13,
                   th["legend"], anchor="start"))

    # the LCF logo in the SE corner, and when this was made, small, SW
    lx = width - 30 - LOGO_PX
    sw.append(logo(lx, ly - 4))
    height = max(ny + 44, ly - 4 + LOGO_PX + 14)
    sw.append(text(LEFT - 50, height - 10,
                   "made " + time.strftime("%Y-%m-%d %H:%M %Z") +
                   " by scripts/figures/bh_t6_roles.py", 9, th["stamp"],
                   anchor="start"))

    return "\n".join(
        [f'<svg xmlns="http://www.w3.org/2000/svg" '
         f'xmlns:xlink="http://www.w3.org/1999/xlink" version="1.1" '
         f'width="{width}" height="{height}" '
         f'viewBox="0 0 {width} {height}">',
         f'<rect width="{width}" height="{height}" fill="{th["bg"]}"/>']
        + title + axes + body + sw + ["</svg>", ""]), hubs, ewps


def main():
    global SIZE
    ap = argparse.ArgumentParser(description="the Blackhole T6 roles SVG")
    ap.add_argument("--dark", action="store_true",
                    help="black background, gold text (for slides)")
    ap.add_argument("--split", choices=("fill", "dashed", "solid"),
                    default="fill",
                    help="a split cell over x = 8, 9: filled behind them "
                    "(default), or only its edges, dashed or solid")
    ap.add_argument("--cell-edges", action="store_true",
                    help="outline the cells (default: fill only)")
    ap.add_argument("--no-coords", dest="coords", action="store_false",
                    help="leave out each cell's x,y label")
    ap.add_argument("--tile", type=int, default=SIZE,
                    help=f"tile size in px, of a {PITCH} px pitch "
                    f"(default {SIZE})")
    ap.add_argument("out", nargs="?", help="the SVG to write")
    a = ap.parse_args()
    SIZE = a.tile
    name = "bh_t6_roles_dark.svg" if a.dark else "bh_t6_roles.svg"
    out = a.out or os.path.join(ROOT, "docs", "figures", name)
    svg, hubs, ewps = build(DARK if a.dark else LIGHT, a.split,
                            a.cell_edges, a.coords)
    if (hubs, ewps) != (35, 105):
        sys.exit(f"bh_t6_roles: {hubs} HUBs, {ewps} EWPs: not 35 and 105")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w") as f:
        f.write(svg)
    print(f"wrote {out}: {hubs} HUBs, {ewps} EWPs")


if __name__ == "__main__":
    main()
