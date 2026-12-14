"""10.4: complete the frozen 10.3 build; no DDL, publication or raw KPI recomputation."""
import argparse
import datetime as dt
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from statistics import median
import shlex
import subprocess
import sys
import time
import uuid
import run_marts_103 as L

A=L.A; B=L.B; C=L.C; I=L.I; Z=L.Z; P=L.P; ROOT=L.ROOT; need=L.need; REG=L.REG
PIN='marts_103_20261214T050054Z_71672b52'
TSV=('mart_opportunity','mart_opportunity_week','mart_segment_funnel','mart_segment_kpi')
TARGETS=tuple(sorted(set(TSV)|set(C.J)))
MAX_ALL_BYTES=128*1024*1024
KEY=tuple(C.CK)
SEG=('segment_type','segment_status','segment_key')


def pinned():
    defs,fp,s,old,created,plan=L.pinned()
    folder=P.MET/PIN; fp.digest(folder/'manifest.json'); m=P.load(folder/'manifest.json')
    need(m['stage']=='10.3' and m['checks']=='PASS' and m['pinned_create']==L.PIN and m['pinned_prepare']==I.PIN and m['pinned_design']==C.PIN and m['loaded_tables']==list(L.TARGETS) and m['source_counts_rechecked'] is True and m['full_raw_fingerprint'] is False and m['registry_empty'] is True and m['published'] is False,'103_manifest_anchor')
    need(set(m['outputs_sha256'])=={'build_intent.json','reconciliation.json'},'103_outputs')
    for f,h in m['outputs_sha256'].items(): fp.verify(folder/f,h,'103_output_hash')
    prev=P.normalized(m['inputs_sha256'])
    for p,h in prev.items(): fp.verify(p,h,'103_input_hash')
    for p in (P.MET/L.PIN/'manifest.json',P.MET/C.PIN/'physical_plan.json',Path(L.__file__)):
        need(p.resolve().relative_to(ROOT).as_posix() in prev,'103_required_anchor')
    build=m['build_id']; L.check_build(build)
    need(P.load(folder/'build_intent.json')==dict(build_id=build,pinned_create=L.PIN,pinned_design=C.PIN,pinned_prepare=I.PIN,targets=list(L.TARGETS),published=False),'103_build_intent')
    r=P.load(folder/'reconciliation.json'); need(r['build_id']==build and r['registry_empty'] is True and r['published'] is False and r['raw_kpi_recomputed'] is False and set(r['tables'])==set(L.TARGETS) and set(r['sql_daily_weekly'])=={'M05','M08','M09','M15'},'103_reconciliation')
    need(all(r['tables'][n]['status']=='PASS' and r['tables'][n]['rows']==plan['tsv_tables'][n]['rows'] for n in L.TARGETS),'103_row_counts')
    need(len(TARGETS)==11 and set(TARGETS).isdisjoint(L.TARGETS) and set(defs)==set(TARGETS)|set(L.TARGETS)|{REG},'104_target_partition')
    need(set(TSV)==set(plan['tsv_tables'])-set(L.TARGETS) and all(x['run'] in ('082','083','084','085','086') for n in TSV for x in plan['tsv_tables'][n]['sources']),'104_source_mapping')
    fp.digest(Path(__file__)); fp.stable(); return defs,fp,s,old,created,plan,build,r


def ref(n):
    need(n in TARGETS,'104_target_allowlist'); return 'analytics.'+C.ident(n)


class Loader:
    def __init__(self,defs,build): L.check_build(build); self.defs=defs; self.build=build
    def read(self,n):
        d=self.defs[n]; fields=', '.join(C.ident(c) for c in d['columns'])
        return A.query(f'SELECT {fields} FROM {ref(n)} WHERE build_id={B.quote_sql(self.build)} LIMIT {L.MAX_ROWS+1}','104_read_'+n)
    def send(self,n,rs):
        ref(n); d=self.defs[n]; need(all(r['build_id']==self.build for r in rs),'mixed_build')
        for name,body,count in C.batches(((n,r) for r in rs)):
            head,_,tail=C.insert_payload(name,d,body,count).partition(b'\n'); need(tail==body,'transport_payload')
            client=A.CLIENT[:-1]+[A.CLIENT[-1]+' --query='+shlex.quote(head.decode('utf-8'))]
            A.run_command(client,'104_insert_'+n,body)
    def once(self,n,rs):
        ref(n); need(all(r['build_id']==self.build for r in rs),'mixed_build'); current=self.read(n)
        if current:
            I.reconcile(rs,current,self.defs[n]); return 'reused'
        self.send(n,rs); I.reconcile(rs,self.read(n),self.defs[n]); return 'inserted' if rs else 'empty'


def prepare_rows(plan,defs,build):
    result={n:L.source_rows(n,plan,defs,build) for n in TSV}; result.update({n:[] for n in C.J})
    paths=[P.MET/A.RUNS[k]/f for k,f in [('093','inference.json'),('094','sensitivity.json'),('095','experiment_design.json'),('092a','component_index.json')]]
    need(sum(p.stat().st_size for p in paths)<=L.MAX_SOURCE_BYTES,'stats_input_limit')
    for n,k,f,r in C.project_stats(*(P.load(p) for p in paths)):
        need(n in C.J and len(result[n])<L.MAX_ROWS,'stats_projection_limit'); result[n].append(C.checked({**C.common(build,A.RUNS[k],f),**r},defs[n]))
    validate_batches(result,plan,defs,build); return result


def validate_batches(data,plan,defs,build):
    need(set(data)==set(TARGETS),'projection_targets'); total=0
    for n,rs in data.items():
        expected=(plan['stats_tables'] if n in C.J else plan['tsv_tables'])[n]['rows']
        need(len(rs)==expected and len(rs)<=L.MAX_ROWS,'projection_count'); seen=set(); size=0
        for r in rs:
            need(r['build_id']==build and C.checked(r,defs[n])==r,'projection_type'); k=tuple(r[c] for c in defs[n]['key']); need(k not in seen,'projection_duplicate'); seen.add(k); size+=len(C.encode(r))
        total+=size; need(size<=L.MAX_SERIALIZED_BYTES and total<=MAX_ALL_BYTES,'compact_memory_guard')
        for _,body,count in C.batches(((n,r) for r in rs)): C.insert_payload(n,defs[n],body,count)


def read_exact(loader,n,expected):
    rs=loader.read(n); I.reconcile(expected,rs,loader.defs[n]); total=A.query('SELECT count() AS n FROM '+('analytics.'+C.ident(n)),'104_total_'+n)
    need(len(total)==1 and int(total[0]['n'])==len(expected),'unexpected_total_count'); return [I.normalized(r,loader.defs[n]) for r in rs]


def fields_key(r,cols): return tuple(r[c] for c in cols)
def index(rs,cols):
    out={}
    for r in rs:
        k=fields_key(r,cols); need(k not in out,'semantic_duplicate_key'); out[k]=r
    return out

def close(a,b,label): need((a is None and b is None) or (a is not None and b is not None and abs(a-b)<=1e-9),label)
def ratio(n,d): return 100*float(Fraction(n,d)) if d else None


def semantics(data):
    # Compare factual snapshot/weekly segment components, not overlapping category totals.
    segkey=('record_id','model_id','scope','date_basis','period_start')+SEG
    ks=index(data['mart_segment_kpi'],segkey); fs=index(data['mart_segment_funnel'],segkey+('stage',))
    opportunity={}
    for table in ('mart_opportunity','mart_opportunity_week'):
        for r in data[table]:
            k=fields_key(r,segkey); stage=r['stage']; source=ks.get(k) if stage is None else fs.get(k+(stage,))
            need(source is not None,'opportunity_source_key'); n,d=r['numerator'],r['denominator']
            expected=(source['numerator'],source['denominator']) if stage is None else (source['sessions_count'],source['cumulative_denominator'])
            need((n,d)==expected and source['population_denominator']==r['population_denominator'] and 0<=n<=d<=r['population_denominator'],'opportunity_source_components')
            rate=ratio(n,d); close(r['value_percent'],rate,'opportunity_rate'); close(r['coverage_percent'],ratio(d,r['population_denominator']),'opportunity_coverage')
            rn,rd=r['reference_numerator'],r['reference_denominator']; need((rn is None)==(rd is None),'reference_pair'); refval=r['reference_percent']
            if rn is not None: need(0<=rn<=rd,'reference_bounds'); close(refval,ratio(rn,rd),'pooled_reference')
            if r['reference_rule']=='leave_one_out_median_eligible_segment_rates': need(rn is None and rd is None,'median_not_pooled')
            gap=None if rate is None or refval is None else refval-rate; close(r['gap_pp'],gap,'opportunity_gap')
            # Use relative tolerance only for derived absolute counts at large magnitudes.
            if table=='mart_opportunity':
                opp=r['opportunity_count']; g=r['gap_pp']; expected_opp=None if g is None else d*max(0,g/100)
                need((opp is None and expected_opp is None) or (opp is not None and expected_opp is not None and abs(opp-expected_opp)<=max(1e-9,1e-12*max(d,abs(opp)))),'opportunity_count')
                if stage is None:
                    sk=fields_key(r,('record_id',)+SEG); need(sk not in opportunity,'opportunity_snapshot_key'); opportunity[sk]=r
    stats=index(data['mart_statistics'],KEY); peers=index(data['mart_statistics_peers'],KEY+('component_id',)); sens=index(data['mart_sensitivity'],KEY+('scenario',)); sp=index(data['mart_sensitivity_peers'],KEY+('scenario','component_id')); screen=index(data['mart_experiment_screening'],KEY)
    family=sum(r['in_family'] for r in stats.values())
    selected={k for k,r in stats.items() if r['selected']}; need(selected==set(screen),'screen_selected_keys')
    for k,r in stats.items():
        o=opportunity.get(fields_key(r,('record_id',)+SEG)); need(o is not None,'statistics_opportunity_key')
        need((r['focal_n'],r['focal_d'],r['population_denominator'])==(o['numerator'],o['denominator'],o['population_denominator']),'statistics_focal_components')
        need(r['family_size']==family and r['analysis_status']=='exploratory','statistics_family_status')
        need((r['reference_n'],r['reference_d'])==(o['reference_numerator'],o['reference_denominator']),'statistics_reference_components')
        for f,g in [('rate_percent','value_percent'),('reference_percent','reference_percent'),('gap_pp','gap_pp')]: close(r[f],o[g],'statistics_reference_value')
    for k,r in peers.items():
        need(k[:3] in stats,'statistics_peer_parent'); o=opportunity.get((r['record_id'],r['peer_segment_type'],r['peer_segment_status'],r['peer_segment_key']))
        need(o is not None and (r['n'],r['d'])==(o['numerator'],o['denominator']),'statistics_peer_components')
    # Fixed peer IDs for every sensitivity scenario, including baseline.
    ids=defaultdict(set); scenario_ids=defaultdict(set); grouped=defaultdict(list)
    for k,r in peers.items():
        ids[k[:3]].add(k[3]); grouped[k[:3]].append((r['n'],r['d']))
    for k,r in stats.items():
        pp=grouped[k]; need(all(0<=n<=d for n,d in pp),'peer_ratio_bounds')
        if r['rule']=='pooled':
            n=sum(n for n,d in pp) if pp else None; d=sum(d for n,d in pp) if pp else None
            need((n,d)==(r['reference_n'],r['reference_d']),'frozen_pooled_components'); v=ratio(n,d)
        else:
            need(r['rule']=='median' and r['reference_n'] is None and r['reference_d'] is None,'frozen_median_components'); v=float(100*median(Fraction(n,d) for n,d in pp)) if len(pp)>=2 and all(d for n,d in pp) else None
        close(v,r['reference_percent'],'frozen_peer_reference')
    for k,r in sp.items():
        need(k[:4] in sens and k[:3]+(k[4],) in peers and r['n']<=r['d'],'sensitivity_peer_parent'); scenario_ids[k[:4]].add(k[4])
        if k[3]=='baseline': need((r['n'],r['d'])==(peers[k[:3]+(k[4],)]['n'],peers[k[:3]+(k[4],)]['d']),'sensitivity_baseline_peer')
    need({k[:3] for k in sens}==selected,'sensitivity_selection')
    for k,r in sens.items():
        st=stats[k[:3]]; need(scenario_ids[k]==ids[k[:3]] and r['focal_n']<=r['focal_d'],'sensitivity_fixed_peers')
        if k[3]=='baseline':
            need((r['focal_n'],r['focal_d'],r['population_denominator'],r['reference_n'],r['reference_d'])==(st['focal_n'],st['focal_d'],st['population_denominator'],st['reference_n'],st['reference_d']),'sensitivity_baseline_components')
            for f in ('rate_percent','reference_percent','gap_pp'): close(r[f],st[f],'sensitivity_baseline_value')
    need({k[:3] for k in sens if k[3]=='baseline'}==selected,'sensitivity_baseline_keys')
    for k,r in screen.items():
        rest=[v for sk,v in sens.items() if sk[:3]==k and sk[3]!='baseline']; need(len(rest)==r['scenario_count']==(4 if k[0]=='M06' else 7),'screen_scenario_count')
        need((bool(r['all_positive']),bool(r['any_undefined']),bool(r['any_small']))==(all(v['direction']=='positive' for v in rest),any(v['direction']=='undefined' for v in rest),any(v['small_focal_or_peer'] for v in rest)),'screen_scenario_summary')
        st=stats[k]; need(r['inference_status']==st['status'] and r['segment_key']==st['segment_key'] and r['flags']==st['flags'],'screen_status')
        for f in ('gap_pp','p_holm','ci_low_pp','ci_high_pp'): close(r[f],st[f],'screen_value')
    design=data['mart_experiment_design']; need(len(design)==1 and design[0]['experiment_status']=='not_run','experiment_not_run'); d=design[0]; candidate=tuple(d['candidate_'+k] for k in KEY)
    if d['status']=='conditional_example': need(candidate==(None,None,None),'conditional_candidate')
    else: need(d['status']=='exploratory_candidate' and candidate in screen and screen[candidate]['screen_pass']==1,'design_candidate')
    for r in data['mart_experiment_scenarios']: need(r['experiment_status']=='not_run' and r['total_n']==2*r['n_per_arm'],'scenario_not_run')
    return dict(opportunity_source_rows=len(data['mart_opportunity'])+len(data['mart_opportunity_week']),statistics_rows=len(stats),peer_rows=len(peers),sensitivity_rows=len(sens),screening_rows=len(screen))


SLICES=(('mart_segment_kpi','M09','result_size','query_timestamp','not_applicable'),('mart_segment_kpi','M25','result_size','query_timestamp','last_touch'),('mart_segment_kpi','M06','search_count','session_cohort_start','not_applicable'),('mart_segment_funnel','M15','search_count','session_cohort_start','last_touch'))


def rollup_sql(build,slice):
    L.check_build(build); need(slice in SLICES,'segment_rollup_slice'); table,rec,typ,basis,model=slice; funnel=table=='mart_segment_funnel'
    fields=('sessions_count','cumulative_denominator','step_denominator') if funnel else ('numerator','denominator')
    keys=('wk','segment_status','segment_key')+(('stage',) if funnel else ())
    sums=[f'sum(toUInt128({C.ident(f)}))' for f in fields]
    sel=['toString(subtractDays(period_start, toDayOfWeek(period_start)-1)) AS wk','segment_status','segment_key']+(['stage'] if funnel else [])+[f'toString({x}) AS {C.ident(f"agg_{f}")}' for x,f in zip(sums,fields)]+[f'100.0 * toFloat64({sums[0]}) / nullIf(toFloat64({sums[1]}), 0.0) AS rate']
    where=' AND '.join(f'{k}={B.quote_sql(v)}' for k,v in [('build_id',build),('record_id',rec),('segment_type',typ),('date_basis',basis),('model_id',model),('scope','day')])
    return 'SELECT '+', '.join(sel)+' FROM '+ref(table)+' WHERE '+where+' GROUP BY '+', '.join(keys),keys,fields


def rollups(data,build):
    out={}
    for sl in SLICES:
        table,rec,typ,basis,model=sl; q,keys,fields=rollup_sql(build,sl)
        expected=[]
        for r in data[table]:
            if (r['record_id'],r['segment_type'],r['date_basis'],r['model_id'],r['scope'])!=(rec,typ,basis,model,'week'): continue
            expected.append(dict(wk=r['period_start'],**{f:r[f] for f in keys[1:]+fields},rate=r['cumulative_rate' if table=='mart_segment_funnel' else 'value']))
        actual=A.query(q,'104_rollup_'+rec)
        for r in actual:
            for f in fields: r[f]=r.pop('agg_'+f)
        out[rec]=L.compare_rollup(expected,actual,keys,fields) if expected or actual else 0
        if not expected: need(not any(r['scope']=='day' and (r['record_id'],r['segment_type'],r['date_basis'],r['model_id'])==(rec,typ,basis,model) for r in data[table]),'missing_week')
        print('104_segment_day_to_week_'+rec+': PASS',flush=True)
    return out


def synthetic_server_gate(s):
    build='marts_20261214t000000z_012345abcdef'
    for sl in SLICES:
        q,_,_=rollup_sql(build,sl); q=I.rewrite(q,sl[0],s.names[sl[0]]).replace(B.quote_sql(build),B.quote_sql(I.GOOD),1)
        # 102b retained structural segment fixtures contain no matching metric slices.
        need(A.query(q,'104_synthetic_sql_'+sl[1])==[],'synthetic_segment_slice')
    n='mart_statistics'; q=f"SELECT toString(focal_n) AS n,toString(focal_d) AS d,100.0*toFloat64(focal_n)/nullIf(toFloat64(focal_d),0.0) AS rate FROM {s.ref(s.names[n])} WHERE build_id='synthetic_complete' AND record_id='M25' AND segment_type='result_size' AND entry_index=0"
    rs=A.query(q,'104_synthetic_statistics_rate'); need(len(rs)==1 and int(rs[0]['n'])==20 and int(rs[0]['d'])==1000,'synthetic_statistics_components'); close(rs[0]['rate'],2.,'synthetic_statistics_rate')
    print('104_server_synthetic_sql_preflight: PASS; writes=false',flush=True)


def selftest():
    from unittest.mock import patch
    build='marts_20261214t000000z_012345abcdef'
    d={'columns':{'build_id':'String','k':'UInt64','v':'Nullable(Float64)'},'key':['build_id','k']}; r=dict(build_id=build,k=2**53+1,v=None); l=Loader({'mart_segment_kpi':d},build)
    with patch.object(l,'read',side_effect=[[],[r],[r]]),patch.object(l,'send') as send:
        need(l.once('mart_segment_kpi',[r])=='inserted' and l.once('mart_segment_kpi',[r])=='reused' and send.call_count==1,'repeat_guard')
    for bad in ([r,r],[dict(r,k=2)],[dict(r,v=0.)]):
        with patch.object(l,'read',return_value=bad),patch.object(l,'send') as send:
            I.reject(lambda:l.once('mart_segment_kpi',[r]),'partial_not_rejected'); need(send.call_count==0,'unexpected_insert')
    with patch.object(A,'run_command',return_value='') as execute:
        l.send('mart_segment_kpi',[r]); args,label,body=execute.call_args.args; need(len(args)==len(A.CLIENT) and 'INSERT INTO analytics.' in args[-1] and body==C.encode(r),'stdin_transport')
    I.reject(lambda:ref(REG),'registry_guard'); I.reject(lambda:ref('mart_kpi'),'phase_guard'); I.reject(lambda:ref('raw_search'),'raw_guard')
    I.reject(lambda:l.once('mart_segment_kpi',[dict(r,build_id='wrong')]),'build_guard')
    # Real 10.2a artificial statistical projection, plus independent segment/opportunity fixture.
    from run_marts_102a import fixture_stats
    data={n:[] for n in TARGETS}
    for n,k,f,r in C.project_stats(*fixture_stats()): data[n].append(r)
    for key,n,d in [('1-5',20,1000),('6-20',40,1000)]:
        x=dict(record_id='M25',model_id='last_touch',scope='snapshot',date_basis='full_query_snapshot',period_start=None,segment_type='result_size',segment_status='present',segment_key=key,numerator=n,denominator=d,population_denominator=2000)
        data['mart_segment_kpi'].append(x)
        rn=60-n; refp=ratio(rn,1000); val=ratio(n,d); gap=refp-val
        data['mart_opportunity'].append(dict(x,stage=None,population_denominator=2000,value_percent=val,coverage_percent=50.,reference_numerator=rn,reference_denominator=1000,reference_percent=refp,reference_rule='leave_one_out_pooled_eligible_nonzero_segments',gap_pp=gap,opportunity_count=d*max(0,gap/100)))
    # Fixture sensitivity was generated with a frozen two-component reference.
    need(semantics(data)['statistics_rows']==1,'semantic_fixture')
    import copy
    for table,field,val in [('mart_opportunity','numerator',19),('mart_statistics','family_size',2),('mart_statistics_peers','n',41),('mart_sensitivity_peers','component_id',99),('mart_experiment_design','experiment_status','completed')]:
        bad=copy.deepcopy(data); bad[table][0][field]=val; I.reject(lambda:semantics(bad),'semantic_negative_'+table)
    empty=copy.deepcopy(data); empty['mart_statistics']=[]; empty['mart_statistics_peers']=[]; empty['mart_sensitivity']=[]; empty['mart_sensitivity_peers']=[]; empty['mart_experiment_screening']=[]; empty['mart_experiment_design'][0].update(status='conditional_example',**{'candidate_'+k:None for k in KEY}); need(semantics(empty)['screening_rows']==0,'empty_screening')
    q,keys,fields=rollup_sql(build,SLICES[0]); need("segment_type='result_size'" in q and 'GROUP BY wk, segment_status, segment_key' in q,'rollup_sql')
    e=[dict(wk='2020-01-06',segment_status='present',segment_key='1-5',numerator=140,denominator=1000,rate=14.),dict(wk=None,segment_status='missing',segment_key=None,numerator=0,denominator=0,rate=None)]; actual=[dict(x,numerator=str(x['numerator']),denominator=str(x['denominator'])) for x in e]; need(L.compare_rollup(e,actual,keys,fields)==2,'rollup_fixture'); I.reject(lambda:L.compare_rollup(e,[dict(actual[0],denominator='999'),actual[1]],keys,fields),'rollup_negative'); I.reject(lambda:L.compare_rollup(e,[actual[0],dict(actual[1],rate=0.)],keys,fields),'rollup_null_guard')
    I.reject(lambda:rollup_sql(build,('mart_segment_kpi','M28','category_l1','query_timestamp','last_touch')),'overlap_rollup_guard')
    print('104_offline_loader_semantics_and_rollup_guards: PASS; server_tested=false',flush=True)


def production():
    start=time.monotonic(); need(A.git('rev-parse','HEAD').strip()==A.HEAD,'head'); status=A.git('status','--porcelain=v1','--untracked-files=normal'); need(not A.git('ls-files','--','data/'),'tracked_local_data')
    defs,fp,s,old,created,plan,build,prior=pinned(); print('104_pinned_103_build_and_input_hashes: PASS',flush=True)
    L.schema_gate(defs,s,created); Z.upstream_guard(old); synthetic_server_gate(s); L.live_sources(old)
    for n in sorted(set(TARGETS)|{REG}): Z.empty(n)
    previous=L.Loader(defs,build)
    for n in L.TARGETS: read_exact(previous,n,L.source_rows(n,plan,defs,build))
    print('104_existing_10_tables_exact_and_registry_empty: PASS',flush=True)
    data=prepare_rows(plan,defs,build); semantics(data); fp.stable(); print('104_all_target_rows_and_semantics_prevalidated: PASS',flush=True)
    stamp=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ'); run=P.MET/('marts_104_'+stamp+'_'+uuid.uuid4().hex[:8]); rel=run.relative_to(ROOT).as_posix()
    for f in ('build_intent.json','reconciliation.json','manifest.json'): need(subprocess.run(['git','check-ignore','-q','--',rel+'/'+f],cwd=ROOT).returncode==0,'ignore')
    run.mkdir(exist_ok=False); P.dump(run/'build_intent.json',dict(build_id=build,pinned_load=PIN,targets=list(TARGETS),published=False)); print('local_run_directory: '+rel,flush=True)
    loader=Loader(defs,build); checks={}
    for n in TARGETS:
        fp.stable(); Z.empty(n); t=time.monotonic(); rs=data[n]; outcome=loader.once(n,rs); need(outcome in ('inserted','empty'),'unexpected_existing_build'); read_exact(loader,n,rs)
        checks[n]=dict(rows=len(rs),status='PASS',wall_seconds=time.monotonic()-t); print('104_'+n+': PASS; exact_keys_and_components=true',flush=True)
    # Read actual DB rows for semantic joins; no many-to-many fact joins in SQL.
    actual={n:read_exact(loader,n,data[n]) for n in TARGETS}; semantic=semantics(actual); print('104_opportunity_statistics_sensitivity_experiment_links: PASS',flush=True)
    controls=rollups(actual,build)
    for n in L.TARGETS: read_exact(previous,n,L.source_rows(n,plan,defs,build))
    Z.empty(REG); fp.stable(); need(A.git('rev-parse','HEAD').strip()==A.HEAD and A.git('status','--porcelain=v1','--untracked-files=normal')==status,'git_changed')
    P.dump(run/'reconciliation.json',dict(build_id=build,tables=checks,previous_tables_reconciled=list(L.TARGETS),semantic_links=semantic,sql_segment_daily_weekly=controls,float_abs_tolerance=1e-9,raw_kpi_recomputed=False,statistics_recomputed=False,registry_empty=True,published=False))
    P.dump(run/'manifest.json',dict(stage='10.4',checks='PASS',build_id=build,pinned_load=PIN,pinned_create=L.PIN,pinned_prepare=I.PIN,pinned_design=C.PIN,inputs_sha256=fp.hashes,outputs_sha256={f:P.sha(run/f) for f in ('build_intent.json','reconciliation.json')},loaded_tables=list(TARGETS),all_fact_tables=sorted(set(TARGETS)|set(L.TARGETS)),registry_empty=True,published=False,source_counts_rechecked=True,full_raw_fingerprint=False,wall_seconds=time.monotonic()-start))
    print('104_all_21_tables_reconciled_registry_empty: PASS',flush=True)
    print('stage10_104_load: PASS; loaded_tables=11; all_fact_tables=21; registry_empty=true; published=false',flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser(); mode=ap.add_mutually_exclusive_group(required=True); mode.add_argument('--reference-only',action='store_true'); mode.add_argument('--load',action='store_true'); args=ap.parse_args()
    try:
        selftest()
        if args.load: production()
    except (Exception,KeyboardInterrupt) as e:
        print('stage10_104: STOP ('+(str(e) if isinstance(e,A.Guard) else type(e).__name__)+'); no automatic cleanup or retry',file=sys.stderr,flush=True); sys.exit(1)
