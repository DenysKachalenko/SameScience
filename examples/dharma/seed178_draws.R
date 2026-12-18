# Seed 178: where the simulated counts differ between lme4 2.0-6 (base) and 2.1-0 (head).
# Added after run 50270773709, outside the fixed protocol (see README, "After the run").
#
# Usage, with the libraries from build_libraries.R under ROOT (one R process per side):
#   Rscript --vanilla seed178_draws.R ROOT base base.rds
#   Rscript --vanilla seed178_draws.R ROOT head head.rds
#   Rscript --vanilla seed178_draws.R compare base.rds head.rds [results/record.json]
# With record.json (needs jsonlite), the refitted residuals are also compared with the run's record.
#
# simulate() draws the 100 observations of simulation 1, then of simulation 2, and so on, so the
# column-major order of the 100 x 250 matrix is the order in which R's rpois() drew the counts.

args <- commandArgs(trailingOnly = TRUE)
if (args[1] != "compare") {
  .libPaths(c(file.path(args[1], args[2]), file.path(args[1], "shared")))
  suppressPackageStartupMessages({ library(DHARMa); library(lme4) })
  set.seed(178)
  testData <- createData(sampleSize = 100, overdispersion = 0.5, family = poisson())
  m <- glmer(observedResponse ~ Environment1 + (1 | group), family = "poisson", data = testData)
  sim <- simulateResiduals(fittedModel = m)
  saveRDS(list(lme4 = as.character(packageVersion("lme4")), dharma = as.character(packageVersion("DHARMa")),
               opt = m@optinfo$conv$opt, messages = m@optinfo$conv$lme4$messages,
               fitted = unname(fitted(m)), sims = sim$simulatedResponse, residuals = residuals(sim)),
          args[3])
} else {
  b <- readRDS(args[2]); h <- readRDS(args[3])
  cat("R", as.character(getRversion()), "; lme4", b$lme4, "->", h$lme4, "; DHARMa", b$dharma, h$dharma, "\n")
  if (length(args) >= 4) {
    rec <- jsonlite::fromJSON(args[4])$outputs$seeds
    cat("refitted residuals identical to the run's record (seed_178): base",
        identical(as.numeric(b$residuals), as.numeric(rec$base$result$seed_178$residuals)), "; head",
        identical(as.numeric(h$residuals), as.numeric(rec$head$result$seed_178$residuals)), "\n")
  }
  cat("convergence: opt", b$opt, h$opt, "; lme4 messages:", length(b$messages), length(h$messages), "\n")
  big <- which(b$fitted >= 10 | h$fitted >= 10)
  cat("observations with a fitted mean >= 10:", big, "; mean", format(b$fitted[big], digits = 8), "->",
      format(h$fitted[big], digits = 8), "\n")
  nobs <- nrow(b$sims)
  diff <- which(b$sims != h$sims)
  obs <- (diff - 1) %% nobs + 1
  sim_of <- function(i) (i - 1) %/% nobs + 1
  cat("simulated counts changed:", length(diff), "of", length(b$sims), "\n")
  first <- min(diff[obs == big[1]]); last <- max(diff[obs == big[1]])
  span <- first:last
  cat("stretch from the first to the last change at observation", big[1], "(simulation", sim_of(first), "to",
      sim_of(last), "):", length(span), "draws;", sum(b$sims[span] != h$sims[span]), "differ;",
      sum(b$sims[span] == h$sims[span]), "equal, of which", sum(b$sims[span] == 0 & h$sims[span] == 0),
      "are zeros under both\n")
  r <- rle(as.vector(b$sims[span] != h$sims[span]))
  cat("longest unbroken run of differing draws in the stretch:", max(r$lengths[r$values]), "\n")
  outside <- diff[diff < first | diff > last]
  cat("changes outside the stretch (simulation/observation):",
      paste0(sim_of(outside), "/", (outside - 1) %% nobs + 1, collapse = " "), "\n")
  sims <- sim_of(first):sim_of(last)
  cat("observation", big[1], "in simulations", min(sims), "-", max(sims), ":", b$sims[big[1], sims], "->",
      h$sims[big[1], sims], "\n")
  cat("residuals changed:", sum(b$residuals != h$residuals), "; largest change",
      format(max(abs(b$residuals - h$residuals)), digits = 6), "\n")
  changed_counts <- b$sims != h$sims
  in_span <- matrix(seq_along(b$sims), nrow = nobs) %in% span
  obs_span <- which(rowSums(changed_counts & in_span) > 0)
  obs_out <- which(rowSums(changed_counts & !in_span) > 0)
  res_changed <- which(b$residuals != h$residuals)
  cat("changed residuals whose observation has changed counts only in the stretch:",
      length(intersect(res_changed, setdiff(obs_span, obs_out))), "; only outside it:",
      length(intersect(res_changed, setdiff(obs_out, obs_span))), "; both:",
      length(intersect(res_changed, intersect(obs_span, obs_out))), "\n")
  cat("relative change of the mean at observation", big[1], ":",
      format((h$fitted[big[1]] - b$fitted[big[1]]) / b$fitted[big[1]], digits = 3),
      "; largest relative change over all fitted means:", format(max(abs(h$fitted / b$fitted - 1)), digits = 3), "\n")
  # simulateResiduals() sets the seed to 123 (its default); the simulations are then rpois() over the
  # fitted means. Count the uniform random numbers the first changed draw at that observation uses:
  # with R's default Mersenne-Twister, .Random.seed[2] moves by one per uniform.
  for (side in list(base = b, head = h)) {
    mu <- rep(side$fitted, ncol(side$sims))
    set.seed(123)
    same <- identical(matrix(rpois(length(mu), mu), nrow = nobs), unname(side$sims))
    set.seed(123)
    invisible(rpois(first - 1, mu[seq_len(first - 1)]))
    before <- .Random.seed[2]
    draw <- rpois(1, mu[first])
    cat("lme4", side$lme4, ": set.seed(123); rpois() reproduces the simulations:", same, "; draw at simulation",
        sim_of(first), "observation", big[1], "=", draw, "using", (.Random.seed[2] - before) %% 624,
        "uniform random numbers\n")
    # Replay the first steps of rpois.c for mu >= 10 with the same random numbers: Step N
    # g = mu + sqrt(mu) * z (z from norm_rand(), two uniforms), candidate floor(g); Step I accepts it
    # if candidate >= floor(mu - 1.1484); Step S accepts it if 6 mu^2 * u >= (mu - candidate)^3.
    set.seed(123)
    invisible(rpois(first - 1, mu[seq_len(first - 1)]))
    m <- mu[first]; z <- rnorm(1); u <- runif(1)
    g <- m + sqrt(m) * z; cand <- floor(g)
    cat("  rpois steps: z", format(z, digits = 6), "; g", format(g, digits = 7), "; candidate", cand,
        "; immediate acceptance needs", floor(m - 1.1484), "or more; squeeze u", format(u, digits = 5),
        "needs >=", format((m - cand)^3 / (6 * m^2), digits = 4), ":",
        if (6 * m^2 * u >= (m - cand)^3) "accepted" else "rejected, rejection loop continues", "\n")
  }
}
