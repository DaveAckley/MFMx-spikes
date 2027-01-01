# SPDX-License-Identifier: GPL-3.0-or-later
"""bcpfile.py -- read a phys's file (NAME.phys, .bcp until 2026-12-07;
inside, a BCP blob) on the host: the blob's header and its
type tables (entry functions, atom symbols), plus the file's appendix
(names, colors, docs).  The format is XULAM's xulam/vm.h 'BCP',
'SYMBOLS' and 'APPENDIX'; XULAM's xulam (its bcpasm.py) writes it.
Used by `elements` and `physics` (cmd_machine.py).  Reads only: the EWP's own
check is verifyBCP, run host side by T6Image::attachPhysics."""

import json
import re

MAGIC = 0x31504342              # 'BCP1'
HEADER = 64
NO_FUNC = 0xffff
APPENDIX_HEAD = re.compile(r"BCP-APPENDIX 1 checksum=(0x[0-9a-fA-F]+)$")
APPENDIX_TYPE = re.compile(r"type (\d+) (.*)$")
APPENDIX_START = re.compile(r"start (\d+) name=(\S+)$")   # xulam --start
KEYVAL = re.compile(r'(\w+)=("(?:[^"\\]|\\.)*"|\S+)')


def rd16(b, i):
    return int.from_bytes(b[i:i + 2], "little")


def rd32(b, i):
    return int.from_bytes(b[i:i + 4], "little")


def symbol_text(w):
    """A slot word -> its symbol ('' for none)."""
    return w.to_bytes(4, "little").split(b"\0")[0].decode("ascii", "replace")


def read(path):
    """-> {path, size, version, checksum, first, types: [{type, symbol,
    func, name, color, doc}], note}.  Raises ValueError if it is no BCP
    file."""
    b = open(path, "rb").read()
    if len(b) < HEADER or rd32(b, 0) != MAGIC:
        raise ValueError(f"{path}: not a BCP file")
    size = rd32(b, 8)
    if not HEADER <= size <= len(b):
        raise ValueError(f"{path}: header size {size}, file {len(b)} bytes")
    version = rd16(b, 4)
    first = rd16(b, 24)
    ntypes = rd16(b, 26)
    otf = rd32(b, 48)
    osym = rd32(b, 52) if version >= 2 else 0
    out = {"path": path, "size": size, "version": version,
           "checksum": rd32(b, 12), "first": first, "types": [], "note": "",
           "start": None}             # the start element's type (--start)
    for i in range(ntypes):
        f = rd16(b, otf + 2 * i)
        out["types"].append({
            "type": first + i,
            "symbol": symbol_text(rd32(b, osym + 4 * i)) if osym else "",
            "func": None if f == NO_FUNC else f,
            "name": "", "color": "", "doc": ""})
    if version < 2:
        out["note"] = f"BCP v{version}: no symbol table"
    _appendix(b[size:], out)
    return out


def _appendix(text, out):
    """Merge the appendix's names, colors and docs into out['types']."""
    if not text:
        out["note"] = out["note"] or "no appendix (no names)"
        return
    lines = text.decode("ascii", "replace").splitlines()
    m = APPENDIX_HEAD.match(lines[0]) if lines else None
    if not m:
        out["note"] = "appendix not understood (ignored)"
        return
    if int(m.group(1), 16) != out["checksum"]:
        out["note"] = "appendix is for another blob (ignored)"
        return
    by_type = {t["type"]: t for t in out["types"]}
    for line in lines[1:]:
        sm = APPENDIX_START.match(line)
        if sm and int(sm.group(1)) in by_type:
            out["start"] = int(sm.group(1))
            continue
        tm = APPENDIX_TYPE.match(line)
        if not tm or int(tm.group(1)) not in by_type:
            continue
        t = by_type[int(tm.group(1))]
        for key, val in KEYVAL.findall(tm.group(2)):
            if val.startswith('"'):
                val = json.loads(val)
            if key in ("name", "color", "doc"):
                t[key] = val


def strings(path):
    """The phys's Strings: a function from a String's value, a word
    offset (XULAM's strs.py), to its text, or None if it is no String's."""
    b = open(path, "rb").read()
    if len(b) < HEADER or rd32(b, 0) != MAGIC:
        raise ValueError(f"{path}: not a BCP file")
    m = re.search(rb"^strings (\d+) (\d+)$", b[rd32(b, 8):], re.M)
    at, words = (int(m[1]), int(m[2])) if m else (0, 0)

    def text(v):
        if not 0 < v < words:
            return None
        head = rd32(b, at + 4 * v)
        n = head & 0xffff
        if head >> 16 != n ^ 0xffff or v + 1 + (n + 3) // 4 > words:
            return None
        i = at + 4 * (v + 1)
        return b[i:i + n].decode("latin-1")
    return text


def type_number(path, word):
    """word -> its type number in the phys at path: a symbol (DR), else
    an element name (DReg).  Exact and case sensitive, like the symbols
    themselves; never a prefix (values do not abbreviate).  ValueError,
    listing what there is, if neither matches."""
    p = read(path)
    for key in ("symbol", "name"):
        for t in p["types"]:
            if t[key] and t[key] == word:
                return t["type"]
    have = [f"{t['symbol'] or '-'} {t['name']}".rstrip() + f" = {t['type']}"
            for t in p["types"]]
    raise ValueError(f"no type {word!r} in {path} (it has "
                     f"{', '.join(have) or 'no types'}; or give a number)")


def summary(path):
    """One phrase for a phys: '4 types from 7: BF1 BF4 DR Re' (each by
    its symbol, else its element name)."""
    p = read(path)
    ts = p["types"]
    word = lambda t: t["symbol"] or t["name"] or str(t["type"])
    words = " ".join(word(t) for t in ts)
    start = [word(t) for t in ts if t["type"] == p["start"]]
    return (f"{len(ts)} type{'' if len(ts) == 1 else 's'} from "
            f"{p['first']}" + (f": {words}" if words else "")
            + (f"; start {start[0]}" if start else ""))


def start_type(path):
    """The phys's start element (xulam --start) as (type, name), or None."""
    p = read(path)
    for t in p["types"]:
        if t["type"] == p["start"]:
            return t["type"], t["symbol"] or t["name"]
    return None


def elements_report(path):
    """`elements` (mfmxctl): one line per element type.  A type with no
    symbol shows its number in the symbol column (Liv 2026-12-17: the
    new xulam drops the later of two elements' equal symbols)."""
    p = read(path)
    head = (f"elements: {p['path']}: BCP v{p['version']}, "
            f"{p['size']} bytes, checksum 0x{p['checksum']:08x}, "
            f"{len(p['types'])} types from {p['first']}")
    if p["note"]:
        head += f" ({p['note']})"
    out = [head, "  type  sym  element name"]
    for t in p["types"]:
        sym = t["symbol"] or str(t["type"])
        line = f"  {t['type']:4d}  {sym:3s}  {t['name']}"
        if t["func"] is None:
            line += " (no behave)"
        if t["color"]:
            line += f"  color={t['color']}"
        if t["doc"]:
            line += f"  doc={json.dumps(t['doc'])}"
        if t["type"] == p["start"]:
            line += "  (start)"
        out.append(line.rstrip())
    return "\n".join(out)
