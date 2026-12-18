# DHARMa replay: lme4 2.0-6 → 2.1-0

DHARMa 0.5.0's numeric-reproducibility test failed under lme4 2.1-0 (DHARMa #558); DHARMa raised
the test's tolerance to 0.01 (#561, commit cde9c1f) and later moved to value snapshots (#602). Ben
Bolker's reverse-dependency check in #558 already diagnosed the case by hand: the two fits differ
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

## Run it

`gh workflow run dharma-replay.yml`. The job summary carries the analysis and both reports; the
log carries the full records.
