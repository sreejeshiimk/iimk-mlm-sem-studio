# R packages used by the studio (tested: R 4.3.3, lme4 1.1-35.1, lmerTest 3.1-3, pbkrtest 0.5.2, glmmTMB 1.1.8,
# lavaan 0.6-17, semTools 0.5-6, mice 3.16.0, performance 0.10.8, jsonlite 1.8.8, OpenMx 2.21.11).
# On Ubuntu 24.04 the same versions install from the system repositories:
#   sudo apt-get install r-base-core r-cran-lme4 r-cran-lmertest r-cran-pbkrtest r-cran-glmmtmb r-cran-lavaan \
#        r-cran-semtools r-cran-mice r-cran-performance r-cran-jsonlite r-cran-openmx
# On Windows/macOS, run this file once in R:  source("install_r_packages.R")
pk <- c("jsonlite", "lme4", "lmerTest", "pbkrtest", "glmmTMB", "lavaan", "semTools", "mice", "performance", "OpenMx")
need <- pk[!vapply(pk, requireNamespace, logical(1), quietly = TRUE)]
if (length(need)) install.packages(need, repos = "https://cloud.r-project.org")
for (p in pk) cat(sprintf("%-12s %s\n", p, as.character(packageVersion(p))))
if (packageVersion("lavaan") < "0.6.5") stop("lavaan 0.6-5 or newer is needed for two-level SEM.")
