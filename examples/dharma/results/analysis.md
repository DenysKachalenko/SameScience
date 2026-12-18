## DHARMa test case, seed 123 (lme4 2.0-6 → 2.1-0)

| Quantity | lme4 2.0-6 | lme4 2.1-0 | Relative change |
|---|---|---|---|
| fixef (Intercept) | -0.06317283 | -0.06342757 | 4.03e-03 |
| fixef Environment1 | 1.174315 | 1.17432 | 4.94e-06 |
| theta | 0.7844565 | 0.7846497 | 2.46e-04 |
| logLik | -149.4045 | -149.4044 | 4.08e-07 |

Largest relative change in the 100 fitted means: 1.65e-04.

Residuals changed: 1 of 100; largest change 0.002641.
- observation 5: 0.522831 → 0.525472
DHARMa's expect_equal() statistic at tolerance 0.01: 0.005025 (passes).
Simulated counts changed: 2 of 25000.
- observation 5, simulation 66: 1 → 0
- observation 88, simulation 90: 1 → 2

| DHARMa test | p (lme4 2.0-6) | p (lme4 2.1-0) |
|---|---|---|
| uniformity | 0.6155 | 0.6155 |
| dispersion | 0.12 | 0.12 |
| zero_inflation | 0.464 | 0.464 |
| outliers | 0.6 | 0.6 |

Against DHARMa's stored reference (tests/manualTests/referenceData.RData):

- lme4 2.0-6: 0 residuals differ, largest difference 0; passes the default tolerance: True; passes 0.01: True
- lme4 2.1-0: 1 residuals differ, largest difference 0.002641; passes the default tolerance: False; passes 0.01: True

## Seeds 1–200 (seed 123 included): the same steps with other data

- Seeds where at least one residual changed: 86 of 200.
- Seeds that would fail the exact test (testthat's default tolerance): 86 of 200.
- Seeds that would fail DHARMa's current tolerance 0.01 (its own rule, strict '<'): 6 of 200, of which 1 sits exactly at 0.01 and fail(s) only through rounding and the strict '<'.
- Among seeds with a change: residuals changed per seed median 1, max 75; largest single change 0.01714, median of the per-seed largest 0.002127.
- Seed with the most changed residuals: seed_178 (75 changed, largest 0.01714, DHARMa statistic 0.009713: passes 0.01).
  - seed_051: 1 residual(s) changed by at most 0.002019 (new value(s) 0.1898); statistic 0.01063829787234055
  - seed_063: 1 residual(s) changed by at most 0.002793 (new value(s) 0.2221); statistic 0.012577390402711221
  - seed_102: 2 residual(s) changed by at most 0.002127 (new value(s) 0.06067, 0.09534); statistic 0.016375625299693247
  - seed_117: 1 residual(s) changed by at most 0.003671 (new value(s) 0.3671); statistic 0.010000000000000104 (exact tie at 0.01)
  - seed_133: 1 residual(s) changed by at most 0.001337 (new value(s) 0.1177); statistic 0.011363636363636341
  - seed_194: 1 residual(s) changed by at most 0.00101 (new value(s) 0.09088); statistic 0.011111111111111203
- p-values (uniformity and dispersion, 400 in all): 4 changed, largest move 0.02119; 0 crossed 0.05. Below 0.05 before → after: uniformity 8 → 8, dispersion 67 → 67 (the data are simulated with overdispersion 0.5).
  - seed_007 uniformity: 0.6405 → 0.6604
  - seed_061 dispersion: 0.224 → 0.232
  - seed_163 uniformity: 0.1581 → 0.1605
  - seed_178 uniformity: 0.2626 → 0.2838
- Note: SameScience's 'seeds' row reports the largest change over all its values, p-values included; the residual figures are the ones above.
