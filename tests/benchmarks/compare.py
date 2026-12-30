"""Compare IIMK engine estimates with lme4/lmerTest reference fits; writes benchmark_report.md and exits non-zero on a tolerance failure."""
import json, math, sys
E = json.load(open('engine_estimates.json')); L = json.load(open('lme4_reference.json'))
TOL = dict(b=1e-3, se=2e-3, var=2e-3, llf=1e-2)   # relative for b/se/var (abs floor 1e-4); absolute for log-likelihood
rows, fails = [], 0
def rel(a, b): return abs(a - b) / max(abs(b), 1e-4)
for tag in ('classroom', 'sahya'):
    for k in ('M0', 'M1', 'M2', 'M3', 'M4'):
        e, l = E[tag].get(k), L[tag].get(k)
        if not e or not l: continue
        lf = {('Intercept' if t == '(Intercept)' else t): v for t, v in l['fixed'].items()}
        for t, v in e['fixed'].items():
            r = lf[t]
            for q in ('b', 'se'):
                d = rel(v[q], r[q]); ok = d <= TOL[q]; fails += not ok
                rows.append((tag, k, f'{q}[{t}]', v[q], r[q], d, ok))
        # variance components
        lv = {}
        for x in l['vc']:
            v1, v2 = x['var1'], x.get('var2')
            if x.get('var1') is None or v1 == 'NA' or x['var1'] is None: key = 'sigma2'
            elif v2 in (None, 'NA'): key = 'Intercept' if v1 == '(Intercept)' else v1
            else: key = 'cov'
            lv[key] = x['vcov']
        for t, v in e['tau'].items():
            if t not in lv: continue
            d = rel(v, lv[t]); ok = d <= TOL['var']; fails += not ok
            rows.append((tag, k, f'tau[{t}]', v, lv[t], d, ok))
        d = rel(e['sigma2'], lv['sigma2']); ok = d <= TOL['var']; fails += not ok
        rows.append((tag, k, 'sigma2', e['sigma2'], lv['sigma2'], d, ok))
        d = abs(e['llf_reml'] - l['llf_reml']); ok = d <= TOL['llf']; fails += not ok
        rows.append((tag, k, 'logLik (REML)', e['llf_reml'], l['llf_reml'], d, ok))
    # ML deviance tests for fixed-effect additions
    for c in E[tag]['_comparison']:
        k = c['model']
        if c.get('test', '') and str(c.get('test')).startswith('ML') and k in L[tag]:
            prev = c['vs']; lr = 2 * (L[tag][k]['llf_ml'] - L[tag][prev]['llf_ml'])
            d = abs(c['chi2'] - lr); ok = d <= 0.05; fails += not ok
            rows.append((tag, k, f'ML deviance χ² vs {prev}', c['chi2'], lr, d, ok))
md = ['# Benchmark: IIMK MLM Engine v1.2.1 vs lme4', '',
      f"Reference: {L['versions']['R']}, lme4 {L['versions']['lme4']}, lmerTest {L['versions']['lmerTest']}. Same exported design matrices; REML estimates; ML for deviance tests.",
      f"Tolerances: coefficients rel {TOL['b']}, SEs rel {TOL['se']}, variance components rel {TOL['var']}, REML log-likelihood abs {TOL['llf']}, deviance χ² abs 0.05.", '',
      f"**Result: {len(rows) - fails} of {len(rows)} comparisons within tolerance; {fails} failures.**", '',
      '| Data | Model | Quantity | Engine | lme4 | Difference | OK |', '|---|---|---|---:|---:|---:|:-:|']
for r in rows: md.append(f'| {r[0]} | {r[1]} | {r[2]} | {r[3]:.6g} | {r[4]:.6g} | {r[5]:.2e} | {"✓" if r[6] else "✗"} |')
# inference: z vs Satterthwaite / KR
md += ['', '## Fixed-effect p-values: engine (Wald z) vs lmerTest (Satterthwaite, Kenward–Roger), Model 4', '',
       '| Data | Term | b | p (engine, z) | df Satterthwaite | p Satterthwaite | p Kenward–Roger |', '|---|---|---:|---:|---:|---:|---:|']
from scipy import stats
for tag in ('classroom', 'sahya'):
    for t, v in E[tag]['M4']['fixed'].items():
        r = L[tag]['M4']['fixed']['(Intercept)' if t == 'Intercept' else t]
        pz = 2 * stats.norm.sf(abs(v['b'] / v['se']))
        md.append(f"| {tag} | {t} | {v['b']:.4f} | {pz:.4g} | {r['df_satt']:.1f} | {r['p_satt']:.4g} | {r['p_kr']:.4g} |")
open('benchmark_report.md', 'w').write('\n'.join(md) + '\n')
print(f'{len(rows) - fails}/{len(rows)} within tolerance; failures: {fails}')
for r in rows:
    if not r[6]: print('FAIL', r)
sys.exit(1 if fails else 0)
