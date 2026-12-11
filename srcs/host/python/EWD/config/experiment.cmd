# EXPERIMENT: Int microbenchmark (EXT, fit, Int fields, getr/setr/addr again) at 1350, ~10 min
# Why (OPEN_ISSUES 'XULAM INT'): 20261211-031939, mix with its color
# step in Int, ran 3763 cycles/event against 3606 in 20261211-014826
# (+4.4%) at the same 82 insns/event.  Suspect: the signed decode Int
# slice 1 added to every getr/setr/addr (an AND and a branch), not the
# rare EXT ops.  The microbenchmark (runsum 'bytecode microbenchmark';
# 38 programs now):
# - getr1, getr2, setr1, addr1 against 20261210-153315's, from before
#   the decode (L / F cycles per insn: getr1 41.6 / 33.1, getr2 44.3 /
#   35.4, setr1 56.9 / 46.5, addr1 78.1 / 67.6).  Higher now = the
#   decode's cost.
# - New: sadd vs add and slt vs lt (EXT's second dispatch, its table in
#   L1); fit and fitss (one instruction each; the clamp they replace was
#   six); getrs, setrs, addrs on an Int(8) field vs getr1, setr1, addr1
#   (the signed path).
# 20 Bench atoms (type 31), each running the next program per event; Liv
# 2026-12-11: keep it short, the benchmark is the point (no mix phase).
# Expect no `.pf` (a BF_OPCODE would point at EXT's dispatch).
# Always run as:
#   python mfmxctl.py --layout seam4 --boot -s config/experiment.cmd --script-exit --abort-on-error
# Needs build_all.sh (the bench programs are compiled into the EWP).
# Expect: `bh0..bh3: OK: busy, running 1350 MHz`.
# The first comment line above is the experiment's name in runsum.txt.
tick slowscan off
policy ewsnap10
events shortcut
elide on
grid off
grid crosses tiny
autoseed off
decay 31
dwell 2 4
physics mix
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
wait 480
zhd
status
quit close
