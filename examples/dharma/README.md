# DHARMa replay: lme4 2.0-6 → 2.1-0

DHARMa 0.5.0's numeric-reproducibility test failed under lme4 2.1-0 (DHARMa #558); DHARMa raised
the test's tolerance to 0.01 (#561, commit cde9c1f) and later moved to value snapshots (#602). Ben
Bolker's reverse-dependency check in #558 already diagnosed the case: the two fits differ
slightly (fixed effects, theta, log-likelihood), 2 of the 25,000 simulated counts change, and one
residual (observation 5) moves by about 0.003. This replay runs the same comparison as an automatic
check, adds what the test does not show (the DHARMa test p-values, and the same steps for seeds
1–200), and reports the numbers DHARMa #681 asks to log.

The workflow `.github/workflows/dharma-replay.yml` (started by hand) builds two R 4.6.1
environments that differ in lme4 alone: DHARMa 0.5.0 (from CRAN, as in #558) and every other CRAN
package, including the recommended Matrix, MASS, lattice, boot, mgcv and nlme, come from one dated
Posit Package Manager snapshot (2026-10-26), and R's base packages come with R 4.6.1. The base side
puts lme4 2.0-6 (2026-10-22 snapshot) first, the head side lme4 2.1-0. Both snapshots hold the same
Matrix (1.7-6), Rcpp (1.1.2), RcppEigen, minqa and nloptr. DHARMa's stored reference (`tests/manualTests/referenceData.RData`)
is downloaded from commit a94b51b, the state before #561.

## Protocol (fixed 2026-12-18, before any run)

**Declared outputs** (`declared_dharma.R`): DHARMa's test as it stood at a94b51b — set.seed(123),
`createData(sampleSize = 100, overdispersion = 0.5, family = poisson())`, `glmer(observedResponse ~
Environment1 + (1 | group), family = "poisson")`, `simulateResiduals()` with its default 250
simulations — split into:
- `fit`: fixed effects, theta, log-likelihood, the 100 fitted means;
- `residuals`: the 100 scaled residuals;
- `simulations`: the 100 × 250 simulated counts;
- `tests`: p-values of `testUniformity`, `testDispersion`, `testZeroInflation`, `testOutliers`;
- `vs_reference`: the comparison with the stored reference, including DHARMa's own rule
  (testthat 3e `expect_equal()`, i.e. waldo `num_equal`) at the default tolerance and at 0.01;
- `seeds`: the same steps for seeds 1–200 (seed 123 included): residuals and the uniformity and
  dispersion p-values. The seed sets the simulated data; `simulateResiduals()` uses its own default
  seed for the 250 simulations, as in DHARMa's test.

**Tolerances** (`tolerances.toml`): residuals 0.01 value by value, absolute (DHARMa's number;
DHARMa's own rule, waldo `num_equal`, is relative over the residuals that changed, so neither rule
implies the other, and both are reported); model quantities, fitted means included, 1e-4 relative
(the level Ben Bolker suggested in #558 for fixef and theta); p-values 0.01 absolute (our choice);
simulated counts and everything else exact. Under these choices the check is deliberately stricter
than DHARMa's test in places (exact simulated counts, fitted means at 1e-4), so its overall verdict
can be "beyond tolerance" while the output that mirrors DHARMa's test passes.

**Erratum (2026-12-18, after the local test run, before CI):** the first version of the line above
and of the comment in `tolerances.toml` called DHARMa's rule looser than the value-by-value check.
That was wrong: the rules are not ordered (a single 0.002 change on a residual of 0.2 fails DHARMa's
rule and passes 0.01 absolute; many changes above 0.01 can pass DHARMa's rule). The wording was
corrected; no value in `tolerances.toml` or `outputs.toml` changed.

**Forecast**, written before the runs from #558: in the seed-123 case one residual
(observation 5, about 0.5228 → 0.5255) and 2 of 25,000 simulated counts change; the fit moves by
about 2.5e-4 in the intercept and theta; with lme4 2.0-6 the residuals reproduce the stored
reference. No forecast for the p-values or for the other seeds. R 4.6.1 and these binaries are
not Ben's setup (R-devel 4.7.0, r2u), so exact reproduction of his numbers is checked, not assumed.

**Reported**: the SameScience classes, the per-seed summary from `analyze_dharma.py` (how many
residuals change, the largest change, DHARMa's rule at the default tolerance and at 0.01, and any
uniformity or dispersion p-value crossing 0.05), the package differences, an A/A control (lme4
2.0-6 against itself) and the time taken.

**Local check before CI.** On 2026-12-18, after the files above were written and before the CI
run, the whole example ran once on Windows (R 4.6.1, the same snapshot dates as Windows binaries)
to test the scripts. DHARMa's reference file was not downloaded for it; a stand-in was made the
way DHARMa made its own (`tests/manualTests/numericReproducibility.R`, lme4 2.0-6). That run
reproduced Ben Bolker's seed-123 numbers and its A/A control was bit-identical. After it, only
wording changed (the erratum above) and the analysis script gained presentation details (exact ties,
p-value moves); no declared output and no tolerance value changed. The CI run on Linux is the one
reported.

## Results (run 50270773709, 2026-12-18)

The reported run is [50270773709](https://github.com/DenysKachalenko/SameScience/actions/runs/50270773709)
(Ubuntu 24.04, commit d6003d9). Its records are kept in `results/`, because GitHub deletes job logs
after 90 days:
- `record.json`: the full record, lme4 2.0-6 (base) against 2.1-0 (head);
- `report.md`: the SameScience report; `aa-report.md`: the A/A control (bit-identical);
- `analysis.md`: the output of `analyze_dharma.py` on `record.json`.

The same example run on Windows (R 4.6.1, Windows binaries of the same snapshots) gave records
identical value for value.

**Note (2026-12-18):** `analysis.md` says the data set at exactly 0.01 (seed 117) fails "only
through rounding and the strict '<'". Its computed statistic is 0.010000000000000104, above 0.01,
so rounding alone decides it: it would fail under '<=' as well. The output is kept as the run
produced it.

## After the run (2026-12-18, outside the fixed protocol)

Three scripts were added after the run, while checking the report for DHARMa #662. They change no
declared output, tolerance or verdict above.

- `snapshot_rule.R` applies DHARMa's two reference comparisons to the residuals in `record.json`,
  with the lme4 2.0-6 residuals as the stored reference (for the test case they equal
  `referenceData.RData` exactly): the comparison as #561 left it (`expect_equal(reference, new,
  tolerance = 0.01)` against a full-precision reference) and the current snapshot test from #602
  (`expect_snapshot_value(style = "deparse", tolerance = 0.01, cran = TRUE)`, which stores
  `deparse()` output with 15 significant digits). Both end in waldo's `num_equal()`, which
  averages over the values that differ, so under the snapshot test almost every residual enters
  the average. Given DHARMa's stored snapshot files
  (`DHARMa/tests/testthat/_snaps/testNumericReproducibility.md`), it also reports how many digits
  each keeps, the total change at which the test would fail, and how the stored values compare with
  the test case's residuals. `results/snapshot_rule.txt` is its output (local R 4.6.1 on Windows,
  on the CI record and on the snapshot files of DHARMa v0.5.1, the CRAN release of 2026-11-07, and
  of DHARMa master at 544663f). The v0.5.1 snapshot holds the lme4 2.0-6 residuals of this run to
  15 digits. The master snapshot comes from DHARMa's changed residuals (#644, #658), so its
  comparison with this run's residuals means nothing; only its digits and sum are of use.
  Usage: `Rscript snapshot_rule.R results/record.json [testNumericReproducibility.md ...]` (needs
  jsonlite). The output in `results/` came from `Rscript snapshot_rule.R record.json
  DHARMa-v0.5.1/testNumericReproducibility.md DHARMa-544663f/testNumericReproducibility.md`, the
  two files being DHARMa's snapshot file at tag v0.5.1 and at commit 544663f.
- `seed178_draws.R` refits data set 178, the one with the most changed residuals, under both lme4
  versions, locates the changed simulated counts, counts the uniform random numbers that `rpois()`
  uses for the first changed draw at observation 72 (simulation 44; the only observation with a
  fitted mean of 10 or more), and replays the first steps of `rpois.c` for that draw. Given
  `record.json`, it also compares the refitted residuals with the run's record, which holds only
  that data set's residuals and p-values. `results/seed178_draws.txt` is its output (local R 4.6.1
  on Windows with the libraries from `build_libraries.R`); the residuals match the record bit for
  bit on both sides.
- `real_tools_check.R` repeats the comparison numbers with the real tools instead of the
  re-implementation in `snapshot_rule.R`: testthat's `expect_equal()` and the snapshot test's own
  save, load and compare steps, with the statistics found by bisection on waldo's `num_equal()`.
  It also runs DHARMa 0.5.1's own test file against 0.5.1's stored snapshot under both lme4
  versions through `testthat::test_file()`, with two controls in which the first stored value is
  moved by +0.4 and +0.5. `results/real_tools_check.txt` is its output: the `rules` run, then the
  `test` run for `base` and for `head`, concatenated (local R 4.6.1 on Windows; testthat 3.3.2,
  waldo 0.6.2, DHARMa 0.5.1 and their dependencies from Posit Package Manager, CRAN snapshot
  2026-12-17). It agrees with `snapshot_rule.txt` on every number both report (its +0.4678 moves
  one residual until the comparison fails, a slightly different quantity from the 0.4658 total
  change in `snapshot_rule.txt`). DHARMa 0.5.1 computes the same residuals as 0.5.0 here, bit for
  bit; its test passes under both lme4 versions, also with the +0.4 control, and fails with +0.5.

## Run it

`gh workflow run dharma-replay.yml`. The job summary carries the analysis and both reports; the
log carries the full records.
