# Shared helpers for the IIMK platform R scripts. Input: <dir>/input.json (+ data.csv); output: <dir>/output.json.
suppressPackageStartupMessages(library(jsonlite))

args <- commandArgs(trailingOnly = TRUE)
JOB_DIR <- args[1]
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

fail <- function(msg) {
  write_out(list(status = "error", message = msg))
  quit(save = "no", status = 0)
}

pkg_version <- function(p) if (requireNamespace(p, quietly = TRUE)) as.character(packageVersion(p)) else NA

# Run an expression, collecting warnings (returned to the user, never hidden).
collect <- function(expr) {
  withCallingHandlers(expr, warning = function(w) {
    WARN <<- c(WARN, conditionMessage(w))
    invokeRestart("muffleWarning")
  })
}

df_rows <- function(d) {  # data.frame -> list of rows, numerics kept numeric
  if (is.null(d) || nrow(d) == 0) return(list())
  lapply(seq_len(nrow(d)), function(i) as.list(d[i, , drop = FALSE]))
}

main <- function(f) {
  tryCatch(f(), error = function(e) fail(conditionMessage(e)))
}
