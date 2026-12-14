"""09.3: exploratory cluster inference on frozen session contributions, stdlib."""
import argparse
from collections import Counter
from fractions import Fraction as F
import datetime as dt
import math
import random
from statistics import median, NormalDist
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

import run_statistics_092b as B
import run_statistics_091a_synthetic as O
A=B.A; P=B.P; ROOT=B.ROOT; MET=B.MET; need=B.need
PRE='statistics_092b_20261214T030756Z_bb19f574'
FILES=('inference.json','simulation.json','source_metadata.tsv','manifest.json')
Z=NormalDist().inv_cdf(.975)


def definitions(plan,entries):
    ids={(e['record_id'],e['segment_type'],e['entry_index']):e['component_id'] for e in entries}
    need(len(ids)==len(entries),'unique_component_index'); out=[]
    for g in plan['family_groups']:
        k=(g['record_id'],g['segment_type']); pool=g['peer_pool_entry_indices']
        need(pool==[i for i,e in enumerate(g['entries']) if e['peer_eligible']],'peer_pool')
        for i,e in enumerate(g['entries']):
            peers=[j for j in pool if j!=i]
            cids=[ids[(*k,j)] for j in [i,*peers]]
            for j,c in zip([i,*peers],cids):
                x=entries[c]; y=g['entries'][j]
                need((x['segment_status'],x['segment_key'],x['expected_n'],x['expected_d'],x['population_denominator'])==(y['segment_status'],y['segment_key'],y['n'],y['d'],y['population_denominator']),'component_plan_identity')
            spec=dict(record_id=k[0],segment_type=k[1],entry_index=i,rule='median' if k[0]=='M28' else 'pooled',component_ids=cids)
            out.append((spec,e))
    need(sum(e['in_family'] for s,e in out)==plan['family_size'],'family_count')
    need({(s['record_id'],s['segment_type'],s['entry_index']) for s,e in out if e['selected']}=={(s['record_id'],s['segment_type'],s['entry_index']) for s in plan['selected']},'selected_identity')
    return out


def collect(rows,defs,width,diag,benchmark_spec=None,verbose=False):
    # Pooled comparisons have few components; use one histogram per eligible
    # comparison. Selected median uses joint sparse vectors; no dense matrices.
    todo=[s for s,e in defs if e['in_family'] and (s['rule']=='pooled' or e['selected'])]
    maps=[{j:(i if s['rule']=='median' else min(i,1)) for i,j in enumerate(s['component_ids'])} for s in todo]
    counters=[Counter() for s in todo]; terms=0; patterns_count=0
    # Inverted routing, avoid visiting every unrelated comparison per session.
    routes={}
    for i,m in enumerate(maps):
        for j,k in m.items(): routes.setdefault(j,[]).append((i,k))
    def stream():
        nonlocal terms,patterns_count
        for row in rows:
            by={}
            for j,n,d in row[1]:
                for i,k in routes.get(j,()):
                    m=by.setdefault(i,{}); a,b=m.get(k,(0,0)); m[k]=(a+n,b+d)
            for i,m in by.items():
                pat=tuple((j,n,d) for j,(n,d) in sorted(m.items()))
                if pat not in counters[i]: terms+=len(pat); patterns_count+=1
                counters[i][pat]+=1
                need(terms<=3000000 and patterns_count<=300000,'pattern_resource_guard')
            yield row
    stats,G=A.repeat(stream(),width,verbose)
    need(stats==diag['components'] and G==diag['session_clusters'],'compact_repeat')
    result={}
    for s,c in zip(todo,counters):
        pat=tuple(sorted(c.items())); w=len(s['component_ids']) if s['rule']=='median' else 2
        B.validate(pat,w)
        nd=[tuple(stats[j][:2]) for j in s['component_ids']]
        if s['rule']=='pooled': nd=[nd[0],tuple(map(sum,zip(*nd[1:])))]
        need(B.totals(pat,w)==tuple(nd),'joint_projection_totals')
        result[key(s)]=pat
    return result


def key(s): return (s['record_id'],s['segment_type'],s['entry_index'])


def diagnostics(patterns,width):
    z=[[0]*7 for _ in range(width)]
    for pat,f in patterns:
        for j,n,d in pat:
            a=z[j]; a[0]+=f*n; a[1]+=f*d; a[2]+=f; a[3]+=f*d*d; a[4]=max(a[4],d); a[5]+=f*(n>0); a[6]+=f*(n<d)
    return z


def diagnostic(z):
    n,d,g,sq,mx,ev,fail=z
    return dict(n=n,d=d,contributing_clusters=g,sum_d_squared=sq,max_d=mx,event_clusters=ev,failure_clusters=fail,effective_clusters=d*d/sq if sq else None,max_denominator_share=mx/d if d else None)


def guard(z,limits):
    n,d,g,sq,mx,ev,fail=z
    return bool(d and sq and g>=limits['min_clusters'] and d*d>=limits['min_effective_clusters']*sq and ev>=limits['min_event_clusters'] and fail>=limits['min_failure_clusters'])


def variance(patterns):
    # Exact integer-centered scores avoid catastrophic cancellation; scale
    # only after summing squares. Common denominator df^2 * dr^2.
    (nf,df),(nr,dr)=B.totals(patterns,2); G=sum(f for p,f in patterns)
    if not df or not dr or G<2: return None
    den=df*df*dr*dr; sumsq=total=0
    for pat,f in patterns:
        x={j:(n,d) for j,n,d in pat}; a,b=x.get(0,(0,0)); c,d=x.get(1,(0,0))
        u=(c*dr-nr*d)*df*df-(a*df-nf*b)*dr*dr
        total+=f*u; sumsq+=f*u*u
    need(total==0,'exact_centering'); return F(G*sumsq,(G-1)*den*den)


def variance_control(patterns):
    # Independent raw cross-moment calculation with exact rational arithmetic.
    (nf,df),(nr,dr)=B.totals(patterns,2); G=sum(f for p,f in patterns)
    if not df or not dr or G<2: return None
    a=(-F(1,df), F(nf,df*df), F(1,dr), -F(nr,dr*dr)); moments=[[0]*4 for _ in range(4)]
    for pat,f in patterns:
        m={j:(n,d) for j,n,d in pat}; x=(*m.get(0,(0,0)),*m.get(1,(0,0)))
        for j in range(4):
            for k in range(4): moments[j][k]+=f*x[j]*x[k]
    return F(G,G-1)*sum(a[j]*a[k]*moments[j][k] for j in range(4) for k in range(4))


def pct(x): return None if x is None else float(100*x)


def summarize_draws(values,central):
    defined=[v for v in values if v is not None]; n=len(values)
    gaps=sorted(F(v[0],v[1]) for v in defined)
    def quant(p):
        pos=F(len(gaps)-1)*p; i=pos.numerator//pos.denominator; a=pos-i
        return pct(gaps[i]*(1-a)+gaps[min(i+1,len(gaps)-1)]*a)
    return dict(draws=n,defined=len(defined),undefined_fraction=(n-len(defined))/n,ci_pp=[quant(F(1,40)),quant(F(39,40))] if defined else None,central_switch_fraction=sum(v[2]!=central for v in defined)/len(defined) if defined else None,tie_fraction=sum(v[3] for v in defined)/len(defined) if defined else None)


def series(patterns,width,seed,count,budget=240,verbose=False):
    start=last=time.perf_counter(); values=[]
    for i in range(count):
        if time.perf_counter()-start>budget: return None
        values.append(B.draw(patterns,width,'median',seed,i))
        now=time.perf_counter()
        if verbose and now-last>=5: print(f'093 bootstrap: RUN (elapsed {now-start:.1f}s)',flush=True); last=now
    return values


def bootstrap(patterns,width,plan,verbose=False):
    base=B.statistic(B.totals(patterns,width),'median'); need(base is not None,'median_base')
    target=plan['bootstrap_target_draws']; pilot=plan['bootstrap_pilot_draws']; need(0<pilot<=target,'bootstrap_counts')
    primary=series(patterns,width,plan['bootstrap_seed'],target,verbose=verbose)
    if primary is None: return dict(status='resource_limit',ci_pp=None)
    control=series(patterns,width,plan['bootstrap_control_seed'],target,verbose=verbose)
    if control is None: return dict(status='resource_limit',ci_pp=None)
    repeat=series(patterns,width,plan['bootstrap_seed'],pilot,verbose=verbose)
    if repeat is None: return dict(status='resource_limit',ci_pp=None)
    need(repeat==primary[:pilot],'bootstrap_pilot_exact_repeat')
    a=summarize_draws(primary,base[2]); b=summarize_draws(control,base[2]); p=summarize_draws(primary[:pilot],base[2])
    ci=a['ci_pp']; cb=b['ci_pp']; status='exploratory_bootstrap'
    flags=[]
    if base[3] or any(x['tie_fraction'] and x['tie_fraction']>=.1 or x['central_switch_fraction'] and x['central_switch_fraction']>=.1 for x in (a,b)): flags.append('median_nonregular_or_unstable')
    if max(a['undefined_fraction'],b['undefined_fraction'])>.01 or ci is None or cb is None: status='bootstrap_undefined'
    elif ci[1]<=ci[0] or cb[1]<=cb[0]: status='degenerate_uncertainty'
    elif max(abs(x-y) for x,y in zip(ci,cb))>max(.05,.1*(ci[1]-ci[0])): status='monte_carlo_unstable'
    return dict(status=status,ci_pp=ci if status=='exploratory_bootstrap' else None,bootstrap_primary=a,bootstrap_control=b,bootstrap_pilot=p,observed_central_peer_positions=base[2],observed_central_tie=base[3],flags=flags)


def analyze(defs,projections,diag,plan,verbose=False):
    records=[]; limits=plan['guards']; all_stats=diag['components']
    for s,e in defs:
        ids=s['component_ids']; z=[all_stats[j] for j in ids]; n,d=z[0][:2]; rate=F(n,d) if d else None; ref=None; rn=rd=None
        if s['rule']=='pooled' and len(z)>=2:
            rn=sum(x[0] for x in z[1:]); rd=sum(x[1] for x in z[1:]); ref=F(rn,rd) if rd else None
        elif s['rule']=='median' and len(z)>=3: ref=median(F(x[0],x[1]) for x in z[1:])
        g=ref-rate if ref is not None and rate is not None else None
        need(pct(g)==e['gap_pp'] and pct(ref)==e['reference_percent'] and (rn,rd)==(e['reference_n'],e['reference_d']),'frozen_gap_reference')
        r=dict(comparison=s,segment_status=e['segment_status'],segment_key=e['segment_key'],selected=e['selected'],in_family=e['in_family'],exclusion_reason=e['exclusion_reason'],focal=diagnostic(z[0]),peers=[dict(component_id=j,**diagnostic(x)) for j,x in zip(ids[1:],z[1:])],population_denominator=e['population_denominator'],coverage_percent=e['coverage_percent'],rate_percent=pct(rate),reference_percent=pct(ref),reference_n=rn,reference_d=rd,gap_pp=pct(g),relative_gap_percent=pct(g/ref) if g is not None and ref else None,union_clusters=None,pooled_reference=None,ci_pp=None,se_pp=None,p_raw=None,p_holm=None,p_reason='outside_family' if not e['in_family'] else 'not_computed',status='outside_family' if not e['in_family'] else 'median_not_prioritized',flags=[],practical_thresholds_pp=plan['practical_thresholds_pp'])
        patterns=projections.get(key(s));
        if patterns is not None:
            width=len(z) if s['rule']=='median' else 2; zz=diagnostics(patterns,width); r['union_clusters']=sum(f for p,f in patterns)
            need(zz[0]==z[0],'focal_cluster_diagnostics')
            if s['rule']=='median': need(zz==z,'median_cluster_diagnostics')
            else: r['pooled_reference']=diagnostic(zz[1])
            if not all(guard(x,limits) for x in zz): r.update(status='insufficient_clusters_or_events',p_reason='insufficient_clusters_or_events')
            elif s['rule']=='pooled':
                v=variance(patterns); need(v==variance_control(patterns),'independent_delta_repeat'); se=math.sqrt(float(v)) if v is not None else 0.
                if se<=0 or not math.isfinite(se): r.update(status='degenerate_uncertainty',p_reason='degenerate_uncertainty')
                else:
                    ci=[100*(float(g)-Z*se),100*(float(g)+Z*se)]; p=math.erfc(abs(float(g)/se)/math.sqrt(2)); flags=[]
                    if ci[0]<-100 or ci[1]>100: flags.append('normal_ci_outside_parameter_range')
                    if p==0: p=math.ulp(0.0); flags.append('p_underflow_upper_bound')
                    r.update(status='exploratory_delta',ci_pp=ci,se_pp=100*se,p_raw=p,p_reason=None,flags=flags)
            else:
                r.update(bootstrap(patterns,width,plan,verbose)); r['p_reason']='median_formal_test_not_planned'
        elif e['in_family']: r['p_reason']='median_formal_test_not_planned'
        records.append(r)
    fam=[r for r in records if r['in_family']]; need(len(fam)==plan['family_size'],'holm_family_size')
    for r,p in zip(fam,O.holm([r['p_raw'] for r in fam])):
        r['p_holm']=p
    for r in records:
        r['holm_reject_exploratory']=None if r['p_holm'] is None else r['p_holm']<plan['alpha']
    return records


def simulate():
    # Clustered binary outcomes, each group's queries share latent Bernoulli
    # result within session, with positive cross-side correlation via shared U.
    rng=random.Random(93001); out=[]
    for diff in (0.,.10):
        reject=covered=naive=0; trials=250; G=250
        for _ in range(trials):
            rows=[]
            for i in range(G):
                u=rng.random(); v=u if rng.random()<.5 else rng.random()
                a=3*int(u<.25); b=4*int(v<.25+diff); rows.append(((0,a,3),(1,b,4)))
            pat=tuple(sorted(Counter(rows).items())); nd=B.totals(pat,2); g=float(F(*nd[1])-F(*nd[0])); se=math.sqrt(float(variance(pat)))
            reject+=abs(g)>Z*se; covered+=abs(g-diff)<=Z*se
            r1,r2=(float(F(*x)) for x in nd); naive_se=math.sqrt(r1*(1-r1)/nd[0][1]+r2*(1-r2)/nd[1][1]); naive+=abs(g)>Z*naive_se
        out.append(dict(true_gap_pp=100*diff,trials=trials,clusters_per_trial=G,cluster_rejection_fraction=reject/trials,cluster_coverage_fraction=covered/trials,naive_query_rejection_fraction=naive/trials))
    need(.005<=out[0]['cluster_rejection_fraction']<=.15 and out[1]['cluster_rejection_fraction']>out[0]['cluster_rejection_fraction'] and out[0]['cluster_coverage_fraction']>=.85,'simulation_sanity')
    return out


def selftest():
    rows=[[(2,3),(0,1),(1,2)],[(0,4),(2,2),(0,0)],[(1,1),(0,0),(0,3)],[(0,0),(1,1),(1,1)]]
    def pat(r): return tuple(sorted(Counter(tuple((j,n,d) for j,(n,d) in enumerate([x[0],tuple(map(sum,zip(*x[1:])))]) if d) for x in r).items()))
    need(variance(pat(rows))==O.exact_variance_oracle(rows),'independent_exact_variance')
    paired=[[(1,1),(1,1)],[(0,1),(0,1)]]; need(variance(pat(paired))==0,'paired_degenerate')
    need(variance(pat(rows*100))==O.exact_variance_oracle(rows*100),'frequency_variance')
    lim=dict(min_clusters=50,min_effective_clusters=30,min_event_clusters=20,min_failure_clusters=20)
    need(guard([25,50,50,50,1,25,25],lim) and not guard([0,50,50,50,1,0,50],lim),'guard')
    need(O.holm([.01,None,.03,.04])==[.04,None,.09,.09],'holm_missing_slots')
    values=[(i,100,(1,),False) for i in range(101)]+[None]
    sm=summarize_draws(values,(1,)); need(sm['ci_pp']==[2.5,97.5] and sm['undefined_fraction']==1/102,'percentile_quantile')
    p=tuple(sorted(Counter([((0,0,1),(1,0,1),(2,1,1))]*60+[((0,1,1),(1,1,1),(2,0,1))]*40).items()))
    b=bootstrap(p,3,dict(bootstrap_target_draws=999,bootstrap_pilot_draws=199,bootstrap_seed=91001,bootstrap_control_seed=91002)); need(b['bootstrap_primary']['draws']==999 and b['bootstrap_control']['defined']==999,'bootstrap_dual_seed')
    # Direct independent bootstrap vs delta on clustered synthetic counts.
    pp=pat(rows*100); v=float(variance(pp)); draws=[B.draw(pp,2,'pooled',93002,i) for i in range(1999)]; xs=[float(F(*x[:2])) for x in draws if x is not None]; mv=sum(xs)/len(xs); bv=sum((x-mv)**2 for x in xs)/(len(xs)-1)
    need(.75<bv/v<1.25,'bootstrap_delta_variance_sanity')
    pipeline_selftest()
    sims=simulate(); print('093 exact_covariance_guards_holm_and_bootstrap: PASS',flush=True); print('093 synthetic_null_alternative_and_delta_bootstrap: PASS',flush=True)
    print('stage09_093_synthetic: PASS; server_tested=false',flush=True); return sims


def pipeline_selftest():
    # Build full frozen-plan shape using the earlier independent inventory
    # function. Exercise all families, excluded rows and median/pooled paths.
    Q=A.B; R=Q.O; raw=[]; codes=[]
    for m,t in Q.FAMILIES:
        ks=['1-5','6-20','21-50','51+','0'] if t=='result_size' else ['1','2-3','4-5','6-10','0'] if t=='search_count' else ['A','B','C','D'] if t=='category_l1' else ['0','1','2','3']
        pairs=[(40,200),(100,200),(60,200),(0,29)]+([(0,50)] if len(ks)==5 else [])
        pop=sum(d for n,d in pairs) if m!='M28' else 500
        for k,(n,d) in zip(ks,pairs):
            raw.append(dict(key=(m,'not_applicable' if m=='M06' else 'last_touch',t,'present',k,R.NULL),period=R.NULL,basis='full_session_snapshot' if m=='M06' else 'full_query_snapshot',n=n,d=d,p=pop))
            if m=='M28': codes.append(dict(segment_id=len(codes),segment_type=t,segment_status='present',segment_key=int(k) if t=='price_bucket' else k))
    opp,_=R.analyze(raw,[]); picked=[]
    for m,t,k,slot in [('M25','result_size','1-5','result_size_purchase'),('M28','category_l1','A','product_mix_purchase')]:
        picked.append(dict(next(r for r in opp if (r['record_id'],r['segment_type'],r['segment_key'])==(m,t,k)),shortlist_family=slot))
    plan=Q.inventory(opp,picked,Q.dictionary(codes)); plan.update(bootstrap_target_draws=999,bootstrap_pilot_draws=199)
    entries=[]; clusters=[]
    for group in plan['family_groups']:
        for i,e in enumerate(group['entries']):
            j=len(entries); entries.append(dict(component_id=j,record_id=group['record_id'],segment_type=group['segment_type'],entry_index=i,segment_status=e['segment_status'],segment_key=e['segment_key'],expected_n=e['n'],expected_d=e['d'],population_denominator=e['population_denominator']))
            # Disjoint synthetic cluster rows; overlap is separately tested by
            # exact covariance and compressed bootstrap oracles.
            clusters.extend([[j,int(k<e['n']),1]] for k in range(e['d']))
    rows=[[i+1,c] for i,c in enumerate(clusters)]; z,G=A.repeat(rows,len(entries)); diag=dict(components=z,session_clusters=G); defs=definitions(plan,entries); proj=collect(rows,defs,len(entries),diag)
    rr=analyze(defs,proj,diag,plan); need(rr==analyze(defs,proj,diag,plan),'pipeline_exact_repeat')
    need(sum(r['in_family'] for r in rr)==12 and sum(r['p_raw'] is not None for r in rr)==6 and sum(r['selected'] for r in rr)==2,'pipeline_family')
    need(all(r['p_raw'] is None for r in rr if r['comparison']['rule']=='median'),'pipeline_median_no_p')
    need(all(r['ci_pp'] is None for r in rr if not r['in_family']),'pipeline_excluded')
    print('093 synthetic_full_family_pipeline_repeat: PASS',flush=True)


def production(sims):
    start=time.perf_counter(); cpu=time.process_time(); pre=MET/PRE; a=MET/B.PRE; pl=MET/B.PLAN; fp=P.Fingerprints(ROOT)
    fp.digest(pre/'manifest.json'); bm=P.load(pre/'manifest.json'); need(bm['checks']=='PASS' and bm['protocol_version']=='0.1' and bm['methodology_version']=='1.0','092b_manifest'); anchors=P.normalized(bm['inputs_sha256'])
    def anchor(path): fp.verify(path,anchors.get(path.relative_to(ROOT).as_posix()),'092b_input_anchor'); return path
    def out(folder,manifest,name):
        path=folder/name; fp.verify(path,manifest['outputs_sha256'].get(name),'output_anchor'); return path
    am=P.load(anchor(a/'manifest.json')); pm=P.load(anchor(pl/'manifest.json'))
    need(all(m['checks']=='PASS' and m['protocol_version']=='0.1' and m['methodology_version']=='1.0' for m in (am,pm)),'prior_manifest')
    for name in ('scripts/run_statistics_092b.py','scripts/run_statistics_092a.py','scripts/run_statistics_091b.py','scripts/run_statistics_091a_synthetic.py','scripts/run_segmentation_081_preflight.py','scripts/run_segmentation_081_membership.py','scripts/run_segmentation_081_synthetic.py','docs/statistics_protocol.md','sql/metrics/statistics/BENCHMARK_092B.md','sql/metrics/statistics/CONTRIBUTIONS_092A.md'): anchor(ROOT/name)
    fp.digest(Path(__file__)); fp.digest(ROOT/'sql/metrics/statistics/INFERENCE_093.md')
    plan_path=anchor(out(pl,pm,'comparison_plan.json')); plan=P.load(plan_path); need(plan['status']=='frozen_before_new_inference' and plan['protocol_version']=='0.1' and plan['methodology_version']=='1.0' and plan['alpha']==.05 and plan['ci_level']==.95 and plan['bootstrap_target_draws']==9999 and plan['bootstrap_pilot_draws']==1999 and plan['bootstrap_seed']==91001 and plan['bootstrap_control_seed']==91002 and fp.digest(ROOT/'docs/statistics_protocol.md')==plan['protocol_sha256'],'plan_contract')
    idx=P.load(anchor(out(a,am,'component_index.json'))); diag=P.load(anchor(out(a,am,'component_diagnostics.json'))); entries=idx['component_order']; need(idx['plan_sha256']==fp.digest(plan_path) and [e['component_id'] for e in entries]==list(range(len(entries))) and len(entries)==len(diag['components']),'index_contract')
    for e,z in zip(entries,diag['components']): need(z[:2]==[e['expected_n'],e['expected_d']],'exact_marginals')
    meta=out(pre,bm,'source_metadata.tsv'); need(P.meta(P.tsv(meta))==P.meta(P.tsv(anchor(out(a,am,'source_metadata.tsv'))))==P.meta(P.tsv(anchor(out(pl,pm,'source_metadata.tsv')))),'metadata_chain')
    bench=P.load(out(pre,bm,'benchmark.json')); saved=P.load(out(pre,bm,'bootstrap_patterns.json')); need(saved['full_population'] is True and saved['plan_sha256']==fp.digest(plan_path) and saved['comparison']==B.choose(plan,entries),'benchmark_pattern_anchor')
    B.resource_preflight(); need(shutil.disk_usage(MET).free>=2*2**30,'disk_guard'); defs=definitions(plan,entries); path=anchor(out(a,am,'session_contributions.jsonl'))
    print('093 frozen_plan_code_compact_and_benchmark: PASS',flush=True)
    t=time.perf_counter(); projections=collect(A.M.rows(path),defs,len(entries),diag,verbose=True); projection_wall=time.perf_counter()-t
    if saved['comparison'] is not None:
        prev=tuple((tuple(tuple(x) for x in pat),f) for pat,f in saved['patterns']); need(prev==projections[key(saved['comparison'])],'092b_exact_pattern_reconciliation')
    print('093 joint_cluster_projections_and_exact_reconciliation: PASS',flush=True)
    t=time.perf_counter(); result=analyze(defs,projections,diag,plan,True); inference_wall=time.perf_counter()-t
    need(all((r['p_raw'] is None)==(r['p_holm'] is None) and (r['p_raw'] is None or r['p_raw']<=r['p_holm']<=1) and (r['ci_pp'] is None or r['ci_pp'][0]<=r['ci_pp'][1]) for r in result),'inference_output_guard')
    print('093 inference_family_and_output_guards: PASS',flush=True)
    run=MET/('statistics_093_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); P.git_guard(run)
    for name in FILES: need(subprocess.run(['git','check-ignore','-q',(run/name).relative_to(ROOT).as_posix()],cwd=ROOT).returncode==0,'git_ignore_guard')
    fp.stable(); run.mkdir(exist_ok=False)
    P.dump(run/FILES[0],dict(schema_version='1.0',protocol_version='0.1',methodology_version='1.0',analysis_status='exploratory',plan_sha256=fp.digest(plan_path),family_size=plan['family_size'],selected=plan['selected'],records=result,notes=['Pointwise intervals, not simultaneous; Holm over full frozen family with missing p slots set to 1 internally only.','Independent sessions is a model assumption; outcome-based selection, confounding and missing coverage remain.','Median intervals are descriptive diagnostics; no formal median p-value.','One in-process worker; resource-limited intervals remain NULL.','Unselected median comparisons retain marginal components, no union-cluster estimate.']))
    P.dump(run/FILES[1],dict(synthetic=True,results=sims)); shutil.copyfile(meta,run/FILES[2]); fp.stable()
    P.dump(run/FILES[3],dict(checks='PASS',methodology_version='1.0',protocol_version='0.1',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=fp.hashes,outputs_sha256={f:P.sha(run/f) for f in FILES[:-1]},performance=dict(projection_wall_seconds=projection_wall,inference_wall_seconds=inference_wall,wall_seconds=time.perf_counter()-start,cpu_seconds=time.process_time()-cpu),note='Computational PASS does not imply significant effects or available intervals.'))
    print('local_run_directory:',run.relative_to(ROOT).as_posix(),flush=True)
    print(f'093 profile: projection wall {projection_wall:.2f}s; inference wall {inference_wall:.2f}s; total wall {time.perf_counter()-start:.2f}s; CPU {time.process_time()-cpu:.2f}s',flush=True)
    print('stage09_093_production: PASS; exploratory_only=true; server_tested=false',flush=True)


def main():
    p=argparse.ArgumentParser(); p.add_argument('--approve-production',action='store_true'); a=p.parse_args(); sims=selftest()
    if a.approve_production: production(sims)

if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print('stage09_093: STOP ('+(str(e) if isinstance(e,P.Stop) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
