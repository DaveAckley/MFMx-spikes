# SPDX-License-Identifier: GPL-3.0-or-later
"""Files: the extensions, old names, writing, and the phys's name
(driver.py and initfiles.py share them)."""
import os

import bcpasm   # (__init__.py put its directory on sys.path)

SRC_EXT = ".xulam"              # xulam source
ASM_EXT = bcpasm.SRC_EXT        # bcp assembly, xulam's output and bcpasm's input
PHYS_EXT = ".phys"              # the phys: a BCP blob (.bcp until 2026-12-07)
# the extensions before 2026-12-07: refused, with the new name
OLD_EXT = {".ulam": SRC_EXT, ".bp": ASM_EXT}
OLD_NOTE = (f"xulam sources are {SRC_EXT} and bcp assembly {ASM_EXT} "
            "since 2026-12-07 (were .ulam and .bp)")


class DriverError(Exception):
    pass


def renamed(path):
    """path with an old extension -> its new name, else None."""
    for old, new in OLD_EXT.items():
        if path.endswith(old):
            return path[:-len(old)] + new
    return None


def write(path, data):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "wb" if isinstance(data, bytes) else "w") as f:
        f.write(data)


def phys_name(a):
    """--name, else the current directory's name: a phys is a directory
    (physics/phys/dreg builds dreg.phys), so building in one names the
    phys after it (Liv 2026-12-07; was the first source's name)."""
    if a.name:
        return a.name
    name = os.path.basename(os.getcwd())
    if not name:
        raise DriverError("no phys name from the directory /: give --name")
    return name
