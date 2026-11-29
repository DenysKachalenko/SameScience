# Iris replays

Replays of real lockfile updates in [SciTools Iris](https://github.com/SciTools/iris), whose bot
opens a pull request that refreshes the environment lock files every few weeks. The workflow
`.github/workflows/iris-replay.yml` (started by hand) builds two conda environments from Iris's
`requirements/locks/py313-linux-64.lock`, the base commit's and the update's, puts the base
commit's Iris source in both, and runs `samescience check` on the outputs declared here. Only the
environment differs between base and head.

## Protocol (fixed 2026-11-29, before any replay ran)

**Declared outputs** (`outputs.toml`, `declared_iris.py`): seven ordinary Iris operations
(regridding with three schemes, an area-weighted global mean, statistics over time,
interpolation, pole rotation and a Mollweide projection, units and calendars, a netCDF save and
load that records every attribute written), and three that mirror Iris tests changed in public
lockfile pull requests (shape masks from polygons, trajectory plots across the date line, barbs on
a polar map). Inputs are closed-form; nothing is random or downloaded. One set serves every replay.

**Tolerance** (`tolerances.toml`): Iris's own default test tolerance, `rtol = 1e-7`, `atol = 1e-8`
(`assert_array_all_close` in `lib/iris/tests/_shared_utils.py`). Strings and integers are exact.

**Cases.** Showcase cases were chosen because their effect on Iris's tests is public, so they show
what a report looks like; they are not a detection rate. Lock-only cases are the five most recent
merged bot updates (before 2026-11-29) whose diff touched only `requirements/locks/`; nothing is
known about their effect on results.

| Case | Base → update | What changed in the py313 lock (selected) | Public effect |
|---|---|---|---|
| showcase-7299-cartopy | 050b643 → 6a61cfa | cartopy 0.25.0 → 0.26.0, pyproj 3.7.2 → 3.8.0, affine, numpy 2.5.2 → 2.5.3 | #7299: 1-d plot fix "for cartopy>=0.26", path tolerance 10× looser, shape-mask test input changed |
| showcase-7319-proj | 3b5dee7 → 92d336b | PROJ 9.8.1 → 9.9.0 (pyproj unchanged), CPython 3.13.17 → 3.13.18 | #7360: expected CRS text "unnamed" → "unknown" |
| showcase-6597-barbs | 7afda81 → c3a43ec | cartopy 0.24.0 → 0.25.0, matplotlib 3.10.3 → 3.10.5, PROJ 9.5.1 → 9.6.2 | #6597: barbs test input rescaled "to avoid floating point issues" |
| lockonly-7279 | 9794510 → 159e113 | 36 packages (pandas, pyvista, vtk, harfbuzz …) | none |
| lockonly-7208 | c2ffc9b → 47ac522 | | none |
| lockonly-7199 | 64878fb → 9864063 | | none |
| lockonly-7191 | 5d7ca14 → 9f539f8 | | none |
| lockonly-7162 | 9c5eb0a → bb9e505 | | none |

**Forecast, written before the runs** (to be checked, not assumed):
- showcase-7319-proj: `netcdf_roundtrip` moves, in the `crs_wkt` text of the rotated grid mapping.
- showcase-7299-cartopy: `trajectory_paths` moves; `shape_mask` may move in the radius-2 masks.
- showcase-6597-barbs: uncertain; the declared barbs grid is not Iris's test grid.
- lock-only cases: no forecast.

**Measured in each job**: the class of every declared output, the packages that changed, the time
to build the two environments and the time the check adds.

## Run it

Start the workflow from the repository's Actions tab ("iris-replay", "Run workflow") or with
`gh workflow run iris-replay.yml`. Each job writes the report to its summary and prints the full
record (`record.json`) in its log.

Locally, the declared outputs run in any environment with Iris and rasterio installed; a check of
an environment against itself (`envs.example.toml`) must report every output bit-identical. On the
applicant's Windows machine (Iris 3.16.2 from PyPI) it did: 10 outputs, 1,298 values, 20 runs in
31 s.
