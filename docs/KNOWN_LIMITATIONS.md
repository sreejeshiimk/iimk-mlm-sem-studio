# Known limitations (v2.2.0)

**Statistics**
* Missing data: complete-case (listwise) for HLM and GLMM, with the effective N reported; FIML for CFA. Two-level FIML failed for the Sahya data
  in lavaan 0.6-17 ("infinite or missing values") although it works for lavaan's demo data — the error is shown, never silently replaced.
  **Multiple imputation is not implemented** (mice is installed and detected for a future release).
* Linear HLM page: two levels. Three-level models are on the **Advanced** page (server edition, OpenMx, verified against lme4). Crossed
  (non-nested) and growth models are not offered yet. The HLM engine's own p-values are Wald z; use the Satterthwaite/Kenward–Roger table with few clusters.
* Advanced page (OpenMx): maximum likelihood, complete cases (listwise), continuous indicators; nested designs only. **Random slopes of latent
  predictors are not available** (they need numerical integration, as in Mplus). Latent factors combined with random slopes are very slow
  (about 12 minutes for 6,900 cases in two levels; a three-level version had not finished after 13 minutes on 2 cores). Wald tests are not
  reported for variances; test a random effect by comparing models. Satterthwaite/Kenward–Roger corrections are not applied on this page.
* GLMM: binomial (0/1) and Poisson only; negative binomial and zero-inflated models (glmmTMB is installed) are not yet in the interface.
  Marginal (population-averaged) effects and predicted-probability plots are not computed.
* Two-level SEM page (lavaan): continuous indicators, ML/MLR; no ordinal two-level models (lavaan 0.7 can, with WLSMV, but it is not
  installed or validated here, and it was impractically slow in the browser); random slopes are on the Advanced page; between-level fit
  depends on the number of clusters.
* Not available anywhere in the studio: Bayesian multilevel SEM (blavaan/Stan were not available to install and validate), three-level SEM
  with random slopes of latent predictors, two-level SEM with categorical indicators.
* CFA: higher-order factors and bifactor models can be written in research mode but have no builder; invariance supports one grouping variable.
* Reliability for two-level models (level-specific ω) is not reported.

**Software**
* AI providers were tested with mocked SDK responses only; real calls depend on your key, model name and quota.
* The Docker image was not built in the development environment; its recipe was verified on an identical Ubuntu 24.04 host.
* The Python engine runs one HLM at a time across all sessions (thread safety of the legacy engine); R jobs run in parallel.
* No user accounts: put the server behind institutional authentication if needed. Sessions end when the browser tab closes; projects are not saved
  on the server (export the project JSON).
* Not validated for publication until independently reviewed (see VALIDATION.md).
