"""Summarise a DHARMa replay record: what lme4 2.1-0 changed against lme4 2.0-6.

Usage: python analyze_dharma.py RECORD.json [OUT.md]

Reads the SameScience record of the base (lme4 2.0-6) and head (lme4 2.1-0) runs and reports:
- for DHARMa's own test case (seed 123): which residuals and simulated counts changed, the model
  quantities, the DHARMa test p-values, and the comparison with DHARMa's stored reference;
- for seeds 1-200: per seed, how many residuals changed, the largest change, DHARMa's own
  expect_equal() rule at tolerance 0.01 (testthat 3e / waldo num_equal: over the differing values,
  the mean absolute difference, divided by the mean |expected| when that exceeds the tolerance, must
  be below the tolerance; DHARMa passed the reference as `object` and the new residuals as
  `expected`), and whether a uniformity or dispersion p-value crossed 0.05.
Standard library only. Numbers are read as decimals from the record's JSON text.
"""
import json
import pathlib
import statistics
import sys


def result(record, output, side):
    run = record["outputs"][output][side]
    if "result" not in run:
        raise SystemExit(f"{output}/{side} has no result: {run.get('error')}")
    return run["result"]


def num(value):
    return float(value)


def waldo_statistic(obj, expected, tolerance):
    diffs = [(o, e) for o, e in zip(obj, expected) if o != e]
    if not diffs:
        return 0.0
    avg_diff = statistics.fmean(abs(o - e) for o, e in diffs)
    avg_y = statistics.fmean(abs(e) for _, e in diffs)
    if avg_y > tolerance:
        avg_diff /= avg_y
    return avg_diff


def residual_change(base, head):
    pairs = list(zip(map(num, base), map(num, head)))
    changed = [(i + 1, b, h) for i, (b, h) in enumerate(pairs) if b != h]
    largest = max((abs(h - b) for _, b, h in changed), default=0.0)
    stat = waldo_statistic([b for b, _ in pairs], [h for _, h in pairs], 0.01)
    return changed, largest, stat


def res_vals(head_residuals, changed):
    """The new values of the changed residuals, rounded for display."""
    return ", ".join(f"{h:.4g}" for _, _, h in changed[:5]) + (" …" if len(changed) > 5 else "")


def main(path, out=None):
    record = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    lines = ["## DHARMa test case, seed 123 (lme4 2.0-6 → 2.1-0)", ""]

    fit_b, fit_h = result(record, "fit", "base"), result(record, "fit", "head")
    lines.append("| Quantity | lme4 2.0-6 | lme4 2.1-0 | Relative change |")
    lines.append("|---|---|---|---|")
    rows = [(f"fixef {k}", fit_b["fixef"][k], fit_h["fixef"][k]) for k in fit_b["fixef"]]
    rows += [("theta", fit_b["theta"], fit_h["theta"]), ("logLik", fit_b["logLik"], fit_h["logLik"])]
    for label, b, h in rows:
        b, h = num(b), num(h)
        rel = abs(h - b) / abs(b) if b else float("inf")
        lines.append(f"| {label} | {b:.7g} | {h:.7g} | {rel:.2e} |")
    fitted_rel = max(abs(num(h) - num(b)) / abs(num(b)) for b, h in zip(fit_b["fitted"], fit_h["fitted"]))
    lines += ["", f"Largest relative change in the 100 fitted means: {fitted_rel:.2e}.", ""]

    res_b = result(record, "residuals", "base")["residuals"]
    res_h = result(record, "residuals", "head")["residuals"]
    changed, largest, stat = residual_change(res_b, res_h)
    lines.append(f"Residuals changed: {len(changed)} of {len(res_b)}; largest change {largest:.4g}.")
    for obs, b, h in changed:
        lines.append(f"- observation {obs}: {b:.6g} → {h:.6g}")
    lines.append(f"DHARMa's expect_equal() statistic at tolerance 0.01: {stat:.4g} "
                 f"({'passes' if stat < 0.01 else 'fails'}).")

    sim_b = result(record, "simulations", "base")["simulated_response"]
    sim_h = result(record, "simulations", "head")["simulated_response"]
    diffs = [(i + 1, j + 1, b, h) for i, (rb, rh) in enumerate(zip(sim_b, sim_h))
             for j, (b, h) in enumerate(zip(rb, rh)) if b != h]
    total = sum(len(r) for r in sim_b)
    lines.append(f"Simulated counts changed: {len(diffs)} of {total}.")
    for obs, s, b, h in diffs[:10]:
        lines.append(f"- observation {obs}, simulation {s}: {b} → {h}")

    p_b, p_h = result(record, "tests", "base"), result(record, "tests", "head")
    lines += ["", "| DHARMa test | p (lme4 2.0-6) | p (lme4 2.1-0) |", "|---|---|---|"]
    for k in p_b:
        lines.append(f"| {k} | {num(p_b[k]):.4g} | {num(p_h[k]):.4g} |")

    ref_b, ref_h = result(record, "vs_reference", "base"), result(record, "vs_reference", "head")
    lines += ["", "Against DHARMa's stored reference (tests/manualTests/referenceData.RData):", ""]
    for label, ref in (("lme4 2.0-6", ref_b), ("lme4 2.1-0", ref_h)):
        lines.append(f"- {label}: {ref['n_differing']} residuals differ, largest difference "
                     f"{num(ref['max_abs_difference']):.4g}; passes the default tolerance: "
                     f"{ref['passes_default_tolerance']}; passes 0.01: {ref['passes_0.01']}")

    seeds_b, seeds_h = result(record, "seeds", "base"), result(record, "seeds", "head")
    per_seed = []
    p_moves = []  # (seed, test, base p, head p) for every p-value that changed
    for seed in sorted(seeds_b):
        b, h = seeds_b[seed], seeds_h[seed]
        changed, largest, stat = residual_change(b["residuals"], h["residuals"])
        crossed = [k for k in ("uniformity", "dispersion")
                   if (num(b[k]) < 0.05) != (num(h[k]) < 0.05)]
        for k in ("uniformity", "dispersion"):
            if num(b[k]) != num(h[k]):
                p_moves.append((seed, k, num(b[k]), num(h[k])))
        per_seed.append({"seed": seed, "n_changed": len(changed), "largest": largest,
                         "waldo": stat, "crossed": crossed, "residuals": res_vals(h["residuals"], changed)})
    n = len(per_seed)
    moved = [s for s in per_seed if s["n_changed"]]
    fail_default = [s for s in per_seed if s["waldo"] >= (2.220446049250313e-16 ** 0.5)]
    fail_001 = [s for s in per_seed if s["waldo"] >= 0.01]
    ties = [s for s in fail_001 if abs(s["waldo"] - 0.01) <= 1e-12]
    crossed = [s for s in per_seed if s["crossed"]]
    largest = sorted((s["largest"] for s in moved), reverse=True)
    lines += ["", f"## Seeds 1–{n} (seed 123 included): the same steps with other data", "",
              f"- Seeds where at least one residual changed: {len(moved)} of {n}.",
              f"- Seeds that would fail the exact test (testthat's default tolerance): {len(fail_default)} of {n}.",
              f"- Seeds that would fail DHARMa's current tolerance 0.01 (its own rule, strict '<'): "
              f"{len(fail_001)} of {n}"
              + (f", of which {len(ties)} {'sits' if len(ties) == 1 else 'sit'} exactly at 0.01 and "
                 "fail(s) only through rounding and the strict '<'." if ties else ".")]
    if largest:
        counts = sorted(s["n_changed"] for s in moved)
        most = max(moved, key=lambda s: s["n_changed"])
        lines.append(f"- Among seeds with a change: residuals changed per seed median {statistics.median(counts):g}, "
                     f"max {counts[-1]}; largest single change {largest[0]:.4g}, "
                     f"median of the per-seed largest {statistics.median(largest):.4g}.")
        lines.append(f"- Seed with the most changed residuals: {most['seed']} ({most['n_changed']} changed, "
                     f"largest {most['largest']:.4g}, DHARMa statistic {most['waldo']:.4g}: "
                     f"{'passes' if most['waldo'] < 0.01 else 'fails'} 0.01).")
    for s in fail_001:
        tie = " (exact tie at 0.01)" if s in ties else ""
        lines.append(f"  - {s['seed']}: {s['n_changed']} residual(s) changed by at most {s['largest']:.4g} "
                     f"(new value(s) {s['residuals']}); statistic {s['waldo']:.17g}{tie}")
    base_low = {k: sum(num(seeds_b[s][k]) < 0.05 for s in seeds_b) for k in ("uniformity", "dispersion")}
    head_low = {k: sum(num(seeds_h[s][k]) < 0.05 for s in seeds_h) for k in ("uniformity", "dispersion")}
    lines.append(f"- p-values (uniformity and dispersion, {2 * n} in all): {len(p_moves)} changed"
                 + (f", largest move {max(abs(h - b) for _, _, b, h in p_moves):.4g}" if p_moves else "")
                 + f"; {len(crossed)} crossed 0.05. Below 0.05 before → after: uniformity "
                 f"{base_low['uniformity']} → {head_low['uniformity']}, dispersion "
                 f"{base_low['dispersion']} → {head_low['dispersion']} (the data are simulated with "
                 f"overdispersion 0.5).")
    for seed, k, b, h in p_moves:
        lines.append(f"  - {seed} {k}: {b:.4g} → {h:.4g}")
    lines.append("- Note: SameScience's 'seeds' row reports the largest change over all its values, "
                 "p-values included; the residual figures are the ones above.")

    text = "\n".join(lines) + "\n"
    if out:
        pathlib.Path(out).write_text(text, encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(text)


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit("usage: analyze_dharma.py RECORD.json [OUT.md]")
    main(*sys.argv[1:])
