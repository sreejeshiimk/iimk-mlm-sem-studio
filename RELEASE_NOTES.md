# Release notes

## v2.3.0 — moderated multilevel mediation, assumption checks, publication-ready reports (30 December 2026)
* Two-level SEM: moderated mediation (index of moderated mediation, conditional indirect effects with labels), totals and contrasts of
  parallel indirect effects, Monte Carlo CIs that are identical in the Studio and on the website.
* Every two-level SEM now runs data screening and assumption checks (14 checks with criteria) and a measurement-model step first.
* Hypotheses linked to parameters; publication-ready APA 7 report in both editions (Word / HTML-PDF).
* Data tools: centring over clusters, product terms.
* Konkan Fresh is the software's example case (Studio Home, Multilevel SEM, CFA preset, Advanced page; website Data and Model pages, Cases,
  Check calculations). Sahya FinServ, the classroom study and Kerala Schools were removed from the software and kept as validation data.

## v2.2.0 — advanced multilevel models in the Studio (30 December 2026)
* New page **Advanced: 3 levels & random slopes** (OpenMx, maximum likelihood): three-level models; random intercepts at Levels 2 and 3;
  random slopes of observed predictors at either level; Level-2 and Level-3 predictors of random intercepts and slopes (cross-level
  moderation); latent factors (3+ items) with random intercepts; residual covariances; ICCs per level from intercept-only models and the
  proportion of variance explained; model equations; reproducible OpenMx script; Word-report section.
* Observed predictors are conditioned on (as in lme4), so likelihoods are directly comparable: every observed-variable model is refitted in
  lme4 and both sets of estimates are shown side by side.
* Long analyses run in the background (IIMK_OMX_TIMEOUT, default 60 min; IIMK_JOB_WORKERS, default 2).
* New teaching dataset: Kerala Schools Learning Study (three levels, simulated with documented generating values).
* Fixed: a single warning from R was shown one character per line on result pages.
* Tests: 43 automated (6 new for OpenMx); smoke test includes a three-level model checked against lme4.

## v2.1.0 — integrated website (17 December 2026)
* One website with a home page, multilevel regression (HLM) and a new **Multilevel SEM & CFA** page that runs lavaan and semTools in the
  browser through webR (R compiled to WebAssembly). Two-level CFA/SEM, equal loadings across levels, zero between-level residuals with reasons,
  contextual effects, multilevel mediation, CFA reliability/validity/HTMT, measurement invariance, path diagrams, written interpretation,
  HTML/PDF report, Excel tables, R script, JSON export.
* The browser runs the same R scripts as the Studio; the model builder and syntax checker are ports tested for identical output (27 checks).
* Built-in "Check calculations" page compares four reference analyses with server results.
* Multilevel SEM extension (Part E) added to the Sahya FinServ case.

## v2.0.0 — IIMK MLM & SEM Studio (17 December 2026)
New Streamlit platform with Python and R engines.
* Data layer: immutable original, versioned datasets with SHA-256, logged and reversible transformations, Level-2 merge, hierarchy and quality checks; SPSS/Stata import.
* CFA (lavaan): builder and validated syntax; ML/MLR/WLSMV; FIML; ω, α, AVE, HTMT, factor correlations; invariance sequence; diagnostics.
* HLM: full engine workflow, plus Satterthwaite/Kenward–Roger tests (lmerTest); GLMM for binary and count outcomes (lme4).
* Two-level SEM (lavaan): two-level builder, equal loadings across levels, zero-residual constraints, contextual and indirect effects, level-specific fit; Sahya teaching model.
* Results registry with provenance; project JSON; combined Word report; reproducible R scripts.
* Optional AI (OpenAI, Anthropic, Gemini) grounded on result IDs with number verification; optional read-only MCP server.
* Tests: 33 automated (benchmarks vs lme4/lavaan, regression, security, AI/MCP) + browser end-to-end tests. Docker recipe and OS launchers.

## v1.3.0 — browser engine (Lite)
* Fixed D1: fixed-effect SEs in random-slope models now match lme4 (146/146 benchmark quantities).

## v1.2.1 — browser engine
* Fixed: null-model-only crash; Cloudflare runtime probe; silent re-pointing of hypotheses; Level-2 sheet selection; Excel header trimming; plurals; wording.
