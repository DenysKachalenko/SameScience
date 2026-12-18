# Declared outputs for the DHARMa replay (lme4 2.0-6 against 2.1-0): each prints one JSON document.
#
# Usage: Rscript --vanilla declared_dharma.R WORKDIR NAME
#
# The fixed case is DHARMa's own numeric-reproducibility test as it stood before the lme4 2.1-0
# update (DHARMa commit a94b51b, tests/testthat/testNumericReproducibility.R): set.seed(123), a
# Poisson GLMM fitted with lme4::glmer, then simulateResiduals() with its default 250 simulations.
# The same steps run in the same order, so the random numbers line up with the test's.
#
# Environment variables, set per side by the envs file:
#   SAMESCIENCE_R_LIBS     library paths to put first (this side's lme4, then the shared library);
#   DHARMA_REFERENCE_RDATA path of DHARMa's tests/manualTests/referenceData.RData (optional).
#
# Numbers are printed with 17 significant digits, so every double survives the round trip.

args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 2) stop("usage: declared_dharma.R WORKDIR NAME")
name <- args[[2]]

libs <- Sys.getenv("SAMESCIENCE_R_LIBS")
if (nzchar(libs)) .libPaths(c(strsplit(libs, .Platform$path.sep, fixed = TRUE)[[1]], .libPaths()))

suppressPackageStartupMessages({
  library(lme4)
  library(DHARMa)
})

# ---- minimal JSON writer --------------------------------------------------------------------

json_string <- function(s) {
  s <- gsub("\\", "\\\\", s, fixed = TRUE)
  s <- gsub("\"", "\\\"", s, fixed = TRUE)
  s <- gsub("\n", "\\n", s, fixed = TRUE)
  s <- gsub("\t", "\\t", s, fixed = TRUE)
  paste0("\"", s, "\"")
}

json_number <- function(x) {
  if (is.na(x) && !is.nan(x)) return("null")
  if (is.nan(x)) return("NaN")
  if (is.infinite(x)) return(if (x > 0) "Infinity" else "-Infinity")
  if (is.integer(x)) return(sprintf("%d", x))
  sprintf("%.17g", x)
}

to_json <- function(x) {
  if (is.null(x)) return("null")
  if (is.list(x)) {
    if (!is.null(names(x))) {
      parts <- vapply(names(x), function(k) paste0(json_string(k), ":", to_json(x[[k]])), "")
      return(paste0("{", paste(parts, collapse = ","), "}"))
    }
    return(paste0("[", paste(vapply(x, to_json, ""), collapse = ","), "]"))
  }
  if (is.character(x)) {
    if (length(x) == 1 && is.null(names(x))) return(json_string(x))
  }
  if (is.logical(x) && length(x) == 1 && is.null(names(x))) {
    return(if (is.na(x)) "null" else if (x) "true" else "false")
  }
  if (is.numeric(x) && length(x) == 1 && is.null(names(x))) return(json_number(x))
  if (!is.null(names(x))) return(to_json(as.list(x)))
  paste0("[", paste(vapply(seq_along(x), function(i) to_json(x[[i]]), ""), collapse = ","), "]")
}

# ---- the case --------------------------------------------------------------------------------

fit_case <- function(seed) {
  set.seed(seed)
  testData <- createData(sampleSize = 100, overdispersion = 0.5, family = poisson())
  fittedModel <- glmer(observedResponse ~ Environment1 + (1 | group),
                       family = "poisson", data = testData)
  simulationOutput <- simulateResiduals(fittedModel = fittedModel)
  list(model = fittedModel, sim = simulationOutput)
}

p_values <- function(sim) {
  quiet <- function(expr) {
    value <- NULL
    utils::capture.output(value <- suppressWarnings(suppressMessages(expr)))
    value
  }
  list(
    uniformity = unname(quiet(testUniformity(sim, plot = FALSE))$p.value),
    dispersion = unname(quiet(testDispersion(sim, plot = FALSE))$p.value),
    zero_inflation = unname(quiet(testZeroInflation(sim, plot = FALSE))$p.value),
    outliers = unname(quiet(testOutliers(sim, plot = FALSE))$p.value)
  )
}

# testthat 3e expect_equal() compares numbers with waldo::num_equal(): over the elements that differ,
# the mean absolute difference, divided by the mean |expected| when that mean exceeds the tolerance,
# must be below the tolerance (waldo R/num_equal.R). DHARMa called
# expect_equal(reference, new residuals), so `expected` is the new residuals.
waldo_statistic <- function(object, expected, tolerance) {
  same <- object == expected
  if (all(same)) return(0)
  avg_diff <- mean(abs(object[!same] - expected[!same]))
  avg_y <- mean(abs(expected[!same]))
  if (is.finite(avg_y) && avg_y > tolerance) avg_diff <- avg_diff / avg_y
  avg_diff
}

outputs <- list(
  fit = function() {
    case <- fit_case(123)
    m <- case$model
    list(
      fixef = as.list(fixef(m)),
      theta = unname(getME(m, "theta")),
      logLik = as.numeric(logLik(m)),
      fitted = unname(fitted(m))
    )
  },
  residuals = function() {
    list(residuals = residuals(fit_case(123)$sim))
  },
  simulations = function() {
    sim <- fit_case(123)$sim$simulatedResponse
    list(simulated_response = lapply(seq_len(nrow(sim)), function(i) as.integer(sim[i, ])))
  },
  tests = function() {
    p_values(fit_case(123)$sim)
  },
  vs_reference = function() {
    path <- Sys.getenv("DHARMA_REFERENCE_RDATA")
    if (!nzchar(path) || !file.exists(path)) stop("DHARMA_REFERENCE_RDATA is not set or missing")
    env <- new.env()
    load(path, envir = env)
    reference <- env$referenceData$mod1$residuals
    new <- residuals(fit_case(123)$sim)
    default_tol <- sqrt(.Machine$double.eps)  # testthat's default tolerance
    list(
      n_differing = sum(reference != new),
      max_abs_difference = max(abs(reference - new)),
      waldo_statistic_at_default = waldo_statistic(reference, new, default_tol),
      waldo_statistic_at_0.01 = waldo_statistic(reference, new, 0.01),
      passes_default_tolerance = waldo_statistic(reference, new, default_tol) < default_tol,
      passes_0.01 = waldo_statistic(reference, new, 0.01) < 0.01
    )
  },
  seeds = function() {
    out <- list()
    for (seed in 1:200) {
      case <- fit_case(seed)
      p <- p_values(case$sim)
      out[[sprintf("seed_%03d", seed)]] <- list(
        residuals = residuals(case$sim),
        uniformity = p$uniformity,
        dispersion = p$dispersion
      )
    }
    out
  }
)

if (!name %in% names(outputs)) stop("unknown output: ", name)
cat(to_json(outputs[[name]]()), "\n", sep = "")
