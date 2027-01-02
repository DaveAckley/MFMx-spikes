# SPDX-License-Identifier: GPL-3.0-or-later
"""The settings command: every mfmxctl setting as the commands that set
it (Liv 2026-12-07), so the output can be pasted back in, or saved and
run with `source FILE` or -s FILE, to set them all again.

Each line is a real command.  What a command line set and the shell
cannot (--config, --layout, --mock, --listen ...) is shown as a comment;
so is what is a STATE of the run rather than a setting (the cycle's
position, a forced leader, holdat).  The order is the order to restore
in: settings applied at 'start' first (they are refused after it), then
the ones that may change any time, then the ones that need a booted
machine.

Each command module (cmd_*.py) owns its settings; add a new one here,
in settings_lines, when a command gains one (selftest `settings`
restores a whole set and compares)."""
import os
import time
from functools import partial


def settings_lines(ctx):
    m, sh, cyc, args = ctx.m, ctx.sh, ctx.cyc, ctx.args
    out = ["# mfmxctl settings "
           + time.strftime("%Y-%m-%d %H:%M:%S")
           + ": paste these lines, or `source` a file of them (mfmxctl -s "
           "FILE), to set them all again"]
    cl = [f"--config {args.config}"]
    for flag, val in (("--layout", args.layout), ("--listen", args.listen)):
        if val is not None:
            cl.append(f"{flag} {val}")
    if args.mock:
        cl.append("--mock")
    out.append("# from the command line, not settable here: " + " ".join(cl))

    out.append("# applied at 'start' (refused after it):")
    out.append(f"physics {m.physics}" if m.physics else "physics none")
    if m.decay is not None:
        out.append(f"decay {m.decay}")
    else:
        try:
            why = m.seeding_type()[1]
        except (OSError, ValueError) as e:
            why = str(e)
        out.append(f"# decay: not set; 'start' seeds {why}")
    out.append(f"autoseed {m.autoseed}")
    out.append(f"events {m.events}")
    out.append(f"elide {'on' if m.elide else 'off'}")
    out.append(f"ptrace {'on' if m.ptrace else 'off'}")
    out.append(f"policy {m.policy}")
    out.append(f"clock {m.clock_at_start}")

    out.append("# any time:")
    lo, hi = cyc.dwell
    out.append(f"dwell {lo:g}" + (f" {hi:g}" if hi != lo else ""))
    out.append(f"cycle repeat {'on' if cyc.repeat else 'off'}")
    out.append(f"cycle first {cyc.first_leader}")
    for name, secs in m.timeouts.items():
        out.append(f"bolt timeout {name} {secs:g}")
    out.append(f"bolt diagnose {'on' if m.diagnose else 'off'}")
    out.append(f"bolt dump {m.dump_on_timeout}")
    hb = m.hbmute.settings_line()
    out.append(hb if hb else "# hbmarks: every T6 file's HB marks on")
    z = m.zoom
    out.append(f"zoom {z.fixed:g}" if z.mode == "fixed" else f"zoom {z.mode}")
    out.append(f"zoom shrink {'on' if z.shrink else 'off'}")
    out.append(f"zoom inset {'on' if z.inset else 'off'}")
    out.append(f"grid edges {'on' if m.edges.on else 'off'}")
    out.append(f"notch {'on' if m.notch.on else 'off'}")
    out.append(f"notch hold {'on' if m.notch.hold else 'off'}")
    cen = m.census
    out.append(f"census {'on' if cen.on else 'off'}")
    out.append(f"census {'show' if cen.shown else 'hide'}")
    out.append(f"census sort {cen.sort} {cen.order}")
    out.append(f"census max {cen.max}")
    out.append(f"prints {'on' if m.prints_shown else 'off'}")
    out.append(f"overlay dim {m.overlay_dim}")
    zr = getattr(m.M, "zhdRestartEnabled", None)
    if zr is not None:
        out.append(f"zhd restart {'on' if zr() else 'off'}")
    ft = sh.ticks.get("frame")
    if ft is not None:
        out.append(f"feed {'on' if ft.enabled else 'off'}")
    for t in sh.ticks.values():
        if t.name == "frame":           # the feed's own tick: `feed` above
            continue
        out.append(f"tick {t.name} {'on' if t.enabled else 'off'}")
        out.append(f"tick {t.name} period {t.period:g}")

    out.append(f"colors {getattr(m, 'color_selector', 0)}")
    out.append("# after boot:")
    if m.inited and getattr(m, "qb", None) is not None:
        out.append(f"grid {'on' if m.qb.mDrawGrid else 'off'}")
        out.append(f"grid labels {'on' if m.qb.mGridLabels else 'off'}")
        from cmd_machine import grid_crosses_name
        out.append(f"grid crosses {grid_crosses_name(m.qb.mGridCross)}")
    else:
        out.append("# grid: not booted yet (QuietBox.mDrawGrid)")
        out.append("# grid labels: not booted yet (QuietBox.mGridLabels)")
        out.append("# grid crosses: not booted yet (QuietBox.mGridCross)")
    if cyc.auto is not None:
        (dlo, dhi), (rlo, rhi) = cyc.auto["delay"], cyc.auto["radius"]
        out.append(f"autonuke on {dlo:g} {dhi:g} {rlo} {rhi}")
    else:
        out.append("# autonuke: off")

    state = []
    if cyc.hold_at is not None:
        state.append(f"cycle holdat {cyc.hold_at[0]}"
                     + (f" {cyc.hold_at[1]}" if cyc.hold_at[1] else ""))
    if cyc.next_leader is not None:
        state.append(f"cycle leader {cyc.next_leader}")
    if state:
        out.append("# state of this run, not restored: " + "; ".join(state))
    return out


def c_settings(ctx, a):
    lines = settings_lines(ctx)
    if not a:
        return "\n".join(lines)
    path = a[0]
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")
    return (f"settings: {len([l for l in lines if not l.startswith('#')])} "
            f"written to {os.path.abspath(path)} (mfmxctl -s {path}, or "
            f"`source {path}`, sets them again)")


def register(ctx):
    ctx.sh.command("settings", partial(c_settings, ctx),
        "settings [FILE]: every setting, as the commands that set it (the "
        "start-time ones first); paste them back, or give FILE to write "
        "them there and `source FILE` (or -s FILE) to set them again",
        maxargs=1)
