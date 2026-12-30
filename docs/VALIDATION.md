# Validation and acceptance tests

All tests run with `python -m pytest -q` (33 tests). Environment of record: Ubuntu 24.04; R 4.3.3; lme4 1.1-35.1; lmerTest 3.1-3;
pbkrtest 0.5.2; glmmTMB 1.1.8; lavaan 0.6-17; semTools 0.5-6; Python 3.12.3 and 3.13; statsmodels 0.14.4; numpy 2.2.5; pandas 2.3.3.

## Statistical benchmarks

| Area | Reference (independent) | Quantities compared | Tolerance | Result |
|---|---|---|---|---|
| Linear mixed models, M0–M4, 2 datasets | lme4 `lmer` on identical design matrices | coefficients, SEs, τ, σ², REML logLik, ML deviance tests | rel. 10⁻³ (b), 2·10⁻³ (SE, variances), 0.01 (logLik), 0.05 (χ²) | **146 / 146** |
| Diagonal random-effect covariance | lme4 `(1|g) + (0+x|g)` | coefficients, SEs, variances | 5 decimals | match |
| Small-sample tests | lmerTest Satterthwaite | df, coefficients | 0.5 df; rel. 10⁻⁴ | pass |
| Logistic GLMM | direct `glmer` run | coefficients, latent ICC | 10⁻⁴; 10⁻³ | pass |
| Poisson GLMM | direct `glmer` on lme4's `grouseticks` | coefficients, SEs | 5 decimals | match (lme4's own convergence warnings passed through) |
| CFA | lavaan tutorial, Holzinger & Swineford (1939) | χ² 85.306, df 24, CFI .931, TLI .896, RMSEA .092, SRMR .065 | 3 decimals | exact |
| Measurement invariance | lavaan tutorial | configural/metric/scalar χ² 115.851 / 124.044 / 164.103 | 3 decimals | exact |
| Two-level SEM | direct lavaan run on `Demo.twolevel` | χ², df, SRMR within/between, every parameter estimate | 10⁻⁶ | exact |
| Konkan Fresh case (moderated two-level mediation) | independently written lavaan script; hand computation of all 10 defined effects | all 106 parameters (max difference 4 × 10⁻¹²); defined effects (2 × 10⁻¹⁶) | 10⁻⁶ | exact |
| Konkan Fresh, website vs Studio | live "Check calculations" page: syntax, log-likelihood, every estimate and SE, measurement model, screening, Monte Carlo CIs (same draws) | see the page | strict | live |
| Sahya teaching MSEM | direct lavaan run | χ²(74) 70.725, admissibility, within slope .562, indirect .598 | 10⁻³ | pass |
| HLM regression baseline | v1.3.0 baseline file | every coefficient, SE and variance (2 datasets) | 10⁻⁶ | pass |

## Advanced page (OpenMx 2.21.11) — `docs/benchmarks/omx_verification.md`

| Comparison | Result |
|---|---|
| Three levels, random intercepts, Level-2 and Level-3 predictors vs lme4 (ML) | identical −2 log-likelihood; largest parameter difference 1.8e-07 |
| Kerala Schools: three levels, random slope, cross-level moderation vs lme4 (ML) | identical −2 log-likelihood (difference 2.7e-09); largest parameter difference 1.1e-04 |
| Latent factor with random intercepts vs equivalent lavaan two-level SEM | −2 log-likelihood difference 2.2e-08; parameters within 1.1e-06 |
| Konkan Fresh extension: random slope + cross-level moderation, OpenMx vs lme4 | largest parameter difference 1.9e-07 |
| Recovery of generating values (Kerala Schools) | study hours 0.784 (SE 0.031) vs 0.80; cross-level moderation 0.295 (0.037) vs 0.25 |

## Defect fixed in v1.3.0 (D1)
In random-slope models the v1.2.x engine reported fixed-effect standard errors from statsmodels' joint information matrix, inflating
some by up to 9% (Sahya M3, manager style: 1.156 vs 1.062). v1.3.0 computes (X′V⁻¹X)⁻¹ at the REML estimates, which reproduces lme4
for all 146 quantities. Coefficients and variance components were already correct and are unchanged.

## Edge cases (engine battery + R layer)
Null-model-only analysis · Level-2 predictors only · diagonal covariance · aggregated continuous moderator with one-tailed hypothesis ·
12 clusters (warning) · singleton clusters with a minimum size · missing values with semicolon/decimal-comma CSV · 3-category Level-1
predictor · ICC ≈ 0 · invalid specification (clean message) · non-binary outcome refused for logistic GLMM · R timeout enforced ·
unknown R script refused · two-level model with within-varying between-only indicators (lavaan error explained).

## Security tests
Model-syntax validator rejects function calls (`system()`, `exp()`), strings, backticks, assignments and unknown variables (7 cases).
MCP: fit tools absent unless enabled; path traversal and malformed IDs refused (4 cases); audit log contains tool names but not
submitted content; results returned without raw data. AI: no API key appears in exports; facts carry stable IDs; numbers not present in the
verified results are flagged.

## End-to-end browser tests
* Studio (`tests/e2e_streamlit.py`): example data → two-level SEM (admissible) → two-factor CFA → composite + recode → HLM from the saved
  Part C specification with Satterthwaite tests (N = 1,860) → logistic GLMM → Word report and project JSON downloads; no exceptions.
* Lite browser edition v1.3.0: full HLM workflow with Level-1 and Level-2 files, 11 result tabs and 5 downloads.

## Not validated
Publication-grade validation requires independent methodological review. AI provider calls were tested with mocked SDKs only (no keys
were available); the Docker image was not built in the development environment (see DEPLOYMENT.md).

Sahya FinServ, the classroom study and Kerala Schools are validation datasets (`tests/fixtures/validation/`); they are no longer offered as examples in the software.
