# MFMx-spikes

This is a repo to store livcomp's early experiments with a Tenstorrent
Blackhole QuietBox. It uses the Tenstorrent `tt-kmd` kernel module,
but _does not_ use the `tt-umd` userspace code. 

Which was probably a big mistake but here we are.

## Warning

livcomp makes NO REPRESENTATION that this code is usable for
_anything_ including instruction. In fact, livcomp explicitly DECLARES
and REPRESENTS that This Is Bad Code.

## Where things are

- CLAUDE.md: start here (rules, doc map, where things stand).
- `make`: the whole build (scripts/build_all.sh); `make help` lists the
  rest (nuke, test ...).
- MILESTONES.md: what first worked, and when.
- evodevo/: how the work evolves and develops: OPEN_ISSUES.md /
  DEFERRED_ISSUES.md / CLOSED_ISSUES.md, what needs work now, what is
  parked, what got done; CLAUDE_ARCHIVE.md; notes/, old dated working
  notes (text dumps), kept for the record; nothing reads them.
- srcs/: the C++ (cross = T6 images, host = the host library and
  tools, shared = both); srcs/host/python/EWD: mfmxctl.
- physics/: the phys (physics/README.md).  The xulam VM and compiler
  are XULAM's, a sibling checkout beside this one (../XULAM): MFMx
  does not build without it.
- docs/: reference docs (geometry, mfmxctl hand-off, eth-seam notes and
  design).
- scripts/: the build (build_all.sh), analysis and one-off helpers.

## Notes

The example README text from pybind/scikit_build_example, which this
repo was started from, was removed on 2026-11-28 (`git show
pre-cleanup:README.md`).

## License

Copyright (C) 2025-2026 The Living Computation Foundation.

MFMx is free software: you can redistribute it and/or modify it under
the terms of the GNU General Public License as published by the Free
Software Foundation, either version 3 of the License, or (at your
option) any later version (LICENSE; each of our files says
`SPDX-License-Identifier: GPL-3.0-or-later`).  It is distributed in the
hope that it will be useful, but WITHOUT ANY WARRANTY; without even the
implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR
PURPOSE.  See the GNU General Public License for more details.

Until 2026-11-28 the repo carried only the pybind11 example project's
BSD license (now cmake/LICENSE.pybind11-example, kept for the build pieces
taken from it).  Files with their own notices keep them, all
GPLv3-compatible:
- MFM-derived headers (itype.h, Dirs.h, Point.h, Random.h, utils.h,
  FXP.h, FailCodes.h, MDist.h): LGPL 2.1 or later.
- Tenstorrent files (dev_mem_map.h, Constants.h, ethprobe12.cpp):
  Apache-2.0.
- T1fastlz.h (FastLZ): MIT.  memops.S, FXP.cpp: BSD.  nanoprintf.h:
  0BSD / Unlicense.
- Fonts: JetBrains Mono, SIL OFL 1.1 (its OFL.txt beside it); NK57
  Monospace (Raymond Larabie, Typodermic Fonts), public domain since
  April 2024 (fonts/NK57Monospace/PUBLIC_DOMAIN.txt).
