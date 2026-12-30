# IIMK MLM & SEM Studio — OpenMx builder for multilevel SEM with up to three levels and random slopes.
# Used by omx.R (the Studio's job runner) and copied verbatim into exported reproducible scripts.
#
# Specification (a list):
#   cluster2, cluster3 ("" for two levels)
#   factors        list of list(name, items)                 Level-1 latent variables (continuous indicators)
#   regressions    list of list(y, x = c(...))               Level-1 fixed effects (x observed or factor)
#   random_intercepts list of list(var, levels = c("2","3"))  random intercepts of Level-1 endogenous variables or factors
#   random_slopes  list of list(y, x, levels = c("2", ...))   random slopes of observed Level-1 predictors
#   level2_predictors / level3_predictors  list of list(target, x = c(...)); target "ri:VAR" or "rs:Y:X"
#   random_cov     TRUE: random effects at the same level covary
#   covariances    list of c(a, b)                            Level-1 residual covariances
# Observed predictors at every level are conditioned on (entered as definition variables), as in lme4 and in lavaan's
# fixed.x = TRUE: their distributions are not modelled, so the likelihood is the conditional likelihood and, for
# observed-variable models, equals lme4's maximum-likelihood fit (verified in tests/test_omx.py). Exogenous factors are
# regressed on the observed predictors that appear with them in a regression, which is equivalent to letting them correlate.
suppressPackageStartupMessages(library(OpenMx))

omx_meta <- new.env()
.reg <- function(label, level, type, lhs, op, rhs) assign(label, list(label = label, level = level, type = type, lhs = lhs, op = op, rhs = rhs), envir = omx_meta)
.lab <- function(...) gsub("[^A-Za-z0-9_]", "_", paste(..., sep = "_"))
.ri <- function(lv, v) paste0("ri", lv, "_", v)
.rs <- function(lv, y, x) paste0("rs", lv, "_", y, "__", x)
.tname <- function(t) if (t$kind == "ri") .ri("", t$var) else .rs("", t$y, t$x)

omx_parse_target <- function(s) {
  p <- strsplit(s, ":", fixed = TRUE)[[1]]
  if (p[1] == "ri" && length(p) == 2) return(list(kind = "ri", var = p[2], key = s))
  if (p[1] == "rs" && length(p) == 3) return(list(kind = "rs", y = p[2], x = p[3], key = s))
  stop(sprintf("Unknown random-effect target '%s'.", s))
}

# variables by role
omx_roles <- function(spec) {
  facs <- vapply(spec$factors, function(f) f$name, "")
  items <- unique(unlist(lapply(spec$factors, function(f) unlist(f$items))))
  ys <- unique(c(vapply(spec$regressions, function(r) r$y, ""), vapply(spec$random_slopes, function(r) r$y, ""),
                 vapply(spec$random_intercepts, function(r) r$var, "")))
  xs <- unique(c(unlist(lapply(spec$regressions, function(r) unlist(r$x))), vapply(spec$random_slopes, function(r) r$x, "")))
  endo <- unique(c(ys, items))
  exo <- setdiff(unique(c(xs, facs)), endo)
  defx <- setdiff(exo, facs)                       # observed exogenous predictors (conditioned on)
  l1obs <- setdiff(unique(c(items, ys)), facs)      # modelled Level-1 variables
  datavars <- unique(c(l1obs, defx))
  l2 <- unique(unlist(lapply(spec$level2_predictors, function(p) unlist(p$x))))
  l3 <- unique(unlist(lapply(spec$level3_predictors, function(p) unlist(p$x))))
  list(facs = facs, items = items, l1obs = l1obs, endo = endo, exo = exo, defx = defx, datavars = datavars, l2 = l2, l3 = l3)
}

# random-effect "carriers" needed at each level: random there, predicted there, or passing a higher level down
omx_carriers <- function(spec, three) {
  tg <- list()
  add <- function(t) tg[[t$key]] <<- t
  for (r in spec$random_intercepts) add(list(kind = "ri", var = r$var, key = paste0("ri:", r$var), levels = unlist(r$levels)))
  for (r in spec$random_slopes) add(list(kind = "rs", y = r$y, x = r$x, key = paste0("rs:", r$y, ":", r$x), levels = unlist(r$levels)))
  for (p in c(spec$level2_predictors, spec$level3_predictors)) { t <- omx_parse_target(p$target); if (is.null(tg[[t$key]])) { t$levels <- character(0); add(t) } }
  pred_at <- function(lv) vapply(if (lv == "2") spec$level2_predictors else spec$level3_predictors, function(p) p$target, "")
  out <- list(`2` = list(), `3` = list())
  for (t in tg) {
    at3 <- three && ("3" %in% t$levels || t$key %in% pred_at("3"))
    at2 <- "2" %in% t$levels || t$key %in% pred_at("2") || at3
    if (at3) out[["3"]][[t$key]] <- c(t, list(random = "3" %in% t$levels, lv = "3"))
    if (at2) out[["2"]][[t$key]] <- c(t, list(random = "2" %in% t$levels, lv = "2"))
  }
  out
}
.cname <- function(t, lv) if (t$kind == "ri") .ri(lv, t$var) else .rs(lv, t$y, t$x)

.cluster_level <- function(lv, spec, carriers, dat_lv, key, predictors, child = NULL, parent_key = NULL) {
  name <- paste0("L", lv)
  lat <- vapply(carriers, .cname, "", lv = lv)
  man <- unique(unlist(lapply(predictors, function(p) unlist(p$x))))
  paths <- list()
  # random-effect variances (fixed at 0 for pass-through carriers) and covariances
  for (i in seq_along(carriers)) {
    t <- carriers[[i]]; l <- lat[i]
    if (t$random) {
      lab <- .lab("var", l); .reg(lab, as.integer(lv), "Random-effect variance", l, "~~", l)
      paths[[length(paths) + 1]] <- mxPath(l, arrows = 2, free = TRUE, values = if (t$kind == "rs") 0.05 else 0.5, labels = lab, lbound = 0)
    } else paths[[length(paths) + 1]] <- mxPath(l, arrows = 2, free = FALSE, values = 0)
  }
  rnd <- lat[vapply(carriers, function(t) isTRUE(t$random), TRUE)]
  if (isTRUE(spec$random_cov) && length(rnd) > 1) {
    pr <- utils::combn(rnd, 2)
    for (k in seq_len(ncol(pr))) {
      lab <- .lab("cov", pr[1, k], pr[2, k]); .reg(lab, as.integer(lv), "Random-effect covariance", pr[1, k], "~~", pr[2, k])
      paths[[length(paths) + 1]] <- mxPath(pr[1, k], pr[2, k], arrows = 2, free = TRUE, values = 0, labels = lab)
    }
  }
  # cluster-level predictors: conditioned on (definition variables carried by zero-variance latents)
  dl <- character(0)
  for (x in man) {
    dx <- paste0("d", lv, "_", x); dl <- c(dl, dx)
    paths[[length(paths) + 1]] <- mxPath("one", dx, free = FALSE, labels = paste0("data.", x))
  }
  for (p in predictors) {
    t <- omx_parse_target(p$target); to <- .cname(t, lv)
    for (x in unlist(p$x)) {
      lab <- .lab("g", lv, to, x)
      .reg(lab, as.integer(lv), if (t$kind == "ri") paste0("Level-", lv, " predictor of a random intercept") else "Cross-level moderation (predictor of a random slope)", to, "~", x)
      paths[[length(paths) + 1]] <- mxPath(paste0("d", lv, "_", x), to, free = TRUE, values = 0, labels = lab)
    }
  }
  # links to the level above (same target)
  if (!is.null(child)) {
    for (i in seq_along(carriers)) {
      t <- carriers[[i]]; up <- .cname(t, as.character(as.integer(lv) + 1))
      if (up %in% child$lat) paths[[length(paths) + 1]] <- mxPath(paste0(child$name, ".", up), lat[i], free = FALSE, values = 1, joinKey = parent_key)
    }
  }
  args <- c(list(name, type = "RAM", latentVars = c(lat, dl), manifestVars = character(0), mxData(dat_lv, type = "raw", primaryKey = key)), if (!is.null(child)) list(child$model), paths)
  list(model = do.call(mxModel, args), lat = lat, name = name)
}
`%+%` <- function(a, b) paste0(a, b)

# Build the full OpenMx model for an analysis dataset (complete cases, IDs as factors).
omx_build <- function(spec, d) {
  rm(list = ls(omx_meta), envir = omx_meta)
  three <- length(spec$cluster3) && nzchar(spec$cluster3)
  R <- omx_roles(spec); car <- omx_carriers(spec, three)
  c2 <- spec$cluster2; c3 <- if (three) spec$cluster3 else NULL
  first <- function(df, key, vars) { df <- df[!duplicated(df[[key]]), c(key, vars), drop = FALSE]; rownames(df) <- NULL; df }
  L3 <- NULL
  if (three && length(car[["3"]])) {
    d3 <- first(d, c3, R$l3)
    L3 <- .cluster_level("3", spec, car[["3"]], d3, c3, spec$level3_predictors)
  }
  d2 <- first(d, c2, c(if (three) c3, R$l2))
  L2 <- .cluster_level("2", spec, car[["2"]], d2, c2, spec$level2_predictors, child = L3, parent_key = c3)
  # Level 1
  paths <- list()
  for (f in spec$factors) {
    it <- unlist(f$items)
    labs <- c(NA, .lab("load", f$name, it[-1]))
    for (k in seq_along(it)[-1]) .reg(labs[k], 1L, "Factor loading", f$name, "=~", it[k])
    paths[[length(paths) + 1]] <- mxPath(f$name, it, free = c(FALSE, rep(TRUE, length(it) - 1)), values = 1, labels = labs)
  }
  dnode <- function(x) if (x %in% R$defx) paste0("d1_", x) else x
  for (x in R$defx) paths[[length(paths) + 1]] <- mxPath("one", paste0("d1_", x), free = FALSE, labels = paste0("data.", x))
  for (r in spec$regressions) for (x in unlist(r$x)) {
    lab <- .lab("b", r$y, x); .reg(lab, 1L, "Level-1 regression (fixed effect)", r$y, "~", x)
    paths[[length(paths) + 1]] <- mxPath(dnode(x), r$y, free = TRUE, values = 0, labels = lab)
  }
  exf <- intersect(R$exo, R$facs)
  for (f in exf) {   # an exogenous factor may correlate with the observed predictors used beside it
    with <- unique(unlist(lapply(Filter(function(r) f %in% unlist(r$x), spec$regressions), function(r) intersect(unlist(r$x), R$defx))))
    for (x in with) {
      lab <- .lab("adj", f, x); .reg(lab, 1L, "Factor regressed on an observed predictor (allows their correlation)", f, "~", x)
      paths[[length(paths) + 1]] <- mxPath(paste0("d1_", x), f, free = TRUE, values = 0, labels = lab)
    }
  }
  for (v in R$endo) {
    lab <- .lab("resvar", v); .reg(lab, 1L, if (v %in% R$facs) "Factor (residual) variance, Level 1" else "Residual variance, Level 1", v, "~~", v)
    paths[[length(paths) + 1]] <- mxPath(v, arrows = 2, free = TRUE, values = if (v %in% R$facs) 0.5 else stats::var(d[[v]]) / 2, labels = lab, lbound = 0)
    if (!(v %in% R$facs)) {
      lab <- .lab("int", v); .reg(lab, 1L, "Intercept", v, "~1", "")
      paths[[length(paths) + 1]] <- mxPath("one", v, free = TRUE, values = mean(d[[v]]), labels = lab)
    }
  }
  for (f in exf) {
    lab <- .lab("var", f); .reg(lab, 1L, if (f %in% unlist(lapply(Filter(function(r) f %in% unlist(r$x), spec$regressions), function(r) intersect(unlist(r$x), R$defx)))) "Factor (residual) variance, Level 1" else "Factor variance, Level 1", f, "~~", f)
    paths[[length(paths) + 1]] <- mxPath(f, arrows = 2, free = TRUE, values = 0.5, labels = lab, lbound = 0)
  }
  if (length(exf) > 1) paths[[length(paths) + 1]] <- mxPath(exf, arrows = 2, connect = "unique.bivariate", free = TRUE, values = 0)
  for (cv in spec$covariances) {
    cv <- unlist(cv); lab <- .lab("rcov", cv[1], cv[2]); .reg(lab, 1L, "Residual covariance, Level 1", cv[1], "~~", cv[2])
    paths[[length(paths) + 1]] <- mxPath(cv[1], cv[2], arrows = 2, free = TRUE, values = 0, labels = lab)
  }
  for (t in car[["2"]]) {
    l <- .cname(t, "2")
    if (t$kind == "ri") paths[[length(paths) + 1]] <- mxPath(paste0("L2.", l), t$var, free = FALSE, values = 1, joinKey = c2)
    else paths[[length(paths) + 1]] <- mxPath(paste0("L2.", l), t$y, free = FALSE, labels = paste0("data.", t$x), joinKey = c2)
  }
  dat1 <- d[, c(c2, R$datavars), drop = FALSE]
  args <- c(list("L1", type = "RAM", manifestVars = R$l1obs, latentVars = c(R$facs, paste0("d1_", R$defx)), mxData(dat1, type = "raw"), L2$model), paths)
  do.call(mxModel, args)
}

omx_fit <- function(model, tries = 10) {
  fit <- tryCatch(suppressMessages(mxRun(model, silent = TRUE, suppressWarnings = TRUE)), error = function(e) NULL)
  if (is.null(fit) || !(fit$output$status$code %in% c(0, 1)))   # retry from perturbed starting values only when needed
    fit <- suppressMessages(mxTryHard(if (is.null(fit)) model else fit, extraTries = tries, silent = TRUE, bestInitsOutput = FALSE, exhaustive = FALSE))
  fit
}

omx_params <- function(fit) {
  sm <- summary(fit)$parameters
  rows <- lapply(seq_len(nrow(sm)), function(i) {
    lab <- sm$name[i]; m <- if (exists(lab, envir = omx_meta, inherits = FALSE)) get(lab, envir = omx_meta) else NULL
    if (is.null(m)) return(NULL)
    est <- sm$Estimate[i]; se <- sm$Std.Error[i]
    is_var <- grepl("variance", m$type, ignore.case = TRUE)
    z <- if (is.finite(se) && se > 0) est / se else NA
    list(label = lab, level = m$level, type = m$type, lhs = m$lhs, op = m$op, rhs = m$rhs, est = est, se = if (is.finite(se)) se else NA,
         z = if (is_var) NA else z, pvalue = if (is_var || is.na(z)) NA else 2 * stats::pnorm(-abs(z)),
         ci.lower = if (is.finite(se) && !is_var) est - 1.959964 * se else NA, ci.upper = if (is.finite(se) && !is_var) est + 1.959964 * se else NA)
  })
  Filter(Negate(is.null), rows)
}
