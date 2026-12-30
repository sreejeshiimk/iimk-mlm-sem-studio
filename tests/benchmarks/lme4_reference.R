# Reference fits with lme4 (REML and ML) and lmerTest (Satterthwaite df) on the IIMK engine's exported design data.
suppressPackageStartupMessages({library(lme4); library(lmerTest); library(jsonlite)})
eng <- fromJSON("engine_estimates.json", simplifyVector = FALSE)
out <- list(versions = list(R = R.version.string, lme4 = as.character(packageVersion("lme4")),
                            lmerTest = as.character(packageVersion("lmerTest"))))
for (tag in c("classroom", "sahya")) {
  d <- read.csv(paste0(tag, "_design.csv"))
  for (k in c("M0","M1","M2","M3","M4")) {
    m <- eng[[tag]][[k]]; if (is.null(m)) next
    rhs <- sub("^[^~]+~", "", m$formula)
    re <- unlist(m$re_terms)
    ref <- if (length(re)) paste0("(1 + ", paste(re, collapse = " + "), " | group_id)") else "(1 | group_id)"
    f <- as.formula(paste(sub("~.*", "", m$formula), "~", rhs, "+", ref))
    ctrl <- lmerControl(optimizer = "bobyqa", optCtrl = list(maxfun = 1e5))
    fr <- lmerTest::lmer(f, data = d, REML = TRUE, control = ctrl)
    fm <- lme4::lmer(f, data = d, REML = FALSE, control = ctrl)
    co <- summary(fr)$coefficients
    kr <- tryCatch(summary(fr, ddf = "Kenward-Roger")$coefficients, error = function(e) NULL)
    vc <- as.data.frame(VarCorr(fr))
    out[[tag]][[k]] <- list(
      fixed = lapply(setNames(seq_len(nrow(co)), rownames(co)), function(i)
        list(b = co[i, "Estimate"], se = co[i, "Std. Error"], df_satt = co[i, "df"], p_satt = co[i, "Pr(>|t|)"],
             p_kr = if (!is.null(kr)) kr[i, "Pr(>|t|)"] else NA, df_kr = if (!is.null(kr)) kr[i, "df"] else NA)),
      vc = lapply(seq_len(nrow(vc)), function(i) list(var1 = vc$var1[i], var2 = vc$var2[i], vcov = vc$vcov[i])),
      llf_reml = as.numeric(logLik(fr)), llf_ml = as.numeric(logLik(fm)),
      singular = isSingular(fr), msgs = paste(fr@optinfo$conv$lme4$messages, collapse = "; "))
  }
}
write_json(out, "lme4_reference.json", auto_unbox = TRUE, digits = NA, pretty = TRUE)
cat("written\n")
