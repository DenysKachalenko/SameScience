# SameScience

Know whether a dependency or toolchain update changed your results.

Status: prototype, not a released tool. Licence: MIT (`LICENSE`). Python package: `samescience`.

## What it does

On a dependency or toolchain update, `samescience check` re-runs a few results that the maintainer
declared, once in the base environment and once in the head environment, and puts each result
into one class:

- **bit-identical**: nothing moved;
- **within tolerance**: numbers moved, all within the declared tolerance policy (a number written
  differently with the same value, such as 2 and 2.0, or 0.1 and 0.10000000000000001, also counts
  here);
- **beyond tolerance**: a number moved beyond its tolerance, two integers differ, a non-finite
  value changed or appeared, or a string or boolean changed;
- **structurally different**: a key or list element was added or removed, a value changed kind
  (number, string, boolean, null, empty list, empty dict), or the output failed in one or both
  environments.

It writes a Markdown report (what a reviewer of the update would read), with the changes that set
the class listed first, and lists the packages and toolchain versions that differ between the two
environments.

`samescience lock` checks that the declarations, the tolerance policy, reference files and any
other protected path change only together with a new bless record (files, reason, approver).

## Files

- `outputs.toml`: declared outputs. Each `[[output]]` has a `name` (ASCII letters and digits, then
  also `_` or `-`; not a Windows device name such as `nul`), a `command` that prints one JSON
  document, and an optional `timeout` in seconds. Other top-level tables than `[[output]]` and
  `[lock]` are rejected, so a misspelled `[[outputs]]` is an error, not a skipped output.
  An argument that is exactly `{runner}` becomes the environment's runner; `{workdir}` (an empty
  directory per output and environment) and `{env}` (`base` or `head`) are replaced anywhere.
- `tolerances.toml`: the tolerance policy (details below).
- `envs.local.toml`: how to run code in the base and head environments (`runner`, optional
  `inventory` command, optional `env_vars`). A runner program given as a path is made absolute
  against `--cwd` without following links (a venv's interpreter link stays inside the venv); a
  bare program name is looked up in that environment's own `PATH` (from `env_vars`). The file is
  machine-specific and not part of the declaration; the cfgrib and Trixi.jl examples have an
  `envs.example.toml` to copy from.
- A `[lock]` table, in `outputs.toml` or its own file, for `samescience lock` (details below).

## How values are compared

A result is flattened to leaves. A leaf's path is shown as keys joined with `.` and list indices
as `[i]`, for example `l2[0]` or `fields.temperature`; the root is `$`. Paths are compared as
sequences of keys and indices, so a key that contains `.` or `[` cannot collide with a nested key.

Numbers are compared as written. Two integers compare exactly by value (so `-0` and `0` are
identical), whatever the tolerance; an integer that becomes a float is compared by exact value
under the tolerance. Floats read from JSON are compared as the decimal text they were written in,
so differences beyond double precision (texts longer than 17 significant digits) or beyond its
range (1e400 against Infinity) are seen. Two float texts of at most 17 significant digits that
denote the same normal double count as the same value written differently. A number passes if
`|head - base| <= atol + rtol * |base|`, computed exactly; if that cannot be computed exactly (an
exponent beyond Decimal's range, or more than 1000 digits), the change is beyond tolerance.

A JSON object with a repeated key is an output error (structurally different): a JSON parser would
otherwise keep only the last value and hide a changed one. Standard output is read as UTF-8, or else
in the locale encoding; if base and head needed different encodings, or a result is nested too
deeply to compare, the output is structurally different.

`tolerances.toml`:

    [default]
    rtol = 1e-12
    atol = 0.0

    [[default.rules]]          # applies to every output
    pattern = "l2*"
    rtol = 1e-8

    [output.my_output]         # applies to one declared output
    rtol = 1e-6

    [[output.my_output.rules]]
    pattern = "energy"
    atol = 1e-3

Rule patterns are `fnmatch` globs on the shown path; a pattern equal to the path also matches it
literally, so `l2[0]` works (as a glob, `[` starts a character class). Every matching rule
overrides only the fields it sets, in this order, later winning: `[default]` values, the
`[[default.rules]]`, the `[output.NAME]` values, the `[[output.NAME.rules]]`.

## The lock

`samescience lock --base <tree> --head <tree> --config <path>` compares two directory trees,
which should be clean exports of the two commits (for example made with `git worktree add` or
`git archive`). `--config` is a path relative to the tree root of a TOML file with a `[lock]`
table, and it is always read from the **base** tree, so a change cannot rewrite its own
protection:

    [lock]
    protected = ["outputs.toml", "tolerances.toml", "declared_run.py", "references/"]
    bless_dir = "blessings"   # default
    strict = false            # default
    ignore = ["runs/*"]       # left out of the comparison; never applied to protected paths

- A change that touches a protected path must add a new TOML file to `bless_dir` that names every
  changed protected path (`files`), gives a `reason` and names who approved it (`approved_by`).
- Bless records are append-only: modifying or deleting an existing record is a violation, and so
  is any problem in an added record.
- Strict mode (`strict = true` or `--strict`): a change that touches a protected path may touch
  nothing else, so references and tolerances change in a separate change.
- Patterns are case-sensitive `fnmatch` globs on `/`-separated paths relative to the tree root;
  `*` also matches `/`; a leading `/` and `.` segments are dropped, and `..` is refused; a pattern
  ending in `/`, or naming a directory (literally or as a glob such as `ref?`), covers everything
  below it; `./` or `/` alone means the whole tree. A pattern that matches no file produces a
  warning.
- Which paths are protected is decided before `ignore` applies, so `ignore` never hides a protected
  path or a bless record.
- The file holding the `[lock]` table is always protected. `--config` must name it exactly as it is
  in the base tree (same case, no trailing dot or space, not through a symbolic link).
- `bless_dir` is never protected; it must lie outside protected directories (a whole-tree pattern
  excepted), and declared code must not read it.
- `.git` entries (directories, or the `.git` file of a linked worktree) are skipped at any depth. A
  symbolic link to a file is compared by its target and, when that file is inside the tree, by its
  content. Links to directories (symbolic links or Windows junctions) are refused with exit 3,
  unless an `ignore` pattern leaves them out, because what lies behind them could change unseen.
  A directory that cannot be listed, or a file that cannot be read, also stops the lock with exit 3.
- `--base` and `--head` must be two separate trees, neither inside the other.
- Protect the code the declared commands run, not only the TOML files; the examples do.

## Exit codes

0 every declared result bit-identical or within tolerance (behaviour that is not declared is not
checked); 1 a declared result moved beyond tolerance, changed shape or failed; 2 lock violated;
3 configuration or usage error (nothing was judged); 4 internal error of this tool (a defect,
not a verdict).

The `--json` record is strict JSON and is written before the Markdown report. Each change lists
`base_text` and `head_text`, the numbers as written, and `abs_diff` as a decimal string (exact
unless it needs more than 1000 digits; omitted beyond Decimal's range); `base` and `head` are
doubles.

## Run

Python 3.11 or newer, standard library only. From the repository root:

    python -m unittest discover -s tests -v
    python examples/planted/run_ladder.py runs/planted
    python examples/lockdemo/run_lockdemo.py runs/lockdemo
    python -m samescience check --outputs examples/cfgrib/outputs.toml --tolerances examples/cfgrib/tolerances.toml --envs examples/cfgrib/envs.local.toml --workdir runs/cfgrib --cwd .

The two demo scripts empty their work directory first, but only one they created themselves
(marked with a `.samescience-demo` file); they refuse any other non-empty directory.

`.github/workflows/tests.yml` runs the unit tests, the planted ladder and the lock demo on Linux,
macOS and Windows with Python 3.11 and 3.13. The cfgrib and Trixi.jl cases are not run in CI
(they need their two environments; see below).

## Cases

- `examples/cfgrib`: cfgrib master (commit 5fb742c) with pandas 2.3.3 vs 3.1.1. The project's own
  test suite passes in both environments (138 passed, 1 skipped, 4 xfailed, 1 xpassed; the skip is
  a test that needs scipy, not installed); the round-trip of a default `pd.date_range` time axis
  through GRIB changes from 2018 to 1970 dates (reported upstream in ecmwf/cfgrib#459). The guard
  classifies it as beyond tolerance; the same round-trip with explicit nanoseconds stays
  bit-identical.
- `examples/trixi`: Trixi.jl v0.15.6 with OrdinaryDiffEqCore 3.9.0 vs 3.10.0, every other package
  identical. The restart elixir's L2 error goes from 0.00796428065630279 to 0.009729486204850805
  (+22.16%; matches SciML/OrdinaryDiffEq.jl#3101 to about 1e-11 relative). That is beyond Trixi's
  own test tolerance (rtol 1.49e-8). The upstream change was an intended solver improvement, and
  Trixi.jl updated its test references for OrdinaryDiffEqCore 3.10 (trixi-framework/Trixi.jl#2838).
- `examples/iris`: eight real SciTools Iris lockfile updates replayed in GitHub Actions from Iris's
  own conda lock files (workflow `iris-replay`, run 46299788733). Five recent bot updates that
  changed only lock files: all 10 declared outputs bit-identical in each (no false alarm), and an
  A/A control was bit-identical in all eight jobs. Three updates whose effect on Iris's tests is
  public: PROJ 9.8.1 → 9.9.0 changes one value, the CRS text written to netCDF ("unnamed" →
  "unknown", the expected value Iris edited in #7360); cartopy 0.25 → 0.26 changes the trajectory
  plot paths, five cells of a polygon mask and one barb's shape (Iris #7299); cartopy 0.24 → 0.25
  flips one barb's shape (Iris #6597). A live run on the then-open bot update #7363 (run
  46432472382, before its effect was known) found all ten outputs bit-identical. Building the two
  environments took 54–99 s and the check 18–34 s per update. The three showcase declarations were written knowing what Iris changed; see
  `examples/iris/README.md`.
- `examples/dharma`: DHARMa 0.5.0's numeric-reproducibility test with lme4 2.0-6 vs 2.1-0
  (florianhartig/DHARMa#558), replayed in GitHub Actions with R 4.6.1 and two environments that
  differ only in lme4 (workflow `dharma-replay`, run 50270773709; records in
  `examples/dharma/results/`). The test case reproduces Ben Bolker's diagnosis in #558 (one
  residual 0.5228 → 0.5255, 2 of 25,000 simulated counts) and its four DHARMa test p-values are
  identical; over 200 data sets 86 change at least one residual and no uniformity or dispersion
  p-value crosses 0.05. The guard classifies the update as beyond tolerance: the simulated counts
  and the match with DHARMa's stored reference were declared exact and the fit at 1e-4, and in the
  200 data sets 8 residuals and 2 p-values move by more than 0.01. The test case's residuals and
  p-values stay within 0.01. The declarations and tolerances were written after #558, knowing Ben
  Bolker's diagnosis (see the forecast in `examples/dharma/README.md`); the 200 data sets were not
  forecast.
- `examples/planted`: a toy dependency in five versions with effects fixed in advance; each update
  gets its planted class and exit code (bit-identical, within tolerance, beyond tolerance,
  structurally different).
- `examples/lockdemo`: an environment update that also widens a test tolerance, modelled on
  tardis-sn/tardis#3596. Without a new bless record the lock fails, with one it passes, strict
  mode asks for a separate change, and a change cannot unprotect itself or reuse an old record.

## Reproducing the cases

Both were run on Windows 11 with Python 3.13.1 and Julia 1.10.10.

cfgrib:

1. Create two virtual environments and install `examples/cfgrib/requirements-base.txt` into one
   and `requirements-head.txt` into the other (`python -m pip install -r ...`). They differ only in
   pandas (and pytz, which pandas 2 needs).
2. Download cfgrib at commit 5fb742c59227d7938b2cc17c7aa8e5879c10c145
   (https://github.com/ecmwf/cfgrib/archive/5fb742c59227d7938b2cc17c7aa8e5879c10c145.zip) and
   unpack it.
3. Make it importable in both environments. We used `examples/cfgrib/register_source.py <venv>
   <unpacked dir> 0.9.15.1`, which adds the source directory with a `.pth` file and writes a
   minimal dist-info with cfgrib's entry points, instead of building it (building needs
   setuptools and setuptools-scm). Installing the unpacked directory with pip should also work;
   we did not try it.
4. Copy `envs.example.toml` to `envs.local.toml`, set the two interpreter paths, and run the check.

Trixi.jl: `examples/trixi/EnvOld` and `EnvNew` hold the Project.toml and Manifest.toml of the two
Julia environments (they differ only in OrdinaryDiffEqCore). We created them with
`examples/trixi/setup_envs.jl`; `julia --project=examples/trixi/EnvNew -e "using Pkg;
Pkg.instantiate()"` (and the same for EnvOld) should install them from the manifests, though we did
not try that route. Then copy `envs.example.toml` to `envs.local.toml` with absolute paths.

## Known limitations

- `check` runs the declared commands. In CI, take the declarations from the base branch and run
  `lock` before `check`, or a change could alter what gets run. The prototype does not enforce
  this order.
- `approved_by` in a bless record is only a field. A CI version would check it against a
  code-owner review; the prototype does not.
- Each environment runs each output once, so a nondeterministic output (random seeds, thread
  scheduling, set ordering) shows up as a change. Make declared outputs deterministic. The
  examples run Python with `-I`, which ignores `PYTHON*` variables such as `PYTHONHASHSEED` in
  `env_vars`.
- `{runner}` is expanded only as a whole argument, not inside a shell string.
- Snapshots in `lock` include every file except `.git` and the `ignore` patterns; untracked build
  output in the trees (for example `__pycache__`) counts as a change. Use clean exports, or list
  such paths in `ignore`.
- Running every declared output twice per update doubles its cost; caching the base result per
  base commit is not implemented.
- The inventory diff keys lines by `name==version`, `name @ url` or the `#egg=` name of `-e`
  lines; other lines, including `#` comment lines, are compared whole.

## How it was written

The code was written with an AI assistant (Claude) and reviewed and run by the author. The tests
in `tests/` are known-answer cases written alongside the code. Four rounds of review by separate
AI agents, run by the same assistant and backed by reproduction scripts and mutation tests, found
defects that were fixed and covered by tests. None of this is an independent human evaluation.
