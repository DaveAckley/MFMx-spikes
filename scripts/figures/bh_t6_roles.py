#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""bh_t6_roles.py -- an SVG of one Blackhole chip in NoC 0 coordinates
(17 x 12 tiles, x right, y down, as in Tenstorrent's tt-isa-documentation
NoC diagrams) showing which T6s run the HUB image and which the EWP
image under the C2X2_EWP_HUB cell, the 2x2 cells themselves, and the
ETH tiles this QuietBox's eth-seams use (Liv 2026-12-09).

Everything MFMx-specific is computed, not typed in:
  - the T6 array (14 x 10) from HubGeometry.py (DemoGlobal.h's mirror);
  - TLBI -> CT6 -> NoC0 as UxC.h does it (TLBI = 14 cy + cx; NoC0
    x = cx + 1, plus 2 more past x = 7; y = cy + 2);
  - the cell (2 x 2, HUB at (1,1)) as config/default10.dtoml's
    [cell.C2X2_EWP_HUB] says;
  - the seam links' ETH tiles as EthSeam.h's SEAM_LINKS_EW / _NS.
The non-T6 tiles (DRAM, PCIe, ARC, SEC, CPU, ETH row) are the
Blackhole's fixed floor plan, drawn plainly so the T6s stand out.

Plain Python, no packages.
  python3 bh_t6_roles.py [OUT.svg]   (default docs/figures/bh_t6_roles.svg)
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "srcs", "host", "python", "EWD"))
from HubGeometry import QUIETBOX_T6_WIDTH, QUIETBOX_T6_HEIGHT  # noqa: E402

NOC_W, NOC_H = 17, 12           # NoC 0 tile grid
CELL_W, CELL_H = 2, 2           # [cell.C2X2_EWP_HUB] size = [2,2]
HUB_AT = (1, 1)                 # image.1.1 = HUB
SEAM_EW = (6, 7, 10, 11)        # EthSeam.h SEAM_LINKS_EW (ETH NoC0 x)
SEAM_NS = (3, 4, 12, 13)        # EthSeam.h SEAM_LINKS_NS
ETH_Y = 1                       # ETH_NOC0_Y

# the fixed floor plan: (x, y) -> label for the non-T6, non-ETH tiles
FIXED = {(2, 0): "PCIe", (11, 0): "PCIe", (8, 0): "ARC", (8, 2): "SEC",
         (8, 3): "CPU", (8, 5): "CPU", (8, 7): "CPU", (8, 9): "CPU"}
DRAM_X = (0, 9)

PITCH, SIZE, R = 60, 50, 5      # tile pitch, tile size, corner radius
LEFT, TOP = 70, 92              # room for row labels; title + col labels
FONT = "DejaVu Sans, Helvetica, Arial, sans-serif"
INK = "#3b2a5c"                 # axes and labels
COL = {
    "hub": ("#f08a24", "#5a2d00"), "ewp": ("#fde7cc", "#7a4a12"),
    "eth": ("#e4eaf6", "#6b7a99"), "ew": ("#3f6fc6", "#ffffff"),
    "ns": ("#1f9a8a", "#ffffff"), "fixed": ("#f0f0f0", "#8a8a8a"),
    "empty": ("#ffffff", "#bbbbbb"),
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
    return LEFT + 5 + PITCH * x, TOP + 5 + PITCH * y


def text(x, y, s, size, fill, weight="normal", anchor="middle"):
    return (f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" '
            f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}" '
            f'dominant-baseline="middle">{s}</text>')


def tile(x, y, kind, lines, stroke="#555555"):
    fill, ink = COL[kind]
    px, py = tile_xy(x, y)
    out = [f'<rect x="{px}" y="{py}" width="{SIZE}" height="{SIZE}" '
           f'rx="{R}" ry="{R}" fill="{fill}" stroke="{stroke}" '
           f'stroke-width="1"/>']
    cx, cy = px + SIZE / 2, py + SIZE / 2
    if len(lines) == 1:
        out.append(text(cx, cy + 1, lines[0][0], lines[0][1], ink,
                        lines[0][2]))
    else:
        for i, (s, size, weight) in enumerate(lines):
            out.append(text(cx, cy + (i - 0.5) * 17 + 1, s, size, ink,
                            weight))
    return out


def build():
    body = []
    roles = {}
    for cy in range(QUIETBOX_T6_HEIGHT):
        for cx in range(QUIETBOX_T6_WIDTH):
            roles[noc0_of_ct6(cx, cy)] = (role_of_ct6(cx, cy),
                                          cy * QUIETBOX_T6_WIDTH + cx)
    hubs = sum(1 for r, _ in roles.values() if r == "hub")
    ewps = len(roles) - hubs

    # the cells, behind the tiles: one outline per 2x2 of CT6; a cell
    # whose columns land either side of NoC x = 8, 9 is drawn as two
    # halves joined by a dashed bridge
    pad = 4
    for cy0 in range(0, QUIETBOX_T6_HEIGHT, CELL_H):
        for cx0 in range(0, QUIETBOX_T6_WIDTH, CELL_W):
            xs = [noc0_of_ct6(cx0 + i, cy0)[0] for i in range(CELL_W)]
            y0 = noc0_of_ct6(cx0, cy0)[1]
            runs = [[xs[0]]]
            for x in xs[1:]:
                if x == runs[-1][-1] + 1:
                    runs[-1].append(x)
                else:
                    runs.append([x])
            boxes = []
            for run in runs:
                px, py = tile_xy(run[0], y0)
                w = PITCH * (len(run) - 1) + SIZE + 2 * pad
                h = PITCH * (CELL_H - 1) + SIZE + 2 * pad
                boxes.append((px - pad, py - pad, w, h))
                body.append(f'<rect x="{px - pad}" y="{py - pad}" '
                            f'width="{w}" height="{h}" rx="9" ry="9" '
                            f'fill="#fff6ea" stroke="#c46a12" '
                            f'stroke-width="2"/>')
            for (ax, ay, aw, ah), (bx, by, bw, bh) in zip(boxes, boxes[1:]):
                ym = ay + ah / 2
                body.append(f'<line x1="{ax + aw}" y1="{ym}" x2="{bx}" '
                            f'y2="{ym}" stroke="#c46a12" stroke-width="2" '
                            f'stroke-dasharray="6 5"/>')

    for y in range(NOC_H):
        for x in range(NOC_W):
            if (x, y) in roles:
                r, tlbi = roles[(x, y)]
                if r == "hub":
                    body += tile(x, y, "hub", [("HUB", 14, "bold"),
                                               (f"T{tlbi}", 11, "normal")],
                                 stroke="#5a2d00")
                else:
                    body += tile(x, y, "ewp", [("EWP", 12, "normal"),
                                               (f"T{tlbi}", 11, "normal")],
                                 stroke="#c98a4a")
            elif y == ETH_Y and x not in DRAM_X and x != 8:
                kind = "ew" if x in SEAM_EW else "ns" if x in SEAM_NS \
                    else "eth"
                sub = {"ew": "E/W", "ns": "N/S", "eth": ""}[kind]
                lines = [("ETH", 12, "bold" if sub else "normal")]
                if sub:
                    lines.append((sub, 11, "normal"))
                body += tile(x, y, kind, lines,
                             stroke="#555555" if sub else "#9aa6c0")
            elif x in DRAM_X:
                body += tile(x, y, "fixed", [("DRAM", 11, "normal")],
                             stroke="#b0b0b0")
            elif (x, y) in FIXED:
                body += tile(x, y, "fixed", [(FIXED[(x, y)], 12, "normal")],
                             stroke="#b0b0b0")
            else:
                body += tile(x, y, "empty", [("", 1, "normal")],
                             stroke="#d0d0d0")

    # axes, as in the TT diagrams: x along the top, y down the left
    gx0, gy0 = LEFT + 5, TOP + 5
    gx1, gy1 = gx0 + PITCH * NOC_W - 10, gy0 + PITCH * NOC_H - 10
    axes = [f'<path d="M {gx0} {TOP - 3} L {gx1 + 3} {TOP - 3}" '
            f'stroke="{INK}" stroke-width="3"/>',
            f'<path d="M {gx1 + 3} {TOP - 9} L {gx1 + 11} {TOP - 3} '
            f'L {gx1 + 3} {TOP + 3} Z" fill="{INK}"/>',
            f'<path d="M {LEFT - 3} {gy0} L {LEFT - 3} {gy1 + 3}" '
            f'stroke="{INK}" stroke-width="3"/>',
            f'<path d="M {LEFT - 9} {gy1 + 3} L {LEFT - 3} {gy1 + 11} '
            f'L {LEFT + 3} {gy1 + 3} Z" fill="{INK}"/>']
    for x in range(NOC_W):
        px, _ = tile_xy(x, 0)
        axes.append(text(px + SIZE / 2, TOP - 16, f"x={x}", 12, INK))
    for y in range(NOC_H):
        _, py = tile_xy(0, y)
        axes.append(text(LEFT - 12, py + SIZE / 2, f"y={y}", 12, INK,
                         anchor="end"))

    width = LEFT + PITCH * NOC_W + 30
    title = [text(LEFT, 26, "Blackhole chip, NoC 0 coordinates: MFMx T6 "
                  "roles", 20, "#222222", "bold", "start"),
             text(LEFT, 52, f"cell C2X2_EWP_HUB: {hubs} HUBs, {ewps} EWPs "
                  "(T = TLBI, the host's T6 index)", 14, "#444444",
                  anchor="start")]

    # the legend, under the grid
    ly = TOP + PITCH * NOC_H + 24
    sw = []
    items = [("hub", "HUB: owns its grid sites, runs the cache exchange"),
             ("ewp", "EWP: runs physics on event windows from its cell's "
              "HUB"),
             ("ew", "ETH, E/W seam link (cards 0-1, 2-3)"),
             ("ns", "ETH, N/S seam link (cards 0-2, 1-3)")]
    for i, (kind, label) in enumerate(items):
        col, row = i % 2, i // 2
        x = LEFT + 5 + col * 520
        y = ly + row * 30
        fill, _ = COL[kind]
        sw.append(f'<rect x="{x}" y="{y}" width="20" height="20" rx="3" '
                  f'fill="{fill}" stroke="#555555"/>')
        sw.append(text(x + 30, y + 11, label, 13, "#333333",
                       anchor="start"))
    ny = ly + 2 * 30 + 6
    sw.append(f'<rect x="{LEFT + 5}" y="{ny}" width="34" height="20" '
              f'rx="6" fill="#fff6ea" stroke="#c46a12" stroke-width="2"/>')
    sw.append(text(LEFT + 50, ny + 11, "a 2x2 cell: one HUB at its (1,1), "
                   "three EWPs; dashed: a cell split by the ARC/CPU and "
                   "DRAM columns", 13, "#333333", anchor="start"))
    height = ny + 44

    return "\n".join(
        [f'<svg xmlns="http://www.w3.org/2000/svg" version="1.1" '
         f'width="{width}" height="{height}" '
         f'viewBox="0 0 {width} {height}">',
         f'<rect width="{width}" height="{height}" fill="white"/>']
        + title + axes + body + sw + ["</svg>", ""]), hubs, ewps


def main():
    out = (sys.argv[1] if len(sys.argv) > 1 else
           os.path.join(ROOT, "docs", "figures", "bh_t6_roles.svg"))
    svg, hubs, ewps = build()
    if (hubs, ewps) != (35, 105):
        sys.exit(f"bh_t6_roles: {hubs} HUBs, {ewps} EWPs: not 35 and 105")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w") as f:
        f.write(svg)
    print(f"wrote {out}: {hubs} HUBs, {ewps} EWPs")


if __name__ == "__main__":
    main()
