# DHARMa's two reference comparisons, applied to the residuals of a replay record.
# Added after run 50270773709, outside the fixed protocol (see README, "After the run").
#
# Usage: Rscript snapshot_rule.R <record.json> [<DHARMa _snaps/testNumericReproducibility.md> ...]
# Needs jsonlite. Each stored snapshot given is summarised (digits kept, sum, the total change at
# which the test would fail) and compared with the test case's residuals under both lme4 versions.
#
# - "#561 comparison": expect_equal(reference, new, tolerance = 0.01) against a full-precision
#   reference (referenceData.RData; a94b51b + cde9c1f).
# - "snapshot test" (#602, current): expect_snapshot_value(new, style = "deparse", tolerance = 0.01).
#   testthat stores paste0(deparse(x), collapse = "\n") and compares x = the reparsed snapshot ("old")
#   with y = the new value (R/snapshot-value.R, R/snapshot-reporter.R).
# Both end in waldo::num_equal(x, y, tolerance): over the values where x != y, mean|x - y| / mean|y|
# (when mean|y| > tolerance) must be below the tolerance; that is sum|x - y| / sum|y| over those values.
# The base side (lme4 2.0-6) plays the stored reference or snapshot, the head side (lme4 2.1-0) the
# new value.

args <- commandArgs(trailingOnly = TRUE)
record <- jsonlite::fromJSON(args[1], simplifyVector = TRUE)
tol <- 0.01

num_equal_stat <- function(x, y) {
  same <- is.na(x) | x == y
  if (all(same)) return(c(n = 0, stat = 0, sum_y = 0))
  avg_diff <- mean(abs(x[!same] - y[!same]))
  avg_y <- mean(abs(y[!same]))
  if (is.finite(avg_y) && avg_y > tol) avg_diff <- avg_diff / avg_y
  c(n = sum(!same), stat = avg_diff, sum_y = sum(abs(y[!same])))
}

# Like testthat's reparse(): evaluate deparsed text with only the few functions deparse() emits, so a
# snapshot file cannot run other code.
reparse <- function(text) {
  env <- new.env(parent = emptyenv())
  for (f in c("c", "structure", ":", "-", "list", "numeric", "integer", "logical", "character")) {
    assign(f, get(f, envir = baseenv()), envir = env)
  }
  eval(parse(text = text), env)
}

snapshot_of <- function(x) reparse(paste0(deparse(x), collapse = "\n"))

compare_case <- function(case, base, head) {
  old <- snapshot_of(base)
  rdata <- num_equal_stat(base, head)
  snap <- num_equal_stat(old, head)
  aa <- num_equal_stat(old, base)
  data.frame(case = case, n_changed = rdata[["n"]], largest_change = max(abs(head - base)),
             stat_561 = rdata[["stat"]], snap_n_differing = snap[["n"]], stat_snapshot = snap[["stat"]],
             snap_fails_at_total_change = tol * snap[["sum_y"]], aa_snapshot = aa[["stat"]])
}

res <- record$outputs$residuals
seeds_b <- record$outputs$seeds$base$result
seeds_h <- record$outputs$seeds$head$result
cases <- rbind(
  compare_case("test (seed 123)", res$base$result$residuals, res$head$result$residuals),
  do.call(rbind, lapply(sort(names(seeds_b)), function(s)
    compare_case(s, seeds_b[[s]]$residuals, seeds_h[[s]]$residuals))))

seeds <- cases[-1, ]
changed <- seeds[seeds$n_changed > 0, ]
one <- changed[changed$n_changed == 1, ]
test <- cases[1, ]
f <- function(x, d = 6) format(x, digits = d)
cat("R", as.character(getRversion()), "\n\n")
cat("DHARMa's test case (seed 123)\n")
cat("  #561 comparison: statistic", f(test$stat_561, 17), if (test$stat_561 < tol) "(passes)" else "(fails)", "\n")
cat("  snapshot test:   statistic", f(test$stat_snapshot), if (test$stat_snapshot < tol) "(passes)" else "(fails)",
    "; values differing from the snapshot", test$snap_n_differing,
    "; fails once the changes add up to", f(test$snap_fails_at_total_change, 4), "\n\n")
cat("Data sets 1-200\n")
cat("  changed at least one residual:", nrow(changed), "\n")
cat("  #561 comparison fails 0.01:", sum(seeds$stat_561 >= tol), ":",
    paste(seeds$case[seeds$stat_561 >= tol], collapse = " "), "\n")
cat("  snapshot test fails 0.01:", sum(seeds$stat_snapshot >= tol), "; largest statistic",
    f(max(seeds$stat_snapshot)), "at", seeds$case[which.max(seeds$stat_snapshot)], "\n")
cat("  values differing from the snapshot per data set: min", min(seeds$snap_n_differing),
    " median", median(seeds$snap_n_differing), " max", max(seeds$snap_n_differing), "\n")
cat("  #561 / snapshot statistic, data sets with a change: min", f(min(changed$stat_561 / changed$stat_snapshot), 3),
    " median", f(median(changed$stat_561 / changed$stat_snapshot), 3),
    " max", f(max(changed$stat_561 / changed$stat_snapshot), 3), "\n")
cat("  same, data sets with a single changed residual (", nrow(one), "): min",
    f(min(one$stat_561 / one$stat_snapshot), 3), " max", f(max(one$stat_561 / one$stat_snapshot), 3), "\n")
cat("  snapshot compared with the run that wrote it (A/A), largest statistic:", f(max(cases$aa_snapshot), 3), "\n\n")
cat("Data sets failing the #561 comparison, and the largest snapshot statistics\n")
show <- unique(rbind(seeds[seeds$stat_561 >= tol, ], head(seeds[order(-seeds$stat_snapshot), ], 3)))
print(show[, c("case", "n_changed", "largest_change", "stat_561", "stat_snapshot")], row.names = FALSE, digits = 6)

for (path in args[-1]) {
  lines <- readLines(path, warn = FALSE)
  body <- sub("^    ", "", lines[grepl("^    ", lines)])
  values <- reparse(paste(body, collapse = "\n"))
  literals <- unlist(regmatches(body, gregexpr("[0-9.]+(e-?[0-9]+)?", body)))
  digits <- nchar(gsub("^0+", "", gsub("[.]|e.*$", "", literals)))
  cat("\nStored snapshot", path, "\n")
  cat("  values", length(values), "; most significant digits stored", max(digits),
      "; sum", f(sum(abs(values))), "; the test fails once the changes add up to at most",
      f(tol * sum(abs(values)), 4), "\n")
  if (length(values) == length(res$base$result$residuals)) {
    base <- res$base$result$residuals; head <- res$head$result$residuals
    snap <- num_equal_stat(values, head)
    cat("  largest |stored - test-case residual| under lme4 2.0-6:", f(max(abs(values - base)), 3),
        "; under lme4 2.1-0:", f(max(abs(values - head)), 3), "\n")
    cat("  stored vs the lme4 2.1-0 residuals: values differing", snap[["n"]], "; statistic", f(snap[["stat"]]), "\n")
  }
}
