# Inventory for an R environment: the R version and the version of every package R would load.
#
# Usage: Rscript --vanilla inventory.R
# Honours SAMESCIENCE_R_LIBS like declared_dharma.R. A package installed in several libraries is
# listed once, from the first library in .libPaths(), which is the copy library() loads.

libs <- Sys.getenv("SAMESCIENCE_R_LIBS")
if (nzchar(libs)) .libPaths(c(strsplit(libs, .Platform$path.sep, fixed = TRUE)[[1]], .libPaths()))

lines <- sprintf("R==%s", getRversion())
seen <- character()
for (lib in .libPaths()) {
  pkgs <- installed.packages(lib.loc = lib, noCache = TRUE)[, c("Package", "Version"), drop = FALSE]
  for (i in seq_len(nrow(pkgs))) {
    if (!pkgs[i, "Package"] %in% seen) {
      seen <- c(seen, pkgs[i, "Package"])
      lines <- c(lines, sprintf("%s==%s", tolower(pkgs[i, "Package"]), pkgs[i, "Version"]))
    }
  }
}
cat(sort(lines), sep = "\n")
cat("\n")
