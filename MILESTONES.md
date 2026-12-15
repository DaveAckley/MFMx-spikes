# MILESTONES -- when things started working

Only the important firsts, newest first, one line each in the form
"First ...".  A date is when it was first seen working (on the
QuietBox unless it says otherwise), not when the code was written.
Runs are named by their full YYYYMMDD-HHMMSS id (the MFMX-<id>
directory); never by the time alone, which is not unique.  Fixes, tunings, soaks and
tool features do not go here: they live in evodevo/CLOSED_ISSUES.md, the git
log, evodevo/CLAUDE_ARCHIVE.md section 4, docs/ERISC_NOTES.md section 9 and
physics/BYTEPHYS.md.  Before 2026-11-13 the only source is the git
log, so that part is thin.

Add a line when something important works for the first time
(DEFINITION OF DONE in CLAUDE.md; Claude suggests, Liv decides).

## 2026-12

- 2026-12-10  First use of xulam references (physics mix) runs on QB (20261210-191139)
- 2026-12-08  First shared lock-free getColor table: cache misses < 0.001% over 1.3G calls (Grass, 20261208-171730)
- 2026-12-08  First atoms colored by their own xulam getColor (Grass, 20261208-031527)
- 2026-12-07  First xulam project built and run out-of-tree (test10, 20261207-002824)
- 2026-12-06  First MFMx DReg run at 1.35 GHz achieves 1.54 AER_HD

## 2026-11

- 2026-11-28  First official license selection: GPL-3.0-or-later (LCF holder); SPDX line in 366 files
- 2026-11-28  First repo cleanup since new physics: 653 files / 23 MB -> 435 / 8.5 MB
- 2026-11-28  First automated CMake phys build; generated files no longer committed
- 2026-11-28  First successful QB run of xulam versions of DReg + Res
- 2026-11-28  First loadable physics QB run: `physics dreg` loaded dreg.bcp at start
- 2026-11-27  First bytecode physics run from a fast-RAM code cache: FB1/FB4 at 3.39x / 2.88x native (20261127-224448)
- 2026-11-26  First bytecode physics on the EWPs: FB1/FB4 at 4.5x / 6.6x native
- 2026-11-25  First EW-lattice caching policy run (ewsnap)
- 2026-11-22  First recovery from a physics FAIL: all 140 hubs survive (boom10)
- 2026-11-22  First ARC message round trip (TEST + GET_AICLK), and first T6 read of ARC telemetry over the NoC
- 2026-11-19  First four-corners cache exchange: +26-32% committed events, default policy since
- 2026-11-18  First 6-hour unattended run, and first true AER figure (20261118-035205)
- 2026-11-17  First automatic link bring-up retry: tt-smi -r until all 32 link ends are Up (20261117-203012)
- 2026-11-17  First full 2x2 array: all four chips, 44 seam hubs, 72 bolts (20261117-142417)
- 2026-11-17  First cache loading across a live E/W eth seam
- 2026-11-16  First T6 -> T6 transfer across an eth seam, 17/17 steps first try (out13)
- 2026-11-16  First gcc-built E1 (ERISC) image running on hardware (e1fwd11, ethfwd13)
- 2026-11-12  First mfmxctl: a single-thread command-line controller, with a mock MFMx

## Earlier (git log only)

- 2026-10-04  First CacheLoaders demonstrated
- 2026-09-30  First PHASER bolt responder ("kind of working", T6BoltResponder)
- 2025-09-28  First commit: import of bud10, then the bud/mud/umd spikes
