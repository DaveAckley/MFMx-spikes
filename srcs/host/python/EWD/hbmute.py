# SPDX-License-Identifier: GPL-3.0-or-later
"""hbmute.py -- the HB mark mute table (Liv 2026-12-07).

HOLD_AT_BIRTH and RUN_EVENTS carry, after their one argument, 8 words =
256 bits, one per T6 file id (srcs/shared/include/PHASER.h HB_MUTE_*):
a set bit mutes that file's HB marks on every tile.  Bit 0 (id 0 is
never a file) means ditto: keep the table already loaded.  All zero =
every file marks.  `start` sends the whole table with HOLD_AT_BIRTH, so
it holds from the T6s' first instruction; each RUN_EVENTS then sends
ditto, or the new table after `hbmarks` changed it.

The ids are the build's (FileIDs.py, T6 files first, ids 1..T6_LAST)."""
import Records

WORDS = 8                       # PhaserBolt::HB_MUTE_WORDS
DITTO = 1                       # PhaserBolt::HB_MUTE_DITTO, bit 0 of word 0
CARRIERS = ("HOLD_AT_BIRTH", "RUN_EVENTS")   # PhaserBolt::carriesHBMute


def s32(w):
    """A u32 table word as the s32 a bolt argument is (pybind: s32)."""
    return w - (1 << 32) if w & 0x80000000 else w


def words(muted):
    """The table for a set of muted file ids -> WORDS u32 words."""
    out = [0] * WORDS
    for fid in muted:
        if not 1 <= fid < WORDS * 32:
            raise ValueError(f"file id {fid} is outside the HB mute table")
        out[fid >> 5] |= 1 << (fid & 31)
    return out


class HBMute:
    """The muted set, and what to send with the next carrier bolt."""

    def __init__(self):
        self.muted = set()      # file ids
        self.sent = None        # the table last sent, or None: none yet

    def reset(self):
        """A new start: the T6s have no table until HOLD_AT_BIRTH."""
        self.sent = None

    def bolt_words(self, cmd_name):
        """The words to append to a bolt's arguments: [] for a bolt that
        does not carry the table, ditto when the T6s have this table
        already, else the table (s32 words)."""
        if cmd_name not in CARRIERS:
            return []
        table = words(self.muted)
        if self.sent == table:
            return [DITTO] + [0] * (WORDS - 1)
        self.sent = table
        return [s32(w) for w in table]

    # ---- names ----------------------------------------------------------
    @staticmethod
    def files():
        """{"/srcs/...": id} of the files that can be muted."""
        return Records.t6_files()

    def resolve(self, word):
        """A file as typed -> its id: a file id, a path ending (exact
        path components: 'hub/src/LiveB.cpp'), or a file name
        ('InterHub.cpp').  Values never abbreviate.  ValueError, naming
        the candidates, if it matches no file or more than one."""
        files = self.files()
        if not files:
            raise ValueError("hbmarks: this build's FileIDs.py has no T6 "
                             "file table (T6_LAST; rebuild, or --mock "
                             "without MFMX_FILEIDS)")
        if word.isdigit():
            fid = int(word)
            if fid in files.values():
                return fid
            raise ValueError(f"hbmarks: no T6 file has id {fid} "
                             f"(T6 ids are 1..{max(files.values())})")
        tail = "/" + word.lstrip("/")
        hits = sorted((p, i) for p, i in files.items() if p.endswith(tail))
        if len(hits) == 1:
            return hits[0][1]
        if not hits:
            raise ValueError(f"hbmarks: no T6 file {word!r}")
        raise ValueError(f"hbmarks: {word!r} is {len(hits)} files: "
                         + ", ".join(p for p, _ in hits)
                         + "; give more of the path")

    def name(self, fid):
        for p, i in self.files().items():
            if i == fid:
                return p.split("/srcs/", 1)[-1]
        return f"id {fid}"

    def short(self, fid):
        """The shortest path ending that names fid alone (for settings,
        so `hbmarks off NAME` reads back to the same file)."""
        files = self.files()
        path = next((p for p, i in files.items() if i == fid), None)
        if path is None:
            return str(fid)
        parts = path.strip("/").split("/")
        for k in range(1, len(parts) + 1):
            tail = "/" + "/".join(parts[-k:])
            if sum(1 for p in files if p.endswith(tail)) == 1:
                return tail.lstrip("/")
        return path

    def report(self):
        if not self.muted:
            return "hbmarks: every T6 file's HB marks are on"
        names = sorted(self.name(f) for f in self.muted)
        return (f"hbmarks: {len(names)} file{'s' if len(names) > 1 else ''} "
                "muted: " + " ".join(names))

    def settings_line(self):
        """The command that sets this again (cmd_settings), or None."""
        if not self.muted:
            return None
        return "hbmarks off " + " ".join(sorted(self.short(f)
                                                 for f in self.muted))
