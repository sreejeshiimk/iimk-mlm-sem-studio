source(file.path(dirname(sub("^--file=", "", grep("^--file=", commandArgs(FALSE), value = TRUE))), "common.R"))
# Multilevel SEM with up to three levels, random intercepts and random slopes (OpenMx, maximum likelihood).
# INPUT: see omx_lib.R; plus null_models (ICCs and variance reduction) and lme4_check (agreement for observed-variable models).
here <- dirname(sub("^--file=", "", grep("^--file=", commandArgs(FALSE), value = TRUE)))
source(file.path(here, "omx_lib.R"))
mxOption(key = "Number of Threads", value = 1L)
SPEC <- fromJSON(file.path(JOB_DIR, "input.json"), simplifyVector = FALSE)
for (k in c("factors", "regressions", "random_intercepts", "random_slopes", "level2_predictors", "level3_predictors", "covariances"))
  if (is.null(SPEC[[k]])) SPEC[[k]] <- list()

main(function() {
  d <- read_job_data()
  if (is.null(d)) fail("No data were supplied.")
  three <- length(SPEC$cluster3) && nzchar(SPEC$cluster3)
  c2 <- SPEC$cluster2; c3 <- if (three) SPEC$cluster3 else NULL
  R <- omx_roles(SPEC)
  need <- c(c2, c3, R$datavars, R$l2, R$l3)
  miss <- setdiff(need, names(d)); if (length(miss)) fail(paste("Not in the data:", paste(miss, collapse = ", ")))
  num <- c(R$datavars, R$l2, R$l3)
  bad <- num[!vapply(num, function(v) is.numeric(d[[v]]), TRUE)]; if (length(bad)) fail(paste("These variables must be numeric:", paste(bad, collapse = ", ")))
  n0 <- nrow(d)
  d <- d[stats::complete.cases(d[, need, drop = FALSE]), need, drop = FALSE]
  if (nrow(d) < 30) fail("Fewer than 30 complete cases remain.")
  dropped <- n0 - nrow(d)
  if (dropped > 0) WARN <<- c(WARN, sprintf("%d of %d rows have a missing value on a model variable and were excluded (complete-case analysis).", dropped, n0))
  d[[c2]] <- as.character(d[[c2]]); if (three) d[[c3]] <- as.character(d[[c3]])
  if (three) {
    k <- tapply(d[[c3]], d[[c2]], function(v) length(unique(v)))
    if (any(k > 1)) fail(sprintf("'%s' is not nested in '%s': %d Level-2 units appear in more than one Level-3 unit. Give each Level-2 unit a unique ID.", c2, c3, sum(k > 1)))
  }
  const_within <- function(v, g) all(tapply(d[[v]], d[[g]], function(z) length(unique(z)) == 1))
  for (v in R$l2) if (!const_within(v, c2)) fail(sprintf("Level-2 predictor '%s' varies within %s units. Use a Level-2 variable (constant within units), or its unit mean.", v, c2))
  for (v in R$l3) if (!const_within(v, c3)) fail(sprintf("Level-3 predictor '%s' varies within %s units.", v, c3))
  d[[c2]] <- factor(d[[c2]]); if (three) d[[c3]] <- factor(d[[c3]])
  n2 <- nlevels(d[[c2]]); n3 <- if (three) nlevels(d[[c3]]) else NA
  model <- omx_build(SPEC, d)
  t0 <- Sys.time()
  fit <- collect(omx_fit(model, tries = 10))
  secs <- as.numeric(difftime(Sys.time(), t0, units = "secs"))
  status <- fit$output$status$code
  if (is.null(status) || !(status %in% c(0, 1))) WARN <<- c(WARN, sprintf("OpenMx status code %s: the optimum may not have been reached (5 = non-convex Hessian, 6 = non-zero gradient). Check the model and the starting values; do not interpret until resolved.", status))
  params <- omx_params(fit)
  m2ll <- fit$output$Minus2LogLikelihood; k <- length(omxGetParameters(fit))
  bnd <- Filter(function(p) grepl("variance", p$type) && abs(p$est) < 1e-6, params)
  if (length(bnd)) WARN <<- c(WARN, paste("Variance estimated at the boundary (zero):", paste(vapply(bnd, function(p) p$lhs, ""), collapse = ", "), "- consider removing that random effect."))
  # random-effect covariance matrices must be positive (semi-)definite
  ests <- setNames(vapply(params, function(p) p$est, 0), vapply(params, function(p) p$label, ""))
  for (p in params) if (p$type == "Random-effect covariance") {
    va <- ests[.lab("var", p$lhs)]; vb <- ests[.lab("var", p$rhs)]
    if (!is.na(va) && !is.na(vb) && abs(p$est) > sqrt(max(va, 0) * max(vb, 0)) + 1e-8)
      WARN <<- c(WARN, sprintf("The covariance of %s and %s is larger than their variances allow (correlation beyond ±1): the random-effect covariance matrix is not positive definite. Remove the near-zero random effect or its covariance.", p$lhs, p$rhs))
  }
  out <- list(status = "ok", openmx_status = status, converged = status %in% c(0, 1), seconds = secs,
              n1 = nrow(d), n2 = n2, n3 = n3, dropped = dropped, minus2LL = m2ll, npar = k, AIC = m2ll + 2 * k, BIC = m2ll + k * log(nrow(d)),
              params = params, OpenMx_version = as.character(packageVersion("OpenMx")),
              cluster_size2 = as.list(summary(as.numeric(table(d[[c2]])))[c("Min.", "Mean", "Max.")]),
              cluster_size3 = if (three) as.list(summary(as.numeric(table(d[!duplicated(d[[c2]]), c3])))[c("Min.", "Mean", "Max.")]) else NULL)
  # variance decomposition from intercept-only (null) models of each observed outcome with random intercepts
  if (isTRUE(SPEC$null_models)) {
    dec <- list()
    for (r in SPEC$random_intercepts) {
      v <- r$var; if (v %in% R$facs) next
      ns <- list(cluster2 = c2, cluster3 = if (three) c3 else "", factors = list(), regressions = list(), random_slopes = list(),
                 random_intercepts = list(list(var = v, levels = r$levels)), level2_predictors = list(), level3_predictors = list(), covariances = list(), random_cov = FALSE)
      keep <- c(c2, c3, v)
      nf <- tryCatch(omx_fit(omx_build(ns, d[, keep, drop = FALSE]), tries = 5), error = function(e) NULL)
      if (is.null(nf)) next
      e <- omxGetParameters(nf)
      s2 <- e[[.lab("resvar", v)]]; t2 <- if ("2" %in% unlist(r$levels)) e[[.lab("var", .ri("2", v))]] else 0
      t3 <- if ("3" %in% unlist(r$levels)) e[[.lab("var", .ri("3", v))]] else 0
      tot <- s2 + t2 + t3
      full <- omxGetParameters(fit)
      g <- function(lab) if (lab %in% names(full)) full[[lab]] else NA
      fs2 <- g(.lab("resvar", v)); ft2 <- if (t2 > 0) g(.lab("var", .ri("2", v))) else NA; ft3 <- if (t3 > 0) g(.lab("var", .ri("3", v))) else NA
      slope_y <- any(vapply(SPEC$random_slopes, function(s) s$y == v, TRUE))
      dec[[v]] <- list(var = v, sigma2 = s2, tau2 = t2, tau3 = t3, icc2 = t2 / tot, icc3 = t3 / tot,
                       icc_class_total = (t2 + t3) / tot,
                       prv1 = (s2 - fs2) / s2, prv2 = if (t2 > 0) (t2 - ft2) / t2 else NA, prv3 = if (t3 > 0) (t3 - ft3) / t3 else NA,
                       prv_note = if (slope_y) "The model has random slopes for this outcome: intercept-variance reduction depends on where predictors are centred." else "")
    }
    out$decomposition <- unname(dec)
  }
  # agreement check with lme4 (observed-variable models with one outcome)
  if (isTRUE(SPEC$lme4_check) && !length(R$facs) && requireNamespace("lme4", quietly = TRUE)) {
    ys <- unique(c(vapply(SPEC$regressions, function(r) r$y, ""), vapply(SPEC$random_intercepts, function(r) r$var, ""), vapply(SPEC$random_slopes, function(r) r$y, "")))
    if (length(ys) == 1) {
      y <- ys
      xs <- unique(unlist(lapply(SPEC$regressions, function(r) unlist(r$x))))
      fx <- xs; map <- setNames(as.list(.lab("b", y, xs)), xs)
      for (p in c(SPEC$level2_predictors, SPEC$level3_predictors)) {
        t <- omx_parse_target(p$target); lv <- if (any(vapply(SPEC$level3_predictors, function(q) identical(q, p), TRUE))) "3" else "2"
        for (z in unlist(p$x)) {
          term <- if (t$kind == "ri") z else paste0(t$x, ":", z)
          fx <- c(fx, term); map[[term]] <- .lab("g", lv, .cname(t, lv), z)
        }
      }
      re <- function(lv, g) {
        ri <- any(vapply(SPEC$random_intercepts, function(r) r$var == y && lv %in% unlist(r$levels), TRUE))
        sl <- vapply(Filter(function(s) lv %in% unlist(s$levels), SPEC$random_slopes), function(s) s$x, "")
        if (!ri && !length(sl)) return(NULL)
        sprintf("(%s %s %s)", paste(c(if (ri) "1" else "0", sl), collapse = " + "), if (isTRUE(SPEC$random_cov)) "|" else "||", g)
      }
      f <- stats::as.formula(paste(y, "~", paste(c("1", fx), collapse = " + "), "+", paste(c(re("2", c2), if (three) re("3", c3)), collapse = " + ")))
      lm4 <- tryCatch(collect(lme4::lmer(f, data = d, REML = FALSE, control = lme4::lmerControl(optimizer = "bobyqa", calc.derivs = FALSE))), error = function(e) e)
      if (inherits(lm4, "error")) out$lme4 <- list(status = "error", message = conditionMessage(lm4))
      else {
        full <- omxGetParameters(fit); fe <- lme4::fixef(lm4); se <- sqrt(diag(as.matrix(stats::vcov(lm4))))
        sm <- summary(fit)$parameters; sev <- setNames(sm$Std.Error, sm$name)
        rows <- list(list(param = "Intercept", omx = full[[.lab("int", y)]], lme4 = unname(fe["(Intercept)"]), omx_se = unname(sev[.lab("int", y)]), lme4_se = unname(se["(Intercept)"])))
        for (term in names(map)) {
          nm <- if (term %in% names(fe)) term else { alt <- paste(rev(strsplit(term, ":")[[1]]), collapse = ":"); if (alt %in% names(fe)) alt else NA }
          if (!is.na(nm)) rows[[length(rows) + 1]] <- list(param = term, omx = full[[map[[term]]]], lme4 = unname(fe[nm]), omx_se = unname(sev[map[[term]]]), lme4_se = unname(se[nm]))
        }
        vc <- as.data.frame(lme4::VarCorr(lm4))
        rows[[length(rows) + 1]] <- list(param = "Residual variance", omx = full[[.lab("resvar", y)]], lme4 = vc$vcov[vc$grp == "Residual"], omx_se = NA, lme4_se = NA)
        for (lv in c("2", if (three) "3")) {
          g <- if (lv == "2") c2 else c3
          sub <- vc[startsWith(vc$grp, g) & (vc$grp == g | grepl(paste0("^", g, "\\.[0-9]+$"), vc$grp)), ]
          for (i in seq_len(nrow(sub))) {
            a <- sub$var1[i]; b <- sub$var2[i]
            la <- if (a == "(Intercept)") .ri(lv, y) else .rs(lv, y, a)
            if (is.na(b)) { lab <- .lab("var", la); nm <- sprintf("Var(%s | %s)", a, g) }
            else { lb <- if (b == "(Intercept)") .ri(lv, y) else .rs(lv, y, b); lab <- if (exists(.lab("cov", la, lb), envir = omx_meta)) .lab("cov", la, lb) else .lab("cov", lb, la); nm <- sprintf("Cov(%s, %s | %s)", a, b, g) }
            if (lab %in% names(full)) rows[[length(rows) + 1]] <- list(param = nm, omx = full[[lab]], lme4 = sub$vcov[i], omx_se = NA, lme4_se = NA)
          }
        }
        rows[[length(rows) + 1]] <- list(param = "-2 log-likelihood", omx = m2ll, lme4 = -2 * as.numeric(stats::logLik(lm4)), omx_se = NA, lme4_se = NA)
        diffs <- vapply(rows[-length(rows)], function(r) abs(r$omx - r$lme4), 0)
        out$lme4 <- list(status = "ok", formula = paste(deparse(f, width.cutoff = 500), collapse = " "), rows = rows, max_abs_diff = max(diffs),
                         logLik = as.numeric(stats::logLik(lm4)), lme4_version = as.character(packageVersion("lme4")))
      }
    }
  }
  write_out(out)
})
