source(file.path(dirname(sub("^--file=", "", grep("^--file=", commandArgs(FALSE), value = TRUE))), "common.R"))
# Generalized linear mixed models with lme4::glmer (Laplace approximation, or adaptive Gauss-Hermite quadrature
# for random-intercept models). INPUT: outcome, family ("binomial"|"poisson"), terms, re_terms, group, nAGQ, null (bool)
suppressPackageStartupMessages(library(lme4))
main(function() {
  d <- read_job_data()
  y <- d[[INPUT$outcome]]
  fam <- INPUT$family
  if (fam == "binomial" && !all(na.omit(y) %in% c(0, 1))) fail("A binary (logistic) model needs the outcome coded 0/1.")
  if (fam == "poisson" && (any(na.omit(y) < 0) || any(na.omit(y) != round(na.omit(y))))) fail("A count (Poisson) model needs non-negative whole numbers.")
  nagq <- as.integer(ifelse(is.null(INPUT$nAGQ), 1, INPUT$nAGQ))
  if (nagq > 1 && length(INPUT$re_terms)) fail("Adaptive quadrature (nAGQ > 1) is only available for random-intercept models; use nAGQ = 1 (Laplace).")
  family <- if (fam == "binomial") binomial(link = "logit") else poisson(link = "log")
  re <- if (length(INPUT$re_terms)) paste0("(1 + ", paste(sprintf("`%s`", INPUT$re_terms), collapse = " + "), " | `", INPUT$group, "`)") else paste0("(1 | `", INPUT$group, "`)")
  ctrl <- glmerControl(optimizer = "bobyqa", optCtrl = list(maxfun = 2e5))
  fitit <- function(terms) {
    rhs <- if (length(terms)) paste(sprintf("`%s`", terms), collapse = " + ") else "1"
    collect(glmer(as.formula(paste0("`", INPUT$outcome, "` ~ ", rhs, " + ", re)), data = d, family = family, nAGQ = nagq, control = ctrl))
  }
  fit <- fitit(INPUT$terms)
  co <- summary(fit)$coefficients
  tab <- data.frame(term = sub("^`(.*)`$", "\\1", rownames(co)), b = co[, 1], se = co[, 2], z = co[, 3], p = co[, 4], row.names = NULL)
  tab$term[tab$term == "(Intercept)"] <- "Intercept"
  tab$lo <- tab$b - qnorm(.975) * tab$se; tab$hi <- tab$b + qnorm(.975) * tab$se
  tab$exp_b <- exp(tab$b); tab$exp_lo <- exp(tab$lo); tab$exp_hi <- exp(tab$hi)
  vc <- as.data.frame(VarCorr(fit))
  out <- list(status = "ok", family = fam, link = if (fam == "binomial") "logit" else "log", nAGQ = nagq,
              estimation = if (nagq > 1) sprintf("adaptive Gauss-Hermite quadrature (%d points)", nagq) else "Laplace approximation",
              table = df_rows(tab), varcomp = df_rows(vc[, c("grp", "var1", "var2", "vcov", "sdcor")]),
              logLik = as.numeric(logLik(fit)), AIC = AIC(fit), BIC = BIC(fit), nobs = nobs(fit), ngroups = as.list(ngrps(fit)),
              singular = isSingular(fit), messages = as.list(fit@optinfo$conv$lme4$messages),
              versions = list(lme4 = pkg_version("lme4")))
  tau00 <- vc$vcov[vc$var1 == "(Intercept)" & is.na(vc$var2)][1]
  if (fam == "binomial") {
    out$icc_latent <- tau00 / (tau00 + pi^2 / 3)
    out$icc_note <- "Latent-response (threshold) ICC: tau00 / (tau00 + pi^2/3), for the logit link; it describes the underlying continuous propensity, not the 0/1 outcome itself."
  } else {
    pr <- residuals(fit, type = "pearson")
    out$dispersion <- sum(pr^2) / df.residual(fit)
    out$icc_note <- "No single ICC is reported for the Poisson model: on the log scale the level-1 variance depends on the mean. See the random-intercept variance instead."
    if (out$dispersion > 1.5) WARN <<- c(WARN, sprintf("Pearson dispersion = %.2f (> 1.5): the counts are overdispersed relative to Poisson; standard errors are likely too small. Consider a negative binomial model.", out$dispersion))
  }
  if (isTRUE(INPUT$null) && length(INPUT$terms)) {
    f0 <- tryCatch(fitit(character(0)), error = function(e) NULL)
    if (!is.null(f0)) {
      v0 <- as.data.frame(VarCorr(f0)); t0 <- v0$vcov[v0$var1 == "(Intercept)" & is.na(v0$var2)][1]
      out$null <- list(tau00 = t0, logLik = as.numeric(logLik(f0)), icc_latent = if (fam == "binomial") t0 / (t0 + pi^2 / 3) else NULL)
      lr <- 2 * (out$logLik - out$null$logLik); dfd <- length(fixef(fit)) - 1
      if (length(INPUT$re_terms) == 0) out$lr_vs_null <- list(chisq = lr, df = dfd, p = pchisq(lr, dfd, lower.tail = FALSE))
    }
  }
  write_out(out)
})
