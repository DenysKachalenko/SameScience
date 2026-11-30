# Iris replays

Replays of real lockfile updates in [SciTools Iris](https://github.com/SciTools/iris), whose bot
opens a pull request that refreshes the environment lock files every few weeks. The workflow
`.github/workflows/iris-replay.yml` (started by hand) builds two conda environments from Iris's
`requirements/locks/py313-linux-64.lock`, the base commit's and the update's, puts the base
commit's Iris source in both, and runs `samescience check` on the outputs declared here. Base and
head share the Iris source and differ in their environments (Python runs with `-B`, so neither
reuses bytecode the other compiled). Each job also checks the base environment against itself
(A/A control), so run-to-run variation on the runner would show.

## Protocol (fixed 2026-11-29, before any replay produced a result)

The first run (46296673006) failed while building the environments, before any output ran
(`iris.std_names` is generated when Iris is installed). After it only the environment steps of the
workflow and the inventory changed: Iris's own generator now writes `std_names.py`, conda is kept
to conda-forge, Python runs with `-B`, the A/A control was added, and the inventory now records
conda build strings. The declarations, tolerances, cases and forecast below are unchanged.

**Declared outputs** (`outputs.toml`, `declared_iris.py`): seven ordinary Iris operations
(regridding with three schemes, an area-weighted global mean, statistics over time,
interpolation, pole rotation and a Mollweide projection, units and calendars, a netCDF save and
load that records every attribute written), and three that mirror Iris tests changed in public
lockfile pull requests (shape masks from polygons, trajectory plots across the date line, barbs on
a polar map). Inputs are closed-form; nothing is random or downloaded. One set serves every replay.

**Tolerance** (`tolerances.toml`): Iris's own default test tolerance, `rtol = 1e-7`, `atol = 1e-8`
(`assert_array_all_close` in `lib/iris/tests/_shared_utils.py`; like `np.allclose`, relative to the
expected, here the base, value). Strings and integers are exact.

**Failures.** An output that fails in both environments is classed "structurally different" by
design (a declared result that cannot run needs a person). In the tally it counts as "did not run"
and is not attributed to the update; the job summary lists such outputs.

**Cases.** Showcase cases were chosen because their effect on Iris's tests is public, so they show
what a report looks like; they are not a detection rate. Lock-only cases are the five most recent
merged bot updates (before 2026-11-29) whose diff touched only `requirements/locks/`; nothing is
known about their effect on results.

| Case | Base → update | What changed in the py313 lock (selected) | Public effect |
|---|---|---|---|
| showcase-7299-cartopy | 050b643 → 6a61cfa | cartopy 0.25.0 → 0.26.0, pyproj 3.7.2 → 3.8.0, affine, numpy 2.5.2 → 2.5.3 | #7299: 1-d plot fix "for cartopy>=0.26", path tolerance 10× looser, shape-mask test input changed |
| showcase-7319-proj | 3b5dee7 → 92d336b | PROJ 9.8.1 → 9.9.0 (pyproj 3.8.0 kept its version but was rebuilt), CPython 3.13.17 → 3.13.18 | #7360: expected CRS text "unnamed" → "unknown" (bot PR #7319 closed unmerged; its lock commit was merged in #7360) |
| showcase-6597-barbs | 7afda81 → c3a43ec | cartopy 0.24.0 → 0.25.0, matplotlib 3.10.3 → 3.10.5, PROJ 9.5.1 → 9.6.2 | #6597: barbs test input rescaled "to avoid floating point issues" |
| lockonly-7279 | 9794510 → 159e113 | 34 version changes, 2 additions, 16 same-version rebuilds (incl. cartopy, matplotlib-base, scipy) | none |
| lockonly-7208 | c2ffc9b → 47ac522 | | none |
| lockonly-7199 | 64878fb → 9864063 | | none |
| lockonly-7191 | 5d7ca14 → 9f539f8 | | none |
| lockonly-7162 | 9c5eb0a → bb9e505 | | none |

**Live cases** (added 2026-11-30): new, still-open bot updates are run by hand with the same frozen
declarations and tolerances, before anyone knows their effect on results (workflow inputs `case`,
`base`, `head`). The first is `live-7363`: Iris PR #7363, base 2c05b4c, update 5397a2b, opened by
the bot on 2026-10-31 and open on 2026-11-30, when Iris's own `tests` jobs passed on it (Python
3.12–3.14) and its `validate` and `benchmark` checks failed. No forecast is made for live cases.

**Forecast, written before the runs** (to be checked, not assumed):
- showcase-7319-proj: `netcdf_roundtrip` moves, in the `crs_wkt` text of the rotated grid mapping.
- showcase-7299-cartopy: `trajectory_paths` moves; `shape_mask` may move in the radius-2 masks.
- showcase-6597-barbs: uncertain; the declared barbs grid is not Iris's test grid.
- lock-only cases: no forecast.

**Measured in each job**: the class of every declared output, the packages that changed
(name, version and conda build), the time to build the two environments, the time the check adds,
and the A/A control's classes.

## Results (run 46299788733, 2026-11-29)

All eight jobs succeeded. Records are printed in each job's log.

| Case | Verdict | What moved | A/A |
|---|---|---|---|
| lockonly-7279 | bit-identical | nothing (52 package changes incl. rebuilds) | bit-identical |
| lockonly-7208 | bit-identical | nothing (14 package changes) | bit-identical |
| lockonly-7199 | bit-identical | nothing (9 package changes) | bit-identical |
| lockonly-7191 | bit-identical | nothing (28 package changes) | bit-identical |
| lockonly-7162 | bit-identical | nothing (13 package changes) | bit-identical |
| showcase-7319-proj | beyond tolerance | `netcdf_roundtrip`: one value, the rotated grid mapping's `crs_wkt`, `GEOGCRS["unnamed",…` → `GEOGCRS["unknown",…` | bit-identical |
| showcase-7299-cartopy | structurally different | `trajectory_paths` (99 values, path structure changed); `shape_mask` (5 cells of the radius-2 all-touched mask); `barbs_polar` (barb 23: 5 → 8 vertices; 134 values within tolerance) | bit-identical |
| showcase-6597-barbs | beyond tolerance | `barbs_polar` (barb 23: 8 → 5 vertices; 25 values within tolerance, max rel 2.7e-16) | bit-identical |
| live-7363 (run 46432472382, 2026-11-30) | bit-identical | nothing (35 package changes, e.g. pandas 3.1.0 → 3.1.1, rebuilt proj, pyproj, libgdal-core); check 28 s, environments 58 s | bit-identical |

The forecast held for every showcase case. Timing on ubuntu-24.04: building the two environments
54–99 s, the check (10 outputs in two environments) 18–34 s, each job 99–167 s in all. Five
lock-only updates is a small sample, and the showcase declarations were written knowing the
public effect, so these results illustrate the report and the false-alarm behaviour; they are not
a detection rate.

## Run it

Start the workflow from the repository's Actions tab ("iris-replay", "Run workflow") or with
`gh workflow run iris-replay.yml` (the fixed eight cases), or for one live case with
`gh workflow run iris-replay.yml -f case=live-<pr> -f base=<full base SHA> -f head=<full head SHA>`. Each job writes the report to its summary and prints the full
record (`record.json`) in its log.

Locally, the declared outputs run in any environment with Iris and rasterio installed; a check of
an environment against itself (`envs.example.toml`) must report every output bit-identical. On the
applicant's Windows machine (Iris 3.16.2 from PyPI) it did: 10 outputs, 1,698 values, 20 runs in
31 s. That check used one platform and the newest package stack; the older stacks first run on the
replay runner.
