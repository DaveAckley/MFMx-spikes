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
m1 = aer.avg_maer(60)
check('1 minute figure ~1000 mAER', m1 and abs(m1 - 1000) < 15, m1)
m5 = aer.avg_maer(300)
check('5 minute figure right from the start (no start-up bias)',
      m5 and abs(m5 - 1000) < 15, m5)
check('before cycle start: no start figure', aer.start_maer() is None)
aer.mark_start()
run(60, per_s * 2)                     # rate doubles after the cycle start
check('start figure ~2000 mAER', abs(aer.start_maer() - 2000) < 30,
      aer.start_maer())
# exponential step response: one tau after the doubling, the 1 minute
# figure is about 1000 + 1000 * (1 - 1/e) (~1665 here, the 1 minute
# totals not yet at steady state); the 5 minute one has moved less
m1, m5 = aer.avg_maer(60), aer.avg_maer(300)
check('1 minute one tau after the step: ~1650', 1550 < m1 < 1750, m1)
check('5 minute has moved, but less', 1000 < m5 < m1, (m5, m1))
run(1800, per_s * 2)
check('5 minute figure ~2000 after 6 tau', abs(aer.avg_maer(300) - 2000) < 30,
      aer.avg_maer(300))
check('1 minute figure ~2000', abs(aer.avg_maer(60) - 2000) < 30,
      aer.avg_maer(60))
txt = aer.text()
check('text has the figures (no occ part from a 3-field snapshot)',
      txt == '[2] AER: 2.00, 2.00, 2.00', txt)
check('hub line without committed counts: ?, and the quiet hubs',
      aer.hub_line(140) == 'hubs ?/140, 138 quiet', aer.hub_line(140))
f = L.LiveAER.fmt_aer
check('three significant digits',
      [f(x) for x in (123456, 12345, 1234, 123.4, None)]
      == ['123', '12.3', '1.23', '0.123', '--'], [f(x) for x in (123456, 12345, 1234, 123.4)])

# a hub whose clock goes back (restart) is not poisoned
clk[1] = 100
evs[1] = 0
run(30, per_s * 2)
check('hub restart: still ~2000', abs(aer.avg_maer(60) - 2000) < 100,
      aer.avg_maer(60))

# a silent hub drops out of the mean and the hub count
state['hubs'] = []
t[0] += 200
check('silent hubs dropped', aer.hubs() == 0 and aer.text() == '', aer.text())
check('no hub reporting: no hub line, no status text',
      aer.hub_line(140) == '' and aer.status_text('AER', 140) == '',
      aer.hub_line(140))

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
w1 = aer.avg_maer(60)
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
      abs(aer.avg_maer(60) - want) < want * 0.02, (aer.avg_maer(60), want))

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
o1 = aer.avg_maer(60, occupied=True)
check('occupied: 1m mean of the full hubs only ~1500',
      o1 and abs(o1 - 1500) < 30, o1)
check('occupied: all-hub mean unchanged',
      abs(aer.avg_maer(60) - want) < want * 0.02, aer.avg_maer(60))
os_ = aer.start_maer(occupied=True)
check('occupied: since cycle start ~1500', os_ and abs(os_ - 1500) < 30, os_)
txt = aer.text('sAER_HD')
check('occupied: text is the occupied figures, [hubs/occupied]',
      txt == '[40/30] sAER_HD: 1.50, 1.50, 1.50', txt)
txt = aer.text('sAER_HD', counts=False)
check('occupied: the overlay text leaves the bracket out',
      txt == 'sAER_HD: 1.50, 1.50, 1.50', txt)
evtot = sum(com.values())
check('events: the running total is every hub\'s latest committed count',
      aer.committed_total() == evtot, (aer.committed_total(), evtot))
ev = '  %s events' % L.LiveAER.fmt_count(evtot)
check('hub line: occupied over the layout, the quiet ones said, events',
      aer.hub_line(140) == 'hubs 30/140, 100 quiet' + ev, aer.hub_line(140))
txt = aer.status_text('sAER_HD', 40)
check('status: the hub line, then the AER line without its bracket',
      txt == 'hubs 30/40' + ev + '  sAER_HD: 1.50, 1.50, 1.50', txt)
check('hub line: every hub reporting, nothing quiet',
      aer.hub_line(40) == 'hubs 30/40' + ev, aer.hub_line(40))
check('hub line: no layout total, the reporting hubs stand in',
      aer.hub_line(0) == 'hubs 30/40' + ev
      and aer.hub_line(None) == 'hubs 30/40' + ev,
      (aer.hub_line(0), aer.hub_line(None)))
check('LIVEAER fields end with the exact events total',
      aer.fields('sAER_HD')[-1] == ('events', evtot), aer.fields('sAER_HD'))
fc = L.LiveAER.fmt_count
check('counts: four significant digits and a unit',
      [fc(x) for x in (999, 1234, 12345678, 271428685824, 1234567890123)]
      == ['999', '1.234K', '12.35M', '271.4G', '1.235T'],
      [fc(x) for x in (999, 1234, 12345678, 271428685824, 1234567890123)])

# a hub restart: its counters start over, the total keeps what it had
before = aer.committed_total()
t[0] += 6
snap = [(k, 10, 600, 7 if k >= 10 else 0) for k in range(40)]
state['hubs'] = snap
aer.update()
check('events: a restart carries the old counts, the total never drops',
      aer.committed_total() == before + 30 * 7,
      (aer.committed_total(), before))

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
during = None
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
    if step == 45:                        # mid-nuke
        during = (aer.avg_maer(60, occupied=True),
                  aer.avg_maer(300, occupied=True), aer.occupied_hubs())
# run 20261206-035735: the old boxcar 5 minute figure counted a hub nuked
# empty mid-window as occupied, empty draws and all
check('nuke: 1 and 5 minute figures stay ~1500 while 10 hubs are empty',
      during and all(abs(x - 1500) < 30 for x in during[:2]), during)
check('nuke: the emptied hubs leave the occupied count', during[2] == 30,
      during)
os_ = aer.start_maer(occupied=True)
check('nuke: pooled occupied since start stays ~1500',
      os_ and abs(os_ - 1500) < 30, os_)
all_ = aer.start_maer()
check('nuke: the all-interval figure shows the empty draws',
      all_ and all_ > 5000, all_)
txt = aer.text('sAER_HD')
check('nuke: text ends with the pooled figure',
      txt.endswith(', 1.50'), txt)

# more time constants (15 minutes, 1 hour): one more figure on the line each
state = {'seeded': True, 'hubs': []}
t = [0.0]
aer = L.LiveAER(lambda: (state['seeded'], list(state['hubs'])),
                clock=lambda: t[0], gap=0.0, taus=(60, 300, 900, 3600))
evs = {k: 0 for k in range(4)}
com = {k: 0 for k in range(4)}
clk = {k: 0 for k in range(4)}
for step in range(20):
    t[0] += 6
    snap = []
    for k in range(4):
        evs[k] += int(S * 6 * 1.5)
        com[k] += int(S * 6 * 1.2)
        clk[k] += 6000
        snap.append((k, evs[k], clk[k], com[k]))
    state['hubs'] = snap
    aer.update()
    if step == 0:
        aer.mark_start()
txt = aer.text('sAER_HD')
check('four time constants: five figures',
      txt == '[4/4] sAER_HD: 1.50, 1.50, 1.50, 1.50, 1.50', txt)
print('FAILURES: %d' % fails)
sys.exit(1 if fails else 0)
