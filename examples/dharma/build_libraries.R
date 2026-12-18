# Build the R libraries for the DHARMa replay: lme4 2.0-6 (base) against lme4 2.1-0 (head).
#
# Usage: Rscript --vanilla build_libraries.R ROOT SNAPSHOT_BASE SNAPSHOT_HEAD
#
# Three libraries under ROOT:
#   shared/  DHARMa 0.5.0 and every dependency except lme4, from SNAPSHOT_HEAD;
#   base/    lme4 only, from SNAPSHOT_BASE (a dated snapshot before lme4 2.1-0 reached CRAN);
#   head/    lme4 only, from SNAPSHOT_HEAD (a dated snapshot after it).
# Each side runs with its own lme4 library first and the shared library second, so the two
# environments differ in lme4 alone. Both snapshots hold the same Matrix, Rcpp, RcppEigen, minqa
# and nloptr, the packages lme4 is compiled against (checked on 2026-12-18).

args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 3) stop("usage: build_libraries.R ROOT SNAPSHOT_BASE SNAPSHOT_HEAD")
root <- args[[1]]
snap_base <- args[[2]]
snap_head <- args[[3]]

# Posit Package Manager serves Linux binaries only when the user agent names the R version.
options(HTTPUserAgent = sprintf("R/%s R (%s)", getRversion(),
                                paste(getRversion(), R.version["platform"], R.version["arch"],
                                      R.version["os"])))

libs <- file.path(root, c("shared", "base", "head"))
names(libs) <- c("shared", "base", "head")
for (lib in libs) dir.create(lib, recursive = TRUE, showWarnings = FALSE)

# R ships recommended packages (Matrix, MASS, lattice, boot, mgcv, nlme) in its own library, and
# install.packages() does not replace them; install the snapshot's versions explicitly so that both
# sides load the same, dated copies from the shared library.
install.packages(c("DHARMa", "Matrix", "MASS", "lattice", "boot", "mgcv", "nlme"),
                 lib = libs[["shared"]], repos = c(CRAN = snap_head))
if (dir.exists(file.path(libs[["shared"]], "lme4"))) remove.packages("lme4", lib = libs[["shared"]])
install.packages("lme4", lib = libs[["base"]], repos = c(CRAN = snap_base), dependencies = FALSE)
install.packages("lme4", lib = libs[["head"]], repos = c(CRAN = snap_head), dependencies = FALSE)

for (side in c("base", "head")) {
  if (!dir.exists(file.path(libs[[side]], "lme4"))) stop("lme4 missing in the ", side, " library")
}
if (dir.exists(file.path(libs[["shared"]], "lme4"))) stop("lme4 is still in the shared library")
