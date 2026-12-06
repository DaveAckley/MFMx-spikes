#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Self-test for host/python/EWD/LiveAER.py.  Run:
    python3 scripts/aer/liveaer_test.py"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'srcs', 'host', 'python',
                                'EWD'))
import LiveAER as L

fails = 0


def check(name, cond, detail=''):
    global fails
    print(('PASS  ' if cond else 'FAIL  ') + name
          + ('' if cond else '   [%s]' % detail))
    if not cond:
        fails += 1


S = L.SITES_PER_HUB
state = {'seeded': False, 'hubs': []}
t = [0.0]
aer = L.LiveAER(lambda: (state['seeded'], list(state['hubs'])),
                clock=lambda: t[0], gap=0.0)

check('no hubs: empty text', (aer.update(), aer.text())[1] == '')

# two hubs, each doing 1000 mAER (= S events per second per hub), hub clocks offset from each other; a mark every 6 s of hub time
def run(secs, rate_hz, hubs=((1, 5000), (2, 900000)), step=6):
    for _ in range(secs // step):
        t[0] += step
        state['hubs'] = [(k, ev(k, rate_hz), ms(k)) for k, _ in hubs]
        aer.update()

clk = {1: 5000, 2: 900000}
evs = {1: 0, 2: 0}
def ms(k):
    clk[k] += 6000
    return clk[k]
def ev(k, rate_hz):
    evs[k] += int(rate_hz * 6)
    return evs[k]

per_s = float(S)                       # AER 1.0 = 1000 mAER per hub
run(30, per_s)
run(90, per_s)
m1 = aer.window_maer(60)
check('1 minute figure ~1000 mAER', m1 and abs(m1 - 1000) < 15, m1)
check('5 minute window still filling -> None', aer.window_maer(300) is None,
      aer.window_maer(300))
check('before cycle start: no start figure', aer.start_maer() is None)
aer.mark_start()
run(60, per_s * 2)                     # rate doubles after the cycle start
check('start figure ~2000 mAER', abs(aer.start_maer() - 2000) < 30,
      aer.start_maer())
check('1 minute now ~2000', abs(aer.window_maer(60) - 2000) < 30,
      aer.window_maer(60))
run(300, per_s * 2)
check('5 minute figure ~2000', abs(aer.window_maer(300) - 2000) < 30,
      aer.window_maer(300))
txt = aer.text()
check('text has the figures (no occ part from a 3-field snapshot)',
      txt == '[2] AER: 2.00, 2.00, 2.00', txt)
f = L.LiveAER.fmt_aer
check('three significant digits',
      [f(x) for x in (123456, 12345, 1234, 123.4, None)]
      == ['123', '12.3', '1.23', '0.123', '--'], [f(x) for x in (123456, 12345, 1234, 123.4)])

# a hub whose clock goes back (restart) is not poisoned
clk[1] = 100
evs[1] = 0
run(30, per_s * 2)
check('hub restart: still ~2000', abs(aer.window_maer(60) - 2000) < 100,
      aer.window_maer(60))

# a silent hub drops out of the mean and the hub count
state['hubs'] = []
t[0] += 200
check('silent hubs dropped', aer.hubs() == 0 and aer.text() == '', aer.text())

# torn marks among many hubs: one low, one absurdly high; figure stays put
state = {'seeded': True, 'hubs': []}
t = [0.0]
aer = L.LiveAER(lambda: (state['seeded'], list(state['hubs'])),
                clock=lambda: t[0], gap=0.0)
NH = 40
evs = {k: 0 for k in range(NH)}
clk = {k: 1000 * k for k in range(NH)}
for step in range(80):                    # 80 marks x 6 s = 480 s
    t[0] += 6
    snap = []
    for k in range(NH):
        evs[k] += int(S * 6)              # 1000 mAER each
        clk[k] += 6000
        v = evs[k]
        if step in (40, 41) and k == 3:
            v = 7                         # torn low
        if step == 50 and k == 5:
            v = evs[k] * 1000             # torn high
        snap.append((k, v, clk[k]))
    state['hubs'] = snap
    aer.update()
    if step == 0:
        aer.mark_start()
w1 = aer.window_maer(60)
check('torn marks among 40 hubs: 1m figure unmoved',
      w1 and abs(w1 - 1000) < 30, w1)
check('torn marks among 40 hubs: all figure unmoved',
      abs(aer.start_maer() - 1000) < 30, aer.start_maer())

# bimodal hubs (a filling grid): 30 full hubs at 1.5 AER, 10 sparse ones at 60;
# the figure is the plain mean (aer.py counts every event), not a trimmed one
state = {'seeded': True, 'hubs': []}
t = [0.0]
aer = L.LiveAER(lambda: (state['seeded'], list(state['hubs'])),
                clock=lambda: t[0], gap=0.0)
evs = {k: 0 for k in range(40)}
clk = {k: 0 for k in range(40)}
for step in range(80):
    t[0] += 6
    snap = []
    for k in range(40):
        evs[k] += int(S * 6 * (60 if k < 10 else 1.5))
        clk[k] += 6000
        snap.append((k, evs[k], clk[k]))
    state['hubs'] = snap
    aer.update()
want = (10 * 60 + 30 * 1.5) / 40 * 1000
check('bimodal hubs: plain mean, not trimmed',
      abs(aer.window_maer(60) - want) < want * 0.02, (aer.window_maer(60), want))

# occupied hubs (4-field snapshots): the same 30 full + 10 sparse hubs, but
# only the full ones commit events (the sparse ones are empty: all their
# events are empty draws); 'occupied' averages the 30 only
state = {'seeded': False, 'hubs': []}
t = [0.0]
aer = L.LiveAER(lambda: (state['seeded'], list(state['hubs'])),
                clock=lambda: t[0], gap=0.0)
evs = {k: 0 for k in range(40)}
com = {k: 0 for k in range(40)}
clk = {k: 0 for k in range(40)}
for step in range(80):
    t[0] += 6
    snap = []
    for k in range(40):
        evs[k] += int(S * 6 * (60 if k < 10 else 1.5))
        if k >= 10:
            com[k] += int(S * 6 * 1.2)    # most of a full hub's events commit
        clk[k] += 6000
        snap.append((k, evs[k], clk[k], com[k]))
    state['hubs'] = snap
    aer.update()
    if step == 0:
        aer.mark_start()
check('occupied: 30 hubs counted', aer.occupied_hubs() == 30,
      aer.occupied_hubs())
o1 = aer.window_maer(60, occupied=True)
check('occupied: 1m mean of the full hubs only ~1500',
      o1 and abs(o1 - 1500) < 30, o1)
check('occupied: all-hub mean unchanged',
      abs(aer.window_maer(60) - want) < want * 0.02, aer.window_maer(60))
os_ = aer.start_maer(occupied=True)
check('occupied: since cycle start ~1500', os_ and abs(os_ - 1500) < 30, os_)
txt = aer.text('sAER_HD')
check('occupied: text is the occupied figures, [hubs/occupied]',
      txt == '[40/30] sAER_HD: 1.50, 1.50, 1.50', txt)

# a big nuke (Liv 2026-12-06): 40 hubs at 1.5 AER, all committing; then 10
# of them are emptied for a while (free empty draws at 60 AER, nothing
# committed) and later refill.  The pooled since-start figure over
# occupied intervals stays at 1.5; the all-interval one does not.
state = {'seeded': True, 'hubs': []}
t = [0.0]
aer = L.LiveAER(lambda: (state['seeded'], list(state['hubs'])),
                clock=lambda: t[0], gap=0.0)
evs = {k: 0 for k in range(40)}
com = {k: 0 for k in range(40)}
clk = {k: 0 for k in range(40)}
for step in range(90):
    t[0] += 6
    snap = []
    for k in range(40):
        nuked = k < 10 and 30 <= step < 60
        evs[k] += int(S * 6 * (60 if nuked else 1.5))
        if not nuked:
            com[k] += int(S * 6 * 1.2)
        clk[k] += 6000
        snap.append((k, evs[k], clk[k], com[k]))
    state['hubs'] = snap
    aer.update()
    if step == 0:
        aer.mark_start()
os_ = aer.start_maer(occupied=True)
check('nuke: pooled occupied since start stays ~1500',
      os_ and abs(os_ - 1500) < 30, os_)
all_ = aer.start_maer()
check('nuke: the all-interval figure shows the empty draws',
      all_ and all_ > 5000, all_)
txt = aer.text('sAER_HD')
check('nuke: text ends with the pooled figure',
      txt.endswith(', 1.50'), txt)
print('FAILURES: %d' % fails)
sys.exit(1 if fails else 0)
