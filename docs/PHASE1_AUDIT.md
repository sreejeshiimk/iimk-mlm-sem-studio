# Phase 1 — Architecture audit and migration plan

**Project:** IIM Kozhikode MLM Engine → research-grade HLM / CFA / SEM / MSEM platform
**Audited version:** v1.2.1 (checkpoint tag `v1.2.1-checkpoint`, commit `4d701c2`)
**Date:** 17 December 2026 · **Status:** awaiting approval of the decisions in §8 before any product code changes

---

## 1. What was inspected, and what is missing

| Inspected | Location in checkpoint |
|---|---|
| Browser app v1.2.0 (as received) and v1.2.1 (as delivered) | `legacy_web/` |
| Python statistical engine (core, web API, interpret, journal, report, figures) | `mlm_engine/` |
| Teaching datasets (classroom; Sahya FinServ) and model specifications | `sample_data/` |
| Deployed static site (cases, PDFs) | `site/` |
| Edge-case battery from the v1.2.1 audit | `tests/legacy_battery.py` |

**Not available in this workspace:** the Streamlit version (`app.py`), its launchers, `Dockerfile`, `requirements.txt` and any tests from the original v1.0 project. These were produced in an earlier session and are not on this machine or in your Downloads folder. **The brief asks to preserve the Streamlit entry point, so this repository is needed before Phase 2** (see §8, decision 1).

## 2. Current architecture

```
Browser (static, e.g. Cloudflare Pages)
 └─ index.html  ── UI: 5 pages (Data, Prepare, Model, Results, Report), ~740 lines JS
     └─ Web Worker ── Pyodide 0.29.5 (CPython 3.13 in WebAssembly, from jsDelivr CDN)
         └─ mlm_engine (Python, ~3,950 lines)
             ├─ core.py       model preparation, fitting (statsmodels MixedLM), tests, diagnostics
             ├─ web.py        JSON API used by the UI; data loading; scales; validation
             ├─ interpret.py  deterministic plain-language interpretations
             ├─ journal.py    APA-style write-up
             ├─ report.py     Word / PDF / Excel export
             └─ figures.py    matplotlib figures
```

Strengths worth preserving: no server, no data leaves the browser; deterministic interpretations (no AI); a single specification object drives the whole run; one common analytic sample across models; reproducible spec save/load; APA reports.

## 3. Current functionality (verified by running it)

* **Data:** CSV/TSV/Excel (sheet choice at both levels), separate Level-2 file merged on a key, variable profile, missing-data summary.
* **Preparation:** scales with reverse coding, minimum-items rule, Cronbach's α, item–total r, α-if-deleted; transformations.
* **Model:** two-level linear mixed models; CWC/GMC/none centring; group means (within/between decomposition); aggregated Level-2 variables with r<sub>wg(J)</sub>, AD, ICC(1), ICC(2); categorical predictors with chosen reference; random slopes (unstructured or diagonal); cross-level interactions; hypotheses with one/two-tailed tests.
* **Estimation:** REML for reporting, ML for fixed-effect deviance tests; four optimisers with best-likelihood selection; 50:50 χ² mixture test for variance components; cluster-bootstrap CI for ICC; Nakagawa–Schielzeth R² with Johnson's random-slope extension; contextual effects; simple slopes and Johnson–Neyman; residual and random-effect diagnostics; leave-one-cluster-out influence.
* **Safeguards present:** refuses outcomes with < 3 distinct values; warns with few clusters; flags singular fits; validates hypotheses (v1.2.1).
* **Output:** results UI, APA Word/PDF, Excel tables, figures, saved specification JSON.

## 4. Benchmark against lme4 (new in this audit)

Reference: R 4.3.3, lme4 1.1-35.1, lmerTest; identical exported design matrices; both teaching datasets, models M0–M4 (`tests/benchmarks/`, report in `benchmark_report.md`).

| Quantity | Result |
|---|---|
| Fixed-effect coefficients | all match (relative difference < 10⁻³) |
| Variance components τ₀₀, τ₁₁, σ² | all match |
| REML log-likelihood | all match (< 0.01) |
| ML deviance tests between models | all match |
| **Fixed-effect standard errors** | **match in random-intercept models; differ in random-slope models (up to 9%)** — see defect D1 |
| p-values | engine uses Wald *z*; lmerTest uses Satterthwaite/Kenward–Roger *t* — see D2 |

## 5. Defects and gaps

Severity: **High** = can change a substantive conclusion; **Medium** = misreports precision or misses a needed safeguard; **Low** = presentation.

| ID | Severity | Finding | Evidence | Proposed fix (phase) |
|---|---|---|---|---|
| **D1** | High | In models with random slopes, fixed-effect SEs come from statsmodels' joint information matrix and are **inflated by up to 9%** (Sahya M3, manager style: 1.156 vs 1.062). Recomputing (X′V⁻¹X)⁻¹ from the engine's *own* variance estimates reproduces lme4 to 4 decimals. CIs, *z* and *p* for these terms are too conservative. | `tests/benchmarks/benchmark_report.md`; gate `test_benchmark_lme4.py` fails | Compute the fixed-effect covariance as the GLS (X′V⁻¹X)⁻¹ at the REML estimates (as lme4 does). Changes reported SEs → **needs your approval** (Phase 3). |
| D2 | Medium | Fixed-effect tests are Wald *z* with no degrees-of-freedom method. Anti-conservative with few clusters (e.g. *df* ≈ 87–118 here, far lower with J = 15). | Same report, p-value table | Offer Satterthwaite and Kenward–Roger through the R adapter; state the df method in every table (Phase 3). |
| D3 | Medium | No provenance fingerprint: reports record software versions and seed, but not a data hash, spec hash or preprocessing log. | Report text check | Evidence layer (Phase 2). |
| D4 | Medium | Missing data: complete-case only (correctly reported, but no ML/MI alternative). | Code read | MI via `mice`/`mitml` with clustering respected; FIML in lavaan for SEM (Phases 2, 4). |
| D5 | Medium | Measurement: α only. No CFA, ω, AVE, HTMT, invariance, multilevel CFA. | Code read | Phase 4–5 via lavaan/semTools. |
| D6 | Medium | Only Gaussian two-level nested models. Binary/count outcomes are refused (correct), but not supported; no 3-level, crossed or growth designs. | Validation message | GLMM via lme4/glmmTMB (Phase 3 extension), after capability tests. |
| D7 | Low | Original data are mutated in session (scales/transforms add columns) with no immutable copy or change log. | `web.py` state | Data layer with immutable original + versioned derived datasets (Phase 2). |
| D8 | Low | No dependency lock; runtime depends on a CDN at a fixed Pyodide version. | Build files | Lock files; optional self-hosting (Phase 7). |

Defects already fixed in v1.2.1 (null-model-only crash, Cloudflare runtime probe, silent hypothesis re-mapping, Level-2 sheet selection, plurals, etc.) are listed in `CHANGES_v1.2.1.md`.

## 6. Engine capabilities verified in this environment

| Capability | Engine | Version verified | Status |
|---|---|---|---|
| Gaussian 2-level LMM, REML/ML | statsmodels MixedLM | 0.14.4 | in use; matches lme4 except D1 |
| Gaussian LMM incl. 3-level, crossed; Satterthwaite / KR | lme4 + lmerTest + pbkrtest | 1.1-35.1 | installed and run |
| GLMM binary/count (Laplace/AGQ); zero-inflation, NB | lme4 `glmer`; glmmTMB | 1.1-35.1; 1.1.8 | installable (apt); not yet tested |
| CFA/SEM ML, MLR, ordinal WLSMV; FIML | lavaan | 0.6-17 | installed |
| Two-level CFA/SEM (continuous indicators) | lavaan `cluster=` | 0.6-17 | installed; ordinal two-level **not** supported by lavaan 0.6-17 |
| ω, AVE, HTMT, invariance helpers | semTools | 0.5-6 | installable (apt) |
| Multiple imputation (clustered) | mice, mitml, pan | 3.16.0 / 0.4-5 / 1.9 | installable (apt) |
| R² / diagnostics cross-check | performance | 0.10.8 | installable (apt) |
| Streamlit | streamlit | 1.68.0 | available (pip) |
| MCP SDK | mcp | 2.3.0 | available (pip) |
| AI SDKs | anthropic 2.22.0 · openai 3.72.0 · google-genai 3.11.1 | | available (pip) |

**Not claimed:** Python-only CFA (semopy) is *not* proposed as a research engine; statsmodels' `BinomialBayesMixedGLM` is variational Bayes, not maximum likelihood, so it is *not* proposed for GLMMs.

## 7. Proposed architecture (preserve, then extend)

```
            ┌───────────────────────── Teaching "Lite" (unchanged path) ─────────────────────────┐
Browser ──▶ │ static index.html + Pyodide + mlm_engine (statsmodels)   → Cloudflare Pages        │
            └───────────────────────────────────────────────────────────────────────────────────┘

            ┌──────────────────────────── Research platform (new) ──────────────────────────────┐
Browser ──▶ │ Streamlit app (pages: Project · Data · Measurement · Model · Results · Report ·    │
            │                Settings) — teaching mode / research mode                           │
            │   domain/   typed schemas (pydantic): Dataset, VariableRoles, ModelSpec, Result     │
            │   data/     immutable original + versioned derived datasets + change log            │
            │   services/ orchestrator: validate spec → choose engine → run → canonical Result   │
            │   engines/  python_statsmodels (= today's mlm_engine core, D1 fixed)               │
            │             r_lme4 · r_glmm · r_lavaan · r_mice  ← Rscript subprocess, JSON in/out, │
            │                                                    timeout + memory limit           │
            │   reporting/ existing interpret/journal/report/figures, fed from canonical Result  │
            │   ai/        optional provider adapters, grounded on Result IDs                     │
            │   mcp/       optional, read-only by default, typed tools                            │
            └───────────────────────────────────────────────────────────────────────────────────┘
```

**Key choices and why**

1. **Keep the browser app as the teaching "Lite" edition.** It works, it is free to host, and students' data never leave their machines. Only D1 is back-ported to it.
2. **Build the research platform as a Streamlit server app with R behind it.** CFA/SEM/MSEM and GLMM need lavaan and lme4, which cannot run in today's Pyodide build. Alternatives considered: rpy2 in-process (rejected: an R crash takes down the app; hard to enforce timeouts) and webR in the browser (rejected for now: package availability and performance for lavaan/bootstraps unverified). Rscript subprocesses with a JSON contract give isolation, timeouts and memory limits.
3. **The existing `mlm_engine` becomes the `python_statsmodels` adapter**, not a rewrite. Its reporting modules are reused by mapping the canonical Result onto the structures they already consume. Every engine's output is cross-checked against the other on the benchmark suite.
4. **Hosting.** Cloudflare Pages can host only the static Lite edition. The research platform needs a container host with R: a university VM, Google Cloud Run, Render or similar, via a single Docker image (R 4.3 + Python 3.12). Streamlit Community Cloud may work via `packages.txt`, but it is unverified and resource-limited, so it is not promised.

## 8. Decisions needed before Phase 2

1. **Streamlit source.** Please upload the original project zip (`IIMK_MLM_Engine_v1.0.zip` or later) so the existing Streamlit entry point and interfaces can be preserved. Without it, Phase 2 would build the Streamlit app fresh on top of `mlm_engine` (documented as a migration, not a silent replacement).
2. **Architecture.** Approve §7: Lite browser edition kept, plus a server-side Streamlit + R research platform.
3. **D1 fix.** Approve changing reported fixed-effect SEs in random-slope models to the GLS covariance (matches lme4). It alters printed SEs/p-values for M3/M4-type models; coefficients are unchanged. The teaching materials quote only M4 SEs, which change by < 0.1% after rounding.
4. **Hosting target** for the research platform (IIMK VM, cloud container service, or local-only for now).

## 9. Phase plan

| Phase | Scope | Exit criteria (verified, not described) |
|---|---|---|
| 2 Foundation | repo layout; pydantic schemas; immutable data + change log; orchestrator; R subprocess runner with timeouts; provenance (data/spec hashes); lock files | unit tests; regression gate green; runner kills a runaway R job |
| 3 HLM | D1 fix; Satterthwaite/KR via R; model builder allowing theory-driven order; comparisons only on identical samples; GLMM (binary/count) after capability tests | lme4 benchmark gate green (all quantities); GLMM benchmarks vs glmer |
| 4 CFA/SEM | measurement-model builder → validated lavaan syntax; ML/MLR/WLSMV; fit with robust/standard distinguished; α, ω, AVE, HTMT; invariance; residuals/MI as diagnostics only | benchmarks vs direct lavaan scripts; HolzingerSwineford1939 reference |
| 5 MSEM | two-level CFA/SEM (continuous); within/between/contextual; supported indirect effects; unsupported designs blocked with reasons | benchmarks vs lavaan; identification failures surfaced |
| 6 AI + MCP | provider adapters (configurable model names); consent and transmission preview; result-ID grounding with numeric verification; prompt library; MCP tools read-only by default; redacted audit log | tests: keys absent from logs; ungrounded numbers rejected; unauthorised MCP calls denied; app works with AI off |
| 7 UI, reporting, deployment | full Streamlit workflow, teaching/research modes, exports incl. R/Python syntax; Dockerfile; health check | end-to-end browser tests; container smoke test |
| 8 Release | full test + benchmark run; limitations; user manual; release notes | all gates green; known limitations documented |

This is a multi-session programme. Each phase ends with a list of modified files, dependencies added, tests run with results, remaining limitations and the next action.

## 10. How to reproduce this audit

```bash
git checkout v1.2.1-checkpoint
pip install pytest statsmodels==0.14.4 pandas scipy matplotlib python-docx openpyxl
sudo apt-get install r-base-core r-cran-lme4 r-cran-lmertest r-cran-pbkrtest r-cran-jsonlite
python -m pytest -q tests/          # regression gate passes; lme4 gate fails on D1 (expected)
```
