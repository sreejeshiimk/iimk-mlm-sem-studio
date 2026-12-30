# Benchmark: IIMK MLM Engine v1.2.1 vs lme4

Reference: R version 4.3.3 (2024-02-29), lme4 1.1.35.1, lmerTest 3.1.3. Same exported design matrices; REML estimates; ML for deviance tests.
Tolerances: coefficients rel 0.001, SEs rel 0.002, variance components rel 0.002, REML log-likelihood abs 0.01, deviance χ² abs 0.05.

**Result: 146 of 146 comparisons within tolerance; 0 failures.**

| Data | Model | Quantity | Engine | lme4 | Difference | OK |
|---|---|---|---:|---:|---:|:-:|
| classroom | M0 | b[Intercept] | 72.4996 | 72.4996 | 7.72e-10 | ✓ |
| classroom | M0 | se[Intercept] | 0.391417 | 0.39142 | 6.39e-06 | ✓ |
| classroom | M0 | tau[Intercept] | 14.3896 | 14.3898 | 1.36e-05 | ✓ |
| classroom | M0 | sigma2 | 22.1551 | 22.1551 | 5.40e-07 | ✓ |
| classroom | M0 | logLik (REML) | -7393.91 | -7393.91 | 4.21e-09 | ✓ |
| classroom | M1 | b[Intercept] | 72.4985 | 72.4985 | 7.72e-10 | ✓ |
| classroom | M1 | se[Intercept] | 0.391396 | 0.391393 | 8.54e-06 | ✓ |
| classroom | M1 | b[Motivation_cwc] | 1.44444 | 1.44444 | 1.69e-15 | ✓ |
| classroom | M1 | se[Motivation_cwc] | 0.0513423 | 0.0513423 | 3.61e-07 | ✓ |
| classroom | M1 | tau[Intercept] | 14.6224 | 14.6222 | 1.79e-05 | ✓ |
| classroom | M1 | sigma2 | 16.5679 | 16.5679 | 7.21e-07 | ✓ |
| classroom | M1 | logLik (REML) | -7054.86 | -7054.86 | 7.28e-09 | ✓ |
| classroom | M2 | b[Intercept] | 75.1687 | 75.1687 | 1.45e-09 | ✓ |
| classroom | M2 | se[Intercept] | 0.406803 | 0.406815 | 2.90e-05 | ✓ |
| classroom | M2 | b[Motivation_cwc] | 1.44444 | 1.44444 | 1.54e-15 | ✓ |
| classroom | M2 | se[Motivation_cwc] | 0.0513401 | 0.0513401 | 1.20e-06 | ✓ |
| classroom | M2 | b[Motivation_gm] | 0.249995 | 0.249995 | 3.75e-07 | ✓ |
| classroom | M2 | se[Motivation_gm] | 0.410406 | 0.410418 | 2.91e-05 | ✓ |
| classroom | M2 | b[Teaching_Style_Lecture] | -5.33805 | -5.33805 | 5.82e-08 | ✓ |
| classroom | M2 | se[Teaching_Style_Lecture] | 0.575507 | 0.575524 | 2.90e-05 | ✓ |
| classroom | M2 | tau[Intercept] | 7.58429 | 7.58477 | 6.36e-05 | ✓ |
| classroom | M2 | sigma2 | 16.5665 | 16.5664 | 2.40e-06 | ✓ |
| classroom | M2 | logLik (REML) | -7022.92 | -7022.92 | 8.55e-08 | ✓ |
| classroom | M3 | b[Intercept] | 75.1298 | 75.1298 | 7.41e-08 | ✓ |
| classroom | M3 | se[Intercept] | 0.406548 | 0.406557 | 2.24e-05 | ✓ |
| classroom | M3 | b[Motivation_cwc] | 1.42471 | 1.42471 | 5.22e-08 | ✓ |
| classroom | M3 | se[Motivation_cwc] | 0.0753519 | 0.0753521 | 3.77e-06 | ✓ |
| classroom | M3 | b[Motivation_gm] | 0.256394 | 0.256393 | 3.25e-06 | ✓ |
| classroom | M3 | se[Motivation_gm] | 0.4099 | 0.40991 | 2.27e-05 | ✓ |
| classroom | M3 | b[Teaching_Style_Lecture] | -5.26097 | -5.26098 | 2.18e-06 | ✓ |
| classroom | M3 | se[Teaching_Style_Lecture] | 0.574754 | 0.574767 | 2.26e-05 | ✓ |
| classroom | M3 | tau[Intercept] | 7.61878 | 7.61915 | 4.84e-05 | ✓ |
| classroom | M3 | tau[Motivation_cwc] | 0.304537 | 0.304542 | 1.56e-05 | ✓ |
| classroom | M3 | sigma2 | 15.7516 | 15.7516 | 2.28e-06 | ✓ |
| classroom | M3 | logLik (REML) | -7002.4 | -7002.4 | 5.69e-08 | ✓ |
| classroom | M4 | b[Intercept] | 75.1685 | 75.1685 | 3.97e-11 | ✓ |
| classroom | M4 | se[Intercept] | 0.406798 | 0.406797 | 5.00e-07 | ✓ |
| classroom | M4 | b[Motivation_cwc] | 1.62161 | 1.62161 | 1.74e-08 | ✓ |
| classroom | M4 | se[Motivation_cwc] | 0.103669 | 0.103669 | 1.51e-06 | ✓ |
| classroom | M4 | b[Motivation_gm] | 0.25819 | 0.25819 | 3.68e-07 | ✓ |
| classroom | M4 | se[Motivation_gm] | 0.409815 | 0.409815 | 4.71e-07 | ✓ |
| classroom | M4 | b[Teaching_Style_Lecture] | -5.33839 | -5.33839 | 9.68e-10 | ✓ |
| classroom | M4 | se[Teaching_Style_Lecture] | 0.57549 | 0.575489 | 4.99e-07 | ✓ |
| classroom | M4 | b[Motivation_cwc_x_Teaching_Style_Lecture] | -0.39239 | -0.39239 | 1.08e-07 | ✓ |
| classroom | M4 | se[Motivation_cwc_x_Teaching_Style_Lecture] | 0.146672 | 0.146673 | 1.51e-06 | ✓ |
| classroom | M4 | tau[Intercept] | 7.61813 | 7.61812 | 1.08e-06 | ✓ |
| classroom | M4 | tau[Motivation_cwc] | 0.275304 | 0.275306 | 5.86e-06 | ✓ |
| classroom | M4 | sigma2 | 15.7466 | 15.7466 | 8.84e-08 | ✓ |
| classroom | M4 | logLik (REML) | -6999.9 | -6999.9 | 2.55e-10 | ✓ |
| classroom | M1 | ML deviance χ² vs M0 | 682.188 | 682.188 | 1.40e-08 | ✓ |
| classroom | M2 | ML deviance χ² vs M1 | 63.7567 | 63.7567 | 2.97e-08 | ✓ |
| classroom | M4 | ML deviance χ² vs M3 | 7.07921 | 7.07921 | 9.64e-08 | ✓ |
| sahya | M0 | b[Intercept] | 91.6733 | 91.6733 | 4.12e-09 | ✓ |
| sahya | M0 | se[Intercept] | 0.754455 | 0.754454 | 1.73e-06 | ✓ |
| sahya | M0 | tau[Intercept] | 58.9257 | 58.9255 | 4.03e-06 | ✓ |
| sahya | M0 | sigma2 | 136.084 | 136.084 | 2.36e-07 | ✓ |
| sahya | M0 | logLik (REML) | -7328.33 | -7328.33 | 3.76e-10 | ✓ |
| sahya | M1 | b[Intercept] | 91.5746 | 91.5746 | 1.25e-08 | ✓ |
| sahya | M1 | se[Intercept] | 0.779441 | 0.779438 | 4.32e-06 | ✓ |
| sahya | M1 | b[Self_Efficacy_cwc] | 4.32915 | 4.32915 | 9.88e-09 | ✓ |
| sahya | M1 | se[Self_Efficacy_cwc] | 0.25402 | 0.254021 | 3.23e-07 | ✓ |
| sahya | M1 | b[Tenure_Months_gmc] | 0.0461995 | 0.0461995 | 6.19e-09 | ✓ |
| sahya | M1 | se[Tenure_Months_gmc] | 0.00940291 | 0.00940291 | 2.80e-07 | ✓ |
| sahya | M1 | b[Training_Hours_gmc] | 0.0832122 | 0.0832123 | 2.00e-06 | ✓ |
| sahya | M1 | se[Training_Hours_gmc] | 0.0325007 | 0.0325008 | 2.48e-07 | ✓ |
| sahya | M1 | b[Gender_Female] | 0.208802 | 0.208801 | 2.67e-06 | ✓ |
| sahya | M1 | se[Gender_Female] | 0.516757 | 0.516758 | 2.82e-07 | ✓ |
| sahya | M1 | tau[Intercept] | 59.0589 | 59.0583 | 1.08e-05 | ✓ |
| sahya | M1 | sigma2 | 114.484 | 114.484 | 6.47e-07 | ✓ |
| sahya | M1 | logLik (REML) | -7181.22 | -7181.22 | 2.76e-09 | ✓ |
| sahya | M2 | b[Intercept] | 87.994 | 87.994 | 9.48e-09 | ✓ |
| sahya | M2 | se[Intercept] | 0.933742 | 0.933746 | 3.84e-06 | ✓ |
| sahya | M2 | b[Self_Efficacy_cwc] | 4.33314 | 4.33314 | 5.44e-10 | ✓ |
| sahya | M2 | se[Self_Efficacy_cwc] | 0.253879 | 0.253879 | 2.67e-07 | ✓ |
| sahya | M2 | b[Tenure_Months_gmc] | 0.046043 | 0.046043 | 3.91e-08 | ✓ |
| sahya | M2 | se[Tenure_Months_gmc] | 0.00935843 | 0.00935843 | 1.95e-07 | ✓ |
| sahya | M2 | b[Training_Hours_gmc] | 0.0687246 | 0.0687246 | 2.88e-07 | ✓ |
| sahya | M2 | se[Training_Hours_gmc] | 0.032491 | 0.032491 | 2.05e-07 | ✓ |
| sahya | M2 | b[Gender_Female] | 0.227009 | 0.227009 | 1.42e-06 | ✓ |
| sahya | M2 | se[Gender_Female] | 0.514389 | 0.514389 | 1.98e-07 | ✓ |
| sahya | M2 | b[Self_Efficacy_gm] | 4.3892 | 4.3892 | 8.14e-09 | ✓ |
| sahya | M2 | se[Self_Efficacy_gm] | 1.27432 | 1.27432 | 4.06e-06 | ✓ |
| sahya | M2 | b[Manager_Style_Coaching] | 5.98717 | 5.98717 | 5.69e-08 | ✓ |
| sahya | M2 | se[Manager_Style_Coaching] | 1.07451 | 1.07452 | 4.04e-06 | ✓ |
| sahya | M2 | b[Location_Rural] | -1.6915 | -1.6915 | 1.14e-08 | ✓ |
| sahya | M2 | se[Location_Rural] | 1.39652 | 1.39652 | 4.06e-06 | ✓ |
| sahya | M2 | b[Location_Urban] | 3.63069 | 3.63069 | 3.24e-07 | ✓ |
| sahya | M2 | se[Location_Urban] | 1.24756 | 1.24757 | 4.14e-06 | ✓ |
| sahya | M2 | b[Market_Potential_c] | 1.71635 | 1.71635 | 3.18e-07 | ✓ |
| sahya | M2 | se[Market_Potential_c] | 0.333335 | 0.333336 | 4.15e-06 | ✓ |
| sahya | M2 | tau[Intercept] | 24.5213 | 24.5215 | 1.09e-05 | ✓ |
| sahya | M2 | sigma2 | 114.359 | 114.359 | 5.35e-07 | ✓ |
| sahya | M2 | logLik (REML) | -7130.41 | -7130.41 | 2.02e-09 | ✓ |
| sahya | M3 | b[Intercept] | 88.3815 | 88.3815 | 1.73e-08 | ✓ |
| sahya | M3 | se[Intercept] | 0.92693 | 0.926936 | 6.21e-06 | ✓ |
| sahya | M3 | b[Self_Efficacy_cwc] | 4.22053 | 4.22053 | 2.50e-07 | ✓ |
| sahya | M3 | se[Self_Efficacy_cwc] | 0.290726 | 0.290727 | 2.52e-06 | ✓ |
| sahya | M3 | b[Tenure_Months_gmc] | 0.0457828 | 0.0457828 | 1.81e-07 | ✓ |
| sahya | M3 | se[Tenure_Months_gmc] | 0.0093206 | 0.00932059 | 3.75e-07 | ✓ |
| sahya | M3 | b[Training_Hours_gmc] | 0.0705999 | 0.0705999 | 3.94e-07 | ✓ |
| sahya | M3 | se[Training_Hours_gmc] | 0.0324176 | 0.0324176 | 3.60e-07 | ✓ |
| sahya | M3 | b[Gender_Female] | 0.203655 | 0.203655 | 2.45e-06 | ✓ |
| sahya | M3 | se[Gender_Female] | 0.512919 | 0.512918 | 3.19e-07 | ✓ |
| sahya | M3 | b[Self_Efficacy_gm] | 4.70831 | 4.70831 | 6.34e-08 | ✓ |
| sahya | M3 | se[Self_Efficacy_gm] | 1.2601 | 1.26011 | 6.59e-06 | ✓ |
| sahya | M3 | b[Manager_Style_Coaching] | 5.21828 | 5.21828 | 1.64e-07 | ✓ |
| sahya | M3 | se[Manager_Style_Coaching] | 1.06195 | 1.06195 | 6.57e-06 | ✓ |
| sahya | M3 | b[Location_Rural] | -1.58391 | -1.58391 | 1.50e-07 | ✓ |
| sahya | M3 | se[Location_Rural] | 1.38067 | 1.38068 | 6.59e-06 | ✓ |
| sahya | M3 | b[Location_Urban] | 3.48206 | 3.48206 | 4.51e-07 | ✓ |
| sahya | M3 | se[Location_Urban] | 1.23166 | 1.23166 | 6.75e-06 | ✓ |
| sahya | M3 | b[Market_Potential_c] | 1.70884 | 1.70885 | 5.29e-07 | ✓ |
| sahya | M3 | se[Market_Potential_c] | 0.32897 | 0.328972 | 6.77e-06 | ✓ |
| sahya | M3 | tau[Intercept] | 24.8306 | 24.831 | 1.74e-05 | ✓ |
| sahya | M3 | tau[Self_Efficacy_cwc] | 2.28728 | 2.28734 | 2.39e-05 | ✓ |
| sahya | M3 | sigma2 | 112.051 | 112.051 | 1.26e-06 | ✓ |
| sahya | M3 | logLik (REML) | -7126.8 | -7126.8 | 6.36e-09 | ✓ |
| sahya | M4 | b[Intercept] | 87.9818 | 87.9818 | 9.42e-09 | ✓ |
| sahya | M4 | se[Intercept] | 0.929445 | 0.92944 | 5.60e-06 | ✓ |
| sahya | M4 | b[Self_Efficacy_cwc] | 3.05788 | 3.05788 | 4.14e-07 | ✓ |
| sahya | M4 | se[Self_Efficacy_cwc] | 0.366771 | 0.366768 | 9.99e-06 | ✓ |
| sahya | M4 | b[Tenure_Months_gmc] | 0.0454764 | 0.0454764 | 9.53e-07 | ✓ |
| sahya | M4 | se[Tenure_Months_gmc] | 0.00928639 | 0.00928639 | 3.73e-07 | ✓ |
| sahya | M4 | b[Training_Hours_gmc] | 0.0730049 | 0.0730051 | 2.32e-06 | ✓ |
| sahya | M4 | se[Training_Hours_gmc] | 0.0322634 | 0.0322634 | 2.41e-07 | ✓ |
| sahya | M4 | b[Gender_Female] | 0.262739 | 0.262739 | 7.72e-07 | ✓ |
| sahya | M4 | se[Gender_Female] | 0.510229 | 0.510229 | 5.29e-08 | ✓ |
| sahya | M4 | b[Self_Efficacy_gm] | 4.69467 | 4.6947 | 5.66e-06 | ✓ |
| sahya | M4 | se[Self_Efficacy_gm] | 1.25738 | 1.25737 | 7.32e-06 | ✓ |
| sahya | M4 | b[Manager_Style_Coaching] | 5.96642 | 5.96642 | 2.88e-07 | ✓ |
| sahya | M4 | se[Manager_Style_Coaching] | 1.0742 | 1.0742 | 5.20e-06 | ✓ |
| sahya | M4 | b[Location_Rural] | -1.54413 | -1.54412 | 7.99e-06 | ✓ |
| sahya | M4 | se[Location_Rural] | 1.37758 | 1.37757 | 7.37e-06 | ✓ |
| sahya | M4 | b[Location_Urban] | 3.48992 | 3.48992 | 2.58e-06 | ✓ |
| sahya | M4 | se[Location_Urban] | 1.22849 | 1.22848 | 7.84e-06 | ✓ |
| sahya | M4 | b[Market_Potential_c] | 1.7089 | 1.70889 | 1.27e-06 | ✓ |
| sahya | M4 | se[Market_Potential_c] | 0.328061 | 0.328059 | 7.97e-06 | ✓ |
| sahya | M4 | b[Self_Efficacy_cwc_x_Manager_Style_Coaching] | 2.49222 | 2.49222 | 1.27e-06 | ✓ |
| sahya | M4 | se[Self_Efficacy_cwc_x_Manager_Style_Coaching] | 0.52543 | 0.525425 | 1.02e-05 | ✓ |
| sahya | M4 | tau[Intercept] | 24.6987 | 24.6983 | 1.41e-05 | ✓ |
| sahya | M4 | tau[Self_Efficacy_cwc] | 0.643742 | 0.643585 | 2.43e-04 | ✓ |
| sahya | M4 | sigma2 | 112.207 | 112.208 | 2.27e-06 | ✓ |
| sahya | M4 | logLik (REML) | -7116.35 | -7116.35 | 2.54e-08 | ✓ |
| sahya | M1 | ML deviance χ² vs M0 | 307.155 | 307.155 | 7.43e-09 | ✓ |
| sahya | M2 | ML deviance χ² vs M1 | 94.1874 | 94.1874 | 2.03e-07 | ✓ |
| sahya | M4 | ML deviance χ² vs M3 | 20.6241 | 20.6241 | 9.16e-08 | ✓ |

## Fixed-effect p-values: engine (Wald z) vs lmerTest (Satterthwaite, Kenward–Roger), Model 4

| Data | Term | b | p (engine, z) | df Satterthwaite | p Satterthwaite | p Kenward–Roger |
|---|---|---:|---:|---:|---:|---:|
| classroom | Intercept | 75.1685 | 0 | 97.3 | 1.122e-125 | 3.167e-125 |
| classroom | Motivation_cwc | 1.6216 | 3.756e-55 | 97.3 | 2.608e-28 | 4.055e-28 |
| classroom | Motivation_gm | 0.2582 | 0.5287 | 96.9 | 0.5302 | 0.5343 |
| classroom | Teaching_Style_Lecture | -5.3384 | 1.755e-20 | 97.4 | 4.74e-15 | 4.915e-15 |
| classroom | Motivation_cwc_x_Teaching_Style_Lecture | -0.3924 | 0.007467 | 97.1 | 0.008764 | 0.008827 |
| sahya | Intercept | 87.9818 | 0 | 131.6 | 6.479e-123 | 2.363e-121 |
| sahya | Self_Efficacy_cwc | 3.0579 | 7.601e-17 | 89.8 | 8.287e-13 | 3.566e-13 |
| sahya | Tenure_Months_gmc | 0.0455 | 9.726e-07 | 1782.8 | 1.06e-06 | 1.11e-06 |
| sahya | Training_Hours_gmc | 0.0730 | 0.02365 | 1781.0 | 0.02377 | 0.02408 |
| sahya | Gender_Female | 0.2627 | 0.6066 | 1779.8 | 0.6067 | 0.6075 |
| sahya | Self_Efficacy_gm | 4.6947 | 0.0001887 | 117.8 | 0.0002921 | 0.0003289 |
| sahya | Manager_Style_Coaching | 5.9664 | 2.788e-08 | 118.1 | 1.747e-07 | 1.812e-07 |
| sahya | Location_Rural | -1.5441 | 0.2623 | 117.7 | 0.2646 | 0.2688 |
| sahya | Location_Urban | 3.4899 | 0.0045 | 112.6 | 0.005341 | 0.005809 |
| sahya | Market_Potential_c | 1.7089 | 1.898e-07 | 111.8 | 8.737e-07 | 1.126e-06 |
| sahya | Self_Efficacy_cwc_x_Manager_Style_Coaching | 2.4922 | 2.104e-06 | 86.9 | 8.182e-06 | 7.378e-06 |
