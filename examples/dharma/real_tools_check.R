# Cross-check of snapshot_rule.R with the real tools, and DHARMa 0.5.1's own test.
# Added after run 50270773709, outside the fixed protocol (see README, "After the run").
#
# Needs a library VERIFY with testthat, waldo and DHARMa 0.5.1 (we used testthat 3.3.2, waldo 0.6.2
# and the other packages from Posit Package Manager, CRAN snapshot 2026-12-17), plus the libraries
# from build_libraries.R under ROOT and jsonlite.
#
#   Rscript --vanilla real_tools_check.R rules VERIFY ROOT results/record.json SNAPSHOT_MD
#     Both comparison rules on the run's residuals with testthat's expect_equal() and the snapshot
#     test's own save/load/compare steps; SNAPSHOT_MD is DHARMa 0.5.1's
#     tests/testthat/_snaps/testNumericReproducibility.md.
#   Rscript --vanilla real_tools_check.R test VERIFY ROOT results/record.json TESTDIR SIDE
#     DHARMa 0.5.1's own test file with its stored snapshot under lme4 SIDE (base or head), via
#     testthat::test_file(). TESTDIR is a scratch copy of DHARMa 0.5.1's tests/testthat holding
#     testNumericReproducibility.R and _snaps/testNumericReproducibility.md.
#
# The statistics are found with waldo's own num_equal() by bisection on the tolerance:
# num_equal(x, y, tol) is TRUE exactly when the statistic is below tol (while mean|y| > tol).

args <- commandArgs(trailingOnly = TRUE)
mode <- args[1]; verify <- args[2]; root <- args[3]; record_path <- args[4]
Sys.setenv(TESTTHAT_EDITION = "3", NOT_CRAN = "")
side <- if (mode == "test") args[6] else NULL
.libPaths(c(verify, if (!is.null(side)) file.path(root, side), file.path(root, "shared")))
suppressPackageStartupMessages(library(testthat))
rec <- jsonlite::fromJSON(record_path)
num_equal <- get("num_equal", asNamespace("waldo"))
statistic <- function(x, y) {
  if (num_equal(x, y, 1e-300)) return(0)
  lo <- 0; hi <- 0.3
  stopifnot(num_equal(x, y, hi))
  for (i in 1:200) { mid <- (lo + hi) / 2; if (num_equal(x, y, mid)) hi <- mid else lo <- mid }
  hi
}
compare_passes <- function(old, new) {
  length(testthat:::waldo_compare(x = old, x_arg = "old", y = new, y_arg = "new", tolerance = 0.01,
                                  quote_strings = FALSE)) == 0
}
stored_snapshot <- function(md) {
  testthat:::reparse(testthat:::snap_from_md(readLines(md))[["residuals are numerically reproducible"]][[1]])
}
versions <- function(pkgs) paste(sprintf("%s %s", pkgs, sapply(pkgs, function(p) as.character(packageVersion(p)))), collapse = "; ")
cat("R", as.character(getRversion()), ";", versions(c("testthat", "waldo")), "; edition", testthat::edition_get(), "\n")

if (mode == "rules") {
  passes_expect_equal <- function(object, expected, ...) {
    tryCatch({ expect_equal(object, expected, ...); TRUE }, expectation_failure = function(e) FALSE)
  }
  save_deparse <- function(x) paste0(deparse(x), collapse = "\n")   # expect_snapshot_value(style = "deparse")
  sb <- rec$outputs$seeds$base$result; sh <- rec$outputs$seeds$head$result
  tab <- do.call(rbind, lapply(sort(names(sb)), function(s) {
    b <- sb[[s]]$residuals; h <- sh[[s]]$residuals; old <- testthat:::reparse(save_deparse(b))
    data.frame(case = s, n_changed = sum(b != h), pass_default = passes_expect_equal(b, h),
               pass_561 = passes_expect_equal(b, h, tolerance = 0.01), stat_561 = statistic(b, h),
               pass_snapshot = compare_passes(old, h), stat_snapshot = statistic(old, h))
  }))
  one <- tab[tab$n_changed == 1, ]
  cat("\nData sets 1-200 (lme4 2.0-6 residuals as the reference, 2.1-0 as new)\n")
  cat("  changed at least one residual:", sum(tab$n_changed > 0), "\n")
  cat("  fail expect_equal() at the default tolerance:", sum(!tab$pass_default), "\n")
  cat("  fail expect_equal(tolerance = 0.01):", sum(!tab$pass_561), ":", paste(tab$case[!tab$pass_561], collapse = " "), "\n")
  cat("  fail the snapshot comparison:", sum(!tab$pass_snapshot), "; largest statistic",
      format(max(tab$stat_snapshot), digits = 6), "at", tab$case[which.max(tab$stat_snapshot)], "\n")
  cat("  #561 / snapshot statistic over the", nrow(one), "data sets with one changed residual:",
      format(min(one$stat_561 / one$stat_snapshot), digits = 3), "to", format(max(one$stat_561 / one$stat_snapshot), digits = 3), "\n")
  for (s in c("seed_117", "seed_178")) {
    x <- tab[tab$case == s, ]
    cat(" ", s, ": changed", x$n_changed, "; #561 statistic", format(x$stat_561, digits = 6), "(passes:", x$pass_561,
        "); snapshot statistic", format(x$stat_snapshot, digits = 6), "\n")
  }
  b <- rec$outputs$residuals$base$result$residuals; h <- rec$outputs$residuals$head$result$residuals
  old <- testthat:::reparse(save_deparse(b))
  cat("\nDHARMa's test case (seed 123)\n")
  cat("  expect_equal() default tolerance passes:", passes_expect_equal(b, h), "; tolerance 0.01 passes:",
      passes_expect_equal(b, h, tolerance = 0.01), "; statistic", format(statistic(b, h), digits = 6), "\n")
  cat("  snapshot comparison passes:", compare_passes(old, h), "; statistic", format(statistic(old, h), digits = 6), "\n")
  i <- which.min(abs(h - 0.3)); lo <- 0; hi <- 1
  for (k in 1:60) { mid <- (lo + hi) / 2; y <- h; y[i] <- y[i] + mid; if (compare_passes(old, y)) lo <- mid else hi <- mid }
  cat("  moving residual", i, "further on top of the lme4 2.1-0 change, the snapshot comparison first fails at +",
      format(hi, digits = 4), "\n")
  snap <- stored_snapshot(args[5])
  cat("\nDHARMa 0.5.1's stored snapshot\n")
  cat("  max |stored - lme4 2.0-6 residuals|", format(max(abs(snap - b)), digits = 3), "\n")
  cat("  against lme4 2.1-0: passes", compare_passes(snap, h), "; values differing", sum(snap != h),
      "; statistic", format(statistic(snap, h), digits = 6), "\n")
}

if (mode == "test") {
  testdir <- args[5]
  suppressPackageStartupMessages({ library(DHARMa); library(lme4) })
  cat("side", side, ";", versions(c("DHARMa", "lme4", "Matrix")), "\n")
  set.seed(123)   # DHARMa 0.5.1's test code, as in its test file
  testData = createData(sampleSize = 100, overdispersion = 0.5, family = poisson())
  fittedModel <- glmer(observedResponse ~ Environment1 + (1|group), family = "poisson", data = testData)
  res <- residuals(simulateResiduals(fittedModel = fittedModel))
  cat("  residuals identical to the run's DHARMa 0.5.0 residuals:",
      identical(as.numeric(res), as.numeric(rec$outputs$residuals[[side]]$result$residuals)), "\n")
  md <- file.path(testdir, "_snaps", "testNumericReproducibility.md")
  before <- unname(tools::md5sum(md))
  r <- as.data.frame(testthat::test_file(file.path(testdir, "testNumericReproducibility.R"), reporter = "silent",
                                         stop_on_failure = FALSE))
  cat("  test_file(): expectations", sum(r$nb), "; failed", sum(r$failed), "; skipped", sum(r$skipped), "; errors", sum(r$error),
      "; snapshot file unchanged:", before == unname(tools::md5sum(md)), "\n")
  snap <- stored_snapshot(md)
  cat("  against the stored snapshot: values differing", sum(snap != res), "; statistic", format(statistic(snap, res), digits = 6), "\n")
  # Controls: the same test against copies of the snapshot with its first value moved by +0.4 (below
  # the total change the comparison absorbs, about 0.47) and by +0.5 (above it).
  for (move in c(0.4, 0.5)) {
    ctrl <- file.path(tempfile("control"), "testthat")
    dir.create(file.path(ctrl, "_snaps"), recursive = TRUE)
    file.copy(file.path(testdir, "testNumericReproducibility.R"), ctrl)
    lines <- readLines(md)
    first <- which(grepl("^    c\\(", lines))[1]
    value <- regmatches(lines[first], regexpr("[0-9.]+", lines[first]))
    lines[first] <- sub(value, format(as.numeric(value) + move, digits = 15), lines[first], fixed = TRUE)
    writeLines(lines, file.path(ctrl, "_snaps", "testNumericReproducibility.md"))
    rc <- as.data.frame(testthat::test_file(file.path(ctrl, "testNumericReproducibility.R"), reporter = "silent",
                                            stop_on_failure = FALSE))
    cat("  control: first stored value", value, "moved by +", move, ": failed", sum(rc$failed), "of", sum(rc$nb), "\n")
  }
}
