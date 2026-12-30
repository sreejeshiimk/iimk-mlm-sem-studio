"""Run the IIMK engine on the two teaching datasets and export (a) its analysis data and (b) its estimates, for an lme4 comparison."""
import sys, json
sys.path.insert(0, '/home/claude/repo')
import matplotlib; matplotlib.use('Agg')
import warnings; warnings.filterwarnings('ignore')
import mlm_engine.web as web
out = {}
def grab(tag):
    R = web.S['R']; eng = web.S['eng']
    eng.D.to_csv(f'{tag}_design.csv', index=False)
    res = {}
    for k, m in R['models'].items():
        res[k] = dict(formula=m['formula'], re_terms=m.get('re_terms'),
                      fixed={r.term: dict(b=r.b, se=r.se) for r in m['table'].itertuples()},
                      tau={a: b for a, b in m['vc']['tau'].items()}, sigma2=m['vc']['sigma2'],
                      llf_reml=m.get('llf_reml', m.get('llf')), llf_ml=m.get('llf_ml'))
    res['_comparison'] = R['comparison'].to_dict('records')
    res['_icc'] = R['null']['icc']; res['_group'] = eng.gcol; res['_y'] = eng.ycol
    out[tag] = res
# classroom
web.load_path('c.xlsx', '/home/claude/repo/tests/fixtures/validation/classroom_teaching_style.xlsx', None, 1, None)
spec = dict(group='Classroom_ID', outcome='Performance', group_label='Classroom', bootstrap=50, influence=False,
            l1=[dict(name='Motivation', center='cwc', add_group_mean=True)],
            l2=[dict(name='Teaching_Style', column='Teaching_Style', kind='categorical', reference='Discussion')],
            random_slopes=['Motivation'], cross_level=[['Motivation', 'Teaching_Style']])
web.run(json.dumps(spec), None); grab('classroom')
# sahya
X = '/home/claude/repo/tests/fixtures/validation/Sahya_FinServ_MLM_Data.xlsx'
web.load_path('x.xlsx', X, 'RM_Survey', 1, None); web.load_path('x.xlsx', X, 'Branch_Records', 2, 'Branch_ID')
web.make_scale('Self_Efficacy', ['SE1', 'SE2', 'SE3', 'SE4'], ['SE4'], 1, 7, 3, 'mean')
s = json.load(open('/home/claude/repo/tests/fixtures/validation/sahya_spec_partC.json')); s['bootstrap'] = 50; s['influence'] = False
web.run(json.dumps(s), None); grab('sahya')
json.dump(web._clean(out), open('engine_estimates.json', 'w'), indent=1, default=str)
for t in out:
    for k in ['M0','M1','M2','M3','M4']:
        if k in out[t]: print(t, k, out[t][k]['formula'], out[t][k]['re_terms'], 'llf', out[t][k]['llf_reml'], out[t][k]['llf_ml'])
