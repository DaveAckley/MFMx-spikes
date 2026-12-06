#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Self-test for srcs/host/python/EWD/Records.py (docs/MARKS.md).  Run:
    python3 scripts/records/records_test.py"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'srcs', 'host', 'python',
                                'EWD'))
import Records as R

fails = 0


def check(name, cond, detail=''):
    global fails
    print(('PASS  ' if cond else 'FAIL  ') + name
          + ('' if cond else '   [%s]' % detail))
    if not cond:
        fails += 1


def raises(fn):
    try:
        fn()
    except R.RecordError:
        return True
    return False


# ---- values: bare, quoted, escapes, round trip
check('bare value stays bare', R.quote('start+30s') == 'start+30s')
check('space is quoted', R.quote('no image') == '"no image"')
check('empty is quoted', R.quote('') == '""')
odd = 'a "q" \\ } =\nend'
check('escapes', R.quote(odd) == '"a \\"q\\" \\\\ \\} =\\nend"',
      R.quote(odd))
check('control char refused', raises(lambda: R.quote('a\x01b')))
check('num', R.num(59.04, 'W', 1) == '59.0W')
check('num: unknown unit refused', raises(lambda: R.num(1, 'furlong')))
check('bad kind refused', raises(lambda: R.body('sensors')))
check('bad key refused', raises(lambda: R.body('K', ('Power', 1))))
check('None field left out', R.body('K', ('a', 1), ('b', None)) == 'K a=1')

# ---- a written record parses back
line = R.record('SENSORS', ('tag', 'start+30s'), ('t', R.num(46.2, 's', 1)),
                ('chip', 'bh0'), ('power', R.num(59, 'W', 1)),
                ('note', odd))
r = R.parse(line)
check('round trip: kind', r is not None and r.kind == 'SENSORS', line)
check('round trip: fields', r.get('tag') == 'start+30s'
      and r.get('chip') == 'bh0' and r.get('note') == odd, r.fields)
check('round trip: header', r.dev == R.HOST_DEV and r.hart == R.HART
      and r.line > 0, line)
check('no table: fid 0', r.fid == 0, line)
check('one line', '\n' not in line and line.endswith('}'))

# ---- numbers and units: fail loudly
check('num with unit', r.num('power', 'W') == 59.0)
check('num: wrong unit refused', raises(lambda: r.num('power', 'mW')))
check('num: unit required', raises(lambda: r.num('power')))
check('missing key refused', raises(lambda: r.get('vcore')))
check('missing key default', r.get('vcore', None) is None)
r2 = R.parse('{0:0 1 5 0,0 hp K n=12 h=0x3edf}')
check('plain count', r2.num('n') == 12.0)
check('hex', r2.num('h') == 0x3edf)
check('hex with a unit refused', raises(lambda: r2.num('h', 'W')))

# ---- lines that are not records
check('plain text: None', R.parse('SENSORS:12s tick bh0 power=59') is None)
check('tile mark: None', R.parse('{23:95 52420 0 2,3 hb .ck:0:320.}') is None)
check('cut off: None', R.parse('{0:0 1 5 0,0 hp K a=1') is None)
check('host printf mark: None',
      R.parse('{157:691 1 5 168,158 ht ->} ZHD HALLO') is None)
check('tile capital word, other kind wanted: None',
      R.parse('{1:2 3 0 2,3 hb HERE HALLO 15}', 'SENSORS') is None)
check('tile capital word, asked for: error',
      raises(lambda: R.parse('{1:2 3 0 2,3 hb HERE HALLO 15}')))
check('broken record: error',
      raises(lambda: R.parse('{0:0 1 5 0,0 hp K a="open}')))
check('bad escape: error',
      raises(lambda: R.parse('{0:0 1 5 0,0 hp K a="x\\q"}')))
lines = ['junk', line, '{23:95 52420 0 2,3 hb .ck:0.}', line[:-1],
         '{1:2 3 0 2,3 hb HERE HALLO 15}', line]
check('records() picks one kind', len(list(R.records(lines, 'SENSORS'))) == 2)

# ---- up=: a helper names ITS caller, not itself
def helper():
    return R.record('K', ('a', 1), up=1)


here = sys._getframe().f_lineno + 1
via = R.parse(helper())
check('up=1: the helper\'s caller line', via.line == here, via.text)
plain, here = R.parse(R.record('K')), sys._getframe().f_lineno
check('up=0: the line that calls record', plain.line == here, plain.text)

# ---- a bare body (a tool's result line, no mark header)
b = R.parse_body('ARCCLK action=busy result=ok sent=yes mhz=1350 fmax=- '
                 'mode=3 fw=0x12080000')
check('body: kind and fields', b.kind == 'ARCCLK' and b.get('sent') == 'yes'
      and b.get('fmax') == '-' and b.num('mhz') == 1350, b and b.fields)
check('body: not a kind -> None', R.parse_body('== card 0') is None)
check('body: broken -> error',
      raises(lambda: R.parse_body('ARCCLK action="busy')))

# ---- file ids from a FileIDs.py, and the run's copy
me = '/' + os.path.relpath(os.path.abspath(__file__), R.ROOT)
with tempfile.TemporaryDirectory() as d:
    fids = os.path.join(d, 'FileIDs.py')
    with open(fids, 'w') as f:
        f.write('PATHS = {\n    7: "/srcs/x.cpp",\n    42: "%s",\n}\n'
                'IDS = {p: i for i, p in PATHS.items()}\n' % me)
    check('load', R.load_fileids(fids) == fids)
    r3 = R.parse(R.record('K', ('a', 1)))
    check('caller id from the table', r3.fid == 42, r3.text)
    check('where', r3.where({42: me}).startswith(me + ':'), r3.where())
    copy = R.keep_fileids(os.path.join(d, 'run'))
    check('run copy', copy and open(copy).read() == open(fids).read())
    os.environ['MFMX_FILEIDS'] = fids
    check('MFMX_FILEIDS wins', R.fileids_beside(None) == fids)
    del os.environ['MFMX_FILEIDS']
    check('missing table: None', R.load_fileids(os.path.join(d, 'no.py'))
          is None and R.keep_fileids(d) is None)
    check('after unload: fid 0', R.parse(R.record('K', ('a', 1))).fid == 0)

# ---- runsum's feed section from FEEDSTAT records (the real feed writes
# them; the mock has no feed), with a plain text line mixed in
import runsum
for ext in ('.mfmk', '.txt'):     # .txt: runs made before 2026-12-06
  with tempfile.TemporaryDirectory() as d:
    with open(os.path.join(d, 'mfmxctl-FEEDSTAT' + ext), 'w') as f:
        for real, dup, gap in ((142, 6, '0.88s'), (146, 4, '1.51s')):
            f.write(R.record('FEEDSTAT', ('window', '30s'), ('real', real),
                             ('dup', dup), ('maxgap', gap),
                             ('maxwrite', '0.52s'), ('drop', 7),
                             ('resync', 1), ('owed', '1.9')) + '\n')
        f.write('FEEDSTAT:pacer: something broke\n')
    feed = runsum.feed(d)
    check('runsum feed (%s): windows and means' % ext,
          'windows 2; real+dup mean 149.0 min 148 max 150 (5 Hz = 150)'
          in feed and 'real mean 144.0, dup mean 5.0' in feed, feed)
    check('runsum feed (%s): drops, gaps' % ext,
          'drops total 14, resyncs 2, owed max 1.9' in feed
          and any('maxgap 1.51 s' in l and 'over 1 s: 1 (first at #2'
                  in l for l in feed), feed)

print('%s: %d failed' % ('FAIL' if fails else 'PASS', fails))
sys.exit(1 if fails else 0)
