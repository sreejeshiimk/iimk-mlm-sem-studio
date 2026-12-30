# Writes web/selftest_reference.json: reference results computed with server R/lavaan through the same R scripts.
# Rscript tools/make_web_reference.R   (needs the Sahya input written by tools/make_web_reference.py)
suppressMessages({library(lavaan); library(jsonlite)})
runjob <- function(dir, script) local({ JOB_DIR <- dir; source("web/r/common_web.R", local = TRUE); eval(parse(text = readLines(script)[-1]), envir = environment()) })
mk <- function(dir, input, data) { dir.create(dir, showWarnings = FALSE, recursive = TRUE); writeLines(toJSON(input, auto_unbox = TRUE), file.path(dir, "input.json")); write.csv(data, file.path(dir, "data.csv"), row.names = FALSE, na = "NA") }
sa_model <- paste(readLines("/tmp/ref/sahya_model.txt"), collapse = "\n")
HS <- 'visual =~ x1 + x2 + x3\ntextual =~ x4 + x5 + x6\nspeed =~ x7 + x8 + x9'
fac <- list(visual = c("x1","x2","x3"), textual = c("x4","x5","x6"), speed = c("x7","x8","x9"))
hs <- HolzingerSwineford1939
mk("/tmp/ref/cfa", list(model = HS, estimator = "ML", missing = "listwise", std_lv = FALSE, factors = fac), hs)
mk("/tmp/ref/inv", list(model = HS, estimator = "ML", missing = "listwise", std_lv = FALSE, factors = fac, group = "school", invariance = TRUE), hs)
TL <- 'level: 1\n    fw =~ y1 + y2 + y3\n    fw ~ x1 + x2 + x3\nlevel: 2\n    fb =~ y1 + y2 + y3\n    fb ~ w1 + w2'
mk("/tmp/ref/tl", list(model = TL, cluster = "cluster", estimator = "ML", missing = "listwise"), Demo.twolevel)
for (j in c("cfa", "inv")) runjob(file.path("/tmp/ref", j), "iimk_platform/r/cfa.R")
for (j in c("tl", "sahya")) runjob(file.path("/tmp/ref", j), "iimk_platform/r/msem.R")
rd <- function(j) fromJSON(file.path("/tmp/ref", j, "output.json"), simplifyVector = FALSE)
pick <- function(o) lapply(o$params, function(p) list(lhs = p$lhs, op = p$op, rhs = p$rhs, level = if (is.null(p$level)) NULL else p$level, est = p$est, se = p$se))
cfa <- rd("cfa"); inv <- rd("inv"); tl <- rd("tl"); sa <- rd("sahya")
ref <- list(
  generated_with = list(R = R.version.string, lavaan = as.character(packageVersion("lavaan")), semTools = as.character(packageVersion("semTools"))),
  cfa = list(model = HS, factors = fac, fit = cfa$fit[c("chisq","df","cfi","tli","rmsea","srmr")], omega = cfa$omega, ave = cfa$ave, params = pick(cfa)),
  invariance = list(chisq = sapply(inv$invariance$models, function(m) m$chisq), df = sapply(inv$invariance$models, function(m) m$df)),
  twolevel = list(model = TL, fit = tl$fit[c("chisq","df","cfi","rmsea","srmr_within","srmr_between")], logl = tl$fit$logl, params = pick(tl)),
  sahya = list(model = sa_model, fit = sa$fit[c("chisq","df","cfi","rmsea","srmr_within","srmr_between")], logl = sa$fit$logl, nobs = sa$nobs, admissible = sa$admissible, params = pick(sa)))
writeLines(toJSON(ref, auto_unbox = TRUE, digits = NA, pretty = TRUE, null = "null"), "web/selftest_reference.json")
cat("ok\n")
