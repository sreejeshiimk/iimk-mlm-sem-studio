# OpenMx engine: verification

Generated 2026-12-30 13:34 by `tools/verify_omx.py`. Software: R version 4.3.3 (2024-02-29); OpenMx 2.21.11; lme4 1.1.35.1; lavaan 0.6.17.

## 1. Three levels, random intercepts, Level-2 and Level-3 predictors (simulated)

N = 2,400 / 200 / 40; 2 s. lme4 formula: `y ~ 1 + x + z + w + (1 | cls) + (1 | school)`

| Parameter | OpenMx | lme4 | Difference |
|---|---:|---:|---:|
| Intercept | 1.914430 | 1.914430 | 7.1e-09 |
| x | 0.644029 | 0.644029 | 2.2e-08 |
| z | 0.278089 | 0.278089 | 1.7e-08 |
| w | 0.307059 | 0.307059 | 3.1e-08 |
| Residual variance | 2.436924 | 2.436924 | 4.1e-08 |
| Var((Intercept) | cls) | 0.495298 | 0.495298 | 3.4e-08 |
| Var((Intercept) | school) | 0.502658 | 0.502658 | 1.8e-07 |
| -2 log-likelihood | 9256.738470 | 9256.738470 | 9.1e-12 |

Largest difference: **1.8e-07**.

## 2. Kerala Schools: three levels, random slope, cross-level moderation

N = 7,022 / 300 / 64; 45 s. lme4 formula: `Achievement ~ 1 + Hours_cwc + SES + Support_c + Hours_cwc:Support_c + Resources_c + (1 + Hours_cwc | Class_ID) + (1 | School_ID)`

| Parameter | OpenMx | lme4 | Difference |
|---|---:|---:|---:|
| Intercept | 52.273825 | 52.273820 | 5.2e-06 |
| Hours_cwc | 0.783802 | 0.783802 | 1.7e-07 |
| SES | 1.628788 | 1.628789 | 5.4e-07 |
| Support_c | 1.076016 | 1.076018 | 2.1e-06 |
| Hours_cwc:Support_c | 0.294578 | 0.294578 | 2.3e-07 |
| Resources_c | 0.863566 | 0.863582 | 1.6e-05 |
| Residual variance | 39.201042 | 39.201043 | 4.6e-07 |
| Var((Intercept) | Class_ID) | 9.854070 | 9.854087 | 1.7e-05 |
| Var(Hours_cwc | Class_ID) | 0.027444 | 0.027444 | 2.1e-07 |
| Cov((Intercept), Hours_cwc | Class_ID) | 0.078561 | 0.078561 | 9.8e-08 |
| Var((Intercept) | School_ID) | 15.542999 | 15.543106 | 1.1e-04 |
| -2 log-likelihood | 46418.962691 | 46418.962691 | 2.7e-09 |

Largest difference: **1.1e-04**.

### Recovery of the generating values (model 2)

| Effect | True | Estimate (SE) |
|---|---:|---:|
| Study hours (within classroom) | 0.8 | 0.784 (0.031) |
| SES | 1.5 | 1.629 (0.076) |
| Teacher support × study hours (cross-level) | 0.25 | 0.295 (0.037) |
| School resources | 1.2 | 0.864 (0.368) |

Model 2 omits engagement, so the teacher-support effect on the intercept also carries its indirect effect through engagement; the SES estimate absorbs the small SES–resources correlation. Random effects are single draws, so sample values differ from population values.

## 3. Latent factor with random intercepts (OpenMx) = equivalent two-level SEM (lavaan)

Sahya FinServ: self-efficacy factor (4 items) with a branch-level random intercept, predicting target achievement (with its own random intercept). The lavaan model has equal loadings and slopes at both levels and zero between-level item residuals, which is the same model.

| Quantity | OpenMx | lavaan | Difference |
|---|---:|---:|---:|
| −2 log-likelihood | 26719.29919 | 26719.29919 | 2.2e-08 |
| Slope Target ← SE | 0.56031 | 0.56031 | 6.1e-07 |
| Loading SE2 | 1.03610 | 1.03610 | 2.2e-07 |
| Loading SE4r | 1.01360 | 1.01360 | 8.3e-07 |
| Within factor variance | 0.77532 | 0.77532 | 8.0e-07 |
| Between factor variance | 0.11017 | 0.11017 | 1.1e-06 |

## 4. Run times observed (2 CPU cores)

| Model (Kerala Schools, ≈ 7,000 students) | Time |
|---|---|
| Three levels, random intercepts only | 2–5 s |
| Three levels, random slope + cross-level moderation | ≈ 40 s |
| Three-level SEM, engagement factor with random intercepts at Levels 2 and 3 | ≈ 50 s |
| Two levels, engagement factor + random slope | ≈ 12 min (measured while sharing the CPUs with another job) |
| Three levels, engagement factor + random slope | not finished after 13 min (stopped) |
