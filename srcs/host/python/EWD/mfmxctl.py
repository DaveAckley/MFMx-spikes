#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""mfmxctl -- command-line controller for the MFMx Blackhole machine.

Replaces the old Textual app (removed; see git history).  One Python thread: a select() loop
reads commands from stdin and runs periodic ticks (slowscan monitoring, bolt
completion polling, optional RTMP frames) in between.  Works in a terminal,
under emacs (M-x shell / M-x pdb), or with piped input.

  mfmxctl.py --mock --boot        # no hardware: use the mock MFMx module
  mfmxctl.py --boot --rtmp        # real machine, with the RTMP video feed
  mfmxctl.py --boot -s run.cmd    # then run the commands in run.cmd as if typed
  mfmxctl.py --boot --listen 8642 # also take commands over HTTP (netctl.py):
                                  #   curl -s -d 'zhd' http://127.0.0.1:8642/cmd

Type 'help' at the prompt.  Typical session:
  boot ; start ; shoot HOLD_AT_BIRTH 0 ; status ; shoot NEW_LEADER 2 1 ; ...
"""
import argparse
import atexit
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TT_SMI_DEFAULT = "/opt/tenstorrent/pipx/bin/tt-smi"


def _git_version(where=HERE):
    """Return a brief git status string for the startup banner ("HASH
    SUBJECT", + " [dirty]"), or '' on failure."""
    try:
        log = subprocess.check_output(
            ["git", "-C", where, "log", "-1", "--format=%h %s"],
            stderr=subprocess.DEVNULL, text=True).strip()
        dirty = subprocess.call(
            ["git", "-C", where, "diff", "--quiet", "HEAD"],
            stderr=subprocess.DEVNULL)
        return log + (" [dirty]" if dirty else "")
    except Exception:
        return ""


def _xulam_lines(module):
    """The banner's XULAM lines (Liv 2026-12-19: every run says which
    XULAM it used).  'XULAM built:' is what the build compiled the EWP
    image and phys with: BuildInfo.py beside the MFMx module, written at
    build time (cmake/WriteBuildInfo.cmake; MFMX_BUILDINFO, if set,
    wins: the selftest).  'XULAM checkout now:' follows when the XULAM
    checkout has moved since (a fetch without a rebuild), or when the
    build left no BuildInfo.py (one from before 2026-12-19)."""
    built, xdir = None, None
    path = os.environ.get("MFMX_BUILDINFO") or os.path.join(
        os.path.dirname(getattr(module, "__file__", "") or ""),
        "BuildInfo.py")
    if os.path.isfile(path):
        scope = {}
        try:
            with open(path) as f:
                exec(compile(f.read(), path, "exec"), scope)
            built, xdir = scope.get("XULAM"), scope.get("XULAM_DIR")
        except Exception:
            pass
    if not xdir:
        xdir = os.environ.get("XULAM_DIR") or os.path.normpath(
            os.path.join(HERE, "..", "..", "..", "..", "..", "XULAM"))
    now = _git_version(xdir) if os.path.isdir(xdir) else ""
    if built:
        lines = [f"XULAM built: {built}"]
        if now and now != built:
            lines.append(f"XULAM checkout now: {now} (NOT what this "
                         "build compiled: rebuild to run it)")
    else:
        lines = ["XULAM built: unknown (no BuildInfo.py beside the MFMx "
                 "module: a build from before 2026-12-19)"]
        if now:
            lines.append(f"XULAM checkout now: {now}")
    return lines


class Queued(argparse.Action):
    """-s FILE and -c CMD: appended to their own list and, in the order
    given, to args.queue as (kind, value), the script mfmxctl runs.  A
    -c value may hold several commands separated by ';': the shell
    splits every line that way (shell.split_commands)."""

    def __call__(self, parser, ns, value, option_string=None):
        getattr(ns, self.dest).append(value)
        if getattr(ns, "queue", None) is None:
            ns.queue = []
        ns.queue.append((self.dest, value))


def parse_args(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--config", default="config/default10.dtoml",
                    help="dtoml config, searched in . then next to this "
                         "script (default: all four cards, seam4, 2x2 cells; "
                         "config/nu1012.dtoml has the smaller layouts)")
    ap.add_argument("--layout", default=None, metavar="NAME",
                    help="use this [layout.NAME] instead of the config's "
                         "activeLayout (the default config has only seam4)")
    ap.add_argument("--physics", default="default", metavar="PHYS",
                    help="load this phys (NAME.phys in the bindirs, where "
                         "the cross build puts it, or a path) into every "
                         "image whose "
                         "config says physics = true; default: default "
                         "(physics/phys/default: BFB1 BFB4 DReg Res); none: "
                         "their compiled-in bfb (also the 'physics' "
                         "command)")
    ap.add_argument("--mock", action="store_true",
                    help="use mock/mfmx instead of the real MFMx module (no hardware)")
    ap.add_argument("--clock", choices=("busy", "idle"), default=None,
                    help="AI clock for the run, set at 'start': busy (the "
                         "default since 2026-12-06: firmware fmax, 1350 on "
                         "the QB) or idle (800); also `clock busy|idle` "
                         "before 'start'.  --mock defaults to idle")
    ap.add_argument("--boot", action="store_true",
                    help="configure, reset chips, and init QuietBox at startup")
    ap.add_argument("--rtmp", action="store_true", help="enable the RTMP video feed")
    ap.add_argument("--no-chip-reset", action="store_true", help="skip 'tt-smi -r' during boot")
    ap.add_argument("--tt-smi", default=TT_SMI_DEFAULT)
    ap.add_argument("--decay", default=None, metavar="TYPE",
                    help="start decay type: a number, or a symbol or element "
                         "name of the phys (also the 'decay' command)")
    ap.add_argument("--events", default="shortcut",
                    help="AER mode: shortcut (default; empty draws are free events) or "
                         "honest (every drawn center is shipped)")
    ap.add_argument("--elide", action=argparse.BooleanOptionalAction,
                    default=True,
                    help="keep the cache bands shared by consecutive corners instead of "
                         "saving and reloading them (four corners only; on by "
                         "default since 2026-12-07; also `elide on|off`)")
    ap.add_argument("--policy", default="fourcorners",
                    help="cache policy: fourcorners (default), supercell, "
                         "ewsnap (EW lattice, branch diagonal-tiles) or "
                         "bigsnap (radius-10 tiles; was ewsnap10)")
    ap.add_argument("--link-wait", type=float, default=6.0,
                    help="boot preflight: seconds to wait for every declared "
                         "eth-seam link to report Up after a chip reset")
    ap.add_argument("--link-resets", type=int, default=10,
                    help="boot preflight: extra 'tt-smi -r' tries if links "
                         "are still not Up (0 = wait only)")
    ap.add_argument("--link-linger", type=float, default=0.0,
                    help="boot preflight experiment: extra seconds every round keeps "
                         "polling (a round that comes Up late is accepted and "
                         "reported as LATE); 0 = off")
    ap.add_argument("--t6s-per-chip", type=int, default=140)
    ap.add_argument("--slowscan-period", type=float, default=2.0,
                    help="seconds between slowscans when they run; 0 turns "
                         "the tick off")
    ap.add_argument("--slowscan", action=argparse.BooleanOptionalAction,
                    default=False,
                    help="periodic slowscans from the start (debugging: they "
                         "read every hub's hostblock, starving the frame tick "
                         "and slowing every bolt to seconds).  Off by default "
                         "since 2026-12-07; a bolt timeout turns them on, and "
                         "`tick slowscan on` and 'scan' work any time")
    ap.add_argument("--slowscan-gap", type=float, default=0.2,
                    help="sleep before each chip's scan (the old Textual app used 0.2)")
    ap.add_argument("--dwell", type=float, nargs="+", default=[2.0, 4.0],
                    metavar="SECS",
                    help="SuperCycle dwell after RUN_EVENTS: SECS, or LO HI for "
                         "a random range (default 2 4 since 2026-12-07; also "
                         "the `dwell` command)")
    ap.add_argument("--first-leader", type=int, default=2,
                    help="leader for the first NEW_LEADER (old C++ debug default: 2)")
    ap.add_argument("-s", "--script", action=Queued, default=[], metavar="FILE",
                    help="run the commands in FILE as if typed at the prompt (after --boot); "
                         "may be repeated; then continue with stdin")
    ap.add_argument("-c", "--command", action=Queued, default=[],
                    metavar="CMD",
                    help="run CMD as if typed at the prompt (after --boot), "
                         "e.g. -c 'physics dreg' -c start -c 'cycle start', "
                         "or several in one: -c 'start; wait 45; cycle "
                         "start' (';' outside quotes splits, as on any "
                         "command line); "
                         "may be repeated; -s files and -c commands run in "
                         "the order given, as one script (--script-exit, "
                         "--abort-on-error)")
    ap.add_argument("--abort-on-error", action="store_true",
                    help="a command-file line that fails (error, unknown "
                         "command) ends the run with exit status 1 after an "
                         "orderly shutdown, and a failed --boot skips the "
                         "script (typed lines never abort)")
    ap.add_argument("--script-exit", action="store_true",
                    help="quit (orderly, like 'quit') when the -s files and "
                         "-c commands are used up, instead of continuing "
                         "with stdin")
    ap.add_argument("--listen", type=int, default=None, metavar="PORT",
                    help="also take commands over HTTP on PORT (POST /cmd, "
                         "GET /state; see netctl.py); 0 picks a free port")
    ap.add_argument("--listen-host", default="127.0.0.1", metavar="ADDR",
                    help="address to listen on (non-loopback needs a token)")
    ap.add_argument("--listen-token", default=os.environ.get("MFMX_LISTEN_TOKEN"),
                    metavar="TOKEN", help="require 'Authorization: Bearer TOKEN' "
                    "(default: $MFMX_LISTEN_TOKEN)")
    ap.add_argument("--listen-allow", default=None, metavar="CMD,CMD|all",
                    help="commands a network client may run (default: "
                         "netctl.ALLOW_DEFAULT, nothing that boots, stops, "
                         "quits or waits)")
    ap.add_argument("--log-prefix", default="mfmxctl")
    ap.add_argument("--verbose", action="store_true")
    return ap.parse_args(argv)


def setup_paths(args):
    """Mock mode puts mock/ FIRST (so 'from mfmx import MFMx' finds the mock)
    and the tomlikey shim LAST (a real tomlikey wins)."""
    extra_bindirs = []
    if args.mock:
        sys.path.insert(0, os.path.join(HERE, "mock"))
        sys.path.append(os.path.join(HERE, "mock", "shims"))
        d = tempfile.mkdtemp(prefix="mfmxctl-mockbin-")
        atexit.register(shutil.rmtree, d, True)
        for n in ("ewp.bin", "hub.bin", "e1fwd16.bin"):
            with open(os.path.join(d, n), "wb") as f:
                f.write(bytes(range(64)))
        # real phys .phys files (XULAM's xulam, each phys's build.args,
        # as physics/physics.cmake does), so `physics NAME` works under
        # --mock as on the QB (where the cross build writes them)
        import subprocess
        root = os.path.join(HERE, "..", "..", "..", "..")
        physics = os.path.join(root, "physics")
        xulam = os.environ.get("XULAM_DIR") or os.path.join(root, "..",
                                                             "XULAM")
        env = {**os.environ, "PYTHONPATH": os.path.join(xulam, "src"),
               "PYTHONDONTWRITEBYTECODE": "1"}
        # all four at once (startup time: the selftest's tty checks)
        procs = [subprocess.Popen([sys.executable, "-m", "xulamc",
                                   "@build.args", "-o",
                                   os.path.join(d, "physics", name),
                                   "--phys-dir", d],
                                  cwd=os.path.join(physics, "phys", name),
                                  env=env, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
                 for name in ("bfb", "dreg", "mix", "default")]
        for p in procs:
            p.wait()
        extra_bindirs.append(d)
    sys.path.insert(0, HERE)
    return extra_bindirs


def add_ticks(sh, m, cyc, args):
    """The periodic ticks that run between commands."""
    # 5 ms (was 0.2 and 0.1): the consensus time is only as fine as the tick
    # that notices it, so 0.1 s ticks made every fast bolt read "0.1 s".  Both
    # ticks return at once when nothing is pending.
    sh.add_tick("bolts", 0.005, m.tick_bolts, True,
                "poll the pending bolt's acks")
    sh.add_tick("cycle", 0.005, cyc.tick, True,
                "advance the SuperCycle state machine")
    noscan = not args.slowscan or args.slowscan_period <= 0
    scan_tick = sh.add_tick("slowscan",
                            args.slowscan_period
                            if args.slowscan_period > 0 else 2.0,
                            m.tick_slowscan, not noscan,
                            "hostblock log monitoring (no-op until booted)")

    def start_scan_ticks():
        """After a bolt timeout: turn the slowscan tick on if it was off.
        True only when this call changed it."""
        if scan_tick.enabled:
            return False
        scan_tick.enabled = True
        scan_tick.due = sh.clock()
        return True
    m.start_scan_ticks = start_scan_ticks
    sh.add_tick("zhd", 1.0, m.tick_zhd, True,
                "say/log when the set of desynced report streams changes")
    sh.add_tick("prints", 1.0, m.tick_prints, True,
                "what the phys prints, on the console (`prints on|off`)")
    sh.add_tick("frame", 1 / 5.1, m.tick_frame, m.feed is not None,
                "graphics frame to the feed")
    from machine_clock import SENSOR_SECS, SENSOR_AFTER_START
    sh.add_tick("sensors", SENSOR_SECS, m.tick_sensors, True,
                "every card's AI clock, temp, power, VCORE (sysfs) to "
                "misc/*-SENSORS.mfmk")
    sh.add_tick("sensors30", 1.0, m.tick_sensors_due, True,
                f"one more sensors sample {SENSOR_AFTER_START:.0f} s after "
                "'start' (cycles on a still empty grid)")


def stop_feed(sh, m):
    """End the video stream before the run summary, so viewers do not
    watch NO DATA while it runs (20261212-164059: 30+ min).  Never fails
    the shutdown."""
    stop = getattr(getattr(m, "feed", None), "stop", None)
    if not callable(stop):
        return
    try:
        sh.say(stop())
    except Exception as e:
        sh.say(f"feed stop failed: {type(e).__name__}: {e}")


def write_run_summary(sh, m, t_start):
    """Leave runsum.txt and send-<RUNDIR>.tgz (a few hundred KB) in the run directory,
    so only that need be copied off the machine.  Never fails the shutdown."""
    try:
        import runsum
        cmd = " ".join(["python", "mfmxctl.py"] + sys.argv[1:])
        sh.say(runsum.write_bundle(m.simDir, list(sh.transcript), cmdline=cmd,
                                   elapsed=time.monotonic() - t_start))
    except Exception as e:
        sh.say(f"run summary failed: {type(e).__name__}: {e}")


def main(argv=None):
    t_start = time.monotonic()
    args = parse_args(argv)
    bad = [f for f in args.script if not os.path.isfile(f)]
    if bad:
        sys.exit(f"mfmxctl: command file not found: {', '.join(bad)}")
    extra_bindirs = setup_paths(args)

    # These are existing repo files, NOT part of the mfmxctl overlay.
    missing = [p for p in ("Config.py", args.config)
               if not (os.path.isfile(os.path.join(HERE, p)) or os.path.isfile(p))]
    if missing:
        sys.exit(f"mfmxctl: missing {', '.join(missing)}.\n"
                 f"  This directory ({HERE}) must be srcs/host/python/EWD of the MFMx-spikes\n"
                 "  checkout (Config.py, config/*.dtoml and RTMPFeed13.py live there);\n"
                 "  copy the mfmxctl files over a checkout, or copy those files in here.")

    from mfmx import MFMx          # real module, or the mock (see setup_paths)
    import Config
    from machine import Machine, NullFeed
    from shell import Shell
    from sequencer import SuperCycle
    from cmdutil import Ctx
    import cmd_machine, cmd_bolts, cmd_cycle, cmd_view, cmd_mock, cmd_settings

    sh = Shell(prompt="mfmx> ")
    _ver = _git_version()
    if _ver:
        sh.say(f"mfmxctl HEAD: {_ver}")
    for line in _xulam_lines(MFMx):     # beside it, as FileIDs.py
        sh.say(line)
    cfg = Config.Config(os.path.join(HERE, "mfmxctl.py"), args.config)
    m = Machine(MFMx, cfg, sh.say, script_dir=HERE, logprefix=args.log_prefix,
                t6s_per_chip=args.t6s_per_chip, verbose=args.verbose,
                decay=args.decay, tt_smi=args.tt_smi,
                policy=args.policy, events=args.events, elide=args.elide,
                # --mock skips the real reset unless a fake --tt-smi is given
                # (the selftests use /bin/true to exercise the preflight)
                reset_chips=not (args.no_chip_reset or
                                 (args.mock and args.tt_smi == TT_SMI_DEFAULT)),
                extra_bindirs=extra_bindirs, slowscan_gap=args.slowscan_gap,
                layout=args.layout, link_wait=args.link_wait,
                link_resets=args.link_resets,
                link_linger=args.link_linger,
                # `--physics none`, as `physics none`: the compiled-in one
                physics=None if args.physics == "none" else args.physics)
    sh.on_trouble = m.trouble            # exceptions -> TROUBLE records
    m.clock_mock = args.mock             # `clock` drives arcclk --mock
    # busy at 'start' unless told otherwise (Liv 2026-12-06); the mock
    # scenarios stay idle unless they ask, so they need not build arcclk
    m.clock_at_start = args.clock or ("idle" if args.mock else "busy")
    dw = args.dwell if len(args.dwell) > 1 else args.dwell * 2
    cyc = SuperCycle(m, sh.say, dwell=tuple(dw[:2]), first_leader=args.first_leader)
    m.scy_fn = lambda: cyc.scy          # the stream's LIVE line shows it
    # `notch hold on`: a notch pauses the cycle with the hubs out of events
    m.notch_hold_fn = lambda: cyc.set_hold_at("RUN_EVENTS")
    state = {"close": False}
    mock = getattr(MFMx, "_mock", None)

    if args.rtmp:
        from RTMPFeed13 import RTMPFeed     # needs cv2/PIL/ffmpeg; real mode only
        m.feed = RTMPFeed(m, "ewd")
    elif args.mock:
        m.feed = NullFeed()

    # ---- commands (cmd_*.py: functions taking (ctx, args)) -----------------------
    ctx = Ctx(sh=sh, m=m, cyc=cyc, args=args, MFMx=MFMx, mock=mock, state=state)
    for mod in (cmd_machine, cmd_bolts, cmd_cycle, cmd_view, cmd_mock,
                cmd_settings):
        mod.register(ctx)
    if sh.undeclared():                 # a command module's bug: say so now
        sys.exit("mfmxctl: commands with no maxargs (Shell.set_maxargs): "
                 + ", ".join(sh.undeclared()))
    add_ticks(sh, m, cyc, args)
    listener = None
    if args.listen is not None:
        import netctl

        def net_state():
            st = {"uptime": round(time.monotonic() - t_start, 1),
                  "booted": bool(m.inited), "events": m.events,
                  "policy": m.policy, "decay": m.decay,
                  "autoseed": m.autoseed_report(),
                  "cycle": cyc.state(), "scy": cyc.scy, "leader": cyc.leader,
                  "run": os.path.basename(str(m.simDir).rstrip("/"))}
            if m.liveaer is not None:
                m.liveaer.update()
                st["aer"] = m.liveaer.status_text(m.aer_label(),
                                                  m.total_hubs())   # as in status
            return st

        allow = netctl.ALLOW_DEFAULT
        if args.listen_allow:
            allow = None if args.listen_allow == "all" else \
                [w.strip() for w in args.listen_allow.split(",") if w.strip()]
        try:
            listener = netctl.Listener(sh, args.listen, host=args.listen_host,
                                       token=args.listen_token, allow=allow,
                                       state_fn=net_state)
        except (OSError, ValueError) as e:
            sys.exit(f"mfmxctl: --listen: {e}")
        sh.add_listener(listener)
        sh.say(listener.describe())

    # SIGTERM/SIGHUP take the same orderly exit path as 'quit'
    for s in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(s, lambda sig, frm: sys.exit(128 + sig))

    try:
        if args.boot:
            try:
                sh.say(m.boot())
            except Exception as e:
                sh.say(f"boot failed: {type(e).__name__}: {e}")
                if args.abort_on_error:
                    sh.say("script skipped (--abort-on-error)")
                    sh.aborted = True
        sh.script_exit = args.script_exit
        sh.abort_on_error = args.abort_on_error
        if not sh.aborted:
            # -s files and -c commands, in the order given, as one script
            for kind, v in getattr(args, "queue", None) or []:
                if kind == "script":
                    sh.load_script(v)
                else:
                    sh.queue_line(v)
            sh.run()
    finally:
        if listener is not None:
            listener.close()
        sh.say("shutting down...")
        sh.say(m.shutdown(close=state["close"]) or "nothing to shut down")
        stop_feed(sh, m)
        write_run_summary(sh, m, t_start)
    return 1 if sh.aborted else 0


if __name__ == "__main__":
    sys.exit(main())
