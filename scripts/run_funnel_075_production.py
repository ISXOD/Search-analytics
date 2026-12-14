"""07.5: local-only alternatives; independent streaming bisect and aggregation."""
import argparse
from bisect import bisect_left, bisect_right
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
import run_funnel_073_production as attr
import run_funnel_074_production as m74
import run_funnel_075_synthetic as ref

ROOT, SQL, METRICS = prev.ROOT, prev.SQL, prev.METRICS
require, sha, rows, SID = prev.require, attr.sha, attr.rows, attr.SID
MODELS=tuple(ref.MODELS)
FIELDS='n1 n2 n3 n4 b q a p e fixed_e aw pw ps pq fixed_pq amb noel known_empty unknown bad'.split()
FINAL=attr.FINAL

def index_queries(q,relaxed):
    pairs=defaultdict(list)
    for r in q:
        kc,kr,cs,rs=attr.arrays(r)
        if attr.valid_time(r) and kc and (relaxed or kr):
            for sku in cs if relaxed else cs&rs:
                pairs[sku].append((r['event_epoch_ms'],*syn.key(r)))
    for seq in pairs.values(): seq.sort()
    return {sku:([v[0] for v in seq],seq) for sku,seq in pairs.items()}

def expected(stream,model):
    first,w,relaxed=ref.MODELS[model]
    q=[r for r in stream if r['record_kind']=='query']
    idx=index_queries(q,relaxed)
    # Previously validated independent control supplies only invariant action/quality fields.
    for r in attr.session_control(iter(stream),Counter()):
        tm=r['action_epoch_ms']; sku=r['product_sku']
        times,seq=idx.get(sku,([],[])) if not r['invalid_action_time'] and not r['invalid_action_sku'] else ([],[])
        hi=bisect_left(times,tm) if times else 0
        lo=bisect_left(times,tm-w*60000,0,hi) if times and w is not None else 0
        n=hi-lo; eq=bisect_right(times,tm)-hi if times else 0
        tie=0; win=None
        if n:
            j=lo if first else hi-1
            tie=(bisect_right(times,times[j],lo,hi)-bisect_left(times,times[j],lo,hi))
            if tie==1: win=seq[j]
        yield dict(r,model_id=model,window_minutes=w,candidate_count=n,extreme_tie_count=tie,
          attribution_status='attributed' if win else 'ambiguous_query_tie' if tie else 'no_eligible_query',
          selected_query_source_file_version=win[1] if win else None,selected_query_source_row_number=win[2] if win else None,
          selected_query_epoch_ms=win[0] if win else None,has_equal_time_query=int(bool(eq)),equal_time_query_count=eq,
          matching_query_count_any_time=len(times),no_strict_predecessor=int(bool(times) and hi==0))

def flags(s,stream,links,model,independent=False):
    relaxed=ref.MODELS[model][2]; q=[r for r in stream if r['record_kind']=='query']; a=[r for r in stream if r['record_kind']=='action']
    h=int(s['b_rows']>0 and s['q_rows']>0)
    require(len(q)==s['q_rows'] and sum(r['product_action_value']=='add' for r in a)==s['a_rows'] and sum(r['product_action_value']=='purchase' for r in a)==s['p_rows'],'compact_control_population')
    # Different formulations: sets per query vs staging flags and lengths.
    fixed={syn.key(r) for r in q if h and ref.eligible(r,False)}
    E={syn.key(r) for r in q if h and ref.eligible(r,relaxed)}
    positive=sum(r['clicked_skus_status'] in syn.KNOWN and bool(r['clicked_skus']) for r in q)
    empty=sum(r['clicked_skus_status']=='explicit_empty' for r in q)
    matched=sum(bool(ref.pairs(r,False)) for r in q)
    require((s['i_rows'],s['e_rows'],s['c_rows'],s['empty_rows'])==(matched,sum(ref.eligible(r,False) for r in q),positive,empty),'compact_control_query_flags')
    n2=int(h and (positive if relaxed else matched)>0)
    aw=[r for r in links if r['attribution_status']=='attributed' and r['action_type']=='add']
    pw=[r for r in links if r['attribution_status']=='attributed' and r['action_type']=='purchase']
    require(all(ref.qk(r) in E for r in aw+pw),'winner_subset_model_E')
    n3=int(n2 and bool(aw))
    if independent:
        complete=m74.chain(aw+pw,True)
    else:
        amin={}; pmax={}
        for r in aw:
            k=(*ref.qk(r),r['product_sku']); t=r['action_epoch_ms']; amin[k]=min(amin.get(k,t),t)
        for r in pw:
            k=(*ref.qk(r),r['product_sku']); t=r['action_epoch_ms']; pmax[k]=max(pmax.get(k,t),t)
        complete=any(amin[k]<pmax[k] for k in amin.keys()&pmax.keys())
    n4=int(n3 and complete); pq={ref.qk(r) for r in pw}
    # Independent M14 existence check via extrema, no triple enumeration in production.
    qt=[r['event_epoch_ms'] for r in q if r['clicked_skus_status'] in syn.KNOWN and r['clicked_skus'] and attr.valid_time(r)]
    at=[r['event_epoch_ms'] for r in a if r['product_action_value']=='add' and attr.valid_time(r)]
    pt=[r['event_epoch_ms'] for r in a if r['product_action_value']=='purchase' and attr.valid_time(r)]
    earliest=min(qt) if qt else None; following=[t for t in at if t>earliest] if qt else []
    # avoid recomputing min(qt) on each add for huge sessions
    seq=[h,int(h and positive>0),int(h and bool(following)),int(h and bool(following) and bool(pt) and min(following)<max(pt))]
    require(all(x<=y for x,y in zip((h,n2,n3,n4),seq)),'M15_subset_M14')
    status=Counter(r['attribution_status'] for r in links)
    require(len(links)==s['a_rows']+s['p_rows'] and len(aw)+len(pw)+status['ambiguous_query_tie']+status['no_eligible_query']==len(links),'action_status_partition')
    return dict(session_id_hash=s['sid'],n1=h,n2=n2,n3=n3,n4=n4,b=int(s['b_rows']>0),q=len(q),a=s['a_rows'],p=s['p_rows'],e=len(E),fixed_e=len(fixed),aw=len(aw),pw=len(pw),ps=int(bool(pw)),pq=len(pq),fixed_pq=len(pq&fixed),amb=status['ambiguous_query_tie'],noel=status['no_eligible_query'],known_empty=int(h and not positive and empty==len(q)),unknown=int(h and not positive and empty<len(q)),bad=0)

def outputs(t,model):
    ns=[t[f'n{i}'] for i in range(1,5)]
    require(ns==sorted(ns,reverse=True),'funnel_monotonicity')
    common=dict(model_id=model,scope='snapshot',period_start=None,period_end=None,methodology_version='1.0')
    f=[]; m=[]
    for i,n in enumerate(ns):
        p=ns[max(0,i-1)]
        f.append(dict(common,record_id='M15',date_basis='full_session_snapshot',stage=i+1,sessions_count=n,cumulative_denominator=ns[0],step_denominator=p,cumulative_rate=syn.rate(n,ns[0]),step_rate=syn.rate(n,p),loss_count=p-n if i else None,loss_rate=syn.rate(p-n,p) if i else None,d_h_known_empty=t['known_empty'],d_h_unknown=t['unknown'],known_empty_rate=syn.rate(t['known_empty'],ns[0]),unknown_rate=syn.rate(t['unknown'],ns[0])))
    for k,n,d,basis in [('M23','pw','p','full_action_snapshot'),('M24','ps','b','full_session_snapshot'),('M25','pq','e','full_query_snapshot'),('M26','aw','a','full_action_snapshot'),('D_M25_FIXED_E','fixed_pq','fixed_e','full_query_snapshot')]:
        require(t[n]<=t[d],'metric_bounds'); m.append(dict(common,record_id=k,date_basis=basis,numerator=t[n],denominator=t[d],value=syn.rate(t[n],t[d]),unit='percent'))
    return f,sorted(m,key=lambda r:r['record_id'])

def compare_model(sessions,control,actual,model,baseline_links=None,windows60=None,return_flags=False):
    streams=[control,actual]+([baseline_links] if baseline_links is not None else [])+([windows60] if windows60 is not None else [])
    cursors=[m74.group_cursor(rr,SID) for rr in streams]
    t=Counter({k:0 for k in FIELDS}); pop=Counter(); resource=Counter(); fs=[]; last=None
    for s in sessions:
        sid=s['sid']; require(set(s)==set(m74.SF) and attr.sku_valid(sid) and (last is None or sid>last),'session_input_schema_order'); last=sid
        require(all(type(s[k]) is int and s[k]>=0 for k in m74.SF[1:]) and s['b_rows']+s['q_rows']>0 and s['a_rows']+s['p_rows']<=s['b_rows'],'session_input_bounds')
        groups=[take(sid) for take,_ in cursors]; stream,links=groups[:2]
        q=[r for r in stream if r['record_kind']=='query']; a=[r for r in stream if r['record_kind']=='action']
        entries=sum(len(r['clicked_skus'])+len(r['product_skus']) for r in q)
        pairs=sum(len(ref.pairs(r,True)) for r in q if attr.valid_time(r))
        require(len(stream)<=attr.MAX_ROWS and entries<=attr.MAX_ENTRIES and pairs+len(a)<=attr.MAX_PARTITION,'relaxed_session_resource_guard')
        resource['stream_rows']+=pairs+len(a); resource['max_partition_upper']=max(resource['max_partition_upper'],pairs+len(a))
        oracle=list(expected(stream,model)); attr.compare_stream(links,oracle)
        if baseline_links is not None:
            base=groups[2]; require(len(base)==len(links),'baseline_action_population')
            for b,l in zip(base,links):
                require(attr.AK(b)==attr.AK(l),'baseline_action_key')
                x,y=b['candidate_count'],l['candidate_count']
                if model=='first_touch': require(x==y,'first_candidate_population')
                elif model=='relaxed_last_touch': require(x<=y,'relaxed_candidate_subset')
                else:
                    require(y<=x,'window_candidate_subset')
                    if y: require(l['attribution_status']==b['attribution_status'] and ref.qk(l)==ref.qk(b),'window_extreme_consistency')
        if windows60 is not None:
            require(len(groups[-1])==len(links),'window_action_count')
            for l,w in zip(links,groups[-1]): require(attr.AK(l)==attr.AK(w) and l['candidate_count']<=w['candidate_count'],'window_30_60_subset')
        f=flags(s,stream,links,model); e=flags(s,stream,oracle,model,True); require(f==e,'independent_session_flags')
        t.update({k:f[k] for k in FIELDS}); pop.update(dict(d_u=1,d_b=f['b'],d_s=int(s['q_rows']>0),d_h=f['n1'],d_b_rows=s['b_rows'],d_q=f['q'],d_add_rows=f['a'],d_purchase_rows=f['p'],d_ba=int(f['a']>0),d_bp=int(f['p']>0)))
        if return_flags: fs.append(f)
    for _,finish in cursors: finish()
    return dict(t),dict(pop),dict(resource),fs

def synthetic_controls():
    for name,b,q in ref.m15.cases()+[('edges_075',*syn.normalize(syn.load('funnel_075_edges.json')))]:
        sessions=m74.source_sessions(b,q); stream=m74.fixture_stream(b,q)
        for model in MODELS:
            links=sorted(ref.oracle(b,q,model),key=attr.AK); ef,et,ff,mm=ref.snapshot(b,q,links,model)
            t,_,_,fs=compare_model(sessions,stream,links,model,return_flags=True)
            require(fs==ef and t==et,'synthetic_stream_flags_or_totals')
            f,m=outputs(t,model); syn.compare(f,ff,'synthetic funnel'); syn.compare(m,mm,'synthetic KPI')
    b,q=next((b,q) for name,b,q in ref.m15.cases() if name=='base')
    links=sorted(ref.oracle(b,q,'last_touch'),key=attr.AK)
    bad=[dict(links[0],candidate_count=links[0]['candidate_count']+1),*links[1:]]
    try: compare_model(m74.source_sessions(b,q),m74.fixture_stream(b,q),bad,'last_touch')
    except prev.Failure: pass
    else: raise prev.Failure('negative_control_not_rejected')
    print('alternative_streaming_control_reference: PASS',flush=True)

def compare_tsv(old,new,keys,fields):
    mapping={tuple(str(r[k]) for k in keys):r for r in old}; require(len(mapping)==len(old),'prior_output_keys')
    for r in new:
        v=mapping.get(tuple(str(r[k]) for k in keys)); require(v is not None,'prior_output_missing')
        for k in fields:
            a,b=v[k],r[k]
            require((a==r'\N' if b is None else int(a)==b if isinstance(b,int) else abs(float(a)-b)<=1e-9 if isinstance(b,float) else a==b),'prior_output_component')

def main():
    p=argparse.ArgumentParser(); p.add_argument('--base-final',type=Path); p.add_argument('--m13-run',type=Path); p.add_argument('--m14-run',type=Path); p.add_argument('--attribution-run',type=Path); p.add_argument('--m15-run',type=Path); p.add_argument('--approve-production',action='store_true'); p.add_argument('--reference-only',action='store_true'); a=p.parse_args()
    if a.reference_only: synthetic_controls(); return
    paths=(a.base_final,a.m13_run,a.m14_run,a.attribution_run,a.m15_run)
    require(a.approve_production and all(paths),'approval_and_paths_required')
    base,r71,r72,r73,r74=(x.resolve() for x in paths)
    for d,prefix in zip((base,r71,r72,r73,r74),('final_','funnel_071_','funnel_072_','funnel_073_','funnel_074_')): require(d.is_dir() and d.parent==METRICS.resolve() and d.name.startswith(prefix),'input_directory')
    require(subprocess.run([sys.executable,str(ROOT/'scripts/run_funnel_075_synthetic.py')],cwd=ROOT).returncode==0,'synthetic_gate'); synthetic_controls()
    run=METRICS/('funnel_075_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); run.mkdir(parents=True,exist_ok=False)
    for ext in ('jsonl','json','sql','txt','tsv'): require(subprocess.run(['git','check-ignore','-q',(run.relative_to(ROOT)/('probe.'+ext)).as_posix()],cwd=ROOT).returncode==0,'ignore_guard')
    print('local_run_directory:',run.relative_to(ROOT),flush=True)
    specs=[(r71,['population_m13.jsonl','source_metadata.tsv']),(r72,['sequential_m14.jsonl','source_metadata.tsv']),(r73,['attribution_last_touch.jsonl','attribution_control_stream.jsonl','source_metadata.tsv']),(r74,['session_input.jsonl','funnel_m15.tsv','attribution_metrics.tsv','source_metadata.tsv'])]
    rel=lambda f:f.resolve().relative_to(ROOT).as_posix()
    inputs=[base/'snapshot.tsv',base/'source_metadata.tsv']; prior=[]
    for d,names in specs:
        mp=d/'manifest.json'; man=json.loads(mp.read_text(encoding='utf-8-sig')); require(man['checks']=='PASS' and man['methodology_version']=='1.0','prior_manifest_status')
        for name in names: require(man['outputs_sha256'].get(name)==sha(d/name),'prior_output_hash')
        old_inputs={k.replace('\\','/'):v for k,v in man['inputs_sha256'].items()}
        for f in inputs[:2]+prior: require(old_inputs.get(rel(f))==sha(f),'prior_manifest_chain')
        # Verify all common consumed outputs, plus mandatory ancestry above.
        for f in inputs:
            if rel(f) in old_inputs: require(old_inputs[rel(f)]==sha(f),'prior_consumed_output_hash')
        if d==r74:
            for f in (r73/'attribution_last_touch.jsonl',r73/'attribution_control_stream.jsonl',r71/'population_m13.jsonl',r72/'sequential_m14.jsonl'):
                require(old_inputs.get(rel(f))==sha(f),'074_consumed_output_hash')
        inputs.extend([mp,*[d/n for n in names]])
        prior += [mp,d/'source_metadata.tsv']
    code=[*sorted((ROOT/'scripts').glob('run_funnel_07*.py')),*sorted(SQL.glob('*.sql')),ROOT/'sql/metrics/07_source_metadata.sql',ROOT/'docs/metrics_spec.md',*sorted(syn.FIX.glob('funnel_07*.json')),syn.FIX/'metrics_synthetic_fixture.json',syn.FIX/'metrics_expected_results.json']
    fingerprint=lambda pp:{rel(f):sha(f) for f in pp}; ib,cb=fingerprint(inputs),fingerprint(code)
    print('prior_manifest_chain: PASS',flush=True)
    baseline=prev.baseline_counts(base/'snapshot.tsv'); m13=list(rows(r71/'population_m13.jsonl')); m14=list(rows(r72/'sequential_m14.jsonl'))
    require(len(m13)==len(m14)==4 and all(all(r[k]==v for k,v in baseline.items()) for r in m13+m14),'prior_population')
    def execute(label,sql):
        sf=run/(label+'.sql'); sf.write_text(sql,encoding='utf-8'); out=run/(label+'.jsonl'); err=run/(label+'.stderr.txt'); print(label+': RUN',flush=True)
        try:
            with sf.open('rb') as si,out.open('wb') as so,err.open('wb') as se: proc=subprocess.run(syn.CLIENT,stdin=si,stdout=so,stderr=se,cwd=ROOT,timeout=330)
        except subprocess.TimeoutExpired: raise prev.Failure(label+'_timeout')
        require(proc.returncode==0,label+'_sql_exit_'+str(proc.returncode)); print(label+': SQL_OK',flush=True); return out
    meta=(ROOT/'sql/metrics/07_source_metadata.sql').read_text(encoding='utf-8-sig'); before=prev.source_meta(list(rows(execute('source_before',meta))))
    require(all(before==prev.source_meta(prev.tsv(d/'source_metadata.tsv')) for d in (base,r71,r72,r73,r74)),'source_reconciliation'); print('source_reconciliation: PASS',flush=True)
    keys=(SQL/'00_exact_keys.sql').read_text(encoding='utf-8-sig')
    for fact in ('browsing','search','products'):
        rr=list(rows(execute('exact_keys_'+fact,keys.replace('/*__SOURCE__*/','SELECT source_file_version,source_row_number FROM analytics.stg_'+fact)))); require(len(rr)==1,'key_check_row_count'); r=rr[0]
        require(r['source_rows']>0 and r['source_rows']==r['unique_keys'] and r['duplicate_key_groups']==r['invalid_keys']==0,'exact_keys_'+fact); print('exact_keys_'+fact+': PASS',flush=True)
    control=r73/'attribution_control_stream.jsonl'; sessions=r74/'session_input.jsonl'; strict=r73/'attribution_last_touch.jsonl'
    # Exact upper bound from verified local stream, includes all relaxed query-SKU pairs.
    from itertools import groupby
    resource=Counter()
    for sid,group in groupby(rows(control),key=SID):
        n=entries=pairs=actions=0
        for r in group:
            n+=1
            if r['record_kind']=='action': actions+=1
            else:
                kc,kr,cs,rs=attr.arrays(r); entries+=len(r['clicked_skus'])+len(r['product_skus']); pairs+=len(cs) if kc and attr.valid_time(r) else 0
            require(n<=attr.MAX_ROWS and entries<=attr.MAX_ENTRIES and pairs+actions<=attr.MAX_PARTITION,'relaxed_resource_guard_stop')
        resource['stream_rows']+=pairs+actions; resource['max_partition_upper']=max(resource['max_partition_upper'],pairs+actions)
    require(resource['stream_rows']<=attr.MAX_STREAM,'relaxed_total_stream_guard')
    require(shutil.disk_usage(run).free>=4*2**30+7*strict.stat().st_size,'local_disk_guard_stop'); print('relaxed_resource_and_disk_guard: PASS',flush=True)
    bs='SELECT '+','.join(k for k,_ in syn.B_FIELDS)+' FROM analytics.stg_browsing'; qs='SELECT '+','.join(k for k,_ in syn.Q_FIELDS)+' FROM analytics.stg_search'
    results={}; fs=[]; ms=[]; files={'last_touch':strict}; repeat_hash={}
    for model in ('last_touch','first_touch','last_touch_60m','last_touch_30m','relaxed_last_touch'):
        if model!='last_touch':
            require(shutil.disk_usage(run).free>=2*2**30+3*strict.stat().st_size,'local_disk_guard_before_model')
            sql=ref.render_attribution(model,bs,qs,FINAL); files[model]=execute('attribution_'+model,sql)
        t,pop,res,_=compare_model(rows(sessions),rows(control),rows(files[model]),model,rows(strict) if model!='last_touch' else None,rows(files['last_touch_60m']) if model=='last_touch_30m' else None)
        require(pop==baseline and res==dict(resource),'model_population_or_resource_reconciliation')
        require(t['fixed_e']==m13[0]['d_e'] and t['known_empty']==m13[0]['d_h_known_empty'] and t['unknown']==m13[0]['d_h_unknown'],'model_fixed_population')
        require(all(t[f'n{i}']<=m14[i-1]['sessions_count'] for i in range(1,5)),'model_funnel_subset')
        if model!='relaxed_last_touch': require(t['e']==t['fixed_e'] and t['n2']==m13[0]['d_h_matched_click'],'strict_model_population')
        f,m=outputs(t,model); results[model]=t; fs.extend(f); ms.extend(m)
        if model=='last_touch':
            compare_tsv(prev.tsv(r74/'funnel_m15.tsv'),f,['stage'],['sessions_count','cumulative_denominator','step_denominator','cumulative_rate','step_rate','loss_count','loss_rate','d_h_known_empty','d_h_unknown'])
            compare_tsv(prev.tsv(r74/'attribution_metrics.tsv'),[r for r in m if r['record_id']!='D_M25_FIXED_E'],['record_id'],['numerator','denominator','value'])
        else:
            repeat=execute('attribution_'+model+'_repeat',sql); require(sha(repeat)==sha(files[model]),'model_repeat_mismatch'); repeat_hash[model]=sha(repeat); repeat.unlink()
        print(model+': independent_full_rows_snapshot_and_repeat: PASS' if model!='last_touch' else model+': prior_snapshot_and_full_rows: PASS',flush=True)
    require(results['last_touch_30m']['aw']<=results['last_touch_60m']['aw']<=results['last_touch']['aw'] and results['last_touch_30m']['pw']<=results['last_touch_60m']['pw']<=results['last_touch']['pw'],'window_attributed_count_nesting')
    require(results['relaxed_last_touch']['e']>=results['last_touch']['e'],'relaxed_E_subset')
    comparison=[]; bm={r['record_id']:r for r in ms if r['model_id']=='last_touch'}; bf={r['stage']:r for r in fs if r['model_id']=='last_touch'}
    for r in ms:
        b=bm[r['record_id']]; comparison.append(dict(model_id=r['model_id'],record_id=r['record_id'],stage=None,numerator=r['numerator'],denominator=r['denominator'],value=r['value'],baseline_numerator=b['numerator'],baseline_denominator=b['denominator'],baseline_value=b['value'],delta_pp=r['value']-b['value'] if r['value'] is not None and b['value'] is not None else None))
    for r in fs:
        b=bf[r['stage']]; comparison.append(dict(model_id=r['model_id'],record_id='M15',stage=r['stage'],numerator=r['sessions_count'],denominator=r['cumulative_denominator'],value=r['cumulative_rate'],baseline_numerator=b['sessions_count'],baseline_denominator=b['cumulative_denominator'],baseline_value=b['cumulative_rate'],delta_pp=r['cumulative_rate']-b['cumulative_rate'] if r['cumulative_rate'] is not None and b['cumulative_rate'] is not None else None))
    coverage=[]
    def cov(t):
        return {'attributed':(t['aw']+t['pw'],t['a']+t['p']),'ambiguous_query_tie':(t['amb'],t['a']+t['p']),'no_eligible_query':(t['noel'],t['a']+t['p']),'eligible_queries_over_Q':(t['e'],t['q']),'eligible_queries_over_Q_H':(t['e'],m13[0]['d_q_h'])}
    for model,t in results.items():
        for status,(n,d) in cov(t).items():
            bn,bd=cov(results['last_touch'])[status]; v,bv=syn.rate(n,d),syn.rate(bn,bd)
            coverage.append(dict(model_id=model,diagnostic=status,numerator=n,denominator=d,value=v,baseline_numerator=bn,baseline_denominator=bd,baseline_value=bv,delta_pp=v-bv if v is not None and bv is not None else None))
    after=prev.source_meta(list(rows(execute('source_after',meta)))); require(before==after and cb==fingerprint(code) and ib==fingerprint(inputs),'source_code_or_input_changed'); print('source_code_and_inputs_unchanged: PASS',flush=True)
    prev.save_tsv(run/'model_funnels.tsv',fs); prev.save_tsv(run/'model_metrics.tsv',ms); prev.save_tsv(run/'model_comparison.tsv',comparison); prev.save_tsv(run/'model_coverage.tsv',coverage); prev.save_tsv(run/'source_metadata.tsv',after); prev.save_json(run/'model_diagnostics.json',results); prev.save_json(run/'relaxed_resource.json',dict(resource))
    prev.save_json(run/'manifest.json',dict(methodology_version='1.0',checks='PASS',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=ib,code_sha256=cb,repeat_sha256=repeat_hash,outputs_sha256={f.name:sha(f) for f in sorted(run.iterdir()) if f.is_file()})); print('funnel_075_production: PASS',flush=True)

if __name__=='__main__':
    try: main()
    except prev.Failure as e: print('funnel_075_production: FAIL ('+str(e)+'); do not use partial outputs',file=sys.stderr); sys.exit(1)
    except Exception as e: print('funnel_075_production: FAIL ('+type(e).__name__+'); do not use partial outputs',file=sys.stderr); sys.exit(1)
