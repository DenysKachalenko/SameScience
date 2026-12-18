## Result check: beyond tolerance

Verdict: a declared result moved beyond its tolerance: needs a person.

| Output | Class | Values changed | Max abs diff | Max rel diff |
|---|---|---|---|---|
| fit | beyond tolerance | 104 (base 104 leaves, head 104) | 0.000255 | 0.00403 |
| residuals | within tolerance | 1 (base 100 leaves, head 100) | 0.00264 | 0.00505 |
| simulations | beyond tolerance | 2 (base 25000 leaves, head 25000) | 1 | 1 |
| tests | bit-identical | 0 (base 4 leaves, head 4) |  |  |
| vs_reference | beyond tolerance | 5 (base 6 leaves, head 6) | 1 | inf |
| seeds | beyond tolerance | 206 (base 20400 leaves, head 20400) | 0.0212 | 0.0807 |

### fit: beyond tolerance
- `fitted[0]`: 1.3418708400843253 -> 1.3416755644412066: beyond tolerance (rtol 0.0001, atol 0)
- `fitted[1]`: 0.35754616345263557 -> 0.35749179487911104: beyond tolerance (rtol 0.0001, atol 0)
- `fitted[2]`: 0.17868821935109133 -> 0.17866043551509742: beyond tolerance (rtol 0.0001, atol 0)
- `fitted[3]`: 0.46435697259587561 -> 0.46428696212354836: beyond tolerance (rtol 0.0001, atol 0)
- `fitted[4]`: 0.22902216629671746 -> 0.22898683700777706: beyond tolerance (rtol 0.0001, atol 0)
- ... 99 more (all in the JSON record)

### residuals: within tolerance
- `residuals[4]`: 0.52283111312426633 -> 0.52547167430166153: within tolerance (rtol 0, atol 0.01)

### simulations: beyond tolerance
- `simulated_response[4][65]`: 1 -> 0: beyond tolerance
- `simulated_response[87][89]`: 1 -> 2: beyond tolerance

### vs_reference: beyond tolerance
- `max_abs_difference`: 0 -> 0.0026405611773951954: beyond tolerance (rtol 0, atol 0)
- `n_differing`: 0 -> 1: beyond tolerance
- `passes_default_tolerance`: True -> False: beyond tolerance
- `waldo_statistic_at_0.01`: 0 -> 0.0050251256281405345: beyond tolerance (rtol 0, atol 0)
- `waldo_statistic_at_default`: 0 -> 0.0050251256281405345: beyond tolerance (rtol 0, atol 0)

### seeds: beyond tolerance
- `seed_007.uniformity`: 0.6405478001255539 -> 0.66040227678648211: beyond tolerance (rtol 0, atol 0.01)
- `seed_178.residuals[4]`: 0.40848591866716738 -> 0.42562518798187371: beyond tolerance (rtol 0, atol 0.01)
- `seed_178.residuals[29]`: 0.5673553648078814 -> 0.57791081345546991: beyond tolerance (rtol 0, atol 0.01)
- `seed_178.residuals[39]`: 0.61555288478173309 -> 0.60385484484303742: beyond tolerance (rtol 0, atol 0.01)
- `seed_178.residuals[44]`: 0.21510963420383633 -> 0.20323832804057745: beyond tolerance (rtol 0, atol 0.01)
- ... 201 more (all in the JSON record)

### What changed in the environment
- lme4 2.0-6 -> 2.1-0
