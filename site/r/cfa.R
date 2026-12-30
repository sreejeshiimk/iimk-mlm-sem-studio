source(file.path(dirname(sub("^--file=", "", grep("^--file=", commandArgs(FALSE), value = TRUE))), "common.R"))
# Single-level CFA/SEM with lavaan: estimates, fit, reliability/validity, diagnostics, optional invariance.
# INPUT: model (validated lavaan syntax), estimator, ordered (items), missing, std_lv, group, invariance, factors (name -> items)
suppressPackageStartupMessages(library(lavaan))

fit_table <- function(fit) {
  est <- lavInspect(fit, "options")$estimator
  test <- lavInspect(fit, "options")$test
  want <- c("npar", "chisq", "df", "pvalue", "cfi", "tli", "rmsea", "rmsea.ci.lower", "rmsea.ci.upper", "rmsea.pvalue",
            "srmr", "aic", "bic", "chisq.scaled", "df.scaled", "pvalue.scaled", "chisq.scaling.factor", "cfi.robust", "tli.robust",
            "rmsea.robust", "rmsea.ci.lower.robust", "rmsea.ci.upper.robust", "cfi.scaled", "tli.scaled", "rmsea.scaled", "logl")
  fm <- tryCatch(fitMeasures(fit), error = function(e) NULL)
  if (is.null(fm)) return(list())
  keep <- intersect(want, names(fm))
  as.list(setNames(as.numeric(fm[keep]), keep))
}

param_table <- function(fit) {
  pe <- parameterEstimates(fit, standardized = TRUE, ci = TRUE)
  keep <- c("lhs", "op", "rhs", "label", "block", "group", "level", "est", "se", "z", "pvalue", "ci.lower", "ci.upper", "std.lv", "std.all")
  pe <- pe[, intersect(keep, names(pe)), drop = FALSE]
  df_rows(pe)
}

main(function() {
  d <- read_job_data()
  if (is.null(d)) fail("No data were supplied.")
  ordered <- if (length(INPUT$ordered)) INPUT$ordered else NULL
  estimator <- INPUT$estimator
  if (!is.null(ordered) && !(estimator %in% c("WLSMV", "ULSMV", "DWLS"))) fail("Ordinal indicators need the WLSMV estimator in this platform.")
  missing <- if (identical(INPUT$missing, "fiml")) { if (!is.null(ordered)) "pairwise" else "ml" } else "listwise"
  group <- if (length(INPUT$group) && nzchar(INPUT$group)) INPUT$group else NULL
  args <- list(model = INPUT$model, data = d, estimator = estimator, missing = missing, std.lv = isTRUE(INPUT$std_lv),
               ordered = ordered)
  if (!is.null(group)) args$group <- group
  fit <- collect(do.call("cfa", args))
  conv <- lavInspect(fit, "converged")
  if (!conv) fail("The model did not converge. Check identification (each factor needs at least three indicators or constraints) and the data.")
  post <- tryCatch(collect(lavInspect(fit, "post.check")), error = function(e) NA)
  out <- list(status = "ok", converged = conv, admissible = isTRUE(post),
              nobs = lavInspect(fit, "nobs"), ntotal = lavInspect(fit, "ntotal"), estimator = estimator,
              test = lavInspect(fit, "options")$test, se = lavInspect(fit, "options")$se, missing = missing,
              fit = fit_table(fit), params = param_table(fit),
              r2 = as.list(unlist(lavInspect(fit, "r2"))),
              lavaan_version = as.character(packageVersion("lavaan")))
  # diagnostics: modification indices (top 15) and largest standardized residual correlations
  mi <- tryCatch(modindices(fit, sort. = TRUE, maximum.number = 15), error = function(e) NULL)
  out$modindices <- if (!is.null(mi)) df_rows(mi[, intersect(c("lhs", "op", "rhs", "mi", "epc", "sepc.all"), names(mi))]) else list()
  rs <- tryCatch(lavResiduals(fit, type = "cor.bentler"), error = function(e) NULL)
  if (!is.null(rs) && is.null(group)) {
    R <- rs$cov; R[upper.tri(R, diag = TRUE)] <- NA
    idx <- which(abs(R) > 0.10, arr.ind = TRUE)
    out$residuals <- if (nrow(idx)) df_rows(data.frame(var1 = rownames(R)[idx[, 1]], var2 = colnames(R)[idx[, 2]], resid_cor = R[idx]))[order(-abs(R[idx]))] else list()
    out$max_abs_resid_cor <- max(abs(R), na.rm = TRUE)
  }
  # reliability and validity (single group)
  if (is.null(group) && requireNamespace("semTools", quietly = TRUE)) {
    suppressPackageStartupMessages(library(semTools))
    out$omega <- tryCatch(as.list(collect(compRelSEM(fit))), error = function(e) { WARN <<- c(WARN, paste("omega:", conditionMessage(e))); NULL })
    out$ave <- tryCatch(as.list(collect(AVE(fit))), error = function(e) { WARN <<- c(WARN, paste("AVE:", conditionMessage(e))); NULL })
    out$alpha <- tryCatch(as.list(collect(compRelSEM(fit, tau.eq = TRUE, obs.var = TRUE))), error = function(e) NULL)
    nf <- length(INPUT$factors)
    if (nf >= 2) {
      ht <- tryCatch(collect(htmt(INPUT$model, data = d, missing = ifelse(missing == "ml", "ml", "listwise"),
                                  ordered = ordered)), error = function(e) { WARN <<- c(WARN, paste("HTMT:", conditionMessage(e))); NULL })
      if (!is.null(ht)) out$htmt <- list(names = rownames(ht), matrix = unname(as.matrix(ht)))
    }
    lv <- tryCatch(lavInspect(fit, "cor.lv"), error = function(e) NULL)
    if (!is.null(lv)) out$factor_cor <- list(names = rownames(lv), matrix = unname(as.matrix(lv)))
  }
  # measurement invariance across groups
  if (!is.null(group) && isTRUE(INPUT$invariance)) {
    steps <- list(configural = character(0), metric = c("loadings"), scalar = c("loadings", if (is.null(ordered)) "intercepts" else "thresholds"),
                  strict = c("loadings", if (is.null(ordered)) "intercepts" else "thresholds", "residuals"))
    fits <- list(); rows <- list()
    for (s in names(steps)) {
      a <- args; a$group.equal <- steps[[s]]
      f <- tryCatch(collect(do.call("cfa", a)), error = function(e) { WARN <<- c(WARN, paste(s, ":", conditionMessage(e))); NULL })
      if (is.null(f) || !lavInspect(f, "converged")) { rows[[s]] <- list(model = s, converged = FALSE); next }
      fits[[s]] <- f
      fm <- fit_table(f)
      rows[[s]] <- c(list(model = s, converged = TRUE), fm[intersect(c("chisq", "df", "cfi", "tli", "rmsea", "srmr", "chisq.scaled", "cfi.robust", "rmsea.robust"), names(fm))])
    }
    tests <- list(); nm <- names(fits)
    for (i in seq_along(nm)[-1]) {
      lr <- tryCatch(collect(lavTestLRT(fits[[nm[i - 1]]], fits[[nm[i]]])), error = function(e) NULL)
      if (!is.null(lr)) tests[[nm[i]]] <- list(vs = nm[i - 1], chisq_diff = lr[2, "Chisq diff"], df_diff = lr[2, "Df diff"], p = lr[2, "Pr(>Chisq)"],
                                               method = attr(lr, "heading")[1])
    }
    out$invariance <- list(models = unname(rows), tests = tests)
  }
  write_out(out)
})
