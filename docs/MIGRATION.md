# Migration notes and rollback

* **Source of record.** The uploaded `IIMK_MLM_Engine (2).html` (v1.2.0) is preserved unchanged in `legacy_web/`. Its embedded Python engine is
  `mlm_engine/` in this repository. The Streamlit version from the original project was not available; the studio's Streamlit app is therefore
  new, built *on top of* the unchanged engine interfaces (`mlm_engine.web` functions and result blocks), not a replacement of them.
* **Statistical change (approved): D1.** Fixed-effect standard errors in random-slope models now use the GLS covariance (X′V⁻¹X)⁻¹ (matches lme4).
  This changes printed SEs, z, p and CIs for random-slope models; coefficients, variance components, likelihoods and deviance tests are unchanged.
  Teaching materials: the interpretation deck quotes only M4 standard errors, which change by < 0.1% after rounding.
* **Saved specifications** from the browser edition (`mlm_model_spec.json`) load unchanged in the studio's HLM page.
* **Session isolation.** `mlm_engine.web` keeps state in a module variable; the studio swaps in each session's own state under a lock (`iimk_platform/hlm_bridge.py`).

## Rollback
```bash
git checkout v1.2.1-checkpoint     # the state before any v1.3/v2.0 change
```
The browser edition v1.2.1 is also kept as `legacy_web/IIMK_MLM_Engine_v1.2.1.html`.
