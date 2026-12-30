source(file.path(dirname(sub("^--file=", "", grep("^--file=", commandArgs(FALSE), value = TRUE))), "common.R"))
main(function() {
  pk <- c("lme4", "lmerTest", "pbkrtest", "glmmTMB", "lavaan", "semTools", "mice", "performance", "jsonlite", "OpenMx")
  v <- setNames(lapply(pk, pkg_version), pk)
  have <- function(p) !is.na(v[[p]])
  feat <- list(
    lmm_satterthwaite = have("lme4") && have("lmerTest"),
    lmm_kenward_roger = have("lme4") && have("lmerTest") && have("pbkrtest"),
    glmm = have("lme4"),
    cfa = have("lavaan"),
    cfa_reliability = have("lavaan") && have("semTools"),
    msem_two_level = have("lavaan") && utils::compareVersion(ifelse(is.na(v$lavaan), "0", v$lavaan), "0.6-5") >= 0,
    multiple_imputation = have("mice"),
    openmx = have("OpenMx")
  )
  write_out(list(status = "ok", R = R.version.string, packages = v, features = feat))
})
