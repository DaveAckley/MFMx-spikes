# SPDX-License-Identifier: GPL-3.0-or-later
"""Records.py -- write and read RECORDS: mark lines whose message is a
KIND word and key=value fields (docs/MARKS.md, the format's one
description).  One line serves people and programs alike:

    {149:251 1 5 9a,3c hp SENSORS tag=start+30s t=46s chip=bh0 power=59.0W}

Writing:  record("SENSORS", ("tag", "tick"), ("power", num(59.0, "W")))
          makes the line; FID:LINE is the caller's file and line, looked
          up in the build's FileIDs.py (load_fileids).  up=N names the
          frame N above instead (a helper's caller); Machine.rec(key,
          kind, ...) writes one to misc/ that way.
Reading:  for r in records(lines, "SENSORS"): r.num("power", "W")
          A missing key or a wrong unit raises RecordError: a reader
          never turns a missing value into 0."""
import os
import re
import shutil
import sys
import threading

# Each key has ONE unit; a number may carry only one of these
UNITS = ("MHz", "mV", "mW", "W", "C", "s", "ms", "us", "B")

HOST_DEV = 5            # DEV of a host mark (HostUtils.cpp KTEEprintf)
HART = "hp"             # host Python (`ht` = host C++ thread)

KIND_RE = re.compile(r"[A-Z][A-Z0-9_]*$")
KEY_RE = re.compile(r"[a-z0-9_]+$")
NUM_RE = re.compile(r"(-?[0-9]+(?:\.[0-9]+)?)([A-Za-z]+)?$")
HEX_RE = re.compile(r"0x[0-9a-fA-F]+$")
BARE_BAD = set(' \t"=\\}')

# where this file sits in the tree: <root>/srcs/host/python/EWD
ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(
    __file__)), "..", "..", "..", ".."))


class RecordError(ValueError):
    pass


# ---- file ids ----------------------------------------------------------
_ids = {}                 # "/srcs/..." -> id (FileIDs.py IDS)
_ids_from = None          # the FileIDs.py loaded, or None
_t6_last = None           # FileIDs.py T6_LAST (since 2026-12-07), or None
_site_ids = {}            # caller filename -> id, cached


def load_fileids(path):
    """Use the id table in FileIDs.py at `path` (the one the build
    installed beside the MFMx module).  A missing file leaves every id 0
    (out of bounds); returns the path loaded, or None."""
    global _ids, _ids_from, _t6_last
    _ids, _ids_from, _t6_last = {}, None, None
    _site_ids.clear()
    if not path or not os.path.isfile(path):
        return None
    scope = {}
    with open(path) as f:
        exec(compile(f.read(), path, "exec"), scope)
    _ids, _ids_from = dict(scope["IDS"]), path
    _t6_last = scope.get("T6_LAST")
    return path


def t6_files():
    """{"/srcs/...": id} of the T6 source files (srcs/cross, srcs/shared):
    the ones with HB marks, whose ids the HB mute table's bits are
    (PHASER.h HB_MUTE_*).  Empty if the loaded table has no T6_LAST (a
    build before 2026-12-07 numbered them among the host files)."""
    if _t6_last is None:
        return {}
    return {p: i for p, i in _ids.items() if 1 <= i <= _t6_last}


def fileids_beside(module):
    """FileIDs.py beside a module (MFMx), or None.  MFMX_FILEIDS, if
    set, wins (the selftest)."""
    env = os.environ.get("MFMX_FILEIDS")
    if env:
        return env
    mod = getattr(module, "__file__", None)
    if not mod:
        return None
    p = os.path.join(os.path.dirname(mod), "FileIDs.py")
    return p if os.path.isfile(p) else None


def keep_fileids(rundir):
    """Copy the loaded FileIDs.py to <rundir>/build/ (docs/MARKS.md sec
    4), so the run's FID:LINEs can be decoded later.  Returns the copy's
    path, or None when no table is loaded."""
    if not _ids_from:
        return None
    d = os.path.join(rundir, "build")
    os.makedirs(d, exist_ok=True)
    out = os.path.join(d, "FileIDs.py")
    shutil.copyfile(_ids_from, out)
    return out


def file_id(filename):
    """The build's id for a source file (any path inside the tree), or 0."""
    fid = _site_ids.get(filename)
    if fid is None:
        rel = os.path.relpath(os.path.abspath(filename), ROOT)
        fid = 0 if rel.startswith("..") else _ids.get("/" + rel, 0)
        _site_ids[filename] = fid
    return fid


# ---- writing -----------------------------------------------------------
def num(value, unit, digits=0):
    """A number with its unit, e.g. num(59.04, "W", 1) -> '59.0W'."""
    if unit not in UNITS:
        raise RecordError(f"unknown unit {unit!r}")
    return f"{value:.{digits}f}{unit}"


def quote(value):
    """A value as written: bare if it can be, else quoted and escaped."""
    s = str(value)
    if s and not (set(s) & BARE_BAD) and min(s) > " ":
        return s
    out = []
    for ch in s:
        if ch in '"\\}':
            out.append("\\" + ch)
        elif ch == "\n":
            out.append("\\n")
        elif ch < " " and ch != "\t":
            raise RecordError(f"control character {ch!r} in a value")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def body(kind, *fields):
    """'KIND key=value ...' from (key, value) pairs, in the order given.
    None values are left out."""
    if not KIND_RE.match(kind):
        raise RecordError(f"bad kind {kind!r}")
    parts = [kind]
    for k, v in fields:
        if v is None:
            continue
        if not KEY_RE.match(k):
            raise RecordError(f"bad key {k!r}")
        parts.append(f"{k}={quote(v)}")
    return " ".join(parts)


def record(kind, *fields, up=0):
    """One record line (no newline) whose FID:LINE is the caller's.  A
    helper that writes records for others passes up=1 (or more), so the
    line names ITS caller: the place that decided to log, not the
    helper."""
    f = sys._getframe(1 + up)
    tid = threading.get_native_id()
    return (f"{{{file_id(f.f_code.co_filename)}:{f.f_lineno} 1 {HOST_DEV} "
            f"{tid & 0xff:x},{(tid >> 8) & 0xff:x} {HART} "
            f"{body(kind, *fields)}}}")


# ---- reading -----------------------------------------------------------
class Record:
    """One parsed record: kind, fields (key -> str, unquoted), and the
    header's fid, line, dev, xy, hart."""

    def __init__(self, kind, fields, fid, line, dev, xy, hart, text):
        self.kind = kind
        self.fields = fields
        self.fid = fid
        self.line = line
        self.dev = dev
        self.xy = xy
        self.hart = hart
        self.text = text

    def has(self, key):
        return key in self.fields

    def get(self, key, default=KeyError):
        if key in self.fields:
            return self.fields[key]
        if default is KeyError:
            raise RecordError(f"{self.kind} record has no {key}= "
                              f"({self.text})")
        return default

    def num(self, key, unit=None):
        """A field as a float; with `unit`, it must carry exactly that
        unit (a bare number has none)."""
        s = self.get(key)
        if HEX_RE.match(s):
            if unit:
                raise RecordError(f"{key}={s}: hex, not {unit}")
            return float(int(s, 16))
        m = NUM_RE.match(s)
        if not m:
            raise RecordError(f"{key}={s}: not a number")
        if (m.group(2) or None) != unit:
            raise RecordError(f"{key}={s}: unit is not {unit}")
        return float(m.group(1))

    def where(self, paths=None):
        """'path:line' from a FileIDs PATHS table, else 'fid:line'."""
        p = (paths or {}).get(self.fid)
        return f"{p or self.fid}:{self.line}"

    def __repr__(self):
        return f"Record({self.text})"


def _value(s, i, text):
    """Read one value starting at s[i]; returns (value, next index)."""
    if i < len(s) and s[i] == '"':
        out, i = [], i + 1
        while i < len(s):
            ch = s[i]
            if ch == '"':
                return "".join(out), i + 1
            if ch == "\\":
                if i + 1 >= len(s):
                    break
                e = s[i + 1]
                if e in '"\\}':
                    out.append(e)
                elif e == "n":
                    out.append("\n")
                else:
                    raise RecordError(f"bad escape \\{e} in {text}")
                i += 2
                continue
            out.append(ch)
            i += 1
        raise RecordError(f"unterminated quote in {text}")
    j = i
    while j < len(s) and s[j] != " ":
        j += 1
    v = s[i:j]
    if not v or set(v) & BARE_BAD:
        raise RecordError(f"bad bare value {v!r} in {text}")
    return v, j


def parse(line, want=None):
    """A Record, or None for a line that is not one (not a mark, cut off
    before its '}', or a message that is not KIND ...), or not of kind
    `want` when given.  A line that IS a record (of kind `want`) but
    breaks the rules raises RecordError.  Tile marks whose message
    happens to start with a capital word are not checked unless asked
    for by kind."""
    text = line.rstrip("\n")
    if not text.startswith("{") or not text.endswith("}"):
        return None
    head = text[1:-1].split(" ", 5)
    if len(head) < 6:
        return None
    fidl, _time, dev, xy, hart, msg = head
    kind, _, rest = msg.partition(" ")
    if not KIND_RE.match(kind) or (want is not None and kind != want):
        return None
    fid, _, ln = fidl.partition(":")
    try:
        fid, ln, dev = int(fid), int(ln), int(dev)
    except ValueError:
        return None
    return Record(kind, _fields(rest, text), fid, ln, dev, xy, hart, text)


def parse_body(text):
    """A bare body 'KIND key=value ...' (no mark header: what a tool
    prints, such as arcclk's ARCCLK line) as a Record with fid 0, or None
    if it does not start with a KIND word."""
    text = text.rstrip("\n")
    kind, _, rest = text.partition(" ")
    if not KIND_RE.match(kind):
        return None
    return Record(kind, _fields(rest, text), 0, 0, None, None, None, text)


def _fields(rest, text):
    """key=value ... -> dict (RecordError on a broken one)."""
    fields, i = {}, 0
    while i < len(rest):
        eq = rest.find("=", i)
        if eq < 0:
            raise RecordError(f"field without '=' in {text}")
        key = rest[i:eq]
        if not KEY_RE.match(key):
            raise RecordError(f"bad key {key!r} in {text}")
        v, i = _value(rest, eq + 1, text)
        fields[key] = v
        if i < len(rest):
            if rest[i] != " ":
                raise RecordError(f"no space after {key}= in {text}")
            i += 1
    return fields


def records(lines, kind):
    """Every record of one kind in `lines` (other lines are skipped)."""
    for l in lines:
        r = parse(l, kind)
        if r is not None:
            yield r
