# Browser (webR) version of common.R: same helpers; JOB_DIR is set by the caller; fail() ends the job without quitting R.
suppressPackageStartupMessages(library(jsonlite))

INPUT <- fromJSON(file.path(JOB_DIR, "input.json"), simplifyVector = TRUE)
WARN <- character(0)

read_job_data <- function() {
  f <- file.path(JOB_DIR, "data.csv")
  if (!file.exists(f)) return(NULL)
  read.csv(f, stringsAsFactors = FALSE, check.names = FALSE, na.strings = c("NA", ""))
}

write_out <- function(x) {
  x$warnings <- I(as.character(unique(c(x$warnings, WARN))))  # always a JSON array, even with one message
  x$`_meta` <- list(R = R.version.string, time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"))
  writeLines(toJSON(x, auto_unbox = TRUE, digits = NA, na = "null", null = "null", pretty = FALSE, force = TRUE),
             file.path(JOB_DIR, "output.json"), useBytes = TRUE)
}

.iimk_done <- function() stop(structure(class = c("iimkDone", "error", "condition"), list(message = "iimk: finished", call = NULL)))

fail <- function(msg) {
  write_out(list(status = "error", message = msg))
  .iimk_done()
}

pkg_version <- function(p) if (requireNamespace(p, quietly = TRUE)) as.character(packageVersion(p)) else NA

collect <- function(expr) {
  withCallingHandlers(expr, warning = function(w) {
    WARN <<- c(WARN, conditionMessage(w))
    invokeRestart("muffleWarning")
  })
}

df_rows <- function(d) {
  if (is.null(d) || nrow(d) == 0) return(list())
  lapply(seq_len(nrow(d)), function(i) as.list(d[i, , drop = FALSE]))
}

main <- function(f) {
  tryCatch(f(), iimkDone = function(e) invisible(NULL),
           error = function(e) write_out(list(status = "error", message = conditionMessage(e))))
}
