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
- OPEN_ISSUES.md / DEFERRED_ISSUES.md / CLOSED_ISSUES.md: what needs
  work now, what is parked, what got done.
- srcs/: the C++ (cross = T6 images, host = the host library and
  tools, shared = both); srcs/host/python/EWD: mfmxctl.
- physics/: the bytecode physics toolchain and the phys
  (physics/README.md).
- docs/: reference docs (geometry, mfmxctl hand-off, eth-seam notes and
  design).
- scripts/: analysis and one-off helpers.
- notes/: old dated working notes (text dumps), kept for the record;
  nothing reads them.

## Notes

LICENSE is the BSD license of the pybind11 example project this repo
was started from (pybind/scikit_build_example); the example's README
text that used to follow here was removed on 2026-11-28 (`git show
pre-cleanup:README.md`).
