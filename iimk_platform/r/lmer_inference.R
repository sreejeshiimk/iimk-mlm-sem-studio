source(file.path(dirname(sub("^--file=", "", grep("^--file=", commandArgs(FALSE), value = TRUE))), "common.R"))
# Refit a Gaussian mixed model with lme4/lmerTest on the engine's prepared design data and return
# fixed-effect tests with a small-sample degrees-of-freedom method (Satterthwaite or Kenward-Roger).
# INPUT: outcome, terms (fixed-effect columns), re_terms (random slopes), group, ddf ("Satterthwaite"|"Kenward-Roger")
suppressPackageStartupMessages({ library(lme4); library(lmerTest) })
main(function() {
  d <- read_job_data()
  nm <- c(INPUT$outcome, INPUT$terms, INPUT$re_terms, INPUT$group)
  bad <- setdiff(nm, names(d)); if (length(bad)) fail(paste("Columns not found:", paste(bad, collapse = ", ")))
  rhs <- if (length(INPUT$terms)) paste(sprintf("`%s`", INPUT$terms), collapse = " + ") else "1"
  re <- if (length(INPUT$re_terms)) paste0("(1 + ", paste(sprintf("`%s`", INPUT$re_terms), collapse = " + "), " | `", INPUT$group, "`)") else paste0("(1 | `", INPUT$group, "`)")
  f <- as.formula(paste0("`", INPUT$outcome, "` ~ ", rhs, " + ", re))
  fit <- collect(lmerTest::lmer(f, data = d, REML = TRUE, control = lmerControl(optimizer = "bobyqa", optCtrl = list(maxfun = 1e5))))
  ddf <- if (identical(INPUT$ddf, "Kenward-Roger")) "Kenward-Roger" else "Satterthwaite"
  co <- collect(summary(fit, ddf = ddf)$coefficients)
  tab <- data.frame(term = sub("^`(.*)`$", "\\1", rownames(co)), b = co[, "Estimate"], se = co[, "Std. Error"], df = co[, "df"],
                    t = co[, "t value"], p = co[, "Pr(>|t|)"], row.names = NULL)
  tab$term[tab$term == "(Intercept)"] <- "Intercept"
  q <- qt(0.975, tab$df); tab$lo <- tab$b - q * tab$se; tab$hi <- tab$b + q * tab$se
  vc <- as.data.frame(VarCorr(fit))
  write_out(list(status = "ok", ddf = ddf, table = df_rows(tab), singular = isSingular(fit),
                 messages = as.list(fit@optinfo$conv$lme4$messages), logLik_reml = as.numeric(logLik(fit)),
                 varcomp = df_rows(vc[, c("grp", "var1", "var2", "vcov", "sdcor")]), nobs = nobs(fit),
                 ngroups = as.list(ngrps(fit)), versions = list(lme4 = pkg_version("lme4"), lmerTest = pkg_version("lmerTest"), pbkrtest = pkg_version("pbkrtest"))))
})
