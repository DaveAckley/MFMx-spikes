# EXPERIMENT: xulam references slice 2: microbenchmark getr/setr/addr vs getm 10 min, then FB1 (4 vs 7) 7 min, FB4 (5 vs 8) 8 min, at 1350, shortcut (sAER_HD), ~28 min
# References, slice 2 (2026-12-10): compiled code now reaches self's
# members by `push TYPE; getr/setr PATH` instead of `push 0; getm/setm`
# (no Layout scan), and x++, x--, x += k (k up to 127) are one `addr`.
# Two questions:
# 1. The microbenchmark (runsum 'bytecode microbenchmark'): five new
#    programs after onein: getr1, getr2, setr1, addr1 (all on self, as
#    xulam emits them) and bind.  Compare getr1 with getm1 (57.1 L /
#    47.0 F cycles per insn in 20261127-141156), getr2 with getm2
#    (58.1 / 48.1), setr1 with setm1 (69.4 / 57.5).  Expect getr/setr
#    near getf/setf (33 / 41 L); bind about getm's cost; addr1 one
#    dispatch doing what took six.  If getr1 is not clearly below getm1,
#    the type check or the 64-bit straddle path is the suspect.
# 2. Real physics ('physics timing'): bfb's BFB1/BFB4 are recompiled
#    with getr/setr/addr; compare the bytecode cycles/event and insns
#    per event with recent bfb runs (FB4's a.age++ was six instructions
#    and is two now, push + addr: insns/event drops by 4; most of FB4 is
#    its 40 copies, so expect a small gain there and more in FB1).
# Bench phase: 20 Bench atoms (type 31), decay 31; each erases itself
# after 4 rounds of all 31 programs.  Then FB1 seeds, a whole-grid nuke,
# then FB4 seeds.  Expect no `.pf` (a BF_REF or BF_TYPE `.pw` line would
# be a compiler bug).
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh first (BytePhys.h changed: hub, EWP and host).
# Expect: `bh0..bh3: OK: busy, running 1350 MHz`; `.bv` LOADED 1 for
# bfb.
# The first comment line above is the experiment's name in runsum.txt.
tick slowscan off
policy ewsnap10
events shortcut
elide on
grid off
autoseed off
decay 31
dwell 2 4
physics bfb
clock busy
start
feed on
zoom auto
zoom shrink on
zhd
cycle repeat on
cycle start
wait 30
echo BENCH: 20 Bench atoms, type 31
seed 10 31
wait 20
seed 10 31
wait 360
status
wait 180
zhd
echo FB1: native type 4 vs bytecode type 7
seed 3 4
seed 3 7
wait 20
seed 3 4
seed 3 7
wait 400
zhd
echo FB4: clear the grid, then native type 5 vs bytecode type 8
nuke 959 540 1150
wait 60
seed 3 5
seed 3 8
wait 20
seed 3 5
seed 3 8
wait 420
zhd
status
quit close
