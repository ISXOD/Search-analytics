"""Boundary sensitivity, primary model only. Local verified snapshot, no fact rescans."""
import argparse
from collections import Counter, defaultdict
import datetime as dt
from itertools import zip_longest
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid
import run_funnel_076 as dyn
import run_funnel_074_synthetic as m15ref

syn, prev, attr, m74, ref = dyn.syn, dyn.prev, dyn.attr, dyn.m74, dyn.ref
ROOT, SQL, METRICS = dyn.ROOT, dyn.SQL, dyn.METRICS
require, sha, rows, SID = prev.require, attr.sha, attr.rows, attr.SID
SCOPES=('baseline','exclude_1h','exclude_24h','exclude_log_1h','exclude_log_24h')
HOUR=3600000
POP=dyn.POPFIELDS
STATS=('attributed','ambiguous_query_tie','no_eligible_query')
FIDS=(('M13','cooccurrence'),('M14','sequential'),('M15','last_touch'))


def bounds(times):
    out=dict(b_lo=None,b_hi=None,q_lo=None,q_hi=None)
    for t in times:
        for k in ('b','q'):
            for ext,field,fn in [('lo','first',min),('hi','last',max)]:
                x=t[k+'_'+field+'_ms']; key=k+'_'+ext
                if x is not None: out[key]=x if out[key] is None else fn(out[key],x)
    lo=[out[k] for k in ('b_lo','q_lo') if out[k] is not None]; hi=[out[k] for k in ('b_hi','q_hi') if out[k] is not None]
    return dict(out,global_lo=min(lo,default=None),global_hi=max(hi,default=None))


def mask(t,g):
    def distance(k):
        low=t[k+'_first_ms']; high=t[k+'_last_ms']
        if low is None: return (None,None)
        return (min(low-g['global_lo'],g['global_hi']-high),min(low-g[k+'_lo'],g[k+'_hi']-high))
    bb,qq=distance('b'),distance('q'); ds=[min((x for x in (bb[i],qq[i]) if x is not None),default=None) for i in range(2)]
    require(all(x is None or x>=0 for x in ds),'boundary_distance_negative')
    return sum(1<<i for i,(d,w) in enumerate(((ds[0],HOUR),(ds[0],24*HOUR),(ds[1],HOUR),(ds[1],24*HOUR)),1) if d is not None and d<=w)


def control_excluded(t,g):
    # Independent interval membership of endpoints; no distance/min-of-distances test.
    out=[]
    for i,(perlog,w) in enumerate(((False,HOUR),(False,24*HOUR),(True,HOUR),(True,24*HOUR)),1):
        hit=False
        for k in ('b','q'):
            l,h=g[(k if perlog else 'global')+'_lo'],g[(k if perlog else 'global')+'_hi']
            for v in (t[k+'_first_ms'],t[k+'_last_ms']):
                if v is not None and (l<=v<=l+w or h-w<=v<=h): hit=True
        if hit: out.append(i)
    return out


def contribution(s,stream,strict,weak):
    h=int(s['b_rows']>0 and s['q_rows']>0); pos=int(h and s['c_rows']>0)
    q=[r for r in stream if r['record_kind']=='query']; a=[r for r in stream if r['record_kind']=='action']
    require(len(q)==s['q_rows'] and len(a)==s['a_rows']+s['p_rows'] and len(q)+len(a)==len(stream),'control_counts')
    keys={syn.key(r) for r in a}; require(len(keys)==len(a),'action_key_duplicate')
    for ls in (strict,weak):
        require(len(ls)==len(a) and {attr.AK(r)[-2:] for r in ls}==keys,'link_action_keys')
    # Common case: browsing-only sessions with no target actions or queries.
    if not stream:
        require(s['b_rows']>0 and s['q_rows']==s['a_rows']==s['p_rows']==0,'empty_control_session')
        return Counter(d_u=1,d_b=1,d_b_rows=s['b_rows'])
    E={syn.key(r) for r in q if h and ref.eligible(r,False)}
    require(len(E)==(s['e_rows'] if h else 0),'eligible_count')
    ke=int(h and not pos and s['empty_rows']==s['q_rows']); un=int(h and not pos and s['empty_rows']<s['q_rows'])
    c=Counter(dict(d_u=1,d_b=int(s['b_rows']>0),d_s=int(s['q_rows']>0),d_h=h,d_b_rows=s['b_rows'],d_q=s['q_rows'],d_add_rows=s['a_rows'],d_purchase_rows=s['p_rows'],d_ba=int(s['a_rows']>0),d_bp=int(s['p_rows']>0),d_e=len(E),d_h_known_empty=ke,d_h_unknown=un))
    co,se,t3,t4=dyn.stage_counts(s,stream)
    wins=[r for r in strict if r['attribution_status']=='attributed']; ww=[r for r in weak if r['attribution_status']=='attributed']
    require(all(ref.qk(r) in E for r in wins+ww),'winner_subset_E')
    aw=[r for r in wins if r['action_type']=='add']; pw=[r for r in wins if r['action_type']=='purchase']
    # Extrema in identical selected-query/SKU group; independent synthetic reference enumerates pairs.
    def complete(ls,strict_order):
        aa={}; pp={}
        for r in ls:
            k=(*ref.qk(r),r['product_sku']); v=r['action_epoch_ms']
            if r['action_type']=='add': aa[k]=min(aa.get(k,v),v)
            else: pp[k]=max(pp.get(k,v),v)
        return any(aa[k]<pp[k] if strict_order else aa[k]<=pp[k] for k in aa.keys()&pp.keys())
    n2=int(h and s['i_rows']>0); n3=int(n2 and bool(aw)); n4=int(n3 and complete(wins,True)); sku=(h,n2,n3,n4)
    require(all(x<=y<=z for x,y,z in zip(sku,se,co)),'session_stagewise_subset')
    for (r,_),ns in zip(FIDS,(co,se,sku)):
        require(list(ns)==sorted(ns,reverse=True),'session_funnel_monotonic')
        c.update({r+'_n'+str(i):v for i,v in enumerate(ns,1)})
    ti=int(n2 and not n4 and complete(ww,False)); tf=int(n2 and not n4 and complete(wins,False))
    c.update(m14_tie3=t3,m14_tie4=t4,m15_tie3=int(n2 and not n3 and any(r['action_type']=='add' for r in ww)),m15_tie4=int(ti or tf),m15_tie_inclusive=ti,m15_tie_fixed=tf,d_attributed_add=len(aw),d_attributed_purchase=len(pw),d_attributed_purchase_sessions=int(bool(pw)),d_attributed_purchase_queries=len({ref.qk(r) for r in pw}))
    for r in strict:
        require(r['action_type'] in ('add','purchase') and r['attribution_status'] in STATS,'action_status_domain')
        c[r['action_type']+'_'+r['attribution_status']]+=1
    require(sum(c['add_'+k] for k in STATS)==s['a_rows'] and sum(c['purchase_'+k] for k in STATS)==s['p_rows'],'status_partition')
    return c


def aggregate(sessions,times,control,strict,weak,g):
    groups=[m74.group_cursor(rr,SID) for rr in (control,strict,weak)]
    buckets=defaultdict(Counter); excluded=[Counter() for _ in SCOPES]; last=None
    for s,t in zip_longest(sessions,times):
        require(s is not None and t is not None,'session_time_count'); sid=s['sid']; require(last is None or sid>last,'session_order'); last=sid
        dyn.valid_cohort(t,s)
        st,ls,lw=(take(sid) for take,_ in groups)
        c=contribution(s,st,ls,lw)
        m=mask(t,g); control_ids=control_excluded(t,g)
        require(m==sum(1<<i for i in control_ids),'boundary_membership_control')
        buckets[m].update(c)
        for i in control_ids: excluded[i].update(c)
    for _,end in groups: end()
    result=reduce_buckets(buckets); base=result['baseline']
    for i,scope in enumerate(SCOPES):
        expected=Counter({k:base[k]-excluded[i][k] for k in base})
        require(result[scope]==expected,'independent_subtraction_control')
    return result,buckets


def reduce_buckets(buckets):
    out={scope:Counter() for scope in SCOPES}
    for m,c in buckets.items():
        for i,scope in enumerate(SCOPES):
            if not (m & (1<<i)): out[scope].update(c)
    return out


def render(totals):
    funnels=[]; metrics=[]; coverage=[]; pops=[]; comparison=[]
    for scope,c in totals.items():
        base=totals['baseline']; common=dict(scope=scope,date_basis='full_snapshot_boundary_sensitivity',period_start=None,period_end=None,methodology_version='1.0')
        require(all(0<=c[k]<=base[k] for k in c),'scenario_subset')
        pops.append(dict(common,model_id='population',**{k:c[k] for k in POP},d_e=c['d_e'],excluded_sessions=base['d_u']-c['d_u'],excluded_queries=base['d_q']-c['d_q'],excluded_sessions_rate=syn.rate(base['d_u']-c['d_u'],base['d_u']),excluded_queries_rate=syn.rate(base['d_q']-c['d_q'],base['d_q'])))
        for rid,model in FIDS:
            ns=[c[rid+'_n'+str(i)] for i in range(1,5)]
            require(ns[0]==c['d_h'] and ns==sorted(ns,reverse=True),'scenario_funnel')
            require(all(c['M15_n'+str(i)]<=c['M14_n'+str(i)]<=c['M13_n'+str(i)] for i in range(1,5)),'scenario_stage_subset')
            for i,n in enumerate(ns,1):
                p=ns[max(0,i-2)]; row=dict(common,record_id=rid,model_id=model,stage=i,sessions_count=n,cumulative_denominator=ns[0],step_denominator=p,cumulative_rate=syn.rate(n,ns[0]),step_rate=syn.rate(n,p),loss_count=p-n if i>1 else None,loss_rate=syn.rate(p-n,p) if i>1 else None,d_h_known_empty=c['d_h_known_empty'],d_h_unknown=c['d_h_unknown'],known_empty_rate=syn.rate(c['d_h_known_empty'],ns[0]),unknown_rate=syn.rate(c['d_h_unknown'],ns[0]),d_tie_n3_only=c['m14_tie3'] if rid=='M14' else c['m15_tie3'] if rid=='M15' else None,d_tie_n4_only=c['m14_tie4'] if rid=='M14' else c['m15_tie4'] if rid=='M15' else None,d_tie_inclusive_n4_only=c['m15_tie_inclusive'] if rid=='M15' else None,d_tie_fixed_n4_only=c['m15_tie_fixed'] if rid=='M15' else None)
                funnels.append(row)
        for rid,n,d in [('M23','d_attributed_purchase','d_purchase_rows'),('M24','d_attributed_purchase_sessions','d_b'),('M25','d_attributed_purchase_queries','d_e'),('M26','d_attributed_add','d_add_rows')]:
            require(0<=c[n]<=c[d],'scenario_metric_bounds')
            metrics.append(dict(common,record_id=rid,model_id='last_touch',numerator=c[n],denominator=c[d],value=syn.rate(c[n],c[d]),unit='percent'))
        for action,rid,den in [('add','M26','d_add_rows'),('purchase','M23','d_purchase_rows')]:
            require(sum(c[action+'_'+k] for k in STATS)==c[den],'scenario_status_partition')
            for k in STATS: coverage.append(dict(common,record_id=rid,model_id='last_touch',status=k,numerator=c[action+'_'+k],denominator=c[den],value=syn.rate(c[action+'_'+k],c[den]),unit='percent'))
    for rs,fields,rate_fields in [(funnels,('record_id','model_id','stage'),('cumulative_rate','step_rate','loss_rate')),(metrics,('record_id','model_id'),('value',))]:
        bl={tuple(r[k] for k in fields):r for r in rs if r['scope']=='baseline'}
        for r in rs:
            b=bl[tuple(r[k] for k in fields)]
            for field in rate_fields:
                x,y=b[field],r[field]
                nkey,dkey= ('numerator','denominator') if field=='value' else ('loss_count','step_denominator') if field=='loss_rate' else ('sessions_count','cumulative_denominator' if field=='cumulative_rate' else 'step_denominator')
                comparison.append(dict(scope=r['scope'],record_id=r['record_id'],model_id=r['model_id'],stage=r.get('stage'),rate_type=field,baseline_numerator=b[nkey],baseline_denominator=b[dkey],scenario_numerator=r[nkey],scenario_denominator=r[dkey],baseline_value=x,scenario_value=y,delta_pp=None if x is None or y is None else y-x))
    for rr,keys in [(funnels,('scope','record_id','model_id','stage')),(metrics,('scope','record_id','model_id')),(coverage,('scope','record_id','status')),(pops,('scope',)),(comparison,('scope','record_id','model_id','stage','rate_type'))]:
        require(len(rr)==len({tuple(r[k] for k in keys) for r in rr}),'boundary_output_keys')
    return funnels,metrics,coverage,pops,comparison


def compare_snapshot(f,m,oldf,oldm):
    fields=dyn.FFIELDS
    require(len(oldf)==12 and {(r['record_id'],int(r['stage'])) for r in oldf}=={(r,i) for r,_ in FIDS for i in range(1,5)},'prior_funnel_keys')
    require(len(oldm)==4 and {r['record_id'] for r in oldm}=={'M23','M24','M25','M26'},'prior_metric_keys')
    for r in oldf:
        x=next((x for x in f if x['scope']=='baseline' and x['record_id']==r['record_id'] and x['stage']==int(r['stage'])),None); require(x is not None,'snapshot_stage')
        dyn.compare_fields(r,{k:x[k] for k in fields})
        if r['record_id'] in ('M14','M15'):
            dyn.compare_fields(r,{k:x[k] for k in ('d_tie_n3_only','d_tie_n4_only')})
        if r['record_id']=='M15': dyn.compare_fields(r,{k:x[k] for k in ('d_tie_inclusive_n4_only','d_tie_fixed_n4_only')})
    for r in oldm:
        x=next(x for x in m if x['scope']=='baseline' and x['record_id']==r['record_id']); dyn.compare_fields(r,{k:x[k] for k in ('numerator','denominator','value')})


def synthetic():
    cases=ref.m15.cases()+[('edges_075',*syn.normalize(syn.load('funnel_075_edges.json'))),('cross_week_unknown',*dyn.boundary_fixture())]
    # Exact inclusive thresholds, +/-1 ms, unequal log coverages and no valid times.
    b,q=syn.normalize(syn.load('metrics_synthetic_fixture.json')); b0=b[0]; q0=q[0]; base=1578000000000; b=[]; q=[]
    for i,x in enumerate((0,HOUR-1,HOUR,HOUR+1,24*HOUR-1,24*HOUR,24*HOUR+1,3*24*HOUR,None)):
        sid=syn.encode('boundary_'+str(i),'session'); t=None if x is None else base+x
        b.append(dict(b0,session_id_hash=sid,source_row_number=i+1,event_epoch_ms=t,timestamp_valid=int(t is not None)))
        tq=None if t is None else t+1000
        q.append(dict(q0,session_id_hash=sid,source_row_number=i+1,event_epoch_ms=tq,timestamp_valid=int(tq is not None)))
    cases.append(('exact_boundaries',b,q))
    for name,b,q in cases:
        ft=dyn.fixture_times(b,q); g=bounds(ft); ls=sorted(ref.oracle(b,q,'last_touch'),key=attr.AK); weak=sorted(m15ref.inclusive_reference(b,q),key=attr.AK)
        result,buckets=aggregate(iter(m74.source_sessions(b,q)),iter(ft),iter(m74.fixture_stream(b,q)),iter(ls),iter(weak),g)
        for i,scope in enumerate(SCOPES):
            # Direct row-level scan against fixed original boundaries, then recalculate links on retained sessions from scratch.
            excluded=set()
            if i:
                perlog=i>=3; w=HOUR if i in (1,3) else 24*HOUR
                for k,rr in [('b',b),('q',q)]:
                    for r in rr:
                        if not dyn.valid(r) or not attr.valid_time(r): continue
                        v=r['event_epoch_ms']; p=k if perlog else 'global'
                        if abs(v-g[p+'_lo'])<=w or abs(v-g[p+'_hi'])<=w: excluded.add(SID(r))
            bb=[r for r in b if SID(r) not in excluded]; qq=[r for r in q if SID(r) not in excluded]; c=result[scope]
            f13,_=syn.oracle(bb,qq); f14,_=dyn.m14.reference(bb,qq); f15,mm,_,diag,_,_=m15ref.reference(bb,qq)
            require(all(c[k]==f13[0][k] for k in POP),'synthetic_boundary_population')
            for rid,ff in [('M13',f13),('M14',f14),('M15',f15)]: require([c[rid+'_n'+str(j)] for j in range(1,5)]==[r['sessions_count'] for r in ff],'synthetic_boundary_funnel')
            f,m,_,_,_=render({'baseline':c}); compare_snapshot(f,m,f13+f14+f15,mm)
            require(c['d_e']==diag['d_e'] and c['d_attributed_purchase_queries']==diag['d_attributed_purchase_queries'],'synthetic_boundary_E')
            # All actions in retained sessions keep identical full strict attribution.
            again=sorted(ref.oracle(bb,qq,'last_touch'),key=attr.AK); require(again==[r for r in ls if SID(r) not in excluded],'synthetic_filtered_links_equivalence')
            if name=='base' and i in (1,2):
                expected={syn.encode(s,'session') for s in syn.load('metrics_expected_results.json')['boundary_sessions_union_hours_inclusive'][str(1 if i==1 else 24)]}; require(excluded==expected,'pinned_boundary_fixture')
            if name=='exact_boundaries' and i in (1,2):
                inside=(0,1,2) if i==1 else (0,1,2,3,4,5)
                outside=(3,8) if i==1 else (6,8)
                require(all(syn.encode('boundary_'+str(j),'session') in excluded for j in inside) and all(syn.encode('boundary_'+str(j),'session') not in excluded for j in outside),'pinned_inclusive_boundary')
        require(render(result)==render(reduce_buckets(dict(reversed(list(buckets.items()))))),'synthetic_repeat')
        print(name+': PASS (5 boundary scenarios; direct row-level control)',flush=True)
    print('funnel_077_synthetic: PASS; production: NOT_RUN',flush=True)


def main():
    p=argparse.ArgumentParser(); p.add_argument('--reference-only',action='store_true'); p.add_argument('--approve-production',action='store_true')
    for k in ('base-final','m13-run','m14-run','attribution-run','m15-run','models-run','dynamics-run'): p.add_argument('--'+k,type=Path)
    a=p.parse_args(); synthetic()
    if not a.approve_production: return
    require(not a.reference_only,'reference_only_conflict'); syn.environment()
    paths=(a.base_final,a.m13_run,a.m14_run,a.attribution_run,a.m15_run,a.models_run,a.dynamics_run); require(all(paths),'input_paths_required')
    base,r71,r72,r73,r74,r75,r76=[x.resolve() for x in paths]
    for d,prefix in zip((base,r71,r72,r73,r74,r75,r76),('final_','funnel_071_','funnel_072_','funnel_073_','funnel_074_','funnel_075_','funnel_076_')): require(d.is_dir() and d.parent==METRICS.resolve() and d.name.startswith(prefix),'input_directory')
    run=METRICS/('funnel_077_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); run.mkdir(parents=True,exist_ok=False)
    for ext in ('json','tsv','txt'): require(subprocess.run(['git','check-ignore','-q',(run.relative_to(ROOT)/('probe.'+ext)).as_posix()],cwd=ROOT).returncode==0,'ignore_guard')
    print('local_run_directory:',run.relative_to(ROOT),flush=True)
    require(shutil.disk_usage(run).free>=2*2**30,'disk_guard')
    profile=[]
    def phase(label,fn):
        print(label+': RUN',flush=True); start=time.perf_counter(); cpu=time.process_time(); result=fn(); w=time.perf_counter()-start; c=time.process_time()-cpu
        profile.append(dict(phase=label,wall_seconds=w,python_cpu_seconds=c)); print(f'{label}: PASS (wall {w:.2f}s; Python CPU {c:.2f}s)',flush=True); return result
    rel=lambda f:f.resolve().relative_to(ROOT).as_posix()
    specs=[(base,['snapshot.tsv','boundary.tsv','source_metadata.tsv']),(r71,['population_m13.jsonl','source_metadata.tsv']),(r72,['sequential_m14.jsonl','source_metadata.tsv']),(r73,['attribution_last_touch.jsonl','attribution_control_stream.jsonl','source_metadata.tsv']),(r74,['session_input.jsonl','inclusive_diagnostic_links.jsonl','funnel_m15.tsv','attribution_metrics.tsv','m15_diagnostics.json','source_metadata.tsv']),(r75,['source_metadata.tsv']),(r76,['session_time_input.jsonl','source_metadata.tsv'])]
    def fingerprint(files): return {rel(f):sha(f) for f in files}
    inputs=[f for d,names in specs for f in [d/'manifest.json',*[d/n for n in names]]]
    mans={d:json.loads((d/'manifest.json').read_text(encoding='utf-8-sig')) for d,_ in specs}
    def verify_inputs():
        ib=fingerprint(inputs); anchor=mans[r76]; ancestors={k.replace('\\','/'):v for k,v in anchor['inputs_sha256'].items()}
        for d,names in specs:
            man=mans[d]; require(man['methodology_version']=='1.0' and (d==base or man['checks']=='PASS'),'prior_manifest_status')
            for name in names: require(man['outputs_sha256'].get(name)==ib[rel(d/name)],'prior_output_hash')
            if d!=r76:
                for f in [d/'manifest.json',d/'source_metadata.tsv']:
                    require(ancestors.get(rel(f))==ib[rel(f)],'076_manifest_chain')
            for name in names:
                f=d/name
                if rel(f) in ancestors: require(ancestors[rel(f)]==ib[rel(f)],'076_consumed_hash')
        return ib
    ib=phase('verified_input_hashes',verify_inputs)
    code=[ROOT/k.replace('\\','/') for k in mans[r76]['code_sha256']]; code.extend([Path(__file__),SQL/'BOUNDARY_077.md']); cb=fingerprint(code)
    require(all(cb[k.replace('\\','/')]==v for k,v in mans[r76]['code_sha256'].items()),'upstream_code_changed')
    meta=(ROOT/'sql/metrics/07_source_metadata.sql').read_text(encoding='utf-8-sig')
    def source():
        r=subprocess.run(syn.CLIENT,input=meta,encoding='utf-8',stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=ROOT,timeout=330); require(r.returncode==0,'source_metadata_SQL_failed'); return prev.source_meta([json.loads(l) for l in r.stdout.splitlines() if l.strip()])
    before=phase('source_before',source); require(all(before==prev.source_meta(prev.tsv(d/'source_metadata.tsv')) for d,_ in specs),'source_reconciliation')
    print('prior_source_and_key_preflight_reused: PASS (no new full fact scans)',flush=True)
    times=r76/'session_time_input.jsonl'; g=phase('boundary_endpoints',lambda:bounds(rows(times)))
    def calc(): return aggregate(rows(r74/'session_input.jsonl'),rows(times),rows(r73/'attribution_control_stream.jsonl'),rows(r73/'attribution_last_touch.jsonl'),rows(r74/'inclusive_diagnostic_links.jsonl'),g)
    result,buckets=phase('one_pass_boundary_aggregation',calc); f,m,c,pop,comp=render(result)
    def reconcile():
        compare_snapshot(f,m,list(rows(r71/'population_m13.jsonl'))+list(rows(r72/'sequential_m14.jsonl'))+prev.tsv(r74/'funnel_m15.tsv'),prev.tsv(r74/'attribution_metrics.tsv'))
        baseline=prev.baseline_counts(base/'snapshot.tsv'); require(all(result['baseline'][k]==v for k,v in baseline.items()),'baseline_pop')
        expected={}
        for r in prev.tsv(base/'boundary.tsv'):
            if r['record_id'].lower() in POP:
                key=(r['scope'],r['record_id'].lower()); require(key not in expected,'stage06_boundary_duplicate'); expected[key]=int(r['numerator'])
        require(expected=={(s,k):result[s][k] for s in SCOPES for k in POP},'stage06_boundary_population')
        old=json.loads((r74/'m15_diagnostics.json').read_text(encoding='utf-8-sig')); bl=result['baseline']; require(all(bl[k]==old[k] for k in ('d_e','d_attributed_add','d_attributed_purchase','d_attributed_purchase_sessions','d_attributed_purchase_queries')),'baseline_attribution_diagnostics')
        require(old['d_ambiguous_rows']==bl['add_ambiguous_query_tie']+bl['purchase_ambiguous_query_tie'] and old['d_no_eligible_rows']==bl['add_no_eligible_query']+bl['purchase_no_eligible_query'],'baseline_status_reconciliation')
        for group in (('exclude_1h','exclude_24h'),('exclude_log_1h','exclude_log_24h')):
            require(all(result[group[1]][k]<=result[group[0]][k] for k in bl),'nested_scenarios')
    phase('snapshot_and_stage06_boundary_reconciliation',reconcile)
    phase('compact_repeat',lambda:require(render(reduce_buckets(dict(reversed(list(buckets.items())))))==(f,m,c,pop,comp),'compact_repeat'))
    after=phase('source_after',source); require(before==after,'source_changed')
    phase('input_and_code_unchanged',lambda:require(ib==fingerprint(inputs) and cb==fingerprint(code),'input_or_code_changed'))
    for name,rr in [('funnel_boundary.tsv',f),('attribution_boundary.tsv',m),('attribution_coverage_boundary.tsv',c),('boundary_populations.tsv',pop),('boundary_comparison.tsv',comp),('performance.tsv',profile)]: prev.save_tsv(run/name,rr)
    prev.save_json(run/'boundary_metadata.json',g); prev.save_json(run/'boundary_components.json',{k:dict(v) for k,v in result.items()}); prev.save_tsv(run/'source_metadata.tsv',after)
    prev.save_json(run/'manifest.json',dict(methodology_version='1.0',checks='PASS',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=ib,code_sha256=cb,outputs_sha256={f.name:sha(f) for f in sorted(run.iterdir()) if f.is_file()},note='Primary model only. Verified immutable local snapshot; no new key scan; repeat compact reducer, not complete extraction.'))
    print('funnel_077_production: PASS',flush=True)

if __name__=='__main__':
    try: main()
    except prev.Failure as e: print('funnel_077: FAIL ('+str(e)+'); do not use partial outputs',file=sys.stderr); sys.exit(1)
    except Exception as e: print('funnel_077: FAIL ('+type(e).__name__+'); do not use partial outputs',file=sys.stderr); sys.exit(1)
