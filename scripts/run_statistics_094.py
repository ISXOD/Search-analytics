"""09.4: targeted fixed-peer descriptive sensitivity, verified local inputs only."""
import argparse
from collections import Counter, defaultdict
import datetime as dt
from fractions import Fraction
from itertools import zip_longest
from pathlib import Path
import shutil
from statistics import median
import subprocess
import sys
import tempfile
import time
import uuid

import run_statistics_093 as I
import run_statistics_092b as B
import run_statistics_092a as A
import run_statistics_091b as F
import run_funnel_077 as W
import run_segmentation_081_membership as M

P=A.P; ROOT=A.ROOT; MET=A.MET; need=P.need
PRE='statistics_093_20261214T031404Z_3ed40390'
MODELS={'first_touch':None,'last_touch_30m':30,'last_touch_60m':60}
FILES=('sensitivity.json','source_metadata.tsv','manifest.json')
SCOPES=W.SCOPES


def add(arr, j, n, d):
    arr[j][0]+=n; arr[j][1]+=d


def bounds_update(g,t):
    for k in ('b','q'):
        for suffix,field,fn in [('lo','first',min),('hi','last',max)]:
            v=t[k+'_'+field+'_ms']; key=k+'_'+suffix
            if v is not None: g[key]=v if g[key] is None else fn(g[key],v)


def stream(sessions,times,compact,width,entries,g,verbose=False):
    """Ordinal mapping proven by identical pinned source and H predicate from 092a."""
    totals={s:[[0,0] for _ in range(width)] for s in SCOPES}; pops={s:Counter() for s in SCOPES}
    it=iter(compact); ordinal=0; last=None; ends={k:None for k in ('b_lo','b_hi','q_lo','q_hi')}; start=progress=time.perf_counter()
    for s,t in zip_longest(sessions,times):
        need(s is not None and t is not None,'session_time_alignment'); sid=s['sid']; need(set(s)==F.S_FIELDS and P.S.HEX.fullmatch(sid) and (last is None or sid>last),'session_schema_order'); last=sid
        W.dyn.valid_cohort(t,s); bounds_update(ends,t)
        nb,nq,na,np=(s[k] for k in M.SF[:4]); h=bool(nb and nq); need(all(type(s[k]) is int and s[k]>=0 for k in M.SF) and nb+nq>0 and na+np<=nb,'session_counts')
        mask=W.mask(t,g); need(mask==sum(1<<j for j in W.control_excluded(t,g)),'boundary_independent_mask')
        triples=[]
        if h:
            ordinal+=1; row=next(it,None); need(row is not None and row[0]==ordinal,'compact_alignment'); triples=row[1]; prev=-1
            for j,n,d in triples:
                need(all(type(v) is int for v in (j,n,d)) and prev<j<width and 0<=n<=d and d>0,'compact_triplet'); prev=j
            sc=[(j,n,d) for j,n,d in triples if entries[j]['record_id']=='M06']; need(len(sc)==1 and sc[0][1:]==(int(np>0),1),'session_contribution_crosscheck')
            need(entries[sc[0][0]]['segment_key']==M.count_bucket(nq),'session_count_segment')
        for i,scope in enumerate(SCOPES):
            if mask & (1<<i): continue
            c=pops[scope]; c.update(d_u=1,d_b=int(bool(nb)),d_s=int(bool(nq)),d_h=int(h),d_q=nq,d_b_rows=nb,d_add_rows=na,d_purchase_rows=np,d_ba=int(bool(na)),d_bp=int(bool(np)),d_e=s['e_rows'] if h else 0,m06_n=int(h and np>0))
            for j,n,d in triples: add(totals[scope],j,n,d)
        if verbose and time.perf_counter()-progress>=10:
            progress=time.perf_counter(); print(f'094 boundary_session_stream: RUN (elapsed {progress-start:.1f}s)',flush=True)
    need(next(it,None) is None,'unconsumed_compact'); lo=[ends[k] for k in ('b_lo','q_lo') if ends[k] is not None]; hi=[ends[k] for k in ('b_hi','q_hi') if ends[k] is not None]
    need(dict(ends,global_lo=min(lo,default=None),global_hi=max(hi,default=None))==g,'boundary_endpoint_reconciliation')
    return totals,pops,ordinal


def qkey(q): return q['query_source_file_version'],q['query_source_row_number']
def winner(a): return a['selected_query_source_file_version'],a['selected_query_source_row_number']


def catalog_map(catalog, dictionary):
    catalog=list(catalog); dims=M.oracle_catalog(catalog); need(dims==M.S.catalog(catalog),'catalog_independent_projection'); codes=F.dictionary(dictionary)
    missing={codes[(t,'catalog_missing',None)] for t in ('category_l1','price_bucket')}
    out={sku:{codes[(t,st,None if k is None else str(k))] for t,st,k in seg if t in ('category_l1','price_bucket')} for sku,seg in dims.items()}
    return out,missing


def query_components(q,purchase,lookup,ids,arr):
    if not q['in_e']:
        need(not purchase,'purchase_outside_E'); return
    j=lookup[('result_size','present',M.size_bucket(q['result_size']))]; add(arr,j,int(bool(purchase)),1)
    for x in q['result']:
        if x in ids: add(arr,ids[x],int(x in purchase),1)


def alt_group(qs,links,model,sku_map,missing):
    qmap={qkey(q):q for q in qs}; need(len(qmap)==len(qs),'duplicate_query_key'); purchases=defaultdict(set); stats=Counter(); keys=set()
    for a in links:
        k=(a['action_source_file_version'],a['action_source_row_number']); need(k not in keys,'duplicate_action_key_in_session'); keys.add(k)
        typ=a['action_type']; st=a['attribution_status']; need(typ in ('add','purchase') and st in ('attributed','ambiguous_query_tie','no_eligible_query') and a['model_id']==model and a['methodology_version']=='1.0' and a['window_minutes']==MODELS[model],'alternative_link_contract'); stats[typ+'_d']+=1
        qk=winner(a)
        if st!='attributed':
            need(qk==(None,None) and a['selected_query_epoch_ms'] is None,'nonwinner_contract'); continue
        q=qmap.get(qk); need(q is not None and q['in_e']==1 and q['session_id_hash']==a['session_id_hash'],'alternative_E_session'); qt=a['selected_query_epoch_ms']; at=a['action_epoch_ms']; sku=a['product_sku']; need(type(qt) is int and type(at) is int and qt==q['event_epoch_ms'] and qt<at and (MODELS[model] is None or at-qt<=MODELS[model]*60000) and a['candidate_count']>0 and a['extreme_tie_count']==1 and P.S.HEX.fullmatch(sku or ''),'alternative_winner_contract')
        seg=sku_map.get(sku,missing); need(bool(seg) and seg<=set(q['matched_click']) and seg<=set(q['result']),'alternative_segment_membership')
        stats[typ+'_n']+=1
        if typ=='purchase': purchases[qk].update(seg)
    stats['M25_n']=len(purchases); stats['M24_n']=int(bool(purchases)); return purchases,stats


def alternatives(paths,lookup,ids,width,sku_map,missing,verbose=False):
    # Merge ordered streams by session; include action-only sessions, no filtering by winner.
    labels=['query',*MODELS]; iterators=[iter(M.grouped(paths[k])) for k in labels]; cur=[next(i,None) for i in iterators]
    totals={k:[[0,0] for _ in range(width)] for k in ['last_touch',*MODELS]}; stats={k:Counter() for k in MODELS}; start=progress=time.perf_counter()
    while any(v is not None for v in cur):
        sid=min(v[0] for v in cur if v is not None); groups=[]
        for i,v in enumerate(cur):
            if v is not None and v[0]==sid: groups.append(v[1]); cur[i]=next(iterators[i],None)
            else: groups.append([])
        qs=groups[0]
        for q in qs:
            need(set(q)==F.Q_FIELDS and (not q['purchase'] or q['in_e']==1),'membership_schema'); query_components(q,set(q['purchase']),lookup,ids,totals['last_touch'])
        for model,ls in zip(MODELS,groups[1:]):
            purchases,c=alt_group(qs,ls,model,sku_map,missing); stats[model].update(c)
            for q in qs:
                query_components(q,purchases.get(qkey(q),set()),lookup,ids,totals[model]); stats[model]['M25_d']+=q['in_e']
        if verbose and time.perf_counter()-progress>=10:
            progress=time.perf_counter(); print(f'094 alternative_link_stream: RUN (elapsed {progress-start:.1f}s)',flush=True)
    return totals,stats


def compare(spec,arr,pop,scenario,base_gap):
    pairs=[arr[j] for j in spec['component_ids']]; n,d=pairs[0]; peers=pairs[1:]; rate=Fraction(n,d) if d else None; ref=None; rn=rd=None
    if spec['rule']=='pooled':
        rn=sum(x[0] for x in peers); rd=sum(x[1] for x in peers); ref=Fraction(rn,rd) if rd else None
    elif len(peers)>=2 and all(b for a,b in peers): ref=median(Fraction(a,b) for a,b in peers)
    gap=ref-rate if ref is not None and rate is not None else None
    g=I.pct(gap); status='undefined' if g is None else 'positive' if gap>0 else 'negative' if gap<0 else 'zero'
    return dict(comparison=spec,scenario=scenario,focal_n=n,focal_d=d,peer_components=[dict(component_id=j,n=a,d=b) for j,(a,b) in zip(spec['component_ids'][1:],peers)],reference_n=rn,reference_d=rd,rate_percent=I.pct(rate),reference_percent=I.pct(ref),gap_pp=g,relative_gap_percent=I.pct(gap/ref) if gap is not None and ref else None,delta_gap_pp=g-base_gap if g is not None and base_gap is not None else None,direction=status,population_denominator=pop,coverage_percent=I.pct(Fraction(d,pop)) if pop else None,small_focal_or_peer=any(b<100 for a,b in pairs),status='descriptive_only' if g is not None else 'undefined_fixed_reference')


def exact_metric(rows,metric,scope,model=None):
    rr=[r for r in rows if r['record_id']==metric and r['scope']==scope and (model is None or r['model_id']==model)]; need(len(rr)==1,'metric_reconciliation_key'); return [int(rr[0][k]) for k in ('numerator','denominator')]


def verify_boundary(tot,pop,entries,expected,old,base):
    need(tot['baseline']==[[e['expected_n'],e['expected_d']] for e in entries],'baseline_components'); fields=('d_u','d_b','d_s','d_h','d_q','d_b_rows','d_add_rows','d_purchase_rows','d_ba','d_bp','d_e')
    for scope in SCOPES:
        need(all(pop[scope][k]==old[scope][k] for k in fields),'boundary_population_reconciliation')
        for metric,nd in [('M06',exact_metric(base,'M06',scope)),('M25',[old[scope]['d_attributed_purchase_queries'],old[scope]['d_e']])]:
            got=[sum(z[i] for e,z in zip(entries,tot[scope]) if e['record_id']==metric) for i in (0,1)]; need(got==nd,'boundary_KPI_reconciliation')
            if metric=='M06': need(got==[pop[scope]['m06_n'],pop[scope]['d_h']],'boundary_M06_independent')
        need(all(0<=n<=d<=expected[j][1] and n<=expected[j][0] for j,(n,d) in enumerate(tot[scope])),'boundary_component_subset')
    for s1,s2 in [('exclude_1h','exclude_24h'),('exclude_log_1h','exclude_log_24h')]:
        need(all(a>=b and c>=d for (a,c),(b,d) in zip(tot[s1],tot[s2])),'boundary_nested')


def verify_alternatives(tot,stats,entries,expected,snapshot,pop):
    for e,z in zip(entries,tot['last_touch']):
        if e['record_id']!='M06': need(z==expected[e['component_id']],'baseline_membership_repeat')
    for model in MODELS:
        c=stats[model]; arr=tot[model]
        for e,z in zip(entries,arr):
            if e['record_id']!='M06': need(z[1]==expected[e['component_id']][1] and 0<=z[0]<=z[1],'alternative_fixed_denominator')
        got=[sum(z[i] for e,z in zip(entries,arr) if e['record_id']=='M25') for i in (0,1)]
        need(got==[c['M25_n'],c['M25_d']]==exact_metric(snapshot,'M25','snapshot',model),'alternative_M25_reconciliation')
        for m,nd in [('M23',[c['purchase_n'],c['purchase_d']]),('M26',[c['add_n'],c['add_d']]),('M24',[c['M24_n'],pop['d_b']])]: need(nd==exact_metric(snapshot,m,'snapshot',model),'alternative_action_reconciliation')


def selftest():
    sid='a'*64; q=dict(query_source_file_version='b'*64,query_source_row_number=1,session_id_hash=sid,in_e=1,event_epoch_ms=10,matched_click=[0,1,2],result=[0,1,2],result_size=2,purchase=[0,2]); sku='c'*64
    a=dict(action_source_file_version='d'*64,action_source_row_number=1,action_type='purchase',attribution_status='attributed',model_id='first_touch',methodology_version='1.0',window_minutes=None,selected_query_source_file_version='b'*64,selected_query_source_row_number=1,selected_query_epoch_ms=10,action_epoch_ms=11,product_sku=sku,candidate_count=1,extreme_tie_count=1,session_id_hash=sid)
    p,c=alt_group([q],[a], 'first_touch',{sku:{1,2}},set()); need(p=={qkey(q):{1,2}} and c['M25_n']==1,'synthetic_alt_purchase')
    arr=[[0,0] for _ in range(4)]; query_components(q,p[qkey(q)],{('result_size','present','1-5'):0},{0:1,1:2,2:3},arr); need(arr==[[1,1],[0,1],[1,1],[1,1]],'synthetic_overlap')
    try: alt_group([q],[dict(a,selected_query_row_number=1,selected_query_epoch_ms=11)],'first_touch',{sku:{1,2}},set())
    except P.Stop: pass
    else: raise P.Stop('synthetic_bad_time_not_rejected')
    spec=dict(component_ids=[0,1,2],rule='median'); r=compare(spec,[[1,4],[1,2],[3,4]],10,'baseline',None); need(r['gap_pp']==37.5 and r['reference_n'] is None,'synthetic_median'); need(compare(spec,[[1,4],[0,0],[3,4]],10,'exclude_1h',37.5)['gap_pp'] is None,'synthetic_fixed_peer_undefined')
    s=dict(sid=sid,b_rows=2,q_rows=1,a_rows=0,p_rows=1,i_rows=1,e_rows=1,c_rows=1,empty_rows=0); t=dict(sid=sid,b_rows=2,q_rows=1,invalid_time_rows=0,b_first_ms=0,b_last_ms=10,q_first_ms=5,q_last_ms=5,cohort_ms=0); g=W.bounds([t]); es=[dict(record_id='M06',segment_key='1'),dict(record_id='M25',segment_key='1-5')]; tt,pp,G=stream([s],[t],[[1,[[0,1,1],[1,1,1]]]],2,es,g); need(G==1 and tt['baseline']==[[1,1],[1,1]] and all(tt[k]==[[0,0],[0,0]] for k in SCOPES[1:]),'synthetic_boundary'); need(pp['baseline']['d_e']==1,'synthetic_boundary_pop')
    # Full artificial file merge, including an action-only session, duplicate
    # purchase events on same q, first-touch reassignment and exact upper window.
    q2=dict(q,query_source_row_number=2,event_epoch_ms=20,purchase=[])
    q=dict(q,**{k:None for k in F.Q_FIELDS-set(q)})
    q2=dict(q2,**{k:None for k in F.Q_FIELDS-set(q2)})
    q2['purchase']=[1,2]; q['purchase']=[]
    def link(model, row, query, when):
        return dict(a,model_id=model,window_minutes=MODELS[model],action_source_row_number=row,selected_query_source_row_number=query['query_source_row_number'],selected_query_epoch_ms=query['event_epoch_ms'],action_epoch_ms=when)
    with tempfile.TemporaryDirectory() as tmp:
        files={k:Path(tmp)/(k+'.jsonl') for k in ('query',*MODELS)}
        files['query'].write_bytes(b''.join(M.line(x) for x in (q,q2)))
        for model in MODELS:
            target=q if model=='first_touch' else q2
            when=target['event_epoch_ms']+(MODELS[model] or 1)*60000
            un=dict(link(model,3,target,when),session_id_hash='f'*64,attribution_status='no_eligible_query',selected_query_source_file_version=None,selected_query_source_row_number=None,selected_query_epoch_ms=None,candidate_count=0,extreme_tie_count=0)
            files[model].write_bytes(b''.join(M.line(x) for x in (link(model,1,target,when),link(model,2,target,when),un)))
        lookup={('result_size','present','1-5'):0}; ids={0:1,1:2,2:3}
        ats,st=alternatives(files,lookup,ids,4,{sku:{1,2}},set())
        need(all(z==[[1,2],[0,2],[1,2],[1,2]] for z in ats.values()),'synthetic_full_stream_components')
        need(all(z['purchase_n']==2 and z['purchase_d']==3 and z['M25_n']==1 and z['M25_d']==2 and z['M24_n']==1 for z in st.values()),'synthetic_global_counts')
        es=[dict(component_id=i,record_id='M25' if i==0 else 'M28') for i in range(4)]
        snapshots=[dict(record_id=k,scope='snapshot',model_id=model,numerator=n,denominator=d) for model in MODELS for k,n,d in [('M25',1,2),('M23',2,3),('M26',0,0),('M24',1,2)]]
        verify_alternatives(ats,st,es,ats['last_touch'],snapshots,{'d_b':2})
        try: verify_alternatives(ats,st,es,ats['last_touch'],snapshots[:-1],{'d_b':2})
        except P.Stop: pass
        else: raise P.Stop('synthetic_bad_global_count_not_rejected')
    print('094 synthetic_fixed_peer_boundary_and_alternative_membership: PASS',flush=True)
    print('094 synthetic_full_stream_and_global_reconciliation: PASS',flush=True)
    print('stage09_094_synthetic: PASS; server_tested=false',flush=True)


def production():
    start=time.perf_counter(); cpu=time.process_time(); fp=P.Fingerprints(ROOT); inf=MET/PRE; a=MET/B.PRE; pl=MET/B.PLAN
    def rel(p): return p.relative_to(ROOT).as_posix()
    def manifest(folder,anchor=None,base=False):
        p=folder/'manifest.json'
        if anchor is not None: fp.verify(p,anchor.get(rel(p)),'manifest_chain')
        else: fp.digest(p)
        v=P.load(p); need(v['checks']==(P.BASE_CHECKS if base else 'PASS') and v['methodology_version']=='1.0','manifest_status'); return v
    def out(folder,m,name,anchor=None):
        p=folder/name; fp.verify(p,m['outputs_sha256'].get(name),'output_hash')
        if anchor is not None: fp.verify(p,anchor.get(rel(p)),'input_anchor')
        return p
    im=manifest(inf); ia=P.normalized(im['inputs_sha256']); am=manifest(a,ia); pm=manifest(pl,ia); pa=P.normalized(pm['inputs_sha256']); aa=P.normalized(am['inputs_sha256'])
    for name in ('scripts/run_statistics_093.py','scripts/run_statistics_092b.py','scripts/run_statistics_092a.py','scripts/run_statistics_091b.py','scripts/run_segmentation_081_preflight.py','scripts/run_segmentation_081_membership.py','docs/statistics_protocol.md'):
        fp.verify(ROOT/name,ia.get(name),'prior_code')
    # 077 code is anchored by its manifest; verify functions used for boundary rules.
    plan_path=out(pl,pm,'comparison_plan.json',ia); plan=P.load(plan_path); need(plan['pinned_runs']==F.RUNS and plan['protocol_version']=='0.1' and plan['status']=='frozen_before_new_inference','plan_contract')
    ip=P.load(out(inf,im,'inference.json')); idx=P.load(out(a,am,'component_index.json',ia)); diag=P.load(out(a,am,'component_diagnostics.json',ia)); entries=idx['component_order']; expected=[z[:2] for z in diag['components']]; need(ip['plan_sha256']==idx['plan_sha256']==fp.digest(plan_path) and ip['selected']==plan['selected'],'inference_plan_anchor')
    defs=I.definitions(plan,entries); selected=[(s,e) for s,e in defs if e['selected']]; ir={I.key(r['comparison']):r for r in ip['records']}; need(len(ir)==len(defs) and all(ir[I.key(s)]['comparison']==s and ir[I.key(s)]['selected']==e['selected'] and ir[I.key(s)]['gap_pp']==e['gap_pp'] for s,e in defs),'inference_identity')
    meta=out(inf,im,'source_metadata.tsv'); reference=P.meta(P.tsv(meta)); need(reference==P.meta(P.tsv(out(a,am,'source_metadata.tsv',ia)))==P.meta(P.tsv(out(pl,pm,'source_metadata.tsv',ia))),'source_chain')
    dirs={k:MET/v for k,v in plan['pinned_runs'].items()}; mans={}
    def previous(k,name,deferred=False,anchor=None):
        if k not in mans:
            mans[k]=manifest(dirs[k],pa,base=k=='06'); need(P.meta(P.tsv(out(dirs[k],mans[k],'source_metadata.tsv',pa)))==reference,'upstream_metadata')
        p=out(dirs[k],mans[k],name,None if deferred else (pa if anchor is None else anchor))
        if deferred: fp.verify(p,plan['deferred_sensitivity_inputs_sha256'].get(rel(p)),'deferred_anchor')
        return p
    fp.digest(Path(__file__)); fp.digest(ROOT/'sql/metrics/statistics/SENSITIVITY_094.md'); need(shutil.disk_usage(MET).free>=2*2**30,'disk_guard'); B.resource_preflight()
    records=[]; boundary_populations=None; alternative_global=None; limitations=['Fixed focal and peers, scenario rates recalculated, no new selection, no model × boundary cross product.','Descriptive direction only; no new p-values or CIs.','Relaxed attribution not run: different eligibility and potential outside-result links; standard M25/M28 not comparable.']
    print('094 pinned_inference_plan_and_metadata: PASS',flush=True)
    boundary_wall=alt_wall=0.; scenario_status='no_selected_comparisons'; alt_status='not_applicable_no_query_candidate'
    if selected:
        print('094 verify_boundary_inputs: RUN',flush=True)
        sessions=previous('074','session_input.jsonl'); times=previous('076','session_time_input.jsonl',True); old=P.load(previous('077','boundary_components.json',True)); base=P.tsv(previous('06','boundary.tsv',anchor=P.normalized(mans['077']['inputs_sha256'])))
        # boundary_metadata is not a deferred 091b item, but its output hash is pinned by the 077 manifest.
        g=P.load(out(dirs['077'],mans['077'],'boundary_metadata.json'))
        for name in ('scripts/run_funnel_077.py','scripts/run_funnel_076.py'):
            cb=P.normalized(mans['077']['code_sha256']); fp.verify(ROOT/name,cb.get(name),'boundary_code')
        path=out(a,am,'session_contributions.jsonl',ia); t0=time.perf_counter(); tot,pop,G=stream(M.rows(sessions),M.rows(times),M.rows(path),len(entries),entries,g,True); boundary_wall=time.perf_counter()-t0
        need(G==diag['session_clusters'],'cluster_count'); verify_boundary(tot,pop,entries,expected,old,base); boundary_populations={k:dict(v) for k,v in pop.items()}
        for s,e in selected:
            for scope in SCOPES:
                r=compare(s,tot[scope],pop[scope]['d_h' if s['record_id']=='M06' else 'd_e'],scope,e['gap_pp']); r['excluded_sessions']=pop['baseline']['d_u']-pop[scope]['d_u']; r['excluded_queries']=pop['baseline']['d_q']-pop[scope]['d_q']; records.append(r)
                if scope=='baseline': need(r['gap_pp']==e['gap_pp'] and r['reference_percent']==e['reference_percent'],'baseline_reference_reconciliation')
        scenario_status='computed'; print('094 boundary_fixed_peers_and_global_reconciliation: PASS',flush=True)
        if any(s['record_id']!='M06' for s,e in selected):
            print('094 verify_alternative_inputs: RUN',flush=True)
            paths={'query':previous('081c','query_membership.jsonl')}; dd=P.load(previous('081c','segment_dictionary.json')); catalog=previous('081b','catalog.jsonl',True); sku_map,missing=catalog_map(M.rows(catalog),dd); cfg=A.layout(plan,dd); need(cfg[0]==entries,'component_dictionary_anchor')
            for m in MODELS: paths[m]=previous('075','attribution_'+m+'.jsonl',True)
            snapshot=P.tsv(previous('078','attribution_snapshot.tsv')); t0=time.perf_counter(); ats,stats=alternatives(paths,cfg[1],cfg[2],len(entries),sku_map,missing,True); alt_wall=time.perf_counter()-t0
            verify_alternatives(ats,stats,entries,expected,snapshot,pop['baseline']); alternative_global={k:dict(v) for k,v in stats.items()}
            for s,e in selected:
                if s['record_id']=='M06': continue
                for m in MODELS:
                    records.append(compare(s,ats[m],pop['baseline']['d_e'],m,e['gap_pp']))
            alt_status='computed_strict_models'; print('094 alternative_membership_and_global_reconciliation: PASS',flush=True)
        else: print('094 attribution_sensitivity: NOT_APPLICABLE',flush=True)
    else: print('094 no_selected_comparisons: PASS (sensitivity not applicable)',flush=True)
    # Compare direction across applicable scenarios; never interpret as causal evidence.
    summaries=[]
    for s,e in selected:
        rr=[r for r in records if r['comparison']==s and r['scenario']!='baseline']; need(len(rr)==(4 if s['record_id']=='M06' else 7),'scenario_count'); summaries.append(dict(comparison=s,all_positive=all(r['direction']=='positive' for r in rr),any_undefined=any(r['direction']=='undefined' for r in rr),any_small=any(r['small_focal_or_peer'] for r in rr),scenario_count=len(rr),inference_status=ir[I.key(s)]['status']))
    run=MET/('statistics_094_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); P.git_guard(run)
    for n in FILES: need(subprocess.run(['git','check-ignore','-q',rel(run/n)],cwd=ROOT).returncode==0,'git_ignore_guard')
    fp.stable(); run.mkdir(exist_ok=False); P.dump(run/FILES[0],dict(schema_version='1.0',methodology_version='1.0',protocol_version='0.1',plan_sha256=fp.digest(plan_path),inference_sha256=fp.digest(inf/'inference.json'),selected=plan['selected'],boundary_status=scenario_status,attribution_status=alt_status,records=records,summaries=summaries,boundary_populations=boundary_populations,alternative_global=alternative_global,limitations=limitations)); shutil.copyfile(meta,run/FILES[1]); fp.stable()
    P.dump(run/FILES[2],dict(checks='PASS',methodology_version='1.0',protocol_version='0.1',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=fp.hashes,outputs_sha256={n:P.sha(run/n) for n in FILES[:-1]},performance=dict(boundary_wall_seconds=boundary_wall,alternative_wall_seconds=alt_wall,wall_seconds=time.perf_counter()-start,cpu_seconds=time.process_time()-cpu),note='Descriptive sensitivity only; empty selection is valid; no DB access.'))
    print('094 output_and_git_guard: PASS',flush=True); print('local_run_directory:',rel(run),flush=True); print(f'094 profile: boundary wall {boundary_wall:.2f}s; alternative wall {alt_wall:.2f}s; total wall {time.perf_counter()-start:.2f}s; CPU {time.process_time()-cpu:.2f}s',flush=True); print('stage09_094_production: PASS; descriptive_only=true; server_tested=false',flush=True)


def main():
    p=argparse.ArgumentParser(); p.add_argument('--approve-production',action='store_true'); a=p.parse_args(); selftest()
    if a.approve_production: production()

if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print('stage09_094: STOP ('+(str(e) if isinstance(e,P.Stop) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
