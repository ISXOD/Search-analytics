"""07.6: local-only daily/weekly reporting from verified full-snapshot links."""
import argparse
from collections import Counter, defaultdict
import datetime as dt
from itertools import zip_longest
import json
from pathlib import Path
import shutil
import subprocess
import sys
import uuid
import run_funnel_071_synthetic as syn
import run_funnel_071_production as prev
import run_funnel_072_synthetic as m14
import run_funnel_073_production as attr
import run_funnel_074_production as m74
import run_funnel_075_synthetic as ref
import run_funnel_075_production as m75

ROOT, SQL, METRICS = prev.ROOT, prev.SQL, prev.METRICS
require, sha, rows, SID = prev.require, attr.sha, attr.rows, attr.SID
MODELS=tuple(ref.MODELS)
EPOCH=dt.datetime(1970,1,1,tzinfo=dt.timezone.utc)
FUNNELS=[('M13','cooccurrence'),('M14','sequential')]+[('M15',m) for m in MODELS]
METRIC_BASIS={'M23':'action_timestamp','M24':'session_cohort_start','M25':'query_timestamp','M26':'action_timestamp','D_M25_FIXED_E':'query_timestamp'}
POPFIELDS=('d_u','d_b','d_s','d_h','d_b_rows','d_q','d_add_rows','d_purchase_rows','d_ba','d_bp')
FFIELDS=('sessions_count','cumulative_denominator','step_denominator','cumulative_rate','step_rate','loss_count','loss_rate','d_h_known_empty','d_h_unknown','known_empty_rate','unknown_rate')

def valid(r): return syn.HEX.fullmatch(r['session_id_hash']) is not None

def day(ms): return (EPOCH+dt.timedelta(milliseconds=ms)).date() if ms is not None else None

def week(d): return d-dt.timedelta(days=d.weekday()) if d is not None else None

def time_sql(b=None,q=None):
    return ref.substitute('16_session_time_input.sql',dict(B_SOURCE=syn.source(b,syn.B_FIELDS) if b is not None else 'SELECT '+','.join(k for k,_ in syn.B_FIELDS)+' FROM analytics.stg_browsing', Q_SOURCE=syn.source(q,syn.Q_FIELDS) if q is not None else 'SELECT '+','.join(k for k,_ in syn.Q_FIELDS)+' FROM analytics.stg_search'))

def fixture_times(b,q):
    bb=[r for r in b if valid(r)]; qq=[r for r in q if valid(r)]; out=[]
    for sid in sorted({SID(r) for r in bb+qq}):
        bs=[r for r in bb if SID(r)==sid]; qs=[r for r in qq if SID(r)==sid]
        bt=[r['event_epoch_ms'] for r in bs if attr.valid_time(r)]; qt=[r['event_epoch_ms'] for r in qs if attr.valid_time(r)]
        bad=len(bs)+len(qs)-len(bt)-len(qt)
        out.append(dict(sid=sid,b_rows=len(bs),q_rows=len(qs),invalid_time_rows=bad,b_first_ms=min(bt,default=None),b_last_ms=max(bt,default=None),q_first_ms=min(qt,default=None),q_last_ms=max(qt,default=None),cohort_ms=None if bad else min(bt+qt)))
    return out

def valid_cohort(t,s):
    require(t['sid']==s['sid'] and t['b_rows']==s['b_rows'] and t['q_rows']==s['q_rows'],'cohort_compact_population')
    require(type(t['invalid_time_rows']) is int and 0<=t['invalid_time_rows']<=s['b_rows']+s['q_rows'],'cohort_invalid_count')
    endpoints=[]
    for k,n in [('b',s['b_rows']),('q',s['q_rows'])]:
        lo,hi=t[k+'_first_ms'],t[k+'_last_ms']; require((lo is None)==(hi is None),'cohort_endpoint_null')
        require(lo is None or (n>0 and type(lo) is int and type(hi) is int and lo<=hi),'cohort_endpoint_range')
        if lo is not None: endpoints.append(lo)
    require(t['cohort_ms']==(None if t['invalid_time_rows'] else min(endpoints)),'cohort_minimum')

class Acc:
    def __init__(self):
        self.parts={s:defaultdict(Counter) for s in ('day','week')}
    def add(self,r,m,date,**kw):
        for scope,p in [('day',date),('week',week(date))]: self.parts[scope][r,m,p].update(kw)
    def get(self,scope,r,m,d): return self.parts[scope].get((r,m,d),Counter())
    def unknown(self):
        for r,m in FUNNELS:
            self.add(r,m,None,n1=0,n2=0,n3=0,n4=0,known_empty=0,unknown=0)
        for m in MODELS:
            for r in METRIC_BASIS: self.add(r,m,None,n=0,d=0)
    def validate(self):
        w=defaultdict(Counter)
        for (r,m,d),c in self.parts['day'].items(): w[r,m,week(d)].update(c)
        require(dict(w)==dict(self.parts['week']),'weekly_daily_components')
    def total(self,r,m,scope='day'):
        t=Counter()
        for (rr,mm,d),c in self.parts[scope].items():
            if (rr,mm)==(r,m): t.update(c)
        return t

def stage_counts(s,stream):
    h=int(s['b_rows']>0 and s['q_rows']>0); pos=int(h and s['c_rows']>0)
    q=[r['event_epoch_ms'] for r in stream if r['record_kind']=='query' and r['clicked_skus_status'] in syn.KNOWN and r['clicked_skus'] and attr.valid_time(r)]
    a=[r['event_epoch_ms'] for r in stream if r['record_kind']=='action' and r['product_action_value']=='add' and attr.valid_time(r)]
    p=[r['event_epoch_ms'] for r in stream if r['record_kind']=='action' and r['product_action_value']=='purchase' and attr.valid_time(r)]
    earliest=min(q) if q else None
    follow=[v for v in a if v>earliest] if q else []
    weak=[v for v in a if v>=earliest] if q else []
    n3=int(h and bool(follow)); n4=int(n3 and bool(p) and min(follow)<max(p))
    w3=int(h and bool(weak)); w4=int(w3 and bool(p) and min(weak)<=max(p))
    c3=int(pos and s['a_rows']>0); c4=int(c3 and s['p_rows']>0)
    return (h,pos,c3,c4),(h,pos,n3,n4),int(w3 and not n3),int(w4 and not n4)

def add_funnel(acc,r,m,d,ns,ke,un,**extra):
    require(list(ns)==sorted(ns,reverse=True),'period_session_monotonic')
    acc.add(r,m,d,**{f'n{i+1}':n for i,n in enumerate(ns)},known_empty=ke,unknown=un,**extra)

def process(sessions,times,control,links_by_model):
    acc=Acc(); acc.unknown(); cursors={m:m74.group_cursor(rr,SID) for m,rr in links_by_model.items()}; take_control,end_control=m74.group_cursor(control,SID)
    last=None
    for s,t in zip_longest(sessions,times):
        require(s is not None and t is not None,'cohort_session_count'); sid=s['sid']; require(last is None or sid>last,'cohort_order'); last=sid; valid_cohort(t,s)
        stream=take_control(sid); q=[r for r in stream if r['record_kind']=='query']; a=[r for r in stream if r['record_kind']=='action']; d=day(t['cohort_ms'])
        require(len(q)==s['q_rows'] and len(a)==s['a_rows']+s['p_rows'],'control_counts')
        require(t['invalid_time_rows']>=sum(not attr.valid_time(r) for r in stream),'cohort_invalid_subset')
        for rr in stream:
            if attr.valid_time(rr):
                k='q' if rr['record_kind']=='query' else 'b'; lo,hi=t[k+'_first_ms'],t[k+'_last_ms']; require(lo is not None and lo<=rr['event_epoch_ms']<=hi,'cohort_time_subset')
        ns13,ns14,tie3,tie4=stage_counts(s,stream); h=ns13[0]
        ke=int(h and s['c_rows']==0 and s['empty_rows']==s['q_rows']); un=int(h and s['c_rows']==0 and s['empty_rows']<s['q_rows'])
        acc.add('D_POP','population',d,d_u=1,d_b=int(s['b_rows']>0),d_s=int(s['q_rows']>0),d_h=h,d_b_rows=s['b_rows'],d_q=s['q_rows'],d_add_rows=s['a_rows'],d_purchase_rows=s['p_rows'],d_ba=int(s['a_rows']>0),d_bp=int(s['p_rows']>0))
        if h:
            add_funnel(acc,'M13','cooccurrence',d,ns13,ke,un)
            add_funnel(acc,'M14','sequential',d,ns14,ke,un,tie_n3_only=tie3,tie_n4_only=tie4)
        qt=[r['event_epoch_ms'] for r in q if attr.valid_time(r)]
        require((t['q_first_ms'],t['q_last_ms'])==(min(qt,default=None),max(qt,default=None)),'query_endpoint_reconciliation')
        actions={syn.key(r):r for r in a}; require(len(actions)==len(a),'control_action_keys')
        for m in MODELS:
            ls=cursors[m][0](sid); require(len(ls)==len(a) and {attr.AK(r)[-2:] for r in ls}==set(actions),'model_action_keys')
            f=m75.flags(s,stream,ls,m); ns=[f[f'n{i}'] for i in range(1,5)]
            require(all(x<=y<=z for x,y,z in zip(ns,ns14,ns13)),'stagewise_model_subset')
            if h: add_funnel(acc,'M15',m,d,ns,ke,un)
            if f['b']: acc.add('M24',m,d,n=f['ps'],d=1)
            bought={ref.qk(r) for r in ls if r['attribution_status']=='attributed' and r['action_type']=='purchase'}
            for r in ls:
                x=actions[attr.AK(r)[-2:]]; require(x['product_action_value']==r['action_type'] and x['event_epoch_ms']==r['action_epoch_ms'] and x['product_sku']==r['product_sku'],'action_time_identity')
                status=r['attribution_status']; ad=day(x['event_epoch_ms'] if attr.valid_time(x) else None); rid='M23' if r['action_type']=='purchase' else 'M26'
                acc.add(rid,m,ad,n=int(status=='attributed'),d=1,amb=int(status=='ambiguous_query_tie'),noel=int(status=='no_eligible_query'))
            for x in q:
                if h and ref.eligible(x,ref.MODELS[m][2]): acc.add('M25',m,day(x['event_epoch_ms']),n=int(syn.key(x) in bought),d=1)
                if h and ref.eligible(x,False): acc.add('D_M25_FIXED_E',m,day(x['event_epoch_ms']),n=int(syn.key(x) in bought),d=1)
    end_control()
    for _,end in cursors.values(): end()
    acc.validate(); return acc

def period_fields(scope,p):
    return dict(scope=scope,period_start=p.isoformat() if p else None,period_end=(p+dt.timedelta(days=1 if scope=='day' else 7)).isoformat() if p else None,methodology_version='1.0')

def output(acc):
    fs=[]; ms=[]; coverage=[]; pop=[]
    for scope,parts in acc.parts.items():
        for (r,m,p),c in sorted(parts.items(),key=lambda x:(x[0][0],x[0][1],x[0][2] or dt.date.min)):
            common=dict(record_id=r,model_id=m,**period_fields(scope,p))
            if r=='D_POP': pop.append(dict(common,date_basis='session_cohort_start',**{k:c[k] for k in POPFIELDS})); continue
            if (r,m) in FUNNELS:
                n=[c[f'n{i}'] for i in range(1,5)]; require(n==sorted(n,reverse=True),'period_funnel_monotonic')
                for i,x in enumerate(n):
                    pr=n[max(0,i-1)]; fs.append(dict(common,date_basis='session_cohort_start',stage=i+1,sessions_count=x,cumulative_denominator=n[0],step_denominator=pr,cumulative_rate=syn.rate(x,n[0]),step_rate=syn.rate(x,pr),loss_count=pr-x if i else None,loss_rate=syn.rate(pr-x,pr) if i else None,d_h_known_empty=c['known_empty'],d_h_unknown=c['unknown'],known_empty_rate=syn.rate(c['known_empty'],n[0]),unknown_rate=syn.rate(c['unknown'],n[0]),d_tie_n3_only=c['tie_n3_only'] if r=='M14' else None,d_tie_n4_only=c['tie_n4_only'] if r=='M14' else None))
            else:
                require(0<=c['n']<=c['d'],'period_metric_bounds'); ms.append(dict(common,date_basis=METRIC_BASIS[r],numerator=c['n'],denominator=c['d'],value=syn.rate(c['n'],c['d']),unit='percent'))
                if r in ('M23','M26'):
                    require(c['n']+c['amb']+c['noel']==c['d'],'period_status_partition')
                    for label,k in [('attributed','n'),('ambiguous_query_tie','amb'),('no_eligible_query','noel')]: coverage.append(dict(common,date_basis=METRIC_BASIS[r],status=label,numerator=c[k],denominator=c['d'],value=syn.rate(c[k],c['d']),unit='percent'))
    for rr,extra in [(fs,('stage',)),(ms,()),(coverage,('status',)),(pop,())]:
        keys=('record_id','model_id','scope','date_basis','period_start')+extra
        require(len(rr)==len({tuple(r[k] for k in keys) for r in rr}),'output_unique_keys')
    return fs,ms,coverage,pop

def check_snap(acc,fs,ms,baseline):
    require(len(fs)==len(FUNNELS)*4 and len(ms)==len(MODELS)*len(METRIC_BASIS),'snapshot_row_count')
    require({(r['record_id'],r['model_id'],int(r['stage'])) for r in fs}=={(r,m,i) for r,m in FUNNELS for i in range(1,5)},'snapshot_funnel_keys')
    require({(r['record_id'],r['model_id']) for r in ms}=={(r,m) for r in METRIC_BASIS for m in MODELS},'snapshot_metric_keys')
    for scope in ('day','week'):
        require(all(acc.total('D_POP','population',scope)[k]==v for k,v in baseline.items()),'snapshot_population')
        for r in fs:
            c=acc.total(r['record_id'],r['model_id'],scope); i=int(r['stage']); n=c[f'n{i}']; prevn=c[f'n{max(i-1,1)}']; h=c['n1']
            expected=dict(sessions_count=n,cumulative_denominator=h,step_denominator=prevn,cumulative_rate=syn.rate(n,h),step_rate=syn.rate(n,prevn),loss_count=prevn-n if i>1 else None,loss_rate=syn.rate(prevn-n,prevn) if i>1 else None,d_h_known_empty=c['known_empty'],d_h_unknown=c['unknown'],known_empty_rate=syn.rate(c['known_empty'],h),unknown_rate=syn.rate(c['unknown'],h))
            compare_fields(r,expected)
            if r['record_id']=='M14': compare_fields(r,dict(d_tie_n3_only=c['tie_n3_only'],d_tie_n4_only=c['tie_n4_only']))
        for r in ms:
            c=acc.total(r['record_id'],r['model_id'],scope); compare_fields(r,dict(numerator=c['n'],denominator=c['d'],value=syn.rate(c['n'],c['d'])))

def compare_fields(r,expected):
    for k,v in expected.items():
        a=r[k]; require((a is None or a==r'\N') if v is None else abs(float(a)-v)<=1e-9 if isinstance(v,float) else str(a)==str(v),'component_mismatch_'+k)

def fixture_reference(b,q,links,scope):
    """Independent synthetic oracle: select whole cohorts; direct row/key sets for event and query metrics."""
    b=[r for r in b if valid(r)]; q=[r for r in q if valid(r)]
    times=fixture_times(b,q); period=lambda ms: day(ms) if scope=='day' else week(day(ms))
    cohort={r['sid']:period(r['cohort_ms']) for r in times}; periods=set(cohort.values())|{None}
    out={}
    for p in periods:
        bb=[r for r in b if cohort[SID(r)]==p]; qq=[r for r in q if cohort[SID(r)]==p]; sids={SID(r) for r in bb+qq}
        fs,_=syn.oracle(bb,qq); ff,_=m14.reference(bb,qq)
        for f,model in [(fs,'cooccurrence'),(ff,'sequential')]:
            c=Counter({f'n{i+1}':r['sessions_count'] for i,r in enumerate(f)}); c.update(known_empty=f[0]['d_h_known_empty'],unknown=f[0]['d_h_unknown'])
            if model=='sequential': c.update(tie_n3_only=f[0]['d_tie_n3_only'],tie_n4_only=f[0]['d_tie_n4_only'])
            out[(f[0]['record_id'],model,p)]=c
        for m,ls in links.items():
            _,t,_,_=ref.snapshot(bb,qq,[r for r in ls if SID(r) in sids],m)
            out['M15',m,p]=Counter({**{f'n{i}':t[f'n{i}'] for i in range(1,5)},'known_empty':t['known_empty'],'unknown':t['unknown']})
            out['M24',m,p]=Counter(n=t['ps'],d=t['b'])
    B={SID(r) for r in b}; S={SID(r) for r in q}; H=B&S
    for m,ls in links.items():
        wins={ref.qk(r) for r in ls if r['attribution_status']=='attributed' and r['action_type']=='purchase'}
        lmap={attr.AK(r)[-2:]:r for r in ls}
        for r,action in [('M23','purchase'),('M26','add')]:
            obs=[x for x in b if x['product_action_value']==action]; by=lambda x:period(x['event_epoch_ms'] if attr.valid_time(x) else None)
            for p in {by(x) for x in obs}|{None}:
                status=Counter(lmap[syn.key(x)]['attribution_status'] for x in obs if by(x)==p)
                out[r,m,p]=Counter(n=status['attributed'],d=sum(status.values()),amb=status['ambiguous_query_tie'],noel=status['no_eligible_query'])
        for r,relaxed in [('M25',ref.MODELS[m][2]),('D_M25_FIXED_E',False)]:
            obs=[x for x in q if SID(x) in H and ref.eligible(x,relaxed)]
            for p in {period(x['event_epoch_ms']) for x in obs}|{None}:
                keys={syn.key(x) for x in obs if period(x['event_epoch_ms'])==p}
                out[r,m,p]=Counter(n=len(keys&wins),d=len(keys))
    return out

def boundary_fixture():
    b,q=syn.normalize(syn.load('metrics_synthetic_fixture.json')); b0=b[0]; q0=q[0]; sku=q0['clicked_skus'][0]
    sunday=1578268799000 # 2020-01-05 23:59:59 UTC
    bb=[]; qq=[]
    for label,bad in [('cross_week',False),('unknown_cohort',True)]:
        sid=syn.encode(label,'session')
        qq.append(dict(q0,session_id_hash=sid,source_row_number=len(qq)+1,event_epoch_ms=sunday,timestamp_valid=1,clicked_skus=[sku],product_skus=[sku]))
        for action,t,ok in [(None,sunday-2000,1),('add',sunday+1000,1),('purchase',sunday+2000,1),('purchase',sunday+3000,1),('purchase',None,0)]+([(None,None,0)] if bad else []):
            # Keep only second session's invalid purchase so first cohort remains known.
            if not bad and not ok: continue
            bb.append(dict(b0,session_id_hash=sid,source_row_number=len(bb)+1,product_action_value=action,product_sku=sku,event_epoch_ms=t,timestamp_valid=ok))
    return bb,qq

def synthetic(local_only=False):
    cases=ref.m15.cases()+[('edges_075',*syn.normalize(syn.load('funnel_075_edges.json'))),('cross_week_and_unknown',*boundary_fixture())]
    if not local_only: syn.environment()
    for name,b,q in cases:
        ft=fixture_times(b,q)
        if not local_only: syn.compare(syn.query(time_sql(b,q)),ft,name+' cohort SQL')
        links={m:sorted(ref.oracle(b,q,m),key=attr.AK) for m in MODELS}
        acc=process(iter(m74.source_sessions(b,q)),iter(ft),iter(m74.fixture_stream(b,q)),{m:iter(ls) for m,ls in links.items()})
        for scope in ('day','week'):
            oracle=fixture_reference(b,q,links,scope); actual={k:v for k,v in acc.parts[scope].items() if k[0]!='D_POP'}
            for k in actual.keys()|oracle.keys(): require(actual.get(k,Counter())==oracle.get(k,Counter()),'synthetic_exact_period_components')
        fs,_=syn.oracle(b,q); ff,_=m14.reference(b,q); ms=[]
        for m,ls in links.items():
            _,_,f,mm=ref.snapshot(b,q,ls,m); fs.extend(f); ms.extend(mm)
        # M13 is the first 4 rows (fs is extended with M15 rows).
        check_snap(acc,fs+ff,ms,{k:fs[0][k] for k in POPFIELDS})
        if name=='cross_week_and_unknown':
            sun=dt.date(2020,1,5); mon=dt.date(2020,1,6)
            require(acc.get('day','M15','last_touch',sun)['n4']==1 and acc.get('day','M15','last_touch',None)['n4']==1,'pinned_cross_week_funnel')
            require(acc.get('day','M25','last_touch',sun)==Counter(n=2,d=2),'pinned_query_day_dedup')
            require(acc.get('day','M23','last_touch',mon)==Counter(n=4,d=4),'pinned_purchase_day')
            require(acc.get('day','M23','last_touch',None)==Counter(n=0,d=1,amb=0,noel=1),'pinned_unknown_action')
            require(acc.get('week','M25','last_touch',dt.date(2019,12,30))['n']==2 and acc.get('week','M26','last_touch',mon)['n']==2,'pinned_monday')
        output(acc)
        print(name+': PASS (all models, exact daily/weekly components)',flush=True)
    b,q=boundary_fixture(); ft=fixture_times(b,q); links={m:sorted(ref.oracle(b,q,m),key=attr.AK) for m in MODELS}
    bad=[dict(ft[0],cohort_ms=123),*ft[1:]]
    try: process(iter(m74.source_sessions(b,q)),iter(bad),iter(m74.fixture_stream(b,q)),{m:iter(ls) for m,ls in links.items()})
    except prev.Failure: pass
    else: raise prev.Failure('negative_cohort_not_rejected')
    badlinks={m:list(ls) for m,ls in links.items()}; badlinks['last_touch']=badlinks['last_touch'][1:]
    try: process(iter(m74.source_sessions(b,q)),iter(ft),iter(m74.fixture_stream(b,q)),{m:iter(ls) for m,ls in badlinks.items()})
    except prev.Failure: pass
    else: raise prev.Failure('negative_action_not_rejected')
    print('dynamics_negative_controls: PASS',flush=True)
    print('funnel_076_synthetic: PASS; production: NOT_RUN',flush=True)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--reference-only',action='store_true'); p.add_argument('--approve-production',action='store_true')
    for name in ('base-final','m13-run','m14-run','attribution-run','m15-run','models-run'): p.add_argument('--'+name,type=Path)
    a=p.parse_args(); synthetic(a.reference_only)
    if not a.approve_production: return
    require(not a.reference_only,'production_requires_SQL_synthetic')
    pp=(a.base_final,a.m13_run,a.m14_run,a.attribution_run,a.m15_run,a.models_run); require(all(pp),'input_paths_required')
    base,r71,r72,r73,r74,r75=[x.resolve() for x in pp]
    for d,prefix in zip((base,r71,r72,r73,r74,r75),('final_','funnel_071_','funnel_072_','funnel_073_','funnel_074_','funnel_075_')): require(d.is_dir() and d.parent==METRICS.resolve() and d.name.startswith(prefix),'input_directory')
    run=METRICS/('funnel_076_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); run.mkdir(parents=True,exist_ok=False)
    for ext in ('jsonl','json','sql','txt','tsv'): require(subprocess.run(['git','check-ignore','-q',(run.relative_to(ROOT)/('probe.'+ext)).as_posix()],cwd=ROOT).returncode==0,'ignore_guard')
    print('local_run_directory:',run.relative_to(ROOT),flush=True)
    files={'last_touch':r73/'attribution_last_touch.jsonl',**{m:r75/('attribution_'+m+'.jsonl') for m in MODELS if m!='last_touch'}}
    specs=[(base,['snapshot.tsv','dynamics.tsv','source_metadata.tsv']),(r71,['population_m13.jsonl','source_metadata.tsv']),(r72,['sequential_m14.jsonl','source_metadata.tsv']),(r73,['attribution_last_touch.jsonl','attribution_control_stream.jsonl','source_metadata.tsv']),(r74,['session_input.jsonl','funnel_m15.tsv','attribution_metrics.tsv','source_metadata.tsv']),(r75,['model_funnels.tsv','model_metrics.tsv','model_diagnostics.json','source_metadata.tsv',*[x.name for m,x in files.items() if m!='last_touch']])]
    rel=lambda f:f.resolve().relative_to(ROOT).as_posix(); inputs=[]; ancestry=[]
    for d,names in specs:
        mp=d/'manifest.json'; man=json.loads(mp.read_text(encoding='utf-8-sig')); require(man['methodology_version']=='1.0' and (d==base or man['checks']=='PASS'),'prior_manifest_status')
        for name in names: require(man['outputs_sha256'].get(name)==sha(d/name),'prior_output_hash')
        old={k.replace('\\','/'):v for k,v in man['inputs_sha256'].items()}
        if d!=base:
            for f in [base/'snapshot.tsv',base/'source_metadata.tsv',*ancestry]: require(old.get(rel(f))==sha(f),'prior_manifest_chain')
            for f in inputs:
                if rel(f) in old: require(old[rel(f)]==sha(f),'prior_consumed_hash')
        inputs.extend([mp,*[d/n for n in names]])
        if d!=base: ancestry.extend([mp,d/'source_metadata.tsv'])
    # Stage 075 explicitly consumed every upstream file necessary for this run, except dynamics.tsv.
    for f in [r71/'population_m13.jsonl',r72/'sequential_m14.jsonl',r73/'attribution_last_touch.jsonl',r73/'attribution_control_stream.jsonl',r74/'session_input.jsonl']:
        require(old.get(rel(f))==sha(f),'075_consumed_input_hash')
    code=[*sorted((ROOT/'scripts').glob('run_funnel_07*.py')),*sorted(SQL.glob('*.sql')),ROOT/'sql/metrics/07_source_metadata.sql',ROOT/'docs/metrics_spec.md',*sorted(syn.FIX.glob('funnel_07*.json')),syn.FIX/'metrics_synthetic_fixture.json',syn.FIX/'metrics_expected_results.json']
    fingerprint=lambda paths:{rel(f):sha(f) for f in paths}; ib,cb=fingerprint(inputs),fingerprint(code)
    print('prior_manifest_chain: PASS',flush=True)
    require(shutil.disk_usage(run).free>=4*2**30+2*(r74/'session_input.jsonl').stat().st_size,'disk_guard')
    def execute(label,sql):
        sf=run/(label+'.sql'); sf.write_text(sql,encoding='utf-8'); out=run/(label+'.jsonl'); err=run/(label+'.stderr.txt'); print(label+': RUN',flush=True)
        try:
            with sf.open('rb') as si,out.open('wb') as so,err.open('wb') as se: proc=subprocess.run(syn.CLIENT,stdin=si,stdout=so,stderr=se,cwd=ROOT,timeout=330)
        except subprocess.TimeoutExpired: raise prev.Failure(label+'_timeout')
        require(proc.returncode==0,label+'_sql_exit_'+str(proc.returncode)); print(label+': SQL_OK',flush=True); return out
    meta=(ROOT/'sql/metrics/07_source_metadata.sql').read_text(encoding='utf-8-sig'); before=prev.source_meta(list(rows(execute('source_before',meta))))
    require(all(before==prev.source_meta(prev.tsv(d/'source_metadata.tsv')) for d,_ in specs),'source_reconciliation'); print('source_reconciliation: PASS',flush=True)
    keys=(SQL/'00_exact_keys.sql').read_text(encoding='utf-8-sig')
    for fact in ('browsing','search','products'):
        rr=list(rows(execute('exact_keys_'+fact,keys.replace('/*__SOURCE__*/','SELECT source_file_version,source_row_number FROM analytics.stg_'+fact)))); require(len(rr)==1,'key_check_row_count'); r=rr[0]
        require(r['source_rows']>0 and r['source_rows']==r['unique_keys'] and r['duplicate_key_groups']==r['invalid_keys']==0,'exact_keys_'+fact); print('exact_keys_'+fact+': PASS',flush=True)
    times=execute('session_time_input',time_sql()); repeat=execute('session_time_input_repeat',time_sql()); require(sha(times)==sha(repeat),'cohort_repeat'); repeat.unlink(); print('session_time_repeat: PASS',flush=True)
    baseline=prev.baseline_counts(base/'snapshot.tsv'); fs=list(rows(r71/'population_m13.jsonl'))+list(rows(r72/'sequential_m14.jsonl'))+prev.tsv(r75/'model_funnels.tsv'); ms=prev.tsv(r75/'model_metrics.tsv')
    def calculate(): return process(rows(r74/'session_input.jsonl'),rows(times),rows(r73/'attribution_control_stream.jsonl'),{m:rows(x) for m,x in files.items()})
    print('dynamics_aggregation: RUN',flush=True); acc=calculate(); check_snap(acc,fs,ms,baseline)
    # Exact per-period comparison to independent previously validated stage-06 cohort aggregates.
    prior={}
    for r in prev.tsv(base/'dynamics.tsv'):
        if r['date_basis']=='session_cohort_start' and r['record_id'].lower() in POPFIELDS:
            k=(r['scope'],r['record_id'].lower(),None if r['period_start']==r'\N' else dt.date.fromisoformat(r['period_start'])); require(k not in prior,'base_dynamics_duplicate'); prior[k]=int(r['numerator'])
    require(bool(prior),'base_dynamics_missing')
    computed={(scope,k,p):c[k] for scope,parts in acc.parts.items() for (r,m,p),c in parts.items() if r=='D_POP' for k in POPFIELDS}
    require(set(prior)==set(computed) and prior==computed,'stage06_daily_weekly_population'); print('daily_weekly_snapshot_and_stage06_reconciliation: PASS',flush=True)
    f,m,c,pop=output(acc)
    # Per-model status totals from stage 075, independently of KPI denominators.
    diagnostics=json.loads((r75/'model_diagnostics.json').read_text(encoding='utf-8-sig'))
    for model in MODELS:
        for scope in ('day','week'):
            pp=acc.total('M23',model,scope); aa=acc.total('M26',model,scope); t=diagnostics[model]
            require(pp['amb']+aa['amb']==t['amb'] and pp['noel']+aa['noel']==t['noel'],'status_snapshot_reconciliation')
    print('dynamics_repeat: RUN',flush=True); acc2=calculate(); require(acc.parts==acc2.parts and output(acc2)==(f,m,c,pop),'dynamics_repeat'); print('dynamics_repeat: PASS',flush=True)
    after=prev.source_meta(list(rows(execute('source_after',meta)))); require(before==after and cb==fingerprint(code) and ib==fingerprint(inputs),'source_code_or_input_changed'); print('source_code_and_inputs_unchanged: PASS',flush=True)
    for name,rr in [('funnel_dynamics.tsv',f),('attribution_dynamics.tsv',m),('attribution_coverage_dynamics.tsv',c),('session_population_dynamics.tsv',pop)]: prev.save_tsv(run/name,rr)
    prev.save_tsv(run/'source_metadata.tsv',after)
    prev.save_json(run/'manifest.json',dict(methodology_version='1.0',checks='PASS',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=ib,code_sha256=cb,outputs_sha256={f.name:sha(f) for f in sorted(run.iterdir()) if f.is_file()})); print('funnel_076_production: PASS',flush=True)

if __name__=='__main__':
    try: main()
    except prev.Failure as e: print('funnel_076: FAIL ('+str(e)+'); do not use partial outputs',file=sys.stderr); sys.exit(1)
    except Exception as e: print('funnel_076: FAIL ('+type(e).__name__+'); do not use partial outputs',file=sys.stderr); sys.exit(1)
