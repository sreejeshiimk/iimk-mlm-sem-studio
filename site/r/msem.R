source(file.path(dirname(sub("^--file=", "", grep("^--file=", commandArgs(FALSE), value = TRUE))), "common.R"))
# Two-level SEM / CFA with lavaan (continuous indicators; ML or MLR). INPUT: model (validated two-level syntax),
# cluster, estimator, missing.
suppressPackageStartupMessages(library(lavaan))

main(function() {
  d <- read_job_data()
  if (is.null(d)) fail("No data were supplied.")
  cl <- INPUT$cluster
  if (!(cl %in% names(d))) fail(paste0("Cluster variable '", cl, "' is not in the data."))
  if (!(INPUT$estimator %in% c("ML", "MLR"))) fail("Two-level models in lavaan support the ML and MLR estimators only.")
  missing <- if (identical(INPUT$missing, "fiml")) "ml" else "listwise"
  fit <- collect(sem(INPUT$model, data = d, cluster = cl, estimator = INPUT$estimator, missing = missing,
                             optim.method = "nlminb", control = list(iter.max = 5000)))
  conv <- lavInspect(fit, "converged")
  if (!conv) fail("The two-level model did not converge. Simplify the between-level model, check that each between-level factor has enough clusters and indicators with between-cluster variance (see the ICCs), or try a saturated between level first.")
  post <- tryCatch(collect(lavInspect(fit, "post.check")), error = function(e) NA)
  fm <- fitMeasures(fit)
  want <- c("npar", "chisq", "df", "pvalue", "cfi", "tli", "rmsea", "srmr_within", "srmr_between", "aic", "bic", "logl",
            "chisq.scaled", "df.scaled", "pvalue.scaled", "chisq.scaling.factor", "cfi.robust", "tli.robust", "rmsea.robust",
            "cfi.scaled", "tli.scaled", "rmsea.scaled")
  fit_list <- as.list(setNames(as.numeric(fm[intersect(want, names(fm))]), intersect(want, names(fm))))
  pe <- parameterEstimates(fit, standardized = TRUE, ci = TRUE)
  keep <- c("lhs", "op", "rhs", "label", "level", "est", "se", "z", "pvalue", "ci.lower", "ci.upper", "std.lv", "std.all")
  pe <- pe[, intersect(keep, names(pe)), drop = FALSE]
  icc <- tryCatch(lavInspect(fit, "icc"), error = function(e) NULL)
  r2 <- tryCatch(lavInspect(fit, "r2"), error = function(e) NULL)
  r2l <- if (is.list(r2)) lapply(r2, function(x) as.list(x)) else list(as.list(r2))
  nclus <- tryCatch(lavInspect(fit, "nclusters"), error = function(e) NA)
  csize <- tryCatch(lavInspect(fit, "cluster.size"), error = function(e) NULL)
  out <- list(status = "ok", converged = conv, admissible = isTRUE(post), nobs = lavInspect(fit, "nobs"),
              nclusters = nclus, cluster_size = if (!is.null(csize)) list(min = min(csize), mean = mean(csize), max = max(csize)) else NULL,
              estimator = INPUT$estimator, missing = missing, fit = fit_list, params = df_rows(pe),
              icc = if (!is.null(icc)) as.list(icc) else NULL, r2 = r2l, lavaan_version = as.character(packageVersion("lavaan")))
  # Monte Carlo confidence intervals for defined (:=) effects (indirect, conditional indirect, index of moderated mediation)
  nrep <- if (is.null(INPUT$mc_reps)) 20000 else as.integer(INPUT$mc_reps)
  if (any(pe$op == ":=") && nrep > 0) {
    mc <- tryCatch({
      suppressPackageStartupMessages(library(semTools))
      set.seed(if (is.null(INPUT$mc_seed)) 20261230 else as.integer(INPUT$mc_seed))
      m <- collect(semTools::monteCarloCI(fit, nRep = nrep, level = 0.95))
      data.frame(name = rownames(m), est = m[, 1], ci.lower = m[, "ci.lower"], ci.upper = m[, "ci.upper"])
    }, error = function(e) { WARN <<- c(WARN, paste("Monte Carlo confidence intervals could not be computed:", conditionMessage(e))); NULL })
    if (!is.null(mc)) out$mc_ci <- list(reps = nrep, seed = if (is.null(INPUT$mc_seed)) 20261230 else as.integer(INPUT$mc_seed),
                                       rows = df_rows(mc), semtools_version = as.character(packageVersion("semTools")))
  }
  if (!is.na(nclus) && nclus < 50) WARN <<- c(WARN, sprintf("Only %d clusters: between-level estimates and fit (SRMR between) can be unstable; many methodologists recommend 50 or more clusters for two-level SEM.", nclus))
  write_out(out)
})
