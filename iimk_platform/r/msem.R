source(file.path(dirname(sub("^--file=", "", grep("^--file=", commandArgs(FALSE), value = TRUE))), "common.R"))
# Two-level SEM / CFA with lavaan (continuous indicators; ML or MLR). INPUT: model (validated two-level syntax),
# cluster, estimator, missing.
suppressPackageStartupMessages(library(lavaan))

mc_defined <- function(fit, nrep, seed) {
  pt <- parTable(fit)
  defs <- pt[pt$op == ":=", ]
  est <- coef(fit)
  vars <- unique(unlist(lapply(defs$rhs, function(x) all.vars(parse(text = x)[[1]]))))
  vars <- intersect(vars, names(est))
  est <- est[vars]                                  # a label repeated under an equality constraint appears once
  V <- vcov(fit)[vars, vars, drop = FALSE]
  e <- eigen((V + t(V)) / 2, symmetric = TRUE)
  root <- e$vectors %*% diag(sqrt(pmax(e$values, 0)), length(vars)) %*% t(e$vectors)
  set.seed(seed)
  Z <- matrix(rnorm(nrep * length(vars)), nrep)
  draws <- sweep(Z %*% root, 2, est, "+"); colnames(draws) <- vars
  env <- as.data.frame(draws)
  res <- lapply(seq_len(nrow(defs)), function(i) {
    v <- eval(parse(text = defs$rhs[i]), env)
    point <- eval(parse(text = defs$rhs[i]), as.list(est))
    q <- quantile(v, c(.025, .975), names = FALSE, type = 7)
    data.frame(name = defs$lhs[i], est = point, ci.lower = q[1], ci.upper = q[2])
  })
  do.call(rbind, res)
}

skew_kurt <- function(x) {          # sample skewness (G1) and excess kurtosis (G2), as reported by SPSS
  x <- x[!is.na(x)]; n <- length(x); m <- mean(x); s2 <- sum((x - m)^2) / n
  if (n < 4 || s2 == 0) return(c(NA, NA))
  g1 <- (sum((x - m)^3) / n) / s2^1.5; g2 <- (sum((x - m)^4) / n) / s2^2 - 3
  c(g1 * sqrt(n * (n - 1)) / (n - 2), ((n + 1) * g2 + 6) * (n - 1) / ((n - 2) * (n - 3)))
}

icc_anova <- function(y, g) {      # ICC(1) from one-way ANOVA with the unbalanced n0 correction
  ok <- !is.na(y) & !is.na(g); y <- y[ok]; g <- factor(g[ok]); J <- nlevels(g); N <- length(y)
  n <- tabulate(g); m <- tapply(y, g, mean); gm <- mean(y)
  msb <- sum(n * (m - gm)^2) / (J - 1); msw <- sum((y - m[g])^2) / (N - J); n0 <- (N - sum(n^2) / N) / (J - 1)
  (msb - msw) / (msb + (n0 - 1) * msw)
}

screen_data <- function(d, cl, scales, level2, used) {
  g <- d[[cl]]
  cs <- table(g)
  out <- list(n_rows = nrow(d), n_clusters = length(cs), cluster_size = list(min = min(cs), median = median(cs), mean = mean(cs), max = max(cs)),
              small_clusters = sum(cs < 5))
  used <- intersect(used, names(d))
  miss <- sapply(used, function(v) sum(is.na(d[[v]])))
  out$missing <- lapply(used, function(v) list(variable = v, n_missing = miss[[v]], pct = 100 * miss[[v]] / nrow(d)))
  out$complete_cases <- sum(stats::complete.cases(d[, used, drop = FALSE]))
  items <- unique(unlist(scales))
  avg_n <- mean(cs)
  out$items <- lapply(items, function(v) {
    x <- d[[v]]; sk <- skew_kurt(x); icc <- icc_anova(x, g)
    list(item = v, n = sum(!is.na(x)), mean = mean(x, na.rm = TRUE), sd = sd(x, na.rm = TRUE), min = min(x, na.rm = TRUE), max = max(x, na.rm = TRUE),
         skew = sk[1], kurtosis = sk[2], icc1 = icc, design_effect = 1 + (avg_n - 1) * icc)
  })
  out$scales <- lapply(names(scales), function(f) {
    its <- scales[[f]]; X <- d[, its, drop = FALSE]; X <- X[stats::complete.cases(X), , drop = FALSE]; k <- length(its)
    C <- stats::cov(X); alpha <- k / (k - 1) * (1 - sum(diag(C)) / sum(C))
    itc <- sapply(its, function(i) stats::cor(X[[i]], rowSums(X[, setdiff(its, i), drop = FALSE])))
    list(scale = f, items = its, n = nrow(X), alpha = alpha, item_total = as.list(itc))
  })
  X <- d[, items, drop = FALSE]; X <- X[stats::complete.cases(X), , drop = FALSE]
  md <- stats::mahalanobis(X, colMeans(X), stats::cov(X))
  out$mahalanobis <- list(n = nrow(X), df = length(items), crit = stats::qchisq(.999, length(items)), n_flagged = sum(md > stats::qchisq(.999, length(items))))
  if (length(level2)) {
    L2 <- do.call(rbind, lapply(split(d[, level2, drop = FALSE], g), function(z) z[1, , drop = FALSE]))
    out$level2_constant <- lapply(level2, function(v) list(variable = v, clusters_varying = sum(tapply(d[[v]], g, function(z) length(unique(z[!is.na(z)])) > 1))))
    out$level2 <- lapply(level2, function(v) {
      x <- L2[[v]]; sk <- skew_kurt(x); z <- (x - mean(x, na.rm = TRUE)) / sd(x, na.rm = TRUE)
      vif <- if (length(level2) > 1) { r2 <- summary(stats::lm(stats::reformulate(setdiff(level2, v), v), data = L2))$r.squared; 1 / (1 - r2) } else 1
      list(variable = v, n = sum(!is.na(x)), mean = mean(x, na.rm = TRUE), sd = sd(x, na.rm = TRUE), skew = sk[1], kurtosis = sk[2],
           n_outliers = sum(abs(z) > 3.29, na.rm = TRUE), vif = vif)
    })
    R <- stats::cor(L2, use = "pairwise.complete.obs")
    out$level2_cor <- list(names = level2, matrix = unname(lapply(seq_len(nrow(R)), function(i) as.numeric(R[i, ]))))
  }
  out
}

measurement_step <- function(model, d, cl, estimator, missing) {
  m <- collect(sem(model, data = d, cluster = cl, estimator = estimator, missing = missing, optim.method = "nlminb", control = list(iter.max = 5000)))
  fm <- fitMeasures(m)
  keep <- intersect(c("chisq", "df", "pvalue", "chisq.scaled", "df.scaled", "pvalue.scaled", "cfi.robust", "tli.robust", "rmsea.robust", "cfi", "tli", "rmsea", "srmr_within", "srmr_between"), names(fm))
  st <- parameterEstimates(m, standardized = TRUE)
  ld <- st[st$op == "=~", c("lhs", "rhs", "level", "std.all")]
  facs <- unique(ld$lhs)
  ave <- lapply(facs, function(f) { l <- ld$std.all[ld$lhs == f]; list(factor = f, level = ld$level[ld$lhs == f][1], ave = mean(l^2), cr = sum(l)^2 / (sum(l)^2 + sum(1 - l^2))) })
  cors <- st[st$op == "~~" & st$lhs != st$rhs & st$lhs %in% facs & st$rhs %in% facs, c("lhs", "rhs", "level", "std.all", "pvalue")]
  list(converged = lavInspect(m, "converged"), admissible = isTRUE(tryCatch(lavInspect(m, "post.check"), error = function(e) FALSE)),
       fit = as.list(setNames(as.numeric(fm[keep]), keep)), loadings = df_rows(ld), ave = ave, factor_cor = df_rows(cors))
}

main(function() {
  d <- read_job_data()
  if (is.null(d)) fail("No data were supplied.")
  cl <- INPUT$cluster
  if (!(cl %in% names(d))) fail(paste0("Cluster variable '", cl, "' is not in the data."))
  if (!(INPUT$estimator %in% c("ML", "MLR"))) fail("Two-level models in lavaan support the ML and MLR estimators only.")
  missing <- if (identical(INPUT$missing, "fiml")) "ml" else "listwise"
  screening <- NULL; mstep <- NULL
  if (!is.null(INPUT$screen)) screening <- tryCatch(screen_data(d, cl, INPUT$screen$scales, unlist(INPUT$screen$level2), names(d)),
                                                    error = function(e) { WARN <<- c(WARN, paste("Data screening failed:", conditionMessage(e))); NULL })
  if (!is.null(INPUT$measurement_model) && nzchar(INPUT$measurement_model))
    mstep <- tryCatch(measurement_step(INPUT$measurement_model, d, cl, INPUT$estimator, missing),
                      error = function(e) { WARN <<- c(WARN, paste("The measurement model could not be estimated:", conditionMessage(e))); NULL })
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
              icc = if (!is.null(icc)) as.list(icc) else NULL, r2 = r2l, lavaan_version = as.character(packageVersion("lavaan")),
              screening = screening, measurement = mstep)
  # Monte Carlo confidence intervals for defined (:=) effects (Preacher & Selig, 2012). Same method as semTools::monteCarloCI
  # (draws of the labelled coefficients from N(estimates, vcov); each := expression evaluated per draw; 2.5/97.5 percentiles),
  # but the draws use the symmetric square root of the covariance matrix, which is unique, so the browser (webR) and the
  # server give identical intervals for the same seed (an eigenvector-based draw can flip signs between linear-algebra libraries).
  nrep <- if (is.null(INPUT$mc_reps)) 20000 else as.integer(INPUT$mc_reps)
  seed <- if (is.null(INPUT$mc_seed)) 20261230 else as.integer(INPUT$mc_seed)
  if (any(pe$op == ":=") && nrep > 0) {
    mc <- tryCatch(mc_defined(fit, nrep, seed), error = function(e) { WARN <<- c(WARN, paste("Monte Carlo confidence intervals could not be computed:", conditionMessage(e))); NULL })
    if (!is.null(mc)) out$mc_ci <- list(reps = nrep, seed = seed, rows = df_rows(mc), method = "symmetric-root Monte Carlo (Preacher & Selig, 2012)")
  }
  if (!is.na(nclus) && nclus < 50) WARN <<- c(WARN, sprintf("Only %d clusters: between-level estimates and fit (SRMR between) can be unstable; many methodologists recommend 50 or more clusters for two-level SEM.", nclus))
  write_out(out)
})
