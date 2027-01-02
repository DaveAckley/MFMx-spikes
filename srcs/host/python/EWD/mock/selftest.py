#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Scenario tests for mfmxctl against the mock MFMx.  No hardware needed.

    python3 mock/selftest.py          # from srcs/host/python/EWD
    python3 mock/selftest.py NAME..   # just those scenarios, in this process
    python3 mock/selftest.py -j 4     # at most 4 scenarios at once
    python3 mock/selftest.py --serial # the old way: one process, in order

By default every scenario runs in its OWN child process (`selftest.py NAME`),
up to -j at once (default 8): about 10 min serial, ~2 min parallel.  Their
output is printed in scenario order once all are done.  A child process also
keeps each scenario's os.environ changes to itself.

Each scenario pipes commands into 'mfmxctl.py --mock' (so the real select loop,
tick scheduler, signal handling and teardown are exercised) and checks the
transcript.  Prints PASS/FAIL per check; exit status is nonzero on any FAIL.
"""
import io
import os
import re
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EWD = os.path.dirname(HERE)
CTL = os.path.join(EWD, "mfmxctl.py")
# The scenarios were written for one card (nu1012.dtoml's ewpandhub, the
# default config until 2026-12-07); they keep it.  A --config given
# later on the command line wins; scenario_defaults runs the real default.
MOCK = ("--mock", "--config", "config/nu1012.dtoml")
fails = []


def check(name, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + name + (f"   [{detail}]" if (detail and not cond) else ""))
    if not cond:
        fails.append(name)


# Bolts go as on the QB (firePHASER + onPhases, the only API since
# 2026-12-11): 'start' fires HOLD_AT_BIRTH before releasing the T6s and
# settles it there (machine_boot.start), so it is not in 'bolt hist' and
# the cycle begins at NEW_LEADER.


def run(script, extra_args=(), timeout=90, env_extra=None, cwd=None):
    env = dict(os.environ, MFMX_MOCK_SIMDIR=tempfile.mkdtemp(prefix="selftest-"),
               **(env_extra or {}))
    p = subprocess.run([sys.executable, CTL, *MOCK, *extra_args], input=script,
                       capture_output=True, text=True, timeout=timeout, env=env,
                       cwd=cwd)
    return p.returncode, untimed(p.stdout + p.stderr)


def untimed(out):
    """out without the time since launch that starts every prompt
    (scenario_prompt_time checks that), so checks can match prompts."""
    return re.sub(r"(?m)^(\d+d )?[\d:]+s? (?=mfmx(-waiting [^>\n]*)?> )", "",
                  out)


FAST = ("mock delay HOLD_AT_BIRTH 0.05 0.2\nmock delay NEW_LEADER 0.05 0.3\n"
        "mock delay RUN_EVENTS 0.01 0.05\n")


def run_script(cmds, **kw):
    """Run cmds from a command file (-s), stdin empty: commands typed on stdin
    are executed DURING 'cycle waitpause' (so quit works), which would reorder
    a piped script."""
    d = tempfile.mkdtemp(prefix="selftest-cmd-")
    f = os.path.join(d, "t.cmd")
    with open(f, "w") as fh:
        fh.write("start\n" + cmds)
    return run("", extra_args=("--boot", "-s", f, "--script-exit"), **kw)


def scenario_normal_cycle():
    rc, out = run("boot\nstart\n" + FAST +
                  "shoot HOLD_AT_BIRTH 0\nwait 0.8\n"
                  "shoot NEW_LEADER 2 1\nwait 0.8\n"
                  "shoot RUN_EVENTS 3\nwait 0.5\nstatus\nbolt hist\nquit\n")
    check("normal: exit 0", rc == 0, f"rc={rc}")
    for cmd in ("HOLD_AT_BIRTH(0)", "NEW_LEADER(2,1,0,0,0)", "RUN_EVENTS(3)"):
        check(f"normal: {cmd} reaches CONSENSUS", f"{cmd} CONSENSUS" in out, out[-600:])
    check("normal: orderly teardown", "stop events: bh0 -> HAS_T6_CODE_RUNNING" in out
          and "quietbox shutdown: ok" in out)
    check("normal: firePHASER bolt API said",
          "non-blocking firePHASER: start() will pre-settle" in out, out[:800])
    # 'start' says each step as it happens (Liv 2026-12-07: its report
    # came all at once at the end, after the hubs' init lines), so the
    # deploy and seeding lines come BEFORE the HOLD_AT_BIRTH firing,
    # which was always said live
    fire = out.find("start: firing HOLD_AT_BIRTH")
    check("normal: start says each step as it happens",
          0 < out.find("seeding type:") < out.find("bh0 -> HAS_T6_CODE_DEPLOYED")
          < fire and out.find("HOLD_AT_BIRTH ack wait") > fire,
          out[:1500])


def scenario_lamers_timeout():
    rc, out = run("boot\nstart\n" + FAST + "mock lamers 0 12 77 78 79\n"
                  "bolt timeout RUN_EVENTS 1\nshoot RUN_EVENTS 0\nwait 1.6\nstatus\nquit\n",
                  extra_args=("--slowscan",))
    check("lamers: bolt TIMEOUT reported", "RUN_EVENTS(0) TIMEOUT" in out, out[-800:])
    check("lamers: lamer TLBIs listed compactly", "lamers 12,77-79" in out, out[-800:])
    check("lamers: auto-diagnosis ran a slowscan", "diagnosing: slowscan" in out)
    check("lamers: exit 0", rc == 0)
    check("lamers: slowscan already on, tick not re-announced",
          "slowscan tick turned ON" not in out, out[-800:])
    # off (the default since 2026-12-07): a timeout must turn it on
    rc, out = run("boot\nstart\n" + FAST + "mock lamers 0 12 77\n"
                  "bolt timeout RUN_EVENTS 1\nshoot RUN_EVENTS 0\nwait 1.6\ntick slowscan\nquit\n")
    check("lamers: timeout turns the slowscan tick ON",
          "slowscan tick turned ON" in out and "slowscan: on every" in out, out[-800:])


def scenario_bolt_dump():
    # default 'chip': a timeout dumps every tile of each chip with lamers
    rc, out = run("boot\nstart\n" + FAST + "mock lamers 0 12 77 78 79\n"
                  "bolt timeout RUN_EVENTS 1\nshoot RUN_EVENTS 0\nwait 1.6\n"
                  "status\nquit\n")
    check("bolt dump: default chip dumps all 140 tiles of the lamer chip",
          "dumping on timeout (chip): dumpl1: 140 tile L1s written to " in out
          and "/dumps/10" in out, out[-900:])
    check("bolt dump: status shows the mode", "dump-on-timeout=chip" in out,
          out[-900:])
    check("bolt dump: dump comes before the diagnosis slowscan",
          out.find("dumping on timeout") < out.find("diagnosing: slowscan"),
          out[-900:])
    check("bolt dump: host slots summarized, lamers vs two that acked",
          "host slots bh0 (want 1): lamers: nonce 0 complete x4; "
          "acked: nonce 1 complete x2" in out
          and out.find("host slots bh0") < out.find("dumping on timeout"),
          out[max(0, out.find("TIMEOUT") - 200):][:900])
    # 'lamers': only the tiles that did not ack; abbreviated, case blind
    rc, out = run("boot\nstart\n" + FAST + "bolt du LA\nmock lamers 0 12 77 78 79\n"
                  "bolt timeout RUN_EVENTS 1\nshoot RUN_EVENTS 0\nwait 1.6\nquit\n")
    check("bolt dump: lamers mode dumps just the 4 lamers",
          "dump-on-timeout lamers" in out
          and "dumping on timeout (lamers): dumpl1: 4 tile L1s written" in out,
          out[-900:])
    # 'off': no dump; junk refused; a clean bolt never dumps
    rc, out = run("boot\nstart\n" + FAST + "bolt dump off\nbolt dump x\n"
                  "shoot RUN_EVENTS 0\nwait 0.5\nmock lamers 0 5\n"
                  "bolt timeout RUN_EVENTS 1\nshoot RUN_EVENTS 1\nwait 1.6\nquit\n")
    check("bolt dump: off means no dump, junk refused",
          "dump-on-timeout off" in out and "unknown bolt dump 'x'" in out
          and "dumping on timeout" not in out
          and "RUN_EVENTS(1) TIMEOUT" in out, out[-900:])
    rc, out = run("boot\nstart\n" + FAST + "shoot RUN_EVENTS 0\nwait 0.5\nquit\n")
    check("bolt dump: no dump without a timeout",
          "CONSENSUS" in out and "dumping on timeout" not in out, out[-600:])


def scenario_ticks_during_pending_bolt():
    rc, out = run("boot\nstart\nmock delay NEW_LEADER 1.0 1.2\ntick slowscan period 0.3\n"
                  "shoot NEW_LEADER 1 1\nwait 1.0\nstatus\nwait 0.6\nquit\n",
                  extra_args=("--slowscan", "--slowscan-gap", "0"))
    runs =[int(l.split("run:")[1].split()[0]) for l in out.splitlines() if l.startswith("slowscans run:")]
    check("ticks: slowscan ticks keep running while a bolt is pending",
          bool(runs) and runs[0] >= 2, f"runs={runs}")
    check("ticks: bolt still completes afterwards", "NEW_LEADER(1,1,0,0,0) CONSENSUS" in out, out[-500:])


def scenario_superseded():
    rc, out = run("boot\nstart\nmock delay NEW_LEADER 1.0 1.2\nshoot NEW_LEADER 1 1\n"
                  "shoot RUN_EVENTS 0\nwait 1.5\nquit\n")
    check("superseded: first bolt marked superseded", "NEW_LEADER superseded" in out, out[-500:])
    check("superseded: second bolt reaches consensus", "RUN_EVENTS(0) CONSENSUS" in out)


def scenario_guards_and_errors():
    rc, out = run("shoot HOLD_AT_BIRTH 0\nboot\nstop\nstep\nshoot NOPE 1\nbogus\nshoot RUN_EVENTS x\n"
                  "decay 3\nquit\n")
    check("guards: shoot before boot refused", "not booted: run 'boot' first" in out)
    check("guards: stop before start leaves chip alone",
          "left alone" in out and "bh0=HAS_ALLOCATED_TLBS" in out, out[-700:])
    check("guards: unknown PHASER command explained", "unknown PHASER command 'NOPE'" in out)
    check("guards: unknown shell command explained", "unknown command 'bogus'" in out)
    check("guards: bad int arg reported, shell survives", "error: ValueError" in out and rc == 0)


def seam_config(ethseams):
    """A copy of nu1012.dtoml with the seamtest layout active and its
    ethseams replaced by 'ethseams' (a TOML array text)."""
    src = open(os.path.join(EWD, "config", "nu1012.dtoml")).read()
    src = src.replace("activeLayout=ewpandhub", "activeLayout=seamtest")
    src = re.sub(r'ethseams = \[.*\]', "ethseams = " + ethseams, src)
    f = os.path.join(tempfile.mkdtemp(prefix="seamcfg-"), "seams.dtoml")
    with open(f, "w") as fh:
        fh.write(src)
    return f


def scenario_ethseams():
    cfg = seam_config('[ "0:E:1:6,7,10,11" ]')
    rc, out = run("boot\nstart\nseams\nstatus\nstop\nseams\nquit\n",
                  extra_args=("--config", cfg))
    check("seams: exit 0", rc == 0, f"rc={rc}\n{out[-800:]}")
    check("seams: declared from the layout",
          "eth-seams declared: bh0-E->bh1 eth6,7,10,11" in out, out[-800:])
    check("seams: all four links up",
          all(f"link bh0 <-> bh1 eth{x} UP" in out for x in (6, 7, 10, 11)), out[-800:])
    # order: declare, then both chips deployed, then links up, then T6 release
    i = [out.find(t) for t in ("eth-seams declared", "bh1 -> HAS_T6_CODE_DEPLOYED",
                               "eth-seams up:", "-> HAS_T6_EVENT_WINDOWS")]
    check("seams: declare < deploy < bring-up < release",
          all(x >= 0 for x in i) and i == sorted(i), str(i))
    check("seams: 'seams' command reports health",
          "bh1 eth11: port=1" in out and "fec corrected=12345" in out, out[-800:])
    check("seams: status line lists the seams", "eth-seams: bh0-E->bh1" in out)
    check("seams: E1 image found through the bindirs",
          "e1image: " in out and out.split("e1image: ")[1].split("\n")[0].endswith("e1fwd16.bin"), out[-600:])
    check("seams: stop tears the links down", "eth-seams down" in out)
    check("seams: FEC counts logged at bring-up and before the down",
          "link FEC counts (up): " in out and
          "link FEC counts (down): " in out and
          out.index("link FEC counts (down)") < out.index("eth-seams down"),
          out[-800:])
    check("seams: no link left after stop", "bh0 eth6: no link" in out, out[-500:])

    cfg = seam_config('[ "0:E:1:6" ]')
    rc, out = run("boot\nstart\nstatus\nstop\nquit\n",
                  extra_args=("--config", cfg))
    check("seams-fail: bring-up failure is reported",
          "eth-seam bring-up failed" in out and "NCH_MAX" in out, out[-800:])
    check("seams-fail: T6s not released", "HAS_T6_EVENT_WINDOWS" not in out
          and "bh0=HAS_T6_CODE_DEPLOYED" in out, out[-800:])
    check("seams-fail: stop still leaves everything down", "eth-seams down" in out, out[-500:])

    # a link that came up only on its one smoke retry (2026-12-07): said
    # under 'eth-seams up:', and a TROUBLE what=link record
    cfg = seam_config('[ "0:E:1:6,7,10,11" ]')
    rc, out = run("boot\nstart\nquit\n",
                  extra_args=("--config", cfg),
                  env_extra={"MFMX_MOCK_SMOKE_RETRY": "bh0 <-> bh1 eth7"})
    check("seams-retry: the retry is said with the links",
          "smoke retry: link bh0 <-> bh1 eth7 came up on its second try"
          in out.split("eth-seams up:")[-1], out[-800:])
    sys.path.insert(0, EWD)
    import Records
    m = re.search(r"run summary: (\S+/runsum\.txt)", out)
    tr = []
    if m:
        p = os.path.join(os.path.dirname(m.group(1)), "misc",
                         "mfmxctl-TROUBLE.mfmk")
        lines = open(p).read().splitlines() if os.path.isfile(p) else []
        tr = list(Records.records(lines, "TROUBLE"))
    check("seams-retry: a TROUBLE what=link record, runsum counts it",
          any(t.get("what") == "link" and "eth7" in t.get("note") for t in tr)
          and m is not None and "link 1" in open(m.group(1)).read(),
          "\n".join(t.text for t in tr) + out[-500:])

    # a sick link (as bh2:eth11 in 20261211-041235): LINKFEC records at
    # bring-up and before the down; runsum names the end and its counts
    rc, out = run("boot\nstart\nstop\nquit\n",
                  extra_args=("--config", cfg),
                  env_extra={"MFMX_MOCK_FECU": "0:7:101"})
    m = re.search(r"run summary: (\S+/runsum\.txt)", out)
    rs = open(m.group(1)).read() if m else ""
    check("seams-fec: runsum names the link end taking uncorrected errors",
          "eth links (LINKFEC" in rs and "8 link ends; during the run: 7 "
          "uncorrected" in rs and "bh0:eth7 (link to bh1): uncorrected 101 "
          "-> 108" in rs, rs[-1500:] + out[-500:])

    # a layout without ethseams is untouched: no seam output at all
    rc, out = run("boot\nstart\nseams\nquit\n")
    check("seams-none: layout without ethseams unchanged",
          "no ethseams in the active layout" in out
          and not any(t in out for t in ("eth-seams declared:", "eth-seams up:",
                                         "\neth-seams down", "link bh", "\neth-seams: bh")),
          out[-500:])


def scenario_link_preflight():
    cfg = seam_config('[ "0:E:1:6,7" ]')
    base = ("--config", cfg, "--link-wait", "0.3")

    rc, out = run("boot\nquit\n", extra_args=base)
    check("preflight: all Up passes quietly",
          "link preflight: all 4 link ends Up" in out
          and "chip reset 1" not in out, out[-600:])

    # fake tt-smi so the mock really "resets"; 8 down reads = 2 rounds
    # of 4 ends, so the third round (after 2 resets) succeeds
    env = dict(os.environ, MFMX_MOCK_LINK_DOWN_POLLS="8")
    os.environ.update(env)
    try:
        rc, out = run("boot\nquit\n",
                      extra_args=base + ("--tt-smi", "/bin/true"))
    finally:
        os.environ.pop("MFMX_MOCK_LINK_DOWN_POLLS")
    check("preflight: resets until the links come up",
          "chip reset 1 of 10" in out and "all 4 link ends Up" in out
          and "extra reset(s)" in out, out[-900:])
    check("preflight: names the links that were down",
          "bh0:eth6(port 2)" in out, out[-900:])

    os.environ["MFMX_MOCK_LINK_DOWN_POLLS"] = "100000"
    try:
        rc, out = run("boot\nquit\n",
                      extra_args=base + ("--tt-smi", "/bin/true",
                                         "--link-resets", "2"))
    finally:
        os.environ.pop("MFMX_MOCK_LINK_DOWN_POLLS")
    check("preflight: gives up after link-resets, naming the links",
          "chip reset 2 of 2" in out and "chip reset 3" not in out
          and "still not Up after 2 extra chip reset(s)" in out
          and "bh1:eth7(port 2)" in out, out[-900:])

    os.environ["MFMX_MOCK_LINK_DOWN_POLLS"] = "100000"
    try:
        rc, out = run("boot\nquit\n", extra_args=base)
    finally:
        os.environ.pop("MFMX_MOCK_LINK_DOWN_POLLS")
    check("preflight: no reset available -> waits once then fails",
          "chip reset 1" not in out and "still not Up after 0 extra" in out,
          out[-900:])

    rc, out = run("boot\nquit\n")
    check("preflight: layouts without seams do not preflight",
          "link preflight:" not in out, out[-400:])


def scenario_abort_on_error():
    def go(extra, lines):
        f = os.path.join(tempfile.mkdtemp(prefix="abort-"), "s.cmd")
        with open(f, "w") as fh:
            fh.write(lines)
        return run("", extra_args=("-s", f, "--script-exit") + extra)

    script = "echo before\nbogus_command\necho after\nquit\n"
    rc, out = go((), script)
    check("abort: default keeps going past a bad line",
          "after" in out.split("bogus_command")[-1] and rc == 0, out[-500:])
    rc, out = go(("--abort-on-error",), script)
    check("abort: flag stops at the bad line, exit 1, orderly shutdown",
          "script aborted (--abort-on-error) at: bogus_command" in out
          and "\nafter\n" not in out.split("script aborted")[-1]
          and "shutting down..." in out and rc == 1, f"rc={rc}\n{out[-600:]}")
    rc, out = go(("--abort-on-error",), "echo ok\nquit\n")
    check("abort: a clean script is unaffected", rc == 0 and "ok" in out, out[-400:])
    rc, out = go(("--abort-on-error",), "start\necho after\nquit\n")
    check("abort: start before boot (a command error) aborts",
          "script aborted" in out and rc == 1, out[-500:])


def run_pty(steps, timeout=60):
    """Run mfmxctl --mock on a pseudo-terminal (stdin is a tty, as when a
    person types).  steps: [(delay_secs, text_to_type), ...].  Returns
    (rc, output, elapsed)."""
    import pty
    env = dict(os.environ,                MFMX_MOCK_SIMDIR=tempfile.mkdtemp(prefix="selftest-"))
    mfd, sfd = pty.openpty()
    t0 = time.monotonic()
    p = subprocess.Popen([sys.executable, CTL, *MOCK], stdin=sfd,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         env=env)
    os.close(sfd)
    for delay, text in steps:
        time.sleep(delay)
        os.write(mfd, text.encode())
    try:
        out, _ = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        out, _ = p.communicate()
    os.close(mfd)
    return p.returncode, out.decode("utf-8", "replace"), time.monotonic() - t0


def scenario_prompt_time():
    """Every prompt starts with the time since launch (Liv 2027-01-01)."""
    sys.path.insert(0, EWD)
    import runsum
    from shell import Shell, time_text
    got = [time_text(s) for s in (0, 59.9, 754, 3725, 86400 + 45296)]
    check("prompt time: 0s, 59s, 12:34, 1:02:05, 1d 12:34:56",
          got == ["0s", "59s", "12:34", "1:02:05", "1d 12:34:56"], str(got))

    now = [1000.0]
    r, w = os.pipe()
    os.write(w, b"later\n# a comment\n")
    os.close(w)
    out = io.StringIO()
    sh = Shell(fd=r, out=out, clock=lambda: now[0])

    def later(args):
        now[0] += 131696

    sh.command("later", later, "later: a day and a half goes by", maxargs=0)
    sh.run()
    os.close(r)
    check("prompt time: each prompt has its own, counted from launch",
          out.getvalue().startswith(
              "0s mfmx> later\n1d 12:34:56 mfmx> # a comment\n"),
          repr(out.getvalue()))
    check("prompt time: the transcript (console.txt) has it too",
          list(sh.transcript) == ["0s mfmx> later",
                                  "1d 12:34:56 mfmx> # a comment"],
          str(list(sh.transcript)))

    old = ["mfmx> # A NAME", "mfmx> decay DR", "mfmx> events shortcut"]
    times = ("7s ", "12:34 ", "1d 02:03:04 ")
    a = runsum.head_info(old)
    b = runsum.head_info([t + ln for t, ln in zip(times, old)])
    check("prompt time: runsum finds the script's name and settings, with "
          "times and without",
          "script: A NAME" in a and "script: A NAME" in b
          and a[-1] == "script: A NAME" == b[-1]
          and "12:34 mfmx> decay DR" in b, f"{a}\n{b}")


def scenario_wait_typed_input():
    rc, out, dt = run_pty([(1.0, "wait 40\n"), (2.0, "quit\n")])
    check("wait-input: a typed quit ends a long wait early (tty)",
          rc == 0 and dt < 20, f"rc={rc} dt={dt:.1f}\n{out[-300:]}")
    rc, out, dt = run_pty([(1.0, "wait 40\n"), (1.5, "wait 5\n"),
                           (1.0, "echo hi\n"), (1.0, "quit\n")])
    check("wait-input: a typed wait inside a wait is refused (tty)",
          "already waiting" in out and "hi" in out and rc == 0 and dt < 20,
          f"dt={dt:.1f}\n{out[-400:]}")
    # (3.0: mfmxctl --mock is up and reading by then, though it compiles
    # four phys first; 1.0 was too little once XULAM's xulam did that)
    rc, out, dt = run_pty([(3.0, "wait 3\n"), (1.0, "echo hi\n")])
    import re
    left = [int(n) for n in
            re.findall(r"\d+s mfmx-waiting (\d+)s> ", out)]
    # the prompt says the wait's time left (Liv 2026-12-07), counting down
    check("wait-input: the wait prompt shows the time left (tty)",
          len(left) >= 2 and left[0] == 3 and left[-1] < left[0]
          and "hi" in out, out[-400:])
    sys.path.insert(0, EWD)
    from shell import Shell
    sh = Shell(fd=os.open(os.devnull, os.O_RDONLY),
               out=open(os.devnull, "w"))
    got = [sh.wait_prompt_left(s) for s in (0.2, 45, 2000, 3725, -1)]
    check("wait-input: time left as 45s, 33:20, 1:02:05",
          got == ["mfmx-waiting 1s> ", "mfmx-waiting 45s> ",
                  "mfmx-waiting 33:20> ", "mfmx-waiting 1:02:05> ",
                  "mfmx-waiting 0s> "], str(got))
    # piped input is all buffered at once: wait must NOT run the rest early
    t0 = time.monotonic()
    rc, out = run("wait 3\necho AFTER\nquit\n")
    dt = time.monotonic() - t0
    check("wait-input: on a pipe the rest of the input waits its turn",
          rc == 0 and dt >= 2.5 and "AFTER" in out, f"dt={dt:.1f}")


def scenario_ethseams_layout_option():
    rc, out = run("quit\n",
                  extra_args=("--layout", "seamtest", "--boot", "-s",
                              os.path.join(EWD, "config", "seamtest.cmd"), "--script-exit"),
                  timeout=150)
    check("layout opt: seamtest script runs to exit 0", rc == 0, f"rc={rc}\n{out[-600:]}")
    check("layout opt: --layout selects seamtest", "layout 'seamtest', chips [0, 1]" in out, out[:600])
    check("layout opt: links up after start", "eth-seams up:" in out, out[-800:])
    check("layout opt: stop tears down", "eth-seams down" in out and "bh0 eth6: no link" in out, out[-600:])
    rc, out = run("quit\n", extra_args=("--layout", "nope", "--boot"))
    check("layout opt: unknown layout is a clear error",
          "unknown layout 'nope'" in out and "seamtest" in out, out[-500:])


def scenario_ethseams_ns():
    d = tempfile.mkdtemp(prefix="seamns-")
    f = os.path.join(d, "ns.cmd")
    with open(f, "w") as fh:
        fh.write(FAST + "dwell 0.2 0.3\nstart\nseams\ncycle start\nwait 4\nseams\n"
                 "cycle stop\nwait 2\nstop\nseams\nquit close\n")
    rc, out = run("quit\n",
                  extra_args=("--layout", "seamns", "--boot", "-s", f, "--script-exit"),
                  timeout=150)
    check("ns: script exits 0", rc == 0, f"rc={rc}\n{out[-600:]}")
    check("ns: layout seamns uses chips 0 and 2", "layout 'seamns', chips [0, 2]" in out, out[:600])
    check("ns: declares the N/S cabling", "declared: bh0-S->bh2 eth3,4,12,13" in out, out[-900:])
    check("ns: all four links come up", all(f"link bh0 <-> bh2 eth{x} UP" in out for x in (3, 4, 12, 13)), out[-900:])
    check("ns: stop tears down", "eth-seams down" in out and "bh2 eth13: no link" in out, out[-600:])


def scenario_ethseams_four():
    d = tempfile.mkdtemp(prefix="seam4-")
    f = os.path.join(d, "four.cmd")
    with open(f, "w") as fh:
        fh.write(FAST + "dwell 0.2 0.3\nstart\nseams\ncycle start\nwait 4\nseams\n"
                 "cycle stop\nwait 2\nstop\nseams\nquit close\n")
    rc, out = run("quit\n",
                  extra_args=("--layout", "seam4", "--boot", "-s", f, "--script-exit"),
                  timeout=200)
    check("four: script exits 0", rc == 0, f"rc={rc}\n{out[-600:]}")
    check("four: layout seam4 uses all four chips", "layout 'seam4', chips [0, 1, 2, 3]" in out, out[:700])
    check("four: declares all four seams",
          all(t in out for t in ("bh0-E->bh1 eth6,7,10,11", "bh2-E->bh3 eth6,7,10,11",
                                 "bh0-S->bh2 eth3,4,12,13", "bh1-S->bh3 eth3,4,12,13")), out[-900:])
    check("four: 16 links come up",
          all(f"link bh{a} <-> bh{b} eth{x} UP" in out
              for a, b, xs in ((0, 1, (6, 7, 10, 11)), (2, 3, (6, 7, 10, 11)),
                               (0, 2, (3, 4, 12, 13)), (1, 3, (3, 4, 12, 13))) for x in xs), out[-1200:])
    check("four: stop tears down", "eth-seams down" in out and "bh3 eth13: no link" in out, out[-600:])
    # four chips' results go one per line under the step's name, bh0 not
    # run onto it (Liv 2026-12-09)
    check("four: shutdown steps list each chip on its own line",
          "close chips:\n  bh0 -> HAS_CHIP_NUM\n  bh1 -> HAS_CHIP_NUM\n"
          "  bh2 -> HAS_CHIP_NUM\n  bh3 -> HAS_CHIP_NUM" in out,
          out[-900:])


def scenario_ethseams_counters():
    d = tempfile.mkdtemp(prefix="seamcyc-")
    f = os.path.join(d, "cyc.cmd")
    with open(f, "w") as fh:
        fh.write(FAST + "dwell 0.2 0.3\nstart\nseams\ncycle start\nwait 4\nseams\n"
                 "cycle stop\nwait 2\nstop\nquit close\n")
    rc, out = run("quit\n",
                  extra_args=("--layout", "seamtest", "--boot", "-s", f, "--script-exit"),
                  timeout=150)
    check("counters: script exits 0", rc == 0, f"rc={rc}\n{out[-600:]}")
    check("counters: 'seams' prints the counter table",
          "channel counters" in out and "total: out=" in out, out[-900:])
    tot = [int(l.split("out=")[1].split()[0]) for l in out.splitlines()
           if l.strip().startswith("total: out=")]
    check("counters: first dump has two totals recorded", len(tot) >= 2, str(tot))
    check("counters: totals move between dumps", len(tot) >= 2 and tot[-1] > tot[0], str(tot))
    check("counters: per-channel line names chip, tile and channel",
          "bh0 eth6 ch0: out=" in out and "bh1 eth11 ch2: out=" in out, out[-900:])


def scenario_ethseams_parse():
    sys.path.insert(0, EWD)
    import machine
    ok = machine.parse_ethseams(["0:E:1:6,7", "0:s:2:3,4", "1:1:0:6"], [0, 1, 2])
    check("seam parse: valid specs", ok == [(0, 3, 1, [6, 7]), (0, 2, 2, [3, 4]), (1, 1, 0, [6])], str(ok))
    check("seam parse: none given", machine.parse_ethseams(None, [0]) == [])
    for bad, why in (("0:E:1", "too few fields"), ("0:X:1:6", "bad direction letter"),
                     ("0:E:1:", "no links"), ("0:E:9:6", "chip not in layout"),
                     ("a:E:1:6", "bad chip number"), ("0:7:1:6", "direction out of range"),
                     ("0:E:1:6,x", "bad link number")):
        try:
            machine.parse_ethseams([bad], [0, 1])
            check(f"seam parse: rejects {why}", False)
        except ValueError:
            check(f"seam parse: rejects {why}", True)


def scenario_sigterm():
    env = dict(os.environ, MFMX_MOCK_SIMDIR=tempfile.mkdtemp(prefix="selftest-"))
    p = subprocess.Popen([sys.executable, CTL, *MOCK], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    p.stdin.write("boot\nstart\n")
    p.stdin.flush()
    time.sleep(1.5)
    p.send_signal(signal.SIGTERM)
    try:
        out, _ = p.communicate(timeout=20)
    except subprocess.TimeoutExpired:
        p.kill()
        out, _ = p.communicate()
        out += "\n(KILLED: did not exit on SIGTERM)"
    check("sigterm: exits with 128+15", p.returncode == 143, f"rc={p.returncode}")
    check("sigterm: orderly teardown ran",
          "stop events: bh0 -> HAS_T6_CODE_RUNNING" in out and "quietbox shutdown: ok" in out, out[-400:])


def _listen_start(stdin_text, *extra):
    """mfmxctl --mock --listen 0 ...: (process, port, lines read so far)."""
    env = dict(os.environ,                MFMX_MOCK_SIMDIR=tempfile.mkdtemp(prefix="selftest-"))
    p = subprocess.Popen([sys.executable, CTL, *MOCK, "--listen", "0", *extra],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, env=env)
    p.stdin.write(stdin_text)
    p.stdin.flush()
    if not stdin_text:
        p.stdin.close()
    seen, port, t0 = [], None, time.time()
    while port is None and time.time() - t0 < 30:
        l = p.stdout.readline()
        if not l:
            break
        seen.append(l)
        mm = re.search(r"listening on http://127\.0\.0\.1:(\d+)", l)
        if mm:
            port = int(mm.group(1))
    return p, port, seen


def _http(port, path, data=None, token=None):
    import urllib.request
    import urllib.error
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                               data=None if data is None else data.encode())
    if token:
        r.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(r, timeout=10) as f:
            return f.status, f.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def scenario_listen():
    import json
    p, port, seen = _listen_start("boot\nstart\nwait 10\necho after wait\nquit\n",
                                  "--listen-token", "tok")
    check("listen: prints its port", port is not None, "".join(seen)[-400:])
    if port is None:
        p.kill()
        return
    time.sleep(1.0)
    check("listen: no token -> 401", _http(port, "/cmd", "echo x")[0] == 401)
    code, body = _http(port, "/cmd", "echo hello net", token="tok")
    check("listen: POST /cmd runs echo", code == 200 and body == "hello net\n", f"{code} {body!r}")
    code, body = _http(port, "/cmd", "stat", token="tok")       # abbreviated
    check("listen: status output comes back", code == 200 and "cache policy" in body, body[:200])
    code, body = _http(port, "/cmd", "echo one\necho two", token="tok")
    check("listen: several lines run in order", body == "one\ntwo\n", repr(body))
    code, body = _http(port, "/cmd", "echo no\nquit", token="tok")
    check("listen: quit refused (403), nothing run", code == 403 and "not allowed" in body,
          f"{code} {body!r}")
    check("listen: unknown command -> 400", _http(port, "/cmd", "zzz", token="tok")[0] == 400)
    code, body = _http(port, "/cmd?c=echo%20via%20get", token="tok")
    check("listen: GET /cmd?c=", code == 200 and body == "via get\n", repr(body))
    code, body = _http(port, "/state", token="tok")
    try:
        st = json.loads(body)
    except ValueError:
        st = {}
    check("listen: GET /state is JSON", code == 200 and st.get("booted") is True
          and "cycle" in st and "aer" in st, body[:300])
    check("listen: unknown path -> 404", _http(port, "/x", token="tok")[0] == 404)
    try:
        out, _ = p.communicate(timeout=60)
    except subprocess.TimeoutExpired:
        p.kill()
        out, _ = p.communicate()
    out = "".join(seen) + out
    check("listen: commands echoed as [net] during the wait",
          "[net] echo hello net" in out and "[net] refused: quit" in out, out[-600:])
    check("listen: the script went on after the wait",
          "after wait" in out and p.returncode == 0, f"rc={p.returncode}")
    check("listen: no 'no echo' ran", "\nno\n" not in out)


def scenario_listen_after_eof():
    p, port, seen = _listen_start("")
    check("listen eof: port", port is not None, "".join(seen)[-300:])
    if port is None:
        p.kill()
        return
    time.sleep(1.0)
    alive = p.poll() is None
    code, body = _http(port, "/cmd", "echo still here")
    check("listen eof: keeps serving after stdin EOF",
          alive and code == 200 and body == "still here\n", f"{alive} {code} {body!r}")
    p.send_signal(signal.SIGTERM)
    try:
        p.wait(timeout=20)          # stdin is closed: no communicate()
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
    p.stdout.close()
    check("listen eof: SIGTERM ends it", p.returncode == 143, f"rc={p.returncode}")


def scenario_listen_nonloopback_needs_token():
    rc, out = run("", extra_args=("--listen", "0", "--listen-host", "0.0.0.0"))
    check("listen: non-loopback without a token is refused",
          rc != 0 and "not loopback" in out, out[-300:])


def scenario_quit_close():
    rc, out = run("boot\nstart\nquit close\n")
    check("quit close: chips fully retreated", "close chips: bh0 -> HAS_CHIP_NUM" in out, out[-400:])


def scenario_shell_tick_errors():
    sys.path.insert(0, EWD)
    from shell import Shell
    r, w = os.pipe()
    sh = Shell(fd=r, out=open(os.devnull, "w"))
    calls = []

    def bad():
        calls.append(1)
        raise RuntimeError("boom")
    t = sh.add_tick("bad", 0.01, bad)
    sh.run_for(0.5)
    check("shell: failing tick is disabled after 3 consecutive errors",
          len(calls) == 3 and not t.enabled, f"calls={len(calls)} enabled={t.enabled}")
    os.close(w)


def hist(text):
    """Parse 'bolt hist' lines: '#3 RUN_EVENTS(1) CONSENSUS 0.1s' -> (cmd, [args], state)."""
    return [(c, [int(x) for x in a.split(",") if x], s)
            for c, a, s in re.findall(r"^#\d+ (\w+)\(([\d,]*)\) (\w+)", text, re.M)]


def sections(out):
    """Split a transcript on '# NAME' marker lines the script echoed."""
    parts = re.split(r"mfmx> # (\w+)\n", out)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2)}


CYC = FAST + "dwell 0.2\n"


def scenario_cycle_run():
    rc, out = run("boot\nstart\n" + CYC.replace("dwell 0.2", "dwell 0.3") +
                  "cycle start\nwait 3.0\ncycle stop\nbolt hist\nquit\n")
    h = hist(out)
    check("cycle: start settled HOLD_AT_BIRTH, cycle begins at NEW_LEADER",
          "HOLD_AT_BIRTH phase pre-settled" in out and bool(h)
          and h[0][0] == "NEW_LEADER", str(h[:2]))
    nl = [a for c, a, s in h if c == "NEW_LEADER"]
    re_ = [a for c, a, s in h if c == "RUN_EVENTS"]
    check("cycle: at least 2 full cycles", len(nl) >= 2 and len(re_) >= 2, f"nl={nl} re={re_}")
    check("cycle: first leader is 2, scy starts at 1", nl[:1] == [[2, 1, 0, 0, 0]], str(nl))
    check("cycle: scy increments by one", [a[1] for a in nl] == list(range(1, len(nl) + 1)), str(nl))
    check("cycle: consecutive leaders differ",
          all(nl[i][0] != nl[i + 1][0] for i in range(len(nl) - 1)), str(nl))
    check("cycle: RUN_EVENTS carries its cycle's scy", all(re_[i] == [nl[i][1]] for i in range(len(re_))),
          f"nl={nl} re={re_}")
    check("cycle: order is NL,RE,NL,RE...",
          [c for c, a, s in h][:4] == ["NEW_LEADER", "RUN_EVENTS"] * 2,
          str([c for c, a, s in h]))


def scenario_cycle_holdat():
    rc, out = run_script(CYC.replace("dwell 0.2", "dwell 0.1") +
                  "cycle holdat NEW_LEADER 3\ncycle status\ncycle start\n"
                  "cycle waitpause 20\ncycle status\ncycle holdat\n")
    check("holdat: armed message", "will pause when next is NEW_LEADER and scy >= 3" in out, out[-300:])
    check("holdat: paused with NEW_LEADER next, scy 3",
          "paused after DWELL (scy 3); next: NEW_LEADER" in out, out[-400:])
    check("holdat: waitpause reports paused", "cycle paused:" in out, out[-300:])
    check("holdat: disarmed after firing", "holdat not armed" in out, out[-200:])
    rc2, out2 = run("boot\nstart\n" + CYC + "cycle holdat bogus\ncycle holdat off\nquit\n")
    check("holdat: bad step rejected", "holdat" in out2 and "must be one of" in out2.replace("\n", " ") or "unknown" in out2.lower(), out2[-300:])


def scenario_cycle_freeze_retry():
    rc, out = run("boot\nstart\n" + CYC + "mock lamers 0 5 6 cmd RUN_EVENTS\nbolt timeout RUN_EVENTS 0.5\n"
                  "cycle start\nwait 2.0\n# A\nbolt hist\nwait 1.5\n# B\nbolt hist\ncycle status\n"
                  "mock clear\ncycle retry\nwait 1.0\n# C\nbolt hist\ncycle status\n"
                  "cycle start\nwait 1.2\ncycle stop\n# D\nbolt hist\nquit\n")
    s = sections(out)
    check("freeze: cycle FROZEN at the failing step, lamers named",
          "FROZEN at scy 1, step RUN_EVENTS" in out and "lamers 5-6" in out, out[-900:])
    check("freeze: stops firing bolts while frozen",
          len(hist(s.get("A", ""))) == 2
          and len(hist(s.get("B", ""))) == 2,
          f"A={hist(s.get('A',''))} B={hist(s.get('B',''))}")
    check("freeze: status shows FROZEN", "cycle: frozen" in s.get("B", ""))
    check("freeze: retry re-fires with the SAME args", "re-firing RUN_EVENTS(1)" in out)
    check("freeze: retry then holds", "cycle: paused" in s.get("C", "")
          and len(hist(s.get("C", ""))) == 3,
          s.get("C", ""))
    check("freeze: 'cycle start' continues with the next cycle (scy 2)",
          any(c == "NEW_LEADER" and a[1] == 2 for c, a, st in hist(s.get("D", ""))), s.get("D", ""))


def scenario_cycle_step_and_hold():
    script = "boot\nstart\n" + CYC
    for i in range(1, 6):
        script += f"cycle step\nwait {0.8 if i != 4 else 0.6}\n# S{i}\nbolt hist\n"
    script += "cycle start\nwait 0.5\ncycle hold\nwait 1.0\n# A\nbolt hist\ncycle status\nwait 1.0\n# B\nbolt hist\nquit\n"
    rc, out = run(script)
    s = sections(out)
    counts = [len(hist(s.get(f"S{i}", ""))) for i in range(1, 6)]
    # NL, RE, DWELL, NL, RE
    want = [1, 2, 2, 3, 4]
    check("step: each 'cycle step' runs exactly one step",
          counts == want, f"{counts} (want {want})")
    check("hold: stops after the current step and stays stopped",
          len(hist(s.get("A", ""))) == len(hist(s.get("B", ""))) and "cycle: paused" in s.get("A", ""),
          f"A={len(hist(s.get('A','')))} B={len(hist(s.get('B','')))}")


def scenario_cycle_late_consensus():
    rc, out = run("boot\nstart\n" + CYC + "mock slow 0 2.0 5\nbolt timeout NEW_LEADER 0.6\n"
                  "cycle start\nwait 6.0\ncycle status\nquit\n", timeout=120)
    check("late: cycle freezes on the slow NEW_LEADER", "FROZEN at scy 1, step NEW_LEADER" in out, out[-700:])
    check("late: reports the frozen bolt reached consensus LATE", "reached consensus LATE" in out, out[-700:])
    check("late: stays frozen (does not resume by itself)", "cycle: frozen" in out)


def scenario_cycle_guards():
    rc, out = run("cycle start\nboot\nstart\nmock delay HOLD_AT_BIRTH 1.0 1.0\ncycle step\nwait 0.3\ncycle step\ncycle retry\ncycle leader 9\n"
                  "cycle leader 1\ncycle bogus\nquit\n")
    check("cycle guards: start before boot refused", "not booted" in out)
    check("cycle guards: step while a step is active refused", "in progress" in out)
    check("cycle guards: retry when not frozen refused", "not frozen" in out)
    check("cycle guards: bad leader rejected, good leader accepted",
          "leader must be 0..3" in out and "next NEW_LEADER will use leader 1" in out)
    check("cycle guards: unknown subcommand explained", "unknown cycle subcommand" in out and rc == 0)


def scenario_abbrev():
    rc, out = run("boot\nsta\nst\nbol hi\ncy sta\ncy st\ncy sto\nfr\nex\n")
    check("abbrev: unique prefix 'sta' is ambiguous (start/status)", "ambiguous command 'sta'" in out, out[-600:])
    check("abbrev: 'st' reported ambiguous with candidates", "ambiguous command 'st'" in out and "stop" in out)
    check("abbrev: 'bol hi' -> bolt hist", "none" in out or "#" in out)
    check("abbrev: ambiguous cycle subcommand 'st'", "ambiguous cycle subcommand 'st'" in out)
    check("abbrev: 'cy sto' -> cycle stop", "cycle stopped" in out)
    check("abbrev: 'fr' -> frame, 'ex' -> exit", "frame" in out and rc == 0)
    rc, out = run("boot\nzzz\nquit\n")
    check("abbrev: unknown still unknown", "unknown command 'zzz'" in out)


def scenario_abbrev_args():
    FASTB = FAST
    rc, out = run("boot\nstart\nq c\n")
    check("args: 'q c' is quit close", "close chips: bh0 -> HAS_CHIP_NUM" in out, out[-400:])
    rc, out = run("boot\nstart\nq x\nquit\n")
    check("args: unknown quit option is refused, not a plain quit",
          "unknown quit option 'x'" in out and "close chips" not in out, out[-400:])
    rc, out = run("boot\ngrid of\ngrid o\ngrid on\ngrid\nquit\n")
    check("args: grid of -> off, o ambiguous, on -> on",
          "mDrawGrid False" in out and "ambiguous grid 'o'" in out and "mDrawGrid True" in out, out[-600:])
    rc, out = run("boot\ngrid crosses\ngrid cr ti\ngrid cr d\ngrid cr no\n"
                  "grid cr f\ngrid cr x\ngrid off\ngrid\nquit\n")
    check("args: grid crosses full (default), tiny, dot, none, full; junk "
          "refused; grid shows them",
          "grid crosses full (at the hub origins" in out and
          "grid crosses tiny" in out and "grid crosses dot" in out and
          "grid crosses none" in out and
          "unknown grid crosses 'x'; one of: full, tiny, dot, none" in out
          and
          "mDrawGrid False, grid crosses full" in out, out[-900:])
    rc, out = run("boot\ngrid la\ngrid off\ngrid la off\ngrid on\ngrid la\ngrid la x\n"
                  "quit\n")
    check("args: grid labels on (default), off; junk refused",
          "grid labels on" in out and
          "grid labels off (not drawn: grid off)" in out and
          "grid labels off\n" in out and
          "unknown grid labels 'x'" in out, out[-900:])
    rc, out = run("boot\nbolt di of\nbolt di ON\nbolt di x\nquit\n")
    check("args: bolt diagnose on|off abbreviated, case blind, junk refused",
          "diagnose-on-timeout False" in out and "diagnose-on-timeout True" in out
          and "unknown bolt diagnose 'x'" in out, out[-600:])
    rc, out = run("boot\ncy l ra\ncy b d\ncy b p\ncy b q\ncy l 3\nquit\n")
    check("args: cycle leader random/N, birth done|pending",
          "next leader: random" in out and "treated as done" in out and "will be sent first" in out
          and "unknown cycle birth 'q'" in out and "leader 3" in out, out[-700:])
    rc, out = run("boot\nstart\nzhd r of\nzhd re on\nzhd r maybe\nzhd a\nzhd zz\nquit\n")
    check("args: zhd sub/value abbreviations, junk refused",
          "requests OFF" in out and "requests ON" in out and "unknown zhd restart 'maybe'" in out
          and "unknown zhd subcommand 'zz'" in out, out[-700:])
    rc, out = run("boot\nstart\n" + FASTB + "shoot hold 0\nwait 0.8\nshoot new_l 2 1\nwait 0.8\nshoot ru 3\nquit\n")
    check("args: bolt names abbreviated (hold, new_l; 'ru' ambiguous or unique, never silent junk)",
          "HOLD_AT_BIRTH(0) CONSENSUS" in out and "NEW_LEADER(2,1,0,0,0) CONSENSUS" in out, out[-700:])
    rc, out = run("boot\ndecay 7\nstart\nseed 3\nseed 25 2\nseed\nseed 0\nseed 5000\nseed al\nseed 1 2 3\nquit\n")
    check("args: seed COUNT [TYPE] (default decay type), bounded, junk refused",
          "seeded 3/3 type 7" in out and "seeded 25/25 type 2" in out
          and out.count("seed count must be 1..1000") == 2
          and "unknown seed option 'al'" in out
          and out.count("usage: seed [COUNT [TYPE]]") == 1, out[-900:])
    rc, out = run("boot\ndecay 7\nstart\nseed hub at023 1 9\nseed hub at023 4\n"
                  "seed hub at033\nseed hub at0zz\nseed hub at933\n"
                  "seed at 210 89 9\nseed at 5000 89\nseed at 1\nseed 1 600\nquit\n")
    check("args: seed hub TAG (HUB only, uncached interior), seed at X Y, type range",
          "seeded 4/4 type 7" in out and "at033 runs EWP, not HUB" in out
          and "at0zz is not a Tensix tile" in out and "chip 9 is not in this layout" in out
          and "Seed@210,89" in out and "BadSeed@5000,89" in out
          and "seed type must be 1..510" in out
          and out.count("usage: seed [COUNT") == 1, out[-900:])
    sys.path.insert(0, EWD)
    import HubGeometry as HG
    import re as _re
    rc, out = run("boot\ndecay 7\nstart\nseed 200\nseed at 68 54\n"
                  "seed at 5 54\n" + "seed\n" * 30 + "quit\n")
    at = [(int(x), int(y)) for x, y in _re.findall(r"^Seed@(\d+),(\d+)", out,
                                                   _re.M)]
    safe = [28 <= x % 137 < 109 and 28 <= y % 108 < 80 for x, y in at]
    check("args: seed N only on hidden sites; seed at warns of others, "
          "and names the nearest hidden one",
          "seeded 200/200" in out and len(at) == 32 and safe[0] and
          not safe[1] and all(safe[2:]) and out.count("WARNING: not a hidden") == 1
          and "seed at 28 54" in out, out[-900:])
    check("geometry: hub_self_rect/hub_uncached_rect follow DG (chip 3 tlbi 139)",
          HG.hub_self_rect(3, 139) == (1781, 972, 137, 108)
          and HG.hub_uncached_rect(0, 15) == (28, 28, 81, 52), "")
    rc, out = run("boot\nstart\nnuke b\nnuke zz\nquit\n")
    check("args: nuke options abbreviated, junk refused",
          "unknown nuke option 'zz'" in out, out[-700:])


def scenario_tick_abbrev():
    rc, out = run("tick sl of\ntick\ntick sl on\ntick zz on\ntick sl x\ntick fr\nquit\n")
    check("tick: name and on/off abbreviated, junk refused",
          "slowscan: off every" in out and "slowscan: on every" in out
          and "no such tick 'zz'" in out and "usage: tick NAME on|off|period SECS|now" in out,
          out[-700:])


def scenario_feed_placeholder():
    rc, out = run("feed on\nwait 1.0\n# PRE\nstatus\nboot\nstart\nwait 1.0\n# POST\nstatus\nquit\n")
    s = sections(out)
    pre, post = s.get("PRE", ""), s.get("POST", "")
    m1 = re.search(r"frames sent: (\d+) sim, (\d+) placeholder", pre)
    m2 = re.search(r"frames sent: (\d+) sim, (\d+) placeholder", post)
    check("placeholder: frames flow before boot, none are sim frames",
          bool(m1) and int(m1.group(1)) == 0 and int(m1.group(2)) > 0, pre[-300:])
    check("placeholder: sim frames take over after boot",
          bool(m2) and int(m2.group(1)) > 0, post[-300:])


def scenario_slowscan_gated():
    rc, out = run("boot\nstep HAS_TRANSPORT_THREAD\nwait 0.8\n# PRE\nstatus\nscan\n# FORCED\nstatus\n"
                  "step HAS_T6_CODE_RUNNING\nwait 0.8\n# POST\nstatus\nquit\n",
                  extra_args=("--slowscan", "--slowscan-period", "0.1",
                              "--slowscan-gap", "0"))
    s = sections(out)
    n = lambda k: int(re.search(r"slowscans run: (\d+)", s.get(k, "")).group(1))
    check("slowscan gate: no automatic scans before the T6s are released", n("PRE") == 0, s.get("PRE", "")[-300:])
    check("slowscan gate: manual 'scan' still works", n("FORCED") == 1, s.get("FORCED", "")[-300:])
    check("slowscan gate: automatic scans resume once released", n("POST") > 1, s.get("POST", "")[-300:])


def scenario_step_names():
    rc, out = run("boot\nstep\nstep HAS_TRANSPORT_THREAD\nstep\nstep has_t6_code_running\nstep\n"
                  "step CODE_RUNNING\nquit\n")
    check("step: bare 'step' lists every step name", out.count("HAS_T6_EVENT_WINDOWS") >= 1
          and "step names, in order" in out and "UNINITTED" in out, out[:900])
    check("step: exact names work (any case)",
          "bh0=HAS_TRANSPORT_THREAD" in out and "bh0=HAS_T6_CODE_RUNNING" in out, out[-900:])
    check("step: short names are NOT accepted; error lists exact names",
          "unknown step 'CODE_RUNNING'" in out and "exact names are" in out, out[-900:])


def scenario_feed_command():
    rc, out = run("feed\nboot\nstart\nfeed on\nwait 1.0\nfeed status\nfeed off\nfeed st\nquit\n")
    check("feed: starts with no feed", "feed: none" in out or "frame tick off" in out, out[:400])
    check("feed: 'feed on' enables frames", "feed on:" in out and "frame tick on" in out, out[-500:])
    # live mAER: the mock MFMx has a fake snapshot; status shows the line
    _rc, lout = run("boot\nstart\nfeed on\nwait 2.5\nstatus\nquit\n")
    # one chip (the mock's default layout) is a quarter of HD: 518K sites
    # as on the overlay (2026-12-09): 'OCCUPIED/LAYOUThubs' first; the
    # mock's 2 reporting hubs of a one-chip layout's 35 leave 33 quiet
    import re as _re
    # then 'ewc', the running total of committed events (2026-12-13;
    # units after the data, attached, 2026-12-18)
    hub_re = (r"\d+/35hubs, 33 quiet, [0-9.]{1,3}[KMGTPE]?ewc  "
              r"sAER_518K: ")
    check("live: status shows the AER line, named for the grid",
          _re.search(r"live: " + hub_re, lout) is not None, lout[-600:])
    check("live: hubs counted, occupied over the layout's",
          _re.search(r"live: \d+/35hubs, 33 quiet", lout) is not None,
          lout[-600:])
    check("live: final figures logged at shutdown",
          _re.search(r"live AER final: " + hub_re, lout) is not None,
          lout[-600:])
    # occupied-hub figures (4-field snapshot) and 'since cycle start'
    _rc, cout = run("boot\nstart\ncycle start\nwait 3.0\nstatus\ncycle stop\nquit\n")
    mm = _re.search(r"live: " + hub_re + r"(\S+), (\S+), (\S+)", cout)
    check("live: occupied figures shown, 'since cycle start' filled",
          mm is not None and mm.group(3) != "--",
          cout[-700:])
    check("feed: 'feed off' stops the tick", "feed frames stopped" in out and rc == 0, out[-500:])
    # the AER names: the grid in the subscript, the counting method as
    # a prefix (honest plain, shortcut 's')
    sys.path.insert(0, EWD)
    from machine_util import aer_name
    names =[aer_name("honest", 1920 * 1080), aer_name("shortcut", 1920 * 1080),
             aer_name("honest", 518400), aer_name("shortcut", 1036800)]
    check("live: AER names", names == ["AER_HD", "sAER_HD", "AER_518K",
                                       "sAER_1.04M"], names)


def scenario_events_mode():
    rc, out = run("events\nevents honest\nevents s\nevents hon\nboot\nstart\n"
                  "mock\nstatus\nevents shortcut\nquit\n")
    check("events: default is shortcut", "events mode: shortcut (applied at next" in out, out[:400])
    check("events: honest accepted (and prefix 'hon')",
          "events mode: honest (applied" in out, out[:600])
    check("events: chips told at start (mock saw every_event=True)",
          "every_event=True" in out, out[-900:])
    check("events: status shows it", "events mode: honest\n" in out, out[-900:])
    check("events: refused after the code is deployed",
          "events mode is applied when the code is deployed" in out, out[-500:])
    rc, out = run("events bogus\nevents\nquit\n")
    check("events: bad name explained, shell survives",
          "want one of shortcut, honest" in out and rc == 0, out[-500:])
    rc, out = run("boot\nstart\nmock\nquit\n")
    check("events: default run tells chips every_event=False",
          "every_event=False" in out, out[-500:])
    rc, out = run("boot\nstart\nmock\nquit\n", extra_args=("--events", "honest"))
    check("events: --events honest tells chips every_event=True",
          "every_event=True" in out, out[-500:])


def scenario_physics_cmd():
    rc, out = run("boot\nphysics\nelements\nphysics dreg\nphysics\n"
                  "start\nphysics\nelements\nphysics bfb\n"
                  "elements nosuch\nquit\n")
    # `default` unless a run chooses another (Liv 2026-12-09; was the
    # compiled-in bfb): BFB1 BFB4 DReg Res, no start element
    check("physics: bare shows the default and the usage",
          "physics: default (images EWP) (applied at next 'start')\n  file "
          in out and "default.phys" in out and
          "usage: physics NAME|PATH|none" in out, out[:600])
    check("elements: before a choice lists the default phys",
          "  type  sym  element name\n    16  BF1  BFB1\n    17  BF4  BFB4\n"
          "    18  DR   DReg\n    19  Re   Res" in out and
          "compiled-in" not in out.split("mfmx> physics dreg")[0],
          out[:900])
    check("physics: bare after a choice names its file",
          "physics: dreg (images EWP) (applied at next 'start')\n  file "
          in out, out[:1400])
    check("physics: after start, bare says loaded; elements lists",
          "(loaded at 'start')" in out and "  16  DR   DReg" in out and
          "  17  Re   Res" in out, out[-1500:])
    check("physics: a change after start is refused, with the usage",
          "choose it before 'start'\nusage:" in out, out[-900:])
    check("elements: a missing phys says no file",
          "elements: no file" in out and "nosuch.phys" in out, out[-500:])
    # physics takes only a value (Liv 2026-12-07): nothing abbreviates,
    # so no keyword competes with a phys's name; `none` exact.  The
    # command itself and `elements` abbreviate like every command.
    rc, out = run("boot\nele\nele dreg\nphy dreg\nphy\nele\n"
                  "phy none\nphy\nele\nphy dr\nphy n\nphy types\nquit\n")
    check("elements: 'ele' lists the default phys",
          "    16  BF1  BFB1\n    17  BF4  BFB4\n    18  DR   DReg" in
          out.split("mfmx> ele dreg")[0], out[:900])
    check("elements: 'ele dreg' lists dreg; 'ele' lists the choice",
          out.count("  18  DR   DReg") == 1 and
          out.count("  16  DR   DReg") == 2 and
          "physics: dreg (images EWP)" in out, out[:1800])
    check("physics: 'phy none' = none; 'ele' then lists the compiled-in bfb",
          "physics: none chosen: the images' compiled-in bfb runs\n" in out
          and "physics: compiled-in (images EWP)" in out and
          "(physics none: the compiled-in one, as bfb.phys)\n" in out,
          out[-1500:])
    check("physics: 'n' and 'types' are names now, not keywords",
          "n.phys\nusage:" in out and
          "types.phys (the listing is the `elements` command now)" in out,
          out[-900:])
    # a choice that works is one line (Liv 2026-12-07: the old reply,
    # usage and all, was hard to read as a success); before boot too,
    # with no CONFIGLEN line and no "(not configured yet)"
    check("physics: a choice is one line: name, types, when, file",
          "mfmx> phy dreg\nphysics: dreg (2 types from 16: DR Re; start DR), "
          "loaded "
          "at 'start': " in out and "dreg.phys\nmfmx> phy\n" in out,
          out[:1800])
    rc, pre = run("physics dreg\nphysics\nphysics nosuch\nphysics\n"
                  "physics bfbdreg\nquit\n")
    check("physics: before boot, plainly",
          "physics: dreg (2 types from 16: DR Re; start DR), "
          "loaded at "
          "'start': " in pre and "CONFIGLEN =" not in pre and
          "not configured" not in pre and
          "physics: dreg (applied at next 'start')" in pre, pre[:1500])
    check("physics: a missing file keeps the earlier choice",
          "physics: no file " in pre and
          pre.count("physics: dreg (applied at next 'start')") == 2,
          pre[:1500])
    check("physics: the old name bfbdreg says what it is called now",
          "bfbdreg.phys (bfbdreg is called default since 2026-12-09)" in pre,
          pre[-900:])
    check("physics: a phys name does not abbreviate ('phy dr')",
          "physics: no file" in out.split("mfmx> phy dr\n")[-1] and
          "dr.phys" in out.split("mfmx> phy dr\n")[-1], out[-600:])
    # a phys's file is NAME.phys since 2026-12-07; an old NAME.bcp is
    # not looked for, but the error says what to type
    rc, out = run("physics dreg.bcp\nelements bfb.bcp\nquit\n")
    check("physics: NAME.bcp says to try NAME",
          "dreg.bcp.phys (a phys is NAME.phys since 2026-12-07: try dreg)"
          in out and "try bfb)" in out, out[-900:])
    # default (was bfbdreg): bfb and dreg in one phys (sources shared,
    # xulam stdlib), loaded with no choice made; no start element, so
    # nothing autoseeds and seed wants a TYPE, as before (Liv 2026-12-09)
    rc, out = run("boot\nstart\nphysics\nelements\nseed 3\nquit\n")
    check("physics: default loads at start and lists all four types",
          "physics: default (images EWP) (loaded at 'start')" in out and
          "    16  BF1  BFB1\n    17  BF4  BFB4\n    18  DR   DReg\n"
          "    19  Re   Res" in out and "(start)" not in out and rc == 0,
          out[-1500:])
    check("physics: default seeds nothing unasked",
          "seeding type: nothing: default names no start element" in out,
          out[-2500:])
    rc, out = run("boot\nstart\nquit\n", extra_args=("--physics", "none"))
    check("physics: --physics none runs the compiled-in bfb",
          "EWP: no physics loaded (mock)" in out and
          "default.phys" not in out and
          "physics none (the compiled-in bfb)" in out, out[-1500:])
    # a bare name is looked for in the current directory first (an
    # out-of-tree xulam project; Liv 2026-12-07), then in the bindirs
    proj = tempfile.mkdtemp(prefix="selftest-proj-")
    root = os.path.join(EWD, "..", "..", "..", "..")
    physics = os.path.join(root, "physics")
    xulam = os.environ.get("XULAM_DIR") or os.path.join(root, "..", "XULAM")
    subprocess.run([sys.executable, "-m", "xulamc",     # XULAM's xulam
                    "@build.args", "--name", "MyProj",
                    "-o", os.path.join(proj, "gen"), "--phys-dir", proj],
                   cwd=os.path.join(physics, "phys", "dreg"),
                   env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
                        "PYTHONPATH": os.path.join(xulam, "src")},
                   capture_output=True, timeout=60)
    check("physics: xulam made MyProj.phys for the next check",
          os.path.isfile(os.path.join(proj, "MyProj.phys")),
          str(os.listdir(proj)))
    rc, out = run("physics MyProj\nelements MyProj\nphysics bfb\nquit\n",
                  extra_args=("--physics", "MyProj"), cwd=proj)
    mine = os.path.join(os.path.realpath(proj), "MyProj.phys")
    check("physics: a bare name finds NAME.phys in the current directory",
          out.count(mine) >= 2 and "  16  DR   DReg" in out
          and "bfb.phys" in out and proj not in out.split("physics bfb")[-1],
          out[-1500:])


def scenario_type_names():
    """decay and seed take a type's symbol or element name (bcpfile.
    type_number) as well as its number (Liv 2026-12-07: 'decay DR')."""
    rc, out = run("physics none\ndecay DR\nphysics dreg\ndecay DR\n"
                  "decay Res\ndecay dr\n"
                  "decay\ndecay 4 5\nboot\nstart\nmock\nseed 3 Re\n"
                  "seed 2 DReg\nseed 2 nope\nseed at 5 5 DR\nseed 2\nquit\n")
    check("types: a symbol not in the phys is refused, listing what is",
          "decay: no type 'DR' in" in out and "bfb.phys" in out and
          "BF1 BFB1 = 16" in out, out[:900])
    check("types: 'decay DR' and 'decay Res' in dreg",
          "start decay type: DR = 16 in dreg" in out and
          "start decay type: Res = 17 in dreg" in out, out[:1500])
    check("types: exact and case sensitive ('decay dr'), extra words",
          "decay: no type 'dr'" in out and
          out.count("start decay type: Res = 17 in dreg") == 2 and
          "usage: decay [TYPE]" in out, out[:2000])
    check("types: 'start' gives the chips the number", "decay=17" in out,
          out[-1500:])
    check("types: seed by symbol and by name, junk refused",
          "seeded 3/3 type 17" in out and "seeded 2/2 type 16" in out and
          "seed: no type 'nope'" in out, out[-1500:])
    check("types: seed at X Y SYMBOL; the default is the decay type",
          "Seed@5,5" in out and "seeded 2/2 type 17" in out, out[-1500:])
    rc, out = run("physics dreg\nboot\nstart\nmock\nquit\n",
                  extra_args=("--decay", "DR"))
    check("types: --decay DR", rc == 0 and "decay=16" in out, out[-1500:])


def scenario_defaults():
    """Liv 2026-12-07: a bare session runs like experiment.cmd set it up:
    no slowscans, elide on, events shortcut, zoom auto +shrink, dwell 2-4;
    --slowscan brings the scans back."""
    rc, out = run("tick slowscan\nzoom\nevents\nelide\ndwell\nquit\n")
    check("defaults: slowscan off, zoom auto +shrink, shortcut, elide on, "
          "dwell 2-4",
          "slowscan: off every 2s" in out and "zoom: auto +shrink" in out
          and "events mode: shortcut (" in out
          and "cache elision: on (" in out and "dwell 2-4s" in out, out)
    rc, out = run("tick slowscan\nquit\n", extra_args=("--slowscan",))
    check("defaults: --slowscan turns them on", "slowscan: on every 2s" in out,
          out)

    # the default config (default10.dtoml): only seam4, all four cards
    def bare(script, *a):
        env = dict(os.environ,                    MFMX_MOCK_SIMDIR=tempfile.mkdtemp(prefix="selftest-"))
        p = subprocess.run([sys.executable, CTL, "--mock", *a], input=script,
                           capture_output=True, text=True, timeout=90, env=env)
        return p.returncode, p.stdout + p.stderr
    rc, out = bare("boot\nquit\n")
    check("defaults: default10.dtoml boots seam4 on all four cards",
          rc == 0 and "; config " in out and
          "/config/default10.dtoml\n" in out and "CONFIGLEN =" not in out and
          "layout 'seam4', chips [0, 1, 2, 3]" in out, out[:1500])
    rc, out = bare("boot\nquit\n", "--layout", "seamtest")
    check("defaults: it offers no other layout",
          "unknown layout 'seamtest'; the config has ['seam4']" in out,
          out[:1500])


def scenario_args_and_c():
    """Too many arguments is an error, not ignored (Liv 2026-12-07:
    `status MySettings.dat` ran status); every command declares its
    most.  -c CMD (repeatable) runs commands from the command line, in
    order with -s FILEs, as one script."""
    rc, out = run("status x\nwhere a b\nstart now\ndecay 7 8\nseed 1 2 3 4 5\n"
                  "echo a b c d e f\nquit\n", extra_args=("--boot",))
    check("args: extra arguments refused, with the usage",
          "status: too many arguments ('x' is extra); usage: status" in out
          and "where: too many arguments ('a b' is extra)" in out and
          "start: too many arguments ('now' is extra)" in out and
          "decay: too many arguments ('8' is extra); usage: decay [TYPE]"
          in out and "seed: too many arguments ('5' is extra)" in out and
          "a b c d e f" in out and "seeding type" not in out, out[-2000:])
    rc, out = run("", extra_args=("--boot", "--abort-on-error",
                                  "--script-exit", "-c", "status x",
                                  "-c", "echo NEVER"))
    check("args: --abort-on-error stops at a line with extra arguments",
          rc == 1 and "too many arguments" in out and "NEVER" not in out,
          out[-800:])
    d = tempfile.mkdtemp(prefix="selftest-c-")
    f = os.path.join(d, "mid.cmd")
    with open(f, "w") as fh:
        fh.write("echo FROM-FILE\n")
    rc, out = run("echo FROM-STDIN\nquit\n",
                  extra_args=("--boot", "-c", "echo FIRST", "-s", f,
                              "-c", "physics dreg", "-c", "start",
                              "-c", "echo LAST"))
    i = [out.find(t) for t in ("FIRST", "FROM-FILE", "seeding type: DR",
                               "LAST", "FROM-STDIN")]
    check("-c: commands and -s files run in the order given, then stdin",
          rc == 0 and all(x >= 0 for x in i) and i == sorted(i), str(i))
    rc, out = run("echo NEVER\n", extra_args=("-c", "echo ONLY",
                                              "--script-exit"))
    check("-c: --script-exit quits when they are used up",
          rc == 0 and "ONLY" in out and "NEVER" not in out, out[-500:])
    # several commands in one -c, split at ';' outside quotes (2026-12-15)
    rc, out = run("echo NEVER\n",
                  extra_args=("-c", "echo ONE; echo 'TW;O' ;; echo THREE",
                              "--script-exit"))
    i = [out.find(t) for t in ("ONE", "TW;O", "THREE")]
    check("-c: 'A; B' is two commands; a quoted ';' and empty pieces are "
          "not", rc == 0 and all(x >= 0 for x in i) and i == sorted(i)
          and "NEVER" not in out, out[-500:])
    # ...on any line: typed, a piece after ';' may be a comment, \; is
    # text, a failing piece stops the rest
    rc, out = run("echo AA; echo BB  ; # a comment\necho CC\\;DD\n"
                  "nosuchcmd; echo SKIPPED\ndwell 0.25 0.75; dwell\nquit\n")
    said = out.splitlines()             # (the typed lines are echoed)
    check("';' splits typed lines too: comments, \\;, stop at a failure",
          "AA" in said and "BB" in said and "CC;DD" in said
          and "unknown command '#'" not in out
          and "unknown command 'nosuchcmd'; try 'help'" in said
          and "SKIPPED" not in said, out[-800:])
    check("dwell takes fractions of a second",
          "dwell 0.25-0.75s" in out, out[-800:])


def scenario_start_element():
    """A phys's start element (xulam --start; Liv 2026-12-07, after run
    20261207-031627 seeded native FB4 with test10 loaded) stands in for
    an unset decay: at 'start', for `seed` with no TYPE, in `decay`'s
    report and in settings.  decay, when set, still wins."""
    rc, out = run("physics dreg\ndecay\nsettings\nboot\nstart\nmock\n"
                  "seed 2\nquit\n")
    check("start element: physics shows it, decay says it will apply",
          "physics: dreg (2 types from 16: DR Re; start DR), loaded" in out
          and "start decay type: not set; at 'start': DR = 16, dreg's "
          "start element" in out and
          "# decay: not set; 'start' seeds DR = 16, dreg's start element"
          in out, out[:2500])
    check("start element: 'start' seeds it and says so; seed too",
          "seeding type: DR = 16, dreg's start element" in out and
          "decay=16" in out and "seeded 2/2 type 16" in out, out[-2500:])
    rc, out = run("physics dreg\ndecay Re\nboot\nstart\nmock\nquit\n")
    check("start element: a set decay still wins",
          "seeding type: decay Re" in out and "decay=17" in out,
          out[-2000:])
    # no decay, no start element: nothing seeds (Liv 2026-12-07: no EWP
    # default; the grid sits empty until a command seeds it).  The
    # default phys has none on purpose (Liv 2026-12-09), so the same.
    rc, out = run("boot\nstart\nmock\nseed 2\nseed 2 16\nquit\n")
    check("start element: neither: nothing autoseeds, said",
          "seeding type: nothing: default names no start element and "
          "decay is not set, so nothing autoseeds" in out and
          "decay=None" in out, out[-2000:])
    check("start element: neither: seed needs a TYPE",
          "seed: no TYPE given, and default names no start element and "
          "decay is not set" in out and
          "seeded 2/2 type 16" in out, out[-2000:])
    rc, out = run("boot\nstart\nmock\nseed 2\nquit\n",
                  extra_args=("--physics", "none"))
    check("start element: physics none: nothing autoseeds either",
          "seeding type: nothing: decay is not set and physics none (the "
          "compiled-in bfb) seeds nothing by itself, so nothing "
          "autoseeds" in out and
          "seed: no TYPE given, and decay is not set and physics none "
          "(the compiled-in bfb) seeds nothing by itself: give one (seed "
          "N TYPE)" in out, out[-2000:])


def scenario_settings():
    """settings (Liv 2026-12-07): every setting as the commands that set
    it; saved to a file and run with -s in a fresh session, it gives the
    same settings back.  Every value here is a non-default one."""
    d = tempfile.mkdtemp(prefix="selftest-settings-")
    f = os.path.join(d, "mine.cmd")
    change = ("physics dreg\ndecay DR\nautoseed off\nevents honest\n"
              "elide off\nptrace on\npolicy bigsnap\nclock busy\ndwell 1 5\n"
              "cycle repeat on\ncycle first 3\nbolt timeout RUN_EVENTS 7\n"
              "bolt diagnose off\nbolt dump lamers\nzoom 3\nzoom shrink off\n"
              "zoom inset on\n"
              "grid edges on\nnotch hold on\nzhd restart off\nfeed off\n"
              "tick slowscan on\ntick sensors period 120\nboot\ngrid off\n"
              "grid labels off\ngrid crosses tiny\nprints off\n"
              "autonuke on 10 20 50 60\ncycle holdat NEW_LEADER 5\n")
    rc, out = run(change + "settings\n" + f"settings {f}\nquit\n")
    first = out.split("mfmx> settings\n")[1].split("mfmx> ")[0]
    check("settings: every changed value is listed as its command",
          all(l in first.splitlines() for l in (
              "physics dreg", "decay DR", "autoseed off", "events honest",
              "elide off", "ptrace on", "policy bigsnap", "clock busy",
              "dwell 1 5", "cycle repeat on", "cycle first 3",
              "bolt timeout RUN_EVENTS 7", "bolt diagnose off",
              "bolt dump lamers", "zoom 3", "zoom shrink off",
              "zoom inset on",
              "grid edges on", "notch hold on", "zhd restart off",
              "feed off", "tick slowscan on", "tick sensors period 120",
              "grid off", "grid labels off",
              "grid crosses tiny", "prints off",
              "autonuke on 10 20 50 60")), first)
    check("settings: start-time ones first, state as a comment",
          first.index("physics dreg") < first.index("# any time:")
          < first.index("# after boot:") and
          "# state of this run, not restored: cycle holdat NEW_LEADER 5"
          in first, first)
    check("settings FILE writes them", rc == 0 and os.path.isfile(f) and
          f"written to {f}" in out, out[-600:])
    rc, out = run("settings\nquit\n", extra_args=("--boot", "-s", f))
    again = out.split("mfmx> settings\n")[1].split("mfmx> ")[0]
    body = lambda s: [l for l in s.splitlines()[1:]
                      if not l.startswith("# state")]
    check("settings: -s FILE in a fresh session gives them all back",
          body(again) == body(first),
          "\n".join(x for x in body(first) if x not in body(again)) or again)


def scenario_elide_and_repeat():
    rc, out = run("elide\nelide of\nelide on\nboot\nstart\nmock\n"
                  "status\nelide off\nquit\n")
    check("elide: default is on (since 2026-12-07)",
          out.split("cache elision: ")[1].startswith("on (applied at next"),
          out[:400])
    check("elide: off and on accepted", "cache elision: off (applied" in out
          and out.count("cache elision: on (applied") == 2, out[:600])
    check("elide: chips told at start (mock saw elide=True)", "elide=True" in out, out[-900:])
    check("elide: status shows it", "cache elision: on\n" in out, out[-900:])
    check("elide: refused after the code is deployed",
          "cache elision is applied when the code is deployed" in out, out[-500:])
    rc, out = run("boot\nstart\nmock\nquit\n")
    check("elide: default run tells chips elide=True", "elide=True" in out, out[-500:])
    rc, out = run("boot\nstart\nmock\nquit\n", extra_args=("--no-elide",))
    check("elide: --no-elide tells chips elide=False", "elide=False" in out, out[-500:])
    rc, out = run("cycle repeat\ncycle repeat on\ncycle rep of\ncycle repeat bogus\nquit\n")
    check("cycle repeat: default off, on accepted, bad value refused",
          "cycle repeat: off" in out and "cycle repeat: on" in out and rc == 0, out[-600:])


def scenario_ptrace():
    """ptrace (2026-12-18): the per-packet marks, off unless asked."""
    rc, out = run("ptrace\nptrace on\nptrace bogus\nboot\nstart\nmock\n"
                  "status\nptrace off\nquit\n")
    check("ptrace: default is off",
          out.split("packet trace: ")[1].startswith("off (applied at next"),
          out[:400])
    check("ptrace: on accepted, a bad value refused",
          "packet trace: on (applied" in out and "ptrace option" in out,
          out[:800])
    check("ptrace: chips told at start (mock saw ptrace=True)",
          "ptrace=True" in out, out[-900:])
    check("ptrace: status shows it", "packet trace: on\n" in out,
          out[-900:])
    check("ptrace: refused after the code is deployed",
          "the packet trace is applied when the code is deployed" in out,
          out[-500:])
    rc, out = run("boot\nstart\nmock\nquit\n")
    check("ptrace: a default run tells chips ptrace=False",
          "ptrace=False" in out, out[-500:])


def scenario_cache_policy():
    rc, out = run("policy\npolicy fourcorners\npolicy supercell\npolicy four\n"
                  "boot\nstart\nmock\nstatus\npolicy supercell\nquit\n")
    check("policy: default is fourcorners", "cache policy: fourcorners (applied at next" in out, out[:400])
    check("policy: fourcorners accepted (prefix 'four' too)",
          "cache policy: fourcorners (applied" in out, out[:600])
    check("policy: chips told at start (mock saw policy=1)", "policy=1" in out, out[-900:])
    check("policy: status shows it", "cache policy: fourcorners\n" in out, out[-900:])
    check("policy: refused after the code is deployed",
          "set it before 'start'" in out, out[-500:])
    rc, out = run("policy corners\npolicy fourcornersish\npolicy\nquit\n")
    check("policy: only unique prefixes of the real names (no 'corners' alias)",
          out.count("want one of supercell, fourcorners") == 2
          and "cache policy: fourcorners (applied" in out, out[-500:])
    rc, out = run("policy fourcorners\npolicy bogus\npolicy\nquit\n")
    check("policy: bad name explained, shell survives",
          "want one of supercell, fourcorners" in out and rc == 0, out[-500:])
    rc, out = run("policy ewsnap\ngrid edges on\ngrid edges\ngrid edges off\n"
                  "quit\n")
    check("grid edges: on/off without chips, says zig-zag under ewsnap",
          "grid edges on (zig-zag T=4 hub boundaries" in out
          and "grid edges off (zig-zag" in out, out[-600:])
    rc, out = run("policy ewsnap\nboot\nstart\nmock\nstatus\nquit\n")
    check("policy: ewsnap reaches the chips as policy=2",
          "cache policy: ewsnap (applied" in out and "policy=2" in out,
          out[-900:])
    rc, out = run("policy b\ngrid edges on\nboot\nstart\nmock\n"
                  "quit\n")
    check("policy: b (bigsnap, was ewsnap10) reaches the chips as policy=3, "
          "edges T=10",
          "cache policy: bigsnap (applied" in out and "policy=3" in out
          and "zig-zag T=10" in out, out[-900:])
    rc, out = run("policy ewsnap10\npolicy\nquit\n")
    check("policy: the old name ewsnap10 is still bigsnap (COMPAT)",
          "cache policy: bigsnap (applied" in out, out[-600:])
    rc, out = run("boot\nstart\nmock\nquit\n")
    check("policy: default run tells chips policy=1", "policy=1" in out, out[-500:])
    rc, out = run("policy supercell\nboot\nstart\nmock\nquit\n")
    check("policy: supercell opt-out tells chips policy=0", "policy=0" in out, out[-500:])


def scenario_dumpl1():
    sys.path.insert(0, EWD)
    import machine as MA
    seq = [MA.leximit(n) for n in (0, 1, 9, 10, 11, 99, 100, 999)]
    check("dumpl1: leximited counter", seq == ["10", "11", "19", "210", "211", "299", "3100", "3999"], str(seq))
    big = [MA.leximit(n) for n in (10**7, 10**8 - 1, 10**8, 10**9, 10**99)]
    check("dumpl1: leximited beyond 8 digits",
          big == ["81" + "0" * 7, "8" + "9" * 8, "919" + "1" + "0" * 8,
                  "9210" + "1" + "0" * 9, "93100" + "1" + "0" * 99], str(big[:4]))
    check("dumpl1: tags", MA.parse_tile_range("at023") == ((0, 0), (2, 2), (3, 3))
          and MA.parse_tile_range("at1ag-at2bz") == ((1, 2), (10, 11), (16, 35)),
          str(MA.parse_tile_range("at023")))
    rc, out = run("dumpl1 at023\nboot\nstart\ndumpl1 at023,at033\ndumpl1 at023-at047\n"
                  "dumpl1 at000-at099\ndumpl1 at023 at023\ndumpl1 at1zz\ndumpl1 at047-at023\n"
                  "dumpl1 junk\ndumpl1 023\ndumpl1 ae011\ndumpl1\nquit\n")
    check("dumpl1: two tiles in the first dir", "2 tile L1s written to " in out and "/dumps/10\n" in out, out[-1500:])
    check("dumpl1: range, next dir", "15 tile L1s written to " in out and "/dumps/11\n" in out, out[-1500:])
    check("dumpl1: range with non-tiles", "56 tile L1s written" in out and "44 not Tensix tiles" in out
          and "/dumps/12; 44" in out, out[-1500:])
    check("dumpl1: duplicates dumped once", "1 tile L1s written to " in out and "/dumps/13\n" in out, out[-1500:])
    check("dumpl1: chip not in the run", "no such chip: [1]" in out, out[-1500:])
    check("dumpl1: backwards range and junk refused", "runs backwards" in out and "bad tile tag" in out and rc == 0,
          out[-1500:])
    check("dumpl1: prefix required, other tile types refused",
          "bad tile tag '023'" in out and "tile type 'e' is not supported" in out, out[-1500:])
    check("dumpl1: usage", "usage: dumpl1" in out, out[-1500:])


def scenario_who():
    import json
    who = {"100,200": [0, 81, True, True, 118, 4, 142],      # ring painter, 24 epochs old
           "7,9": [2, 15, False, False, 0, 4, -1]}          # epoch unknown
    rc, out = run("boot\nstart\nwho 100 200\nwho 7 9\nwho 5 5\nwho 5000 1\nwho\nwho a b\nquit\n",
                  env_extra={"MFMX_MOCK_WHO": json.dumps(who)})
    check("who: ring painter, hub tag, epoch lag",
          "who (100,200): last painted by at0e7 bh0:81 from its S/E CACHE RING" in out
          and "epoch 118, 24 behind the newest seen (142)" in out
          and "hub-relative pixel (100,92)" in out, out[-900:])
    check("who: unknown epoch, self sites",
          "who (7,9): last painted by at223 bh2:15 from its own SELF sites" in out
          and "epoch unknown" in out, out[-900:])
    check("who: never painted, out of range, usage, junk",
          "nobody has painted that pixel" in out and "outside the 1920x1080" in out
          and "usage: who X Y" in out and "must be integers" in out, out[-900:])


def scenario_specks_who():
    """zoom specks' hub-truth: dump + decode + HUB: EMPTY / type N (fake dump)."""
    import struct, tempfile, types, json
    sys.path.insert(0, os.path.join(HERE, ".."))
    sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "..", "scripts", "l1dump"))
    os.environ["MFMX_MOCK_WHO"] = json.dumps({
        "10,10": [0, 15, False, True, 40, 4, 51, 30, 40],     # SELF, hub holds type 4
        "20,20": [0, 15, False, True, 40, 4, 51, 31, 41]})    # SELF, hub says empty
    import l1grid, machine
    tmp = tempfile.mkdtemp()
    addr = 0x1000
    l1 = bytearray(addr + l1grid.W * l1grid.H * l1grid.ATOM + 8)
    def put(x, y, ty):      # a parity-valid atom word of that type
        w = next(w for w in range(ty, 1 << 16, 1 << 9) if l1grid.valid_parity(w))
        struct.pack_into("<H", l1, addr + (x * l1grid.H + y) * l1grid.ATOM, w)
    put(30, 40, 4)
    mp = os.path.join(tmp, "hub.map")
    open(mp, "w").write("  0x%x  MFM::theT6Grid\n" % addr)
    os.environ["MFMX_HUB_MAP"] = mp
    sys.path.insert(0, os.path.join(HERE, "mfmx"))
    fake = types.SimpleNamespace(M=__import__("MFMx"))
    fake.tlbi_to_noc = machine.Machine.tlbi_to_noc
    fake.who_row = lambda x, y: machine.Machine.who_row(fake, x, y)
    fake.hist_text = lambda pt: machine.Machine.hist_text(fake, pt)
    fake.hub_map_path = lambda: machine.Machine.hub_map_path(fake)
    def dumpl1(tags):
        d = os.path.join(tmp, "dumps"); os.makedirs(d, exist_ok=True)
        for t in tags:
            open(os.path.join(d, t + ".l1"), "wb").write(bytes(l1))
        fake.last_dump_dir = d
        return "ok"
    fake.dumpl1 = dumpl1
    rows = machine.Machine.specks_who(fake, [(10, 10), (20, 20)])
    check("specks_who: hub value read from the dump",
          len(rows) == 2 and "HUB: type 4" in rows[0] and "HUB: EMPTY" in rows[1]
          and "site (30,40)" in rows[0], str(rows))
    # a RING painter: its own cache copy is empty, the OWNER (tlbi 16) holds 4
    os.environ["MFMX_MOCK_WHO"] = json.dumps({
        "10,10": [0, 15, False, True, 40, 4, 51, 30, 40],
        "20,20": [0, 15, False, True, 40, 4, 51, 31, 41],
        "30,30": [0, 15, True, True, 40, 4, 51, 5, 6],
        "31,31": [0, 15, True, True, 40, 4, 51, 5, 6],
        "32,32": [0, 15, True, True, 40, 4, 51, 30, 40]})
    os.environ["MFMX_MOCK_OWNER"] = json.dumps({"30,30": [0, 16, 30, 40],
                                                "31,31": [0, 16, 31, 41],
                                                "32,32": [0, 16, 31, 41]})
    os.environ["MFMX_MOCK_HIST"] = json.dumps({"30,30": [
        [True, True, 4, 150, 1], [True, False, 0, 150, 0], [False, False, 4, 148, 1]]})
    rows = machine.Machine.specks_who(fake, [(30, 30)])
    check("specks_who: RING row also reads the OWNER hub's SELF",
          len(rows) == 1 and "HUB: EMPTY" in rows[0] and
          "OWNER at0" in rows[0] and "type 4" in rows[0].split("OWNER")[1],
          str(rows))
    check("specks_who: RING, owner holds an atom: not a TURD",
          "TURD" not in rows[0], str(rows))
    rows3 = machine.Machine.specks_who(fake, [(31, 31), (32, 32)])
    check("specks_who: RING with ring AND owner empty: TURD",
          "=> TURD" in rows3[0], str(rows3))
    check("specks_who: ring holds atom, owner empty: kept band, not TURD",
          "TURD" not in rows3[1] and "kept band" in rows3[1], str(rows3))
    rows2 = machine.Machine.specks_who(fake, [(20, 20)])
    check("specks_who: SELF painter, own site empty: TURD",
          "=> TURD" in rows2[0], str(rows2))
    check("specks_who: HIST newest first, dropped marked",
          "HIST: R4@e150v < S0@e150s < -S4@e148v" in rows[0], str(rows))
    os.environ["MFMX_HUB_MAP"] = os.path.join(tmp, "nope.map")
    rows = machine.Machine.specks_who(fake, [(10, 10)])
    check("specks_who: missing hub.map is said, not raised",
          "hub truth unavailable" in rows[-1], str(rows))


def scenario_specks_refresh():
    """zoom specks refresh: ask every listed speck's hubs, look again, count repairs."""
    import types
    import numpy as np
    sys.path.insert(0, EWD)
    sys.path.insert(0, os.path.join(HERE, "mfmx"))
    import machine, zoomview
    mock = __import__("MFMx")
    mock._refreshed.clear()
    fake = types.SimpleNamespace(M=mock)
    fake.specks_refresh = lambda pts: machine.Machine.specks_refresh(fake, pts)
    fake.refresh_stats_text = lambda: machine.Machine.refresh_stats_text(fake)
    n = machine.Machine.specks_refresh(fake, [(10, 10), (20, 20), (30, 30)])
    check("specks_refresh: asks the hubs behind every point",
          n == 3 and mock._refreshed == [(10, 10), (20, 20), (30, 30)], str(n))
    check("refresh_stats_text: totals line",
          "3 sites asked, 3 answered, 0 turds" in machine.Machine.refresh_stats_text(fake))
    class ZV(zoomview.ZoomView):
        looks = 0
        def specks(self, img, radius=5):
            return (np.array([10, 20]), np.array([10, 20]))
        def occupied_mask(self, img):
            ZV.looks += 1
            m = np.zeros((40, 40), bool)
            m[10, 10] = m[20, 20] = True
            if ZV.looks >= 2:       # the look after the refresh: (20,20) repainted empty
                m[20, 20] = False
            return m
    z = ZV()
    out = z.specks_report(None, 5, annotate=lambda pts: ["a", "b"], later=lambda: None,
                          refresh=lambda pts: len(pts), refresh_wait=0.0)
    check("specks_report refresh: line counts the repaired turd",
          "refresh asked 2 hubs about 2 specks; 1 repainted empty" in out, out)
    check("specks_report refresh: only the repaired row is marked",
          "a STILL" in out and "b STILL REPAIRED" in out, out)
    mock._refreshed.clear()


def scenario_zoom_by_type():
    """Auto zoom's box by atom type (Liv 2026-12-10): a black atom (a
    drained Mixer) is occupied; [0] (no census pass yet) falls back to
    the pixels; [1] (nothing occupied) keeps the box."""
    import numpy as np
    sys.path.insert(0, EWD)
    import zoomview
    img = np.zeros((1080, 1920, 3), np.uint8)
    img[:] = zoomview.EMPTY_BGR
    img[500:520, 1500:1520] = (200, 200, 200)   # a bright patch, east
    z = zoomview.ZoomView()
    z.box_fn = lambda: [1, 100, 200, 300, 400]  # black atoms, west
    z.apply(img)
    check("zoom by type: the box is the occupied atoms', not the pixels'",
          z.box == [100, 200, 300, 400] and "(by type)" in z.status(),
          z.status())
    z = zoomview.ZoomView()
    z.box_fn = lambda: [0]
    z.apply(img)
    check("zoom by type: before the first census pass, the pixels",
          z.box == [1500, 500, 1520, 520] and "(by pixels)" in z.status(),
          z.status())
    z.box_fn = lambda: [1]
    z.apply(img)
    check("zoom by type: nothing occupied keeps the box",
          z.box == [1500, 500, 1520, 520] and "(by type)" in z.status(),
          z.status())
    rc, out = run("boot\nstart\nfeed on\nwait 1.5\nzoom\nquit\n",
                  env_extra={"MFMX_MOCK_OCCBOX": "10,20,300,400"})
    check("zoom by type: mfmxctl's zoom reads the QuietBox's box",
          "(by type)" in out, out[-600:])


def scenario_zhd():
    import json
    rows = [(0, 81, 3270179, 12, 0, 40, 1, True, 3270179, 123456, 125, 2, 0, True),   # at0e7, asked, waiting
            (0, 15, 19900001, 0, 3, 0, 0, False, 0, 0, 0, 0, 0, False),                 # at023, healthy
            (2, 111, 500, 5, 0, 0, 1, False, 400, 9000, 9, 1, 1, False)]                # restarted
    rc, out = run("boot\nstart\nzhd\nzhd all\nzhd restart off\nzhd restart on\nzhd restart maybe\nquit\n",
                  env_extra={"MFMX_MOCK_ZHD": json.dumps(rows)})
    check("zhd: summary counts", "3 report streams, 1 desynced, 1 recovered" in out
          and "3 intact reports carried a bad atom" in out, out[-900:])
    check("zhd: restarts done and pending", "1 restarts done, 1 requested and waiting" in out
          and "restart requested, waiting for the hub" in out, out[-900:])
    check("zhd: restart switch", "requests OFF" in out and "zhd restart: requests ON" in out
          and "unknown zhd restart 'maybe'" in out, out[-900:])
    check("zhd: names the desynced hub with the break point",
          "at0e7 bh0:81 DESYNCED" in out and "broke at report 3270179" in out
          and "garbage" in out, out[-900:])
    check("zhd: 'all' lists healthy hubs too", "at023 bh0:15 ok" in out, out[-900:])
    rc, out = run("boot\nstart\nzhd break at0a7,at323 at023 ae011 at0zz junk\nzhd break\nquit\n")
    check("zhd break: tags mapped, chip/tile errors named",
          "at0a7: one compressed byte will be dropped (bh0:" in out
          and "at323: no report stream there" in out and "at023: one compressed byte" in out
          and "ae011:" in out and "at0zz: not a Tensix tile" in out and "junk:" in out
          and "usage: zhd break" in out, out[-900:])
    sys.path.insert(0, EWD)
    import machine as MA
    check("zhd break: noc -> tlbi is the inverse of tlbi -> noc for all 140 tiles",
          all(MA.Machine.noc_to_tlbi(*MA.Machine.tlbi_to_noc(t)) == t for t in range(140))
          and MA.Machine.noc_to_tlbi(10, 7) == 77 and MA.Machine.noc_to_tlbi(14, 7) == 81
          and MA.Machine.noc_to_tlbi(8, 7) is None and MA.Machine.noc_to_tlbi(2, 12) is None)
    rc, out = run("boot\nstart\nzhd\nquit\n")
    check("zhd: no rows is not an error", rc == 0 and "0 report streams" not in out and "no report streams" in out, out[-500:])


def scenario_hubgeom():
    repo = os.path.abspath(os.path.join(EWD, "..", "..", "..", ".."))
    p = subprocess.run(["scripts/hubgeom/hubgeom_check.sh"], cwd=repo,
                       capture_output=True, text=True, timeout=90)
    check("hubgeom: Python and C++ geometry agree", p.returncode == 0 and "PASS hubgeom" in p.stdout,
          p.stdout[-400:] + p.stderr[-400:])


def banner_free(out):
    """out without the banner lines that carry git subjects ('mfmxctl
    HEAD:', and since 2026-12-19 'XULAM built:', 'XULAM checkout
    now:'), which may contain any word (a commit message once said
    'superseded')."""
    return "\n".join(l for l in out.split("\n")
                     if not l.startswith(("mfmxctl HEAD:", "XULAM built:",
                                          "XULAM checkout now:")))


def scenario_runsum():
    """mfmxctl leaves runsum.txt and send-RUNDIR.tgz in the run directory."""
    import re
    import tarfile
    import tempfile
    # the build's BuildInfo.py (cmake/WriteBuildInfo.cmake): its XULAM
    # reaches the banner and runsum's 'run' section; a XULAM_DIR with no
    # checkout adds no 'checkout now' line
    binfo = os.path.join(tempfile.mkdtemp(prefix="binfo"), "BuildInfo.py")
    with open(binfo, "w") as f:
        f.write('XULAM = "abc1234 a test subject"\n'
                'XULAM_DIR = "/nonexistent/XULAM"\nMFMX = "x"\n')
    rc, out = run(FAST + "start\nshoot HOLD_AT_BIRTH 0\nwaitbolt\n"
                  "shoot NEW_LEADER 2 1\nwaitbolt\nquit\n",
                  extra_args=("--boot",),
                  env_extra={"MFMX_BUILDINFO": binfo})
    check("runsum: the banner names the XULAM the build compiled",
          "XULAM built: abc1234 a test subject" in out
          and "XULAM checkout now:" not in out, out[:600])
    m = re.search(r"run summary: (\S+/runsum\.txt); send (\S+/send-[^/\s]+\.tgz)", out)
    check("runsum: shutdown reports the files", rc == 0 and m is not None,
          out[-500:])
    if not m:
        return
    # trouble lines: a healthy run has none, even with settings, status
    # and zhd output (Liv 2026-12-07: `bolt timeout ...`, `bolt
    # timeouts: ...` and `0 desynced` were counted); a real TIMEOUT is
    sys.path.insert(0, EWD)
    import runsum
    check("runsum: settings, status and zhd lines are not trouble",
          not any(runsum.is_trouble(l) for l in (
              "bolt timeout RUN_EVENTS 10",
              "bolt timeouts: HOLD_AT_BIRTH=60s NEW_LEADER=60s "
              "RUN_EVENTS=10s  diagnose-on-timeout=True",
              "zhd: 140 report streams, 0 desynced; 0 restarts done"))
          and runsum.is_trouble("bolt #7 RUN_EVENTS(3) TIMEOUT 10.006s")
          and runsum.is_trouble("zhd: 140 report streams, 2 desynced"),
          "is_trouble")
    # a command's exception reaches Shell.on_trouble (mfmxctl: a TROUBLE
    # record); a refused or unknown command does not
    from shell import Shell
    sh = Shell(fd=os.open(os.devnull, os.O_RDONLY),
               out=open(os.devnull, "w"))
    told = []
    sh.on_trouble = lambda what, note: told.append((what, note))

    def boom(args):
        raise RuntimeError("kaboom")
    sh.command("boom", boom, "boom: raises", maxargs=0)
    sh.dispatch("boom")
    sh.dispatch("nosuchcommand")
    sh.dispatch("boom extra")
    check("runsum: a command's exception is trouble, a bad line is not",
          told == [("command", "boom: RuntimeError: kaboom")], str(told))
    names = tarfile.open(m.group(2)).getnames()
    check("runsum: send-RUNDIR.tgz has the summary, console and misc logs",
          "runsum.txt" in names and "console.txt" in names
          and any(n.startswith("misc/") for n in names), str(names))
    text = open(m.group(1)).read()
    check("runsum: summary has consensus times and the command line",
          "NEW_LEADER" in text and "mfmxctl.py --mock" in text, text[:600])
    check("runsum: the 'run' section names the build's XULAM",
          "XULAM built: abc1234 a test subject" in text, text[:600])
    check("runsum: a healthy run has no trouble records, no crash lines",
          "trouble records: 0\n" in text
          and "crash lines in the console: 0" in text,
          text[text.find("== console highlights"):][:600])
    check("runsum: summary times itself, report gives the total",
          re.search(r"== runsum timing\nstarted \d{4}-\d\d-\d\d [0-9:]+.*"
                    r", took [0-9.]+ s \(tile logs [0-9.]+ s\)", text)
          is not None and re.search(r"KB; [0-9.]+ s in all\)", out)
          is not None, text[-300:])

    # torn bolts: BOLTR_TORN marks in fake tile logs (the mock writes none)
    sys.path.insert(0, os.path.join(HERE, ".."))
    import runsum
    d = tempfile.mkdtemp(prefix="runsum-torn-")
    os.mkdir(os.path.join(d, "tiles"))
    logs = {"at0a6": ["{13:146 1 0 10,6 hb .sw:340:b60.}",
                      "{63:248 2 0 10,6 hb BOLTR_TORN:db.}"],
            "at0a7": ["{63:248 2 0 11,6 hb BOLTR_TORN:db.}",
                      "{63:248 9 0 11,6 hb BOLTR_TORN:dc.}"],
            "at0a8": ["{13:146 1 0 12,6 hb .sw:340:b60.}"]}
    for name, ls in logs.items():
        with open(os.path.join(d, "tiles", name + ".mfmk"), "w") as f:
            f.write("\n".join(ls) + "\n")
    s = runsum.scan_tiles(d)
    torn = "\n".join(runsum.torn_bolts(s))
    check("runsum: counts BOLTR_TORN marks per tile and seq",
          "3 marks on 2 tiles, 2 distinct seq" in torn and "db x2" in torn
          and len(s.used) == 2, torn)
    os.remove(os.path.join(d, "tiles", "at0a7.mfmk"))
    with open(os.path.join(d, "tiles", "at0a6.mfmk"), "w") as f:
        f.write("{13:146 1 0 10,6 hb .sw:340:b60.}\n")
    torn = "\n".join(runsum.torn_bolts(runsum.scan_tiles(d)))
    check("runsum: says so when no bolt was torn",
          "none in 2 tile logs" in torn
          and "no waits in 2 tile logs" in torn, torn)

    # body checksum waits (2026-12-12): BOLTR_BADSUM:SEQ, then
    # BOLTR_SUMOK:SEQ:FAILS when it passed; one tile never passed
    with open(os.path.join(d, "tiles", "at0a6.mfmk"), "w") as f:
        f.write("{63:270 5 0 10,6 hb BOLTR_BADSUM:9d.}\n"
                "{63:281 5 0 10,6 hb BOLTR_SUMOK:9d:3.}\n")
    with open(os.path.join(d, "tiles", "at0a8.mfmk"), "w") as f:
        f.write("{63:270 5 0 12,6 hb BOLTR_BADSUM:9d.}\n")
    torn = "\n".join(runsum.torn_bolts(runsum.scan_tiles(d)))
    check("runsum: counts body checksum waits and their failed checks",
          "2 waits on 2 tiles, 1 distinct seq" in torn
          and "9d x2" in torn and "resolved 1 (failed checks max 3" in torn
          and "1 never passed" in torn, torn)

    # the console transcript keeps its head on long runs (2026-12-15)
    import shell as _shell
    tr = _shell.Transcript(head=3, tail=4)
    tr.extend(f"l{i}" for i in range(12))
    got = list(tr)
    check("transcript: the first lines, one 'dropped' line, the last lines",
          got[:3] == ["l0", "l1", "l2"] and got[-4:] == ["l8", "l9", "l10",
                                                         "l11"]
          and "5 console lines dropped" in got[3] and len(got) == 8
          and len(tr) == 8, got)
    tr2 = _shell.Transcript(head=3, tail=4)
    tr2.extend(["a", "b"])
    check("transcript: a short console is kept whole, no marker",
          list(tr2) == ["a", "b"], list(tr2))

    # the parallel tile scan (2026-12-13) equals the serial one
    d2 = tempfile.mkdtemp(prefix="runsum-par-")
    os.mkdir(os.path.join(d2, "tiles"))
    for i in range(20):
        with open(os.path.join(d2, "tiles", f"at0{i:02x}.mfmk"), "w") as f:
            f.write(f"{{13:146 1 0 10,6 hb .sw:{300 + i:x}:b60.}}\n"
                    f"{{32:1 2 0 10,6 hb .cp:{i % 3}.}}\n"
                    "---12.5---\n"
                    f"{{13:119 3 0 10,6 hb .pt:7:1000:{i + 1:x}:55.}}\n"
                    + ("{63:270 5 0 10,6 hb BOLTR_BADSUM:9d.}\n"
                       if i % 7 == 0 else ""))
    ser = vars(runsum.scan_tiles(d2, workers=1))
    par = vars(runsum.scan_tiles(d2, workers=3))
    check("runsum: the parallel tile scan equals the serial one",
          ser == par and ser["files"] == 20 and ser["badsum"] == 3,
          {k: (ser[k], par[k]) for k in ser if ser[k] != par[k]})

    # physics failures (Liv 2026-12-10): `.pf`/`.pw` marks, decoded with
    # FailCodes.h, the run's build/FileIDs.py and the tree's source line
    # (here a bytecode BF_TYPE in a type 11 atom: BAD_CAST is FailCodes'
    # 25th code; the line of its FAIL is looked up in Physics.cpp, so
    # edits above it do not break this)
    pf_none = "\n".join(runsum.physics_failures(runsum.scan_tiles(d), d,
                                                os.path.join(d, "misc")))
    check("runsum: says so when no physics failed",
          "== physics failures" in pf_none and
          "none in 2 tile logs" in pf_none, pf_none)
    pfd = tempfile.mkdtemp(prefix="runsum-pf-")
    for sub in ("tiles", "misc", "build"):
        os.mkdir(os.path.join(pfd, sub))
    with open(os.path.join(pfd, "build", "FileIDs.py"), "w") as f:
        f.write('PATHS = {13: "/srcs/cross/images/ewp/src/Physics.cpp"}\n'
                "IDS = {}\n")
    want = "case xulam::vm::BF_TYPE: FAIL(BAD_CAST);"
    phys_cpp = os.path.join(EWD, "..", "..", "..", "cross", "images", "ewp",
                            "src", "Physics.cpp")
    with open(phys_cpp) as f:
        line = next(i for i, t in enumerate(f, 1) if want in t)
    pfv, pwv = 25 << 9 | 11, 13 << 16 | line
    with open(os.path.join(pfd, "tiles", "at0a6.mfmk"), "w") as f:
        f.write(f"{{13:352 1 0 10,6 hb .pf:{pfv}.}}\n"
                f"{{13:354 1 0 10,6 hb .pw:{pwv}.}}\n"
                f"{{13:352 2 0 10,6 hb .pf:{pfv}.}}\n")
    pf = "\n".join(runsum.physics_failures(runsum.scan_tiles(pfd), pfd,
                                           os.path.join(pfd, "misc")))
    check("runsum: decodes physics failure marks",
          "2 .pf marks on 1 tiles" in pf and
          f".pf:{pfv} x2: FAIL BAD_CAST, center type 11" in pf and
          f"Physics.cpp:{line}  <- {want}" in pf, pf)

    # what the phys prints (prints.py): a String, an Int, a text over two
    # marks, an object; a failed event's; a torn one; the EWP's own limit;
    # and the same as a run goes on, a mark cut in the middle of its line
    import prints
    em = tempfile.mkdtemp(prefix="runsum-em-")
    os.mkdir(os.path.join(em, "tiles"))
    log = os.path.join(em, "tiles", "at1c6.mfmk")
    mark = "{{13:99 1 0 10,6 hb .{}.}}\n".format
    text = (mark("em:10:1:0:2:100:5:220:fffffffd") + "---12.500---\n"
            + mark("em:11:2:0:4:820:6c6c6548:820:6f77206f:818:646c72")
            + mark("em:11:2:3:4:922:220010") + mark("ed:7")
            + mark("em:10:1:0:2:320:9"))
    with open(log, "w") as f:
        f.write(text[:90])
    phys = prints.Phys(None, {16: "Foo", 17: "Bar"})
    phys.strings = {5: "hi\nthere"}.get
    live = prints.Follower(em)
    got = live.new()
    with open(log, "a") as f:
        f.write(text[90:])
    got += live.new()
    check("prints: followed live, whatever the reads cut",
          [e.line(phys) for e in got] == [
              "at1c6 Foo: hi\\nthere -3", "at1c6 Bar (FAILED): Hello world"]
          and live.new() == [] and live.dropped() == 7,
          repr([e.line(phys) for e in got]))
    with open(log, "a") as f:
        f.write(mark("em:10:1:0:1:501:1") + mark("em:11:0:0:2:922:30010:a20:2a"))
    got = live.new()
    check("prints: a torn event is left out, an object whole",
          [e.line(phys) for e in got] == [
              "at1c6 Foo: true", "at1c6 Bar (no change): Foo{0x2a}"],
          repr([e.line(phys) for e in got]))
    ts = runsum.scan_tiles(em)
    em_lines = "\n".join(runsum.physics_prints(ts, em))
    check("runsum: lists what the phys printed",
          "4 events printed, on 1 tiles; 7 more not logged" in em_lines
          and ts.prints_torn == 1 and "(String 5) -3" in em_lines, em_lines)
    check("runsum: says so when nothing printed",
          runsum.physics_prints(runsum.scan_tiles(pfd), pfd)[-1] == "none")

    # physics timing: any type, named from the run's ELEMENT records
    # (Liv 2026-12-07: test10's DR, type 9, had no timing); a run with
    # none names 7 and 8 as bfb's bytecode FB1/FB4, as before
    pt = tempfile.mkdtemp(prefix="runsum-pt-")
    os.mkdir(os.path.join(pt, "tiles"))
    os.mkdir(os.path.join(pt, "misc"))
    with open(os.path.join(pt, "tiles", "at0a6.mfmk"), "w") as f:
        f.write("---100---\n"
                "{5:116 1 0 10,6 hb .pt:9:3e8:2710:3e8.}\n"
                "{5:116 2 0 10,6 hb .pt:7:800:c80:0.}\n"
                "{5:116 3 0 10,6 hb .pt:4:100:64:0.}\n")
    plain = "\n".join(runsum.physics_timing(runsum.scan_tiles(pt),
                                            os.path.join(pt, "misc")))
    with open(os.path.join(pt, "misc", "mfmxctl-ELEMENT.mfmk"), "w") as f:
        f.write("{1:2 1 5 0,0 hp ELEMENT type=7 sym=BF1 name=BFB1 "
                "phys=test10.phys}\n"
                "{1:2 1 5 0,0 hp ELEMENT type=9 sym=DR name=DReg start=yes "
                "phys=test10.phys}\n")
    named = "\n".join(runsum.physics_timing(runsum.scan_tiles(pt),
                                            os.path.join(pt, "misc")))
    check("runsum: physics timing names every type from ELEMENT records",
          "type 9 (DR DReg): 1000 events on 1 tiles, 10 cycles/event, "
          "1.0 bytecode insns/event" in named
          and "type 7 (BF1 BFB1): 2048 events" in named
          and "type 4 (FB1 native): 256 events" in named
          and "timed events per" in named and "share" not in named
          and "bytecode / native, FB1" in named
          and "type 7 (FB1 bytecode)" in plain and "type 9 (type 9)" in plain,
          named + "\n--\n" + plain)
    # a phys whose type 7 is not BFB1 (blinky's MyElement): no FB1 ratio
    with open(os.path.join(pt, "misc", "mfmxctl-ELEMENT.mfmk"), "w") as f:
        f.write("{1:2 1 5 0,0 hp ELEMENT type=7 sym=ME name=MyElement "
                "start=yes phys=blinky.phys}\n")
    other = "\n".join(runsum.physics_timing(runsum.scan_tiles(pt),
                                            os.path.join(pt, "misc")))
    check("runsum: no FB1 bytecode/native ratio when type 7 is not BFB1",
          "type 7 (ME MyElement)" in other
          and "bytecode / native" not in other, other)

    # the clock the host gave the tiles, from the head of all.mfmk
    with open(os.path.join(d, "all.mfmk"), "w") as fh:
        for c in range(4):
            fh.write(f"CodeManager.cpp:200: AICLK 1350 MHz from "
                     f"/sys/class/tenstorrent/tenstorrent!{c}/tt_aiclk\n")
    hc = "\n".join(runsum.host_aiclk(d))
    check("runsum: reports the AI clock the host gave the tiles",
          "1350 MHz from /sys/class/tenstorrent/tenstorrent!0/tt_aiclk x1"
          in hc and hc.count(" x1") == 4, hc)


def scenario_records():
    """Every converted misc log writes records (docs/MARKS.md) that name
    their source line, and runsum reads them: BOLT (fire, done, lamers),
    CYCLE (begin, done, frozen), NUKE shoot, SEED, CLOCK, LIVEAER, in
    misc/*.mfmk files."""
    import json
    import re
    import tarfile
    sys.path.insert(0, EWD)
    import Records
    # a fake id table: each producer file gets its own id
    ids = {"machine.py": 1, "machine_bolts.py": 2, "sequencer.py": 3,
           "cmd_machine.py": 4, "machine_clock.py": 5, "machine_boot.py": 6,
           "machine_frames.py": 7}
    fids = os.path.join(tempfile.mkdtemp(prefix="selftest-fids-"),
                        "FileIDs.py")
    with open(fids, "w") as fh:
        fh.write("PATHS = {\n" + "".join(
            f'    {i}: "/srcs/host/python/EWD/{n}",\n'
            for n, i in ids.items())
            + "}\nIDS = {p: i for i, p in PATHS.items()}\n")
    # the census (2026-12-09): fixed counts over the 1918 x 1080 sites
    cen = {"0": 1500000, "16": 500000, "17": 71440}
    rc, out = run("boot\nclock busy\nstart\n" + CYC + "seed 2 16\nnuke 100 50 20\n"
                  "mock lamers 0 5 6 cmd RUN_EVENTS\n"
                  "bolt timeout RUN_EVENTS 0.5\ncycle start\nwait 2.5\n"
                  "census\ncensus so ty d\ncensus max 2\ncensus off\n"
                  "census on\ncensus h\ncensus s\ncensus sh x\n"
                  "census max 99\ncensus sort size\n"
                  "overlay\noverlay d 70\noverlay dim 101\noverlay dim x\n"
                  "settings\nquit\n",
                  env_extra={"MFMX_FILEIDS": fids, "MFMX_MOCK_COLORS": "1",
                             "MFMX_MOCK_CENSUS": json.dumps(cen)})
    m = re.search(r"run summary: (\S+/runsum\.txt)", out)
    check("records: run ends with a summary", m is not None, out[-800:])
    if not m:
        return
    misc = os.path.join(os.path.dirname(m.group(1)), "misc")
    text = open(m.group(1)).read()

    def recs(key, kind):
        p = os.path.join(misc, f"mfmxctl-{key}.mfmk")
        lines = open(p).read().splitlines() if os.path.isfile(p) else []
        return list(Records.records(lines, kind))

    def ev(rs, e):
        return [r for r in rs if r.get("event") == e]

    bolt = recs("BOLT", "BOLT")
    done = ev(bolt, "done")
    lam = ev(bolt, "lamers")
    check("records: BOLT fire/done/lamers",
          ev(bolt, "fire") and done
          and any(d.get("state") == "timeout" for d in done)
          and any(l.get("chip") == "bh0" and l.get("tlbis") == "5-6"
                  for l in lam)
          and all(d.num("secs", "s") >= 0 for d in done),
          "\n".join(r.text for r in bolt[-6:]))
    cyc = recs("CYCLE", "CYCLE")
    check("records: CYCLE begin/done/frozen",
          ev(cyc, "begin") and ev(cyc, "done")
          and any(f.get("step") == "RUN_EVENTS" and "lamers" in f.get("why")
                  for f in ev(cyc, "frozen")),
          "\n".join(r.text for r in cyc[-6:]))
    el = recs("ELEMENT", "ELEMENT")
    check("records: ELEMENT per type of the phys run (default)",
          {(e.get("type"), e.get("sym"), e.get("name")) for e in el}
          >= {("16", "BF1", "BFB1"), ("17", "BF4", "BFB4"),
              ("18", "DR", "DReg"), ("19", "Re", "Res")}
          and all(e.get("phys") == "default.phys" for e in el)
          and not [e.get("type") for e in el if e.has("start")],
          "\n".join(e.text for e in el))
    tr = recs("TROUBLE", "TROUBLE")
    whats = [t.get("what") for t in tr]
    check("records: TROUBLE open first, then the timeout and the freeze",
          whats[:1] == ["open"] and "timeout" in whats and "frozen" in whats
          and all(t.num("t", "s") >= 0 for t in tr),
          "\n".join(t.text for t in tr))
    check("records: runsum lists trouble from the records",
          re.search(r"trouble records: \d+ \(frozen 1, timeout 1\)", text)
          is not None and "crash lines in the console: 0" in text,
          text[text.find("== console highlights"):][:900])
    nk = ev(recs("NUKE", "NUKE"), "shoot")
    check("records: NUKE shoot with its disc",
          len(nk) == 1 and nk[0].num("x") == 100 and nk[0].num("y") == 50
          and nk[0].num("r2") == 400, str(nk))
    sd = recs("SEED", "SEED")
    check("records: SEED x2, type 16, sites",
          len(sd) == 2 and all(s.get("type") == "16" and s.get("ok") == "yes"
                               and s.has("x") for s in sd), str(sd))
    ck = recs("CLOCK", "CLOCK")
    check("records: CLOCK result per chip",
          ck and all(c.get("ok") == "yes" and c.get("sent") == "yes"
                     and c.num("mhz", "MHz") > 0 for c in ck
                     if c.get("action") == "busy"),
          "\n".join(c.text for c in ck))
    co = recs("COLORS", "COLORS")
    check("records: COLORS at shutdown (the mock's fixed getColor figures)",
          len(co) == 1 and co[0].num("calls") == 1000
          and co[0].num("cold") == 38 and co[0].num("collision") == 10
          and co[0].num("raced") == 2 and co[0].get("perrun") == "1.500us"
          and co[0].num("t", "s") >= 0,
          "\n".join(c.text for c in co))
    check("records: runsum shows the host getColor section",
          "== host getColor (COLORS record at shutdown)" in text
          and "1000 calls, 95.0% cache hits, faults 0" in text
          and "runs 50 (cold 38, collision 10, raced 2), 1.500us per run"
          in text, text[text.find("== host getColor"):][:400])
    check("records: the census command (report, sort, max, off, refusals)",
          "2071440 sites, 571440 occupied (27.59%)" in out
          and "BFB1 (type 16)" in out and "Empty (type 0)" in out
          and "sorted by type down, at most 44 lines" in out
          and "sorted by type down, at most 2 lines" in out
          and "census off (no scan, no records), shown, sorted by type "
          "down" in out
          and "census on, hidden, sorted by type down" in out
          and "census max: 1 .. 44 lines" in out
          and "census sort" in out and "size" in out, out[-2500:])
    check("records: census show|hide (h = hide; s is show or sort; "
          "show takes nothing)",
          "usage: census show" in out
          and "ambiguous census option 's': show, sort" in out
          and "\ncensus on\ncensus hide\n" in out, out[-3000:])
    check("records: overlay dim (default 60, set, refusals, settings)",
          "overlay dim 60\n" in out
          and "overlay dim 70 (the picture behind the logo block's text "
          "at 30% brightness)" in out
          and "overlay dim: 0 .. 100" in out
          and "overlay dim: 'x' is not a number" in out
          and "\noverlay dim 70\n" in out and "\ncensus max 2\n" in out,
          out[-3000:])
    ce = recs("CENSUS", "CENSUS")
    fin = [c for c in ce if c.get("tag", "") == "final"]
    check("records: CENSUS final at shutdown, every type's count",
          len(fin) == 1 and fin[0].num("sites") == 2071440
          and fin[0].num("occupied") == 571440
          and fin[0].get("types") == "0:1500000,16:500000,17:71440"
          and fin[0].get("scanmax", "").endswith("ms"),
          "\n".join(c.text for c in ce))
    sstop = re.search(r"census scan: stopped after (\d+) scans", out)
    check("records: the census scanned on its own thread, stopped first "
          "at shutdown (before the QuietBox goes)",
          sstop is not None and int(sstop.group(1)) >= 1
          and out.find("census scan: stopped") < out.find("quietbox shutdown"),
          out[-1500:])
    check("records: the shutdown says the census (as sorted: type down)",
          "census:  3%  71K BF4  24% 500K BF1  72% 1.5M ___, logged" in out,
          out[-1500:])
    check("records: runsum shows the census section",
          "== census (CENSUS records" in text
          and "FINAL: occupied 27.6%;  72% 1.5M ___;  24% 500K BF1;   3%  "
          "71K BF4" in text and "host scan (QuietBox census, once a "
          "second): last" in text, text[text.find("== census"):][:600])
    la = recs("LIVEAER", "LIVEAER")
    check("records: LIVEAER final",
          any(a.get("tag", "") == "final" and a.has("hubs") for a in la),
          "\n".join(a.text for a in la))
    # each names the file that decided to log (Machine.rec passes up=1),
    # never machine.py, where Machine.rec lives
    want = {"BOLT": {2}, "CYCLE": {3}, "NUKE": {3}, "SEED": {4},
            "CLOCK": {5}, "LIVEAER": {6, 7}, "TROUBLE": {1, 2, 3},
            "COLORS": {6}, "CENSUS": {6, 7}}
    got = {kind: {r.fid for r in recs(kind, kind)} for kind in want}
    check("records: each names its producer's file, not Machine.rec",
          all(got[k] and got[k] <= want[k] for k in want), str(got))
    check("records: runsum reads them",
          "timeouts: 1" in text and "RUN_EVENTS(1) TIMEOUT" in text
          and "bh0:" in text and "lamers 5-6" in text
          and "nukes shot: 1; seeds logged: 2" in text
          and "LIVEAER:" in text and "FINAL [" in text,
          text[:2500])
    # files holding records are .mfmk (mfmx-log-jumpr-12.el); no record
    # lands in a .txt; the bundle carries both and all-tail.mfmk
    misplaced, mfmk = [], []
    for n in sorted(os.listdir(misc)):
        lines = open(os.path.join(misc, n), errors="replace").read()
        has = any(Records.parse(l) for l in lines.splitlines()
                  if l.startswith("{"))
        if n.endswith(".mfmk"):
            mfmk.append(n)
        elif has:
            misplaced.append(n)
    check("records: logs with records are .mfmk, none in a .txt",
          not misplaced and {"mfmxctl-BOLT.mfmk", "mfmxctl-CYCLE.mfmk",
                             "mfmxctl-CLOCK.mfmk"} <= set(mfmk),
          f"misplaced {misplaced}; mfmk {mfmk}")
    rundir = os.path.dirname(misc)
    tgz = [os.path.join(rundir, n)
           for n in os.listdir(rundir) if n.endswith(".tgz")]
    names = tarfile.open(tgz[0]).getnames() if tgz else []
    check("records: send-*.tgz has misc/*.mfmk",
          tgz and all("misc/" + n in names for n in mfmk), str(names))
    # the mock writes no all.mfmk (the C++ host does): give it one
    import runsum
    with open(os.path.join(rundir, "all.mfmk"), "w") as fh:
        fh.write("pid=1,tid=2\n{1:2 1 5 0,0 ht ->} hello\n")
    runsum.write_bundle(rundir, [])
    names = tarfile.open(tgz[0]).getnames() if tgz else []
    check("records: all.mfmk's tail is bundled as all-tail.mfmk",
          "all-tail.mfmk" in names and "all.mfmk.tail" not in names,
          str(names))


def scenario_clock():
    """clock busy/idle (machine_clock.py, arcclk --mock as firmware 18.8):
    busy after boot, refused after start, and idle on the way out
    whichever way that is (quit, an aborted command file, SIGTERM)."""
    rc, out = run("boot\nclock busy\nstatus\nclock\nstart\nclock busy\n"
                  "quit\n")
    check("clock: busy reaches the firmware fmax on every chip",
          "bh0: OK: busy, running 1350 MHz (the firmware fmax)" in out
          and "clock: busy on every chip" in out, out[-1500:])
    check("clock: status and 'clock' show it",
          "AI clock: busy on bh0" in out
          and "AICLK 1350 (mock) MHz  (busy, set by mfmxctl)" in out,
          out[-1500:])
    check("clock: busy refused once 'start' has run",
          "'start' already wrote the clock" in out, out[-1500:])
    check("clock: quit releases every chip",
          "AI clock idle: bh0: released: idle" in out and rc == 0,
          out[-1500:])

    # busy is the default at 'start' (Liv 2026-12-06; --mock alone stays
    # idle, so the other scenarios need no arcclk)
    rc, out = run("boot\nstart\nquit\n", extra_args=("--clock", "busy"))
    check("clock: --clock busy raises it at 'start', quit releases",
          rc == 0 and "bh0: OK: busy, running 1350 MHz" in out
          and "AI clock idle: bh0: released: idle" in out, out[-1500:])
    rc, out = run("clock busy\nboot\nstart\nquit\n")
    check("clock: 'clock busy' before boot waits for 'start'",
          rc == 0 and "'start' will make it busy" in out
          and "bh0: OK: busy, running 1350 MHz" in out, out[-1500:])
    rc, out = run("boot\nclock idle\nstart\nquit\n",
                  extra_args=("--clock", "busy"))
    check("clock: 'clock idle' before start keeps the run at 800",
          rc == 0 and "'start' leaves it there" in out
          and "OK: busy" not in out and "AI clock idle" not in out,
          out[-1500:])
    rc, out = run("boot\nstart\nquit\n")
    check("clock: plain --mock stays idle",
          rc == 0 and "OK: busy" not in out, out[-1500:])

    d = tempfile.mkdtemp(prefix="selftest-cmd-")
    f = os.path.join(d, "t.cmd")
    with open(f, "w") as fh:
        fh.write("clock busy\nno_such_command\nstart\n")
    rc, out = run("", extra_args=("--boot", "-s", f, "--script-exit",
                                  "--abort-on-error"))
    check("clock: an aborted command file still releases",
          rc == 1 and "AI clock idle: bh0: released: idle" in out,
          out[-1500:])

    # the device will not open (mfmxctl holds it): arcclk stops before
    # sending anything; the run stops, nothing is marked busy or released
    with open(f, "w") as fh:
        fh.write("clock busy\nstart\n")
    rc, out = run("", extra_args=("--boot", "-s", f, "--script-exit",
                                  "--abort-on-error"),
                  env_extra={"MOCK_NO_OPEN": "1"})
    check("clock: a device that will not open stops the run cleanly",
          rc == 1 and "clock busy failed on bh0" in out
          and "(nothing sent: card untouched)" in out
          and "no chip went busy: nothing to release" in out
          and "release FAILED" not in out and "AI clock idle" not in out
          and "AI clock release" not in out, out[-1500:])

    # card sensors: a fake sysfs tree (tt_aiclk + hwmon) for chips 0..3
    sysfs = tempfile.mkdtemp(prefix="selftest-sysfs-")
    for c in range(4):
        hw = os.path.join(sysfs, f"tenstorrent!{c}", "device", "hwmon",
                          "hwmon1")
        os.makedirs(hw)
        for name, val in (("temp1_input", "42715"),
                          ("power1_input", "68000000"),
                          ("in0_input", "862")):
            with open(os.path.join(hw, name), "w") as fh:
                fh.write(val + "\n")
        with open(os.path.join(sysfs, f"tenstorrent!{c}", "tt_aiclk"),
                  "w") as fh:
            fh.write("1350\n")
    # a fake id table (docs/MARKS.md): machine_clock.py is id 149
    fids = os.path.join(sysfs, "FileIDs.py")
    with open(fids, "w") as fh:
        fh.write('PATHS = {149: "/srcs/host/python/EWD/machine_clock.py"}\n'
                 'IDS = {p: i for i, p in PATHS.items()}\n')
    # (the wait lets the one-time sample 30 s after 'start' happen)
    rc, out = run("boot\nclock busy\nclock\nstart\nwait 32\nquit\n",
                  env_extra={"MFMX_SYSFS_TT": sysfs, "MFMX_FILEIDS": fids})
    m = re.search(r"run summary: (\S+/runsum\.txt)", out)
    summ = open(m.group(1)).read() if m else ""
    rundir = os.path.dirname(m.group(1)) if m else ""
    sens = os.path.join(rundir, "misc", "mfmxctl-SENSORS.mfmk") if m else ""
    log = open(sens).read() if m and os.path.isfile(sens) else ""
    check("clock: 'clock' shows temp, power and VCORE",
          "temp 42.7 C  power 68.0 W  vcore 862 mV" in out, out[-1500:])
    sys.path.insert(0, EWD)
    import Records
    recs = list(Records.records(log.splitlines(), "SENSORS"))
    tags = [r.get("tag") for r in recs if r.get("chip") == "bh0"]
    busy = [r for r in recs if r.get("tag") == "clock busy"
            and r.get("chip") == "bh0"]
    check("clock: sensors logged after busy, at start, 30 s on, at shutdown",
          tags[:2] == ["clock busy", "start"]
          and tags.count("start+30s") == 1 and tags[-1] == "final"
          and len(recs) == len({r.get("chip") for r in recs}) * len(tags)
          and busy and busy[0].num("aiclk", "MHz") == 1350
          and busy[0].num("temp", "C") == 42.7
          and busy[0].num("power", "W") == 68.0
          and busy[0].num("vcore", "mV") == 862, log[-800:])
    check("clock: SENSORS records carry machine_clock.py's file id",
          recs and all(r.fid == 149 and r.hart == "hp" for r in recs)
          and all(l.startswith("{149:") for l in log.splitlines()),
          log[:400])
    kept = os.path.join(rundir, "build", "FileIDs.py")
    tgz = [n for n in os.listdir(rundir) if n.startswith("send-")] if m else []
    import tarfile
    names = (tarfile.open(os.path.join(rundir, tgz[0])).getnames()
             if tgz else [])
    check("clock: the run keeps build/FileIDs.py and sends it",
          os.path.isfile(kept) and open(kept).read() == open(fids).read()
          and "build/FileIDs.py" in names, f"{kept} {names}")
    check("clock: runsum shows each card's ranges",
          "== cards (sysfs" in summ
          and "bh0: AICLK 1350..1350 MHz, temp 42.7..42.7 C, power "
              "68.0..68.0 W, VCORE 862..862 mV" in summ
          and "CLOCK MOVED" not in summ, summ[-1500:])

    with open(f, "w") as fh:
        fh.write("clock busy\nwait 60\n")
    env = dict(os.environ, PYTHONUNBUFFERED="1",
               MFMX_MOCK_SIMDIR=tempfile.mkdtemp(prefix="selftest-"))
    p = subprocess.Popen([sys.executable, CTL, *MOCK, "--boot", "-s", f,
                          "--script-exit"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, env=env)
    seen = []
    t0 = time.monotonic()
    for line in p.stdout:
        seen.append(line)
        if "clock: busy on every chip" in line or time.monotonic() - t0 > 60:
            break
    p.send_signal(signal.SIGTERM)
    rest, _ = p.communicate(timeout=60)
    out = "".join(seen) + rest
    check("clock: SIGTERM mid-run still releases",
          "AI clock idle: bh0: released: idle" in out, out[-1500:])


def scenario_notch():
    """notch on: a corner square that empties is logged, named by its
    owner hub, pauses the cycle with notch hold on, and lands in runsum."""
    import json
    import re
    sys.path.insert(0, os.path.dirname(CTL))     # EWD/, for HubGeometry
    import HubGeometry as HG
    x, y = 3 * HG.T6GRID_BASE_WIDTH, 2 * HG.T6GRID_BASE_HEIGHT
    px, py = x + 10, y + 10
    rc, out = run(FAST + "boot\nstart\nnotch\nnotch on\nnotch hold on\n"
                  "cycle start\nfeed on\nwait 3\nnotch list\nnotch\n"
                  "cycle status\nnotch off\nnotch hold\nnotch bogus\nquit\n",
                  env_extra={"MFMX_MOCK_NOTCH": json.dumps(
                      {"after": 6, "x": x, "y": y, "side": 20}),
                      "MFMX_MOCK_OWNER": json.dumps(
                          {f"{px},{py}": [0, 16, 30, 40]})})
    check("notch: off by default, on resets",
          "notch watch off" in out and "notch watch on" in out, out[-1500:])
    check("notch: a 20x20 SE notch logged once with its owner",
          out.count(f"[notch] NOTCH scy") == 1
          and f"corner ({x},{y}) SE 20x20 fill 100% -> 0%" in out
          and f"who {px} {py} owner at0" in out, out[-1500:])
    check("notch: hold arms holdat RUN_EVENTS once",
          "[notch] will pause when next is RUN_EVENTS" in out, out[-1500:])
    check("notch: list, status count, hold off after firing, junk",
          "1 notches" in out and "notch hold off" in out
          and "notch subcommand" in out, out[-1500:])
    m = re.search(r"run summary: (\S+/runsum\.txt)", out)
    text = open(m.group(1)).read() if m else ""
    check("notch: runsum counts it, controls alongside",
          "corner notches of side 20 or more: 1" in text
          and re.search(r"corner +117 .* 0\.01\(   1\)", text)
          and re.search(r"center +\d+ ", text),
          text[-1500:] or out[-500:])
    check("notch: status counts by kind",
          "1 notches (corner 1 at 117 points, edge 0 at" in out, out[-1500:])


def scenario_command_file():
    d = tempfile.mkdtemp(prefix="selftest-cmd-")
    main_f, sub_f, self_f = (os.path.join(d, n) for n in ("main.cmd", "sub.cmd", "self.cmd"))
    with open(sub_f, "w") as f:
        f.write("echo SUBFILE-ONE\necho SUBFILE-TWO\n")
    with open(self_f, "w") as f:
        f.write(f"source {self_f}\n")
    with open(main_f, "w") as f:
        f.write("# comment\n\n" + FAST + "start\necho BEFORE\nshoot HOLD_AT_BIRTH 0\nwaitbolt\n"
                f"shoot NEW_LEADER 2 1\nwaitbolt\nsource {sub_f}\necho AFTER\n"
                f"source {self_f}\necho STILL-ALIVE\n")
    rc, out = run("echo FROM-STDIN\nquit\n", extra_args=("--boot", "-s", main_f))
    check("script: exit 0", rc == 0, f"rc={rc}")
    check("script: bolts settle in order",
          "HOLD_AT_BIRTH(0) CONSENSUS" in out and "NEW_LEADER(2,1,0,0,0) CONSENSUS" in out
          and "superseded" not in banner_free(out).lower(), out[-900:])
    i = [out.find(t) for t in ("BEFORE", "SUBFILE-ONE", "SUBFILE-TWO", "AFTER", "STILL-ALIVE", "FROM-STDIN")]
    check("script: nested source runs in place, then stdin continues",
          all(x >= 0 for x in i) and i == sorted(i), str(i))
    check("script: self-sourcing file is cut off, script continues",
          "nested more than" in out and "STILL-ALIVE" in out)
    rc, out = run("echo NEVER\n", extra_args=("--boot", "-s", main_f, "--script-exit"))
    check("script-exit: quits when files are used up", rc == 0 and "NEVER" not in out
          and "STILL-ALIVE" in out and "shutting down" in out, out[-500:])
    rc, out = run("quit\n", extra_args=("-s", os.path.join(d, "no-such.cmd")))
    check("script: missing file is a clear startup error", rc != 0 and "command file not found" in out, out[:300])


def scenario_installed_command():
    """`mfmxctl` as the wheel installs it: srcs/host/python/ctl.py.in,
    configured as CMake does, in site/mfmx/ beside a stand-in for the real
    module, run through the entry point (pyproject.toml: mfmxctl =
    "mfmx.ctl:main") from somewhere else."""
    root = os.path.normpath(os.path.join(EWD, "..", "..", "..", ".."))
    with open(os.path.join(root, "srcs", "host", "python", "ctl.py.in")) as f:
        text = f.read()
    d = tempfile.mkdtemp(prefix="selftest-inst-")
    pkg = os.path.join(d, "site", "mfmx")
    os.makedirs(pkg)
    for tree, name in ((root, "ctl.py"), (os.path.join(d, "gone"), "old.py")):
        with open(os.path.join(pkg, name), "w") as f:
            f.write(text.replace("@CMAKE_SOURCE_DIR@", tree))
    # the installed real module: --mock must never reach it
    with open(os.path.join(pkg, "MFMx.py"), "w") as f:
        f.write("raise ImportError('the installed MFMx, not the mock')\n")
    work = os.path.join(d, "elsewhere")
    os.makedirs(work)
    with open(os.path.join(work, "t.cmd"), "w") as f:
        f.write("echo FROM-ELSEWHERE\nphysics default\nelements\n")

    def launch(mod, *a):
        bin_ = os.path.join(d, f"{mod}-launcher")
        with open(bin_, "w") as f:
            f.write("import sys\n"
                    f"sys.path.insert(0, {os.path.join(d, 'site')!r})\n"
                    f"from mfmx.{mod} import main\n"
                    "sys.exit(main())\n")
        env = dict(os.environ,                    MFMX_MOCK_SIMDIR=tempfile.mkdtemp(prefix="selftest-"),
                   PYTHONPATH=os.path.join(d, "site"))
        p = subprocess.run([sys.executable, "-I", bin_, *a], cwd=work,
                           input="", capture_output=True, text=True,
                           timeout=90, env=env)
        return p.returncode, p.stdout + p.stderr

    rc, out = launch("ctl", "--mock", "-s", "t.cmd", "--script-exit")
    check("installed: mfmxctl runs the tree's mfmxctl.py from elsewhere",
          rc == 0 and "FROM-ELSEWHERE" in out and "shutting down" in out,
          f"rc={rc} {out[-600:]}")
    check("installed: --mock gets the mock, not the installed module",
          "the installed MFMx" not in out and "    19" in out, out[-600:])
    rc, out = launch("ctl", "--help")
    check("installed: --help is mfmxctl's", rc == 0 and "--mock" in out,
          out[-300:])
    rc, out = launch("old")
    check("installed: a checkout that is gone says so",
          rc != 0 and "was built from" in out and "Rebuild" in out, out)

    # `xulam` (pyproject.toml: xulam = "mfmx.xulam:main"): XULAM_DIR's
    # compiler, for an out-of-tree phys (srcs/host/python/xulam.py.in)
    xdir = os.environ.get("XULAM_DIR") or os.path.join(root, "..", "XULAM")
    xdir = os.path.abspath(xdir)
    with open(os.path.join(root, "srcs", "host", "python",
                           "xulam.py.in")) as f:
        xtext = f.read()
    for tree, name in ((xdir, "xulam.py"),
                       (os.path.join(d, "gone"), "oldx.py")):
        with open(os.path.join(pkg, name), "w") as f:
            f.write(xtext.replace("@XULAM_DIR@", tree))
    proj = os.path.join(work, "MyProj")
    os.makedirs(proj)
    with open(os.path.join(proj, "Spot.xulam"), "w") as f:
        f.write("element Spot {\n  Void behave() { }\n}\n")
    with open(os.path.join(proj, "build.args"), "w") as f:
        f.write("--name myproj\n--start Spot\n.\n")
    work0, work = work, proj
    rc, out = launch("xulam", "@build.args")
    check("installed: xulam builds an out-of-tree phys from elsewhere",
          rc == 0 and os.path.isfile(os.path.join(proj, "myproj.phys"))
          and "start Spot" in out, f"rc={rc} {out[-600:]}")
    work = work0
    rc, out = launch("xulam", "--help")
    check("installed: xulam --help is the compiler's",
          rc == 0 and "--start" in out and "--depfile" in out, out[-300:])
    rc, out = launch("oldx")
    check("installed: a XULAM that is gone says so",
          rc != 0 and "built" in out and "Rebuild" in out, out)


def scenario_wait_quiet():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    from sequencer import wait_quiet
    t = [0.0]
    def clock(): return t[0]
    def sleep(x): t[0] += x
    # counter grows for 2s (ticks every poll), then stops
    def reader():
        return int(min(t[0], 2.0) * 100)
    ok, waited, grew = wait_quiet(reader, sleep, clock, quiet_s=1.0, cap=30.0)
    check("quiet: waits out a draining counter", ok and 2.9 <= waited <= 3.6 and grew == 200,
          f"{ok} {waited} {grew}")
    t[0] = 0.0
    ok, waited, grew = wait_quiet(lambda: int(t[0] * 100), sleep, clock, quiet_s=1.0, cap=5.0)
    check("quiet: gives up at the cap if it never settles", (not ok) and 5.0 <= waited <= 5.5,
          f"{ok} {waited}")
    t[0] = 0.0
    ok, waited, grew = wait_quiet(lambda: None, sleep, clock)
    check("quiet: no counter means quiet at once", ok and waited == 0.0 and grew is None)
    rc, out = run_script(CYC.replace("dwell 0.2", "dwell 0.1") +
                  "cycle holdat NEW_LEADER 2\ncycle start\ncycle waitpause quiet 0.5\n")
    check("quiet: waitpause quiet end to end", "cycle paused:" in out
          and "reports quiet for 0.5s" in out, out[-400:])
    rc, out = run_script(CYC.replace("dwell 0.2", "dwell 0.1") +
                  "cycle holdat NEW_LEADER 2\ncycle start\ncycle waitpause 30\n")
    # a typed quit ends a waitpause that would otherwise wait for scy 99999
    rc3, out3 = run("boot\nstart\n" + CYC.replace("dwell 0.2", "dwell 0.1") +
                    "cycle holdat NEW_LEADER 99999\ncycle start\ncycle waitpause 60\nquit\n",
                    timeout=30)
    check("waitpause: a typed quit interrupts it", rc3 == 0 and "interrupted" in out3
          or "shutting down" in out3, f"rc={rc3} " + out3[-300:])
    check("quiet: plain waitpause unchanged", "cycle paused:" in out and "reports quiet" not in out,
          out[-300:])


def scenario_hbmarks():
    """hbmarks: the HB mark mute table rides HOLD_AT_BIRTH and RUN_EVENTS
    as 8 words after their argument (hbmute.py, PHASER.h HB_MUTE_*): the
    whole table at start, then ditto (word 0 bit 0) until it changes
    (Liv 2026-12-07)."""
    import ast
    import re
    fids = os.path.join(tempfile.mkdtemp(prefix="selftest-hb-"),
                        "FileIDs.py")
    paths = {1: "/srcs/cross/images/hub/src/LiveB.cpp",
             2: "/srcs/cross/images/ewp/src/LiveB.cpp",
             3: "/srcs/cross/src/CrossUtils.cpp",
             31: "/srcs/cross/src/T6EPs.cpp",
             40: "/srcs/shared/src/Random.cpp",
             41: "/srcs/host/src/CodeManager.cpp"}
    with open(fids, "w") as fh:
        fh.write("PATHS = {\n" + "".join(f'    {i}: "{p}",\n'
                                          for i, p in paths.items())
                 + "}\nIDS = {p: i for i, p in PATHS.items()}\n"
                 "T6_LAST = 40\n")
    rc, out = run("hbmarks\nhbmarks off LiveB.cpp\n"
                  "hbmarks off hub/src/LiveB.cpp CrossUtils.cpp 31\n"
                  "hbmarks off Random.cpp\nhbmarks on Random.cpp\n"
                  "hbmarks off CodeManager.cpp\nhbmarks off Crossutils.cpp\n"
                  "settings\nboot\nstart\nmock\n" + FAST +
                  "shoot NEW_LEADER 2 1\nwaitbolt\nshoot RUN_EVENTS 3\n"
                  "waitbolt\nmock\nhbmarks on all\nshoot NEW_LEADER 1 2\n"
                  "waitbolt\nshoot RUN_EVENTS 4\nwaitbolt\nmock\nquit\n",
                  env_extra={"MFMX_FILEIDS": fids})
    # what a bare `mock` printed (the `mock delay` lines print it too)
    seen = [ast.literal_eval(m) for m in
            re.findall(r"mfmx> mock\n[^\n]*bolt_args=(\{[^}]*\})", out)]
    check("hbmarks: a bare name of two files is refused, naming both",
          "'LiveB.cpp' is 2 files" in out and "ewp/src/LiveB.cpp" in out,
          out[:1200])
    check("hbmarks: host files and misspelled names are refused",
          "no T6 file 'CodeManager.cpp'" in out
          and "no T6 file 'Crossutils.cpp'" in out, out[:1600])
    check("hbmarks: muted by path ending, name and id; on unmutes",
          "3 files muted: cross/images/hub/src/LiveB.cpp "
          "cross/src/CrossUtils.cpp cross/src/T6EPs.cpp" in out
          and "the tiles get it with HOLD_AT_BIRTH at 'start'" in out,
          out[:1600])
    check("hbmarks: settings gives it back, shortest unique names",
          "hbmarks off CrossUtils.cpp T6EPs.cpp hub/src/LiveB.cpp" in out,
          out[out.find("# mfmxctl settings"):][:1500])
    w0 = (1 << 1) | (1 << 3) | (1 << 31)          # ids 1, 3, 31
    table = [w0 - (1 << 32)] + [0] * 7            # word 0 as an s32
    ditto = [1] + [0] * 7
    check("hbmarks: start sends the whole table with HOLD_AT_BIRTH",
          len(seen) == 3 and seen[0].get("HOLD_AT_BIRTH") == [0] + table,
          str(seen[:1]))
    check("hbmarks: RUN_EVENTS sends ditto while it is unchanged; "
          "NEW_LEADER carries none",
          len(seen) >= 2 and seen[1].get("RUN_EVENTS") == [3] + ditto
          and seen[1].get("NEW_LEADER") == [2, 1, 0, 0, 0], str(seen[1:2]))
    check("hbmarks: a change goes with the next RUN_EVENTS",
          len(seen) == 3 and seen[2].get("RUN_EVENTS") == [4] + [0] * 8
          and "the tiles get it with the next RUN_EVENTS" in out
          and "every T6 file's HB marks are on" in out,
          str(seen[2:]) + out[-600:])
    check("hbmarks: bolts still read as their own args",
          "RUN_EVENTS(3) CONSENSUS" in out and "RUN_EVENTS(4) CONSENSUS"
          in out, out[-900:])


def scenario_names():
    return [n[9:] for n in globals() if n.startswith("scenario_")]


def run_parallel(names, jobs):
    """Each scenario in its own `selftest.py NAME` process, `jobs` at once.
    Returns the number of failed checks (or crashed scenarios)."""
    from concurrent.futures import ThreadPoolExecutor
    me = os.path.abspath(__file__)

    def one(name):
        t0 = time.monotonic()
        try:
            p = subprocess.run([sys.executable, me, name], capture_output=True,
                               text=True, timeout=900)
            out, rc = p.stdout + p.stderr, p.returncode
        except subprocess.TimeoutExpired as e:
            out, rc = (e.stdout or "") if isinstance(e.stdout, str) else "", -1
            out += "\nFAIL  scenario timed out (900 s)\n"
        return name, rc, out, time.monotonic() - t0

    t0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=jobs) as ex:
        results = list(ex.map(one, names))
    bad = []
    for name, rc, out, secs in results:
        print(f"--- {name}  ({secs:.1f} s)")
        body = [l for l in out.splitlines()
                if l.startswith(("PASS", "FAIL")) or "Traceback" in l
                or (rc != 0 and l.strip())]
        body = [l for l in body if not l.startswith(("--- ", "ALL PASS"))]
        print("\n".join(body))
        fl = [l[6:].split("   [")[0] for l in out.splitlines()
              if l.startswith("FAIL  ")]
        if rc != 0 and not fl:
            fl = [f"{name}: exit {rc}"]
        bad += fl
    print(f"\n{len(names)} scenarios, -j {jobs}, "
          f"{time.monotonic() - t0:.0f} s wall")
    return bad


if __name__ == "__main__":
    args = sys.argv[1:]
    jobs = 8
    if args[:1] == ["-j"] and len(args) >= 2:
        jobs = max(1, int(args[1]))
        args = args[2:]
    if not args:
        bad = run_parallel(scenario_names(), jobs)
        print()
        print("ALL PASS" if not bad else f"{len(bad)} FAILED: {bad}")
        sys.exit(1 if bad else 0)
    only = [] if args == ["--serial"] else args
    for name, fn in list(globals().items()):
        if name.startswith("scenario_") and (not only or name[9:] in only):
            print(f"--- {name[9:]}")
            fn()
    print()
    print("ALL PASS" if not fails else f"{len(fails)} FAILED: {fails}")
    sys.exit(1 if fails else 0)
