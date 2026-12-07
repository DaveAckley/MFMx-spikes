# SPDX-License-Identifier: GPL-3.0-or-later
"""Bolt commands: shoot, bolt, waitbolt, hbmarks.

Each command is a module-level function taking (ctx, args); register(ctx)
adds them to the shell.  ctx is the cmdutil.Ctx built by mfmxctl.main."""
import time
from functools import partial

from shell import AbbrevError
from cmdutil import kw, need

DUMP_MODES = ("off", "lamers", "chip")
USAGE = ("usage: bolt [hist | timeout CMD SECS | diagnose on|off"
         " | dump off|lamers|chip]")


def c_shoot(ctx, a):
    m = ctx.m
    if not a:
        return ("usage: shoot CMD [int args...]\ncommands: "
                + ", ".join(m.cmd_names() if m.inited else ["(boot first)"]))
    bolt = a[0].upper()
    if m.inited:
        try:
            bolt = kw(bolt, [n.lower() for n in m.cmd_names()], "bolt command").upper()
        except AbbrevError as e:
            if not str(e).startswith("ambiguous"):
                pass            # unknown: m.fire explains and lists the real names
            else:
                raise
    bargs = [int(x, 0) for x in a[1:]]
    if bolt == "NEW_LEADER":      # always 5 words: words persist from bolt to
        bargs += [0] * (5 - len(bargs))   # bolt on the device, a stale blast must not fire
    b = m.fire(bolt, bargs)
    return (f"fired bolt #{b.seq} {b.cmd} nonce={b.nonce}; "
            f"timeout {b.timeout:g}s (result is reported when it completes)"
            if m.async_api else None)


def c_bolt(ctx, a):
    m, sh = ctx.m, ctx.sh
    if not a:
        return m.bolt.describe(time.monotonic()) if m.bolt else "no bolt yet"
    a = [sh.resolve(a[0], ("hist", "timeout", "diagnose", "dump"),
                    "bolt subcommand")] + a[1:]
    if a[0] == "hist":
        now = time.monotonic()
        return "\n".join(b.describe(now) for b in m.bolt_history) or "none"
    if a[0] == "timeout":
        need(a, 3, "bolt timeout CMD SECS")
        m.timeouts[a[1].upper()] = float(a[2])
        return f"{a[1].upper()} timeout {float(a[2]):g}s"
    if a[0] == "diagnose":
        need(a, 2, "bolt diagnose on|off")
        m.diagnose = kw(a[1], ("on", "off"), "bolt diagnose") == "on"
        return f"diagnose-on-timeout {m.diagnose}"
    if a[0] == "dump":
        need(a, 2, "bolt dump off|lamers|chip")
        m.dump_on_timeout = kw(a[1], DUMP_MODES, "bolt dump")
        return f"dump-on-timeout {m.dump_on_timeout}"
    raise ValueError(USAGE)


def c_waitbolt(ctx, a):
    """Run ticks until the pending bolt settles (for command files)."""
    m, sh = ctx.m, ctx.sh
    b = m.bolt
    if b is None:
        return "no bolt yet"
    cap = float(a[0]) if a else b.timeout + 5.0
    end = time.monotonic() + cap
    while b.state == "pending" and time.monotonic() < end:
        sh.run_for(0.1)
    return b.describe(time.monotonic())


HB_USAGE = ("usage: hbmarks [on|off all|FILE...]  (FILE: a T6 source by "
            "name, path ending or id: InterHub.cpp, hub/src/LiveB.cpp, 42)")


def c_hbmarks(ctx, a):
    """The HB mark mute table (hbmute.py): which T6 source files' HB
    marks are dropped on the tiles.  It rides HOLD_AT_BIRTH (so it holds
    through init) and RUN_EVENTS."""
    m, sh = ctx.m, ctx.sh
    hb = m.hbmute
    if not a:
        return hb.report()
    sub = sh.resolve(a[0], ("on", "off"), "hbmarks subcommand")
    rest = a[1:]
    if not rest:
        raise ValueError(HB_USAGE)
    if rest == ["all"]:                  # a value: exact, never abbreviated
        ids = set(hb.files().values())
        if not ids:
            hb.resolve("all")            # raises: no T6 file table
    else:
        ids = {hb.resolve(w) for w in rest}
    if sub == "off":
        hb.muted |= ids
    else:
        hb.muted -= ids
    when = ("the next RUN_EVENTS" if getattr(m, "events_running", None)
            else "HOLD_AT_BIRTH at 'start'")
    return f"{hb.report()} (the tiles get it with {when})"


def register(ctx):
    sh = ctx.sh
    sh.command("shoot", partial(c_shoot, ctx),
        "shoot CMD [ARGS]: fire a PHASER bolt (async; completion is reported)")
    sh.command("bolt", partial(c_bolt, ctx),
        "bolt [hist | timeout CMD SECS | diagnose on|off | dump off|lamers|chip]:"
        " bolt state and policy (dump: dumpl1 on a timeout; default chip ="
        " every tile of a chip with lamers)")
    sh.command("waitbolt", partial(c_waitbolt, ctx),
               "waitbolt [SECS]: let ticks run until the pending bolt settles (default: its timeout + 5s)")
    sh.command("hbmarks", partial(c_hbmarks, ctx),
        "hbmarks [on|off all|FILE...]: which T6 source files' HB marks the "
        "tiles drop (a 256-bit table riding HOLD_AT_BIRTH, so it holds "
        "through init, and RUN_EVENTS); FILE: name, path ending or file "
        "id; bare: what is muted")
    # the most arguments each takes (Shell.set_maxargs)
    sh.set_maxargs({"shoot": None,      # CMD and its int args
                    "bolt": 3,          # bolt timeout CMD SECS
                    "waitbolt": 1,
                    "hbmarks": None})   # on|off and any number of files
