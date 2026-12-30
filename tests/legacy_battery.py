import sys,json,time,io,traceback,importlib
sys.path.insert(0,'/home/claude/repo')
import matplotlib; matplotlib.use('Agg')
import numpy as np, pandas as pd
import mlm_engine.web as web
def load_df(df,name='d.csv',sep=','):
    b=df.to_csv(index=False,sep=sep).encode(); open('/tmp/x','wb').write(b); return json.loads(web.load_path(name,'/tmp/x',None,1,None))
res=[]
def case(nm,df,spec,sep=','):
    t=time.time()
    try:
        load_df(df,sep=sep); e=json.loads(web.validate_json(json.dumps(spec)))
        if e: res.append((nm,'VALIDATION',e)); return
        web.run(json.dumps(spec),None); R=web.S['R']
        o=web.build_outputs('T','A','B'); json.loads(web.results())
        res.append((nm,'OK',f"{time.time()-t:.0f}s models={list(R['models'])} warn={len(R['warnings'])} sizes={ {k:len(v)//1000 for k,v in o.items()} }"))
    except Exception as ex: res.append((nm,'FAIL',traceback.format_exc()[-1500:]))
cl=pd.read_excel(''+str(__import__('pathlib').Path(__file__).resolve().parents[1]/'tests'/'fixtures'/'validation'/'classroom_teaching_style.xlsx')+'')
base=dict(group='Classroom_ID',outcome='Performance',group_label='Classroom',bootstrap=100,influence=False)
case('classroom full',cl,{**base,'l1':[{'name':'Motivation','center':'cwc','add_group_mean':True}],'l2':[{'name':'Teaching_Style','column':'Teaching_Style','kind':'categorical','reference':'Discussion'}],'random_slopes':['Motivation'],'cross_level':[['Motivation','Teaching_Style']],'influence':True})
case('numeric-coded moderator',cl,{**base,'l1':[{'name':'Motivation','center':'cwc'}],'l2':[{'name':'Style_Code','column':'Style_Code','kind':'categorical','reference':'0'}],'random_slopes':['Motivation'],'cross_level':[['Motivation','Style_Code']]})
case('null only',cl,{**base})
case('only L2',cl,{**base,'l2':[{'name':'Teaching_Style','column':'Teaching_Style','kind':'categorical','reference':'Lecture'}]})
case('gmc + diagonal',cl,{**base,'l1':[{'name':'Motivation','center':'gmc'}],'random_slopes':['Motivation'],'re_cov':'diagonal'})
case('aggregate continuous moderator',cl,{**base,'l1':[{'name':'Motivation','center':'cwc'}],'l2':[{'name':'MotAvg','source':'aggregate','column':'Motivation'}],'random_slopes':['Motivation'],'cross_level':[['Motivation','MotAvg']],
   'hypotheses':[{'id':'H1','type':'cross','predictor':'Motivation','moderator':'MotAvg','direction':'negative'}],'hyp_tails':'one'})
small=cl[cl.Classroom_ID.isin(sorted(cl.Classroom_ID.unique())[:12])]
case('J=12 small',small,{**base,'l1':[{'name':'Motivation','center':'cwc'}],'random_slopes':['Motivation']})
sg=cl.copy(); sg.loc[sg.index[:40],'Classroom_ID']=[f'S{i}' for i in range(40)]
case('singletons + min size 2',sg,{**base,'l1':[{'name':'Motivation','center':'cwc'}],'min_group_size':2})
ms=cl.copy(); ms.loc[ms.sample(200,random_state=1).index,'Motivation']=np.nan
case('missing + semicolon decimal comma',ms,{**base,'l1':[{'name':'Motivation','center':'cwc','add_group_mean':True}]},sep=';')
cat=cl.copy(); cat['Gender']=np.random.default_rng(1).choice(['F','M','X'],len(cat),p=[.48,.48,.04])
case('categorical L1 3 levels',cat,{**base,'l1':[{'name':'Motivation','center':'cwc'},{'name':'Gender','kind':'categorical','reference':'M'}],
   'hypotheses':[{'id':'H1','type':'l1','predictor':'Gender','level':'F','direction':'nonzero'}]})
zero=cl.copy(); zero['Performance']=zero['Performance'].sample(frac=1,random_state=3).values  # no clustering
case('ICC ~ 0',zero,{**base,'l1':[{'name':'Motivation','center':'cwc'}],'random_slopes':['Motivation']})
case('bad spec (validation)',cl,{**base,'outcome':'Teaching_Style'})
for r in res: print(r[0],'|',r[1],'|',r[2] if r[1]!='FAIL' else '\n'+r[2])
