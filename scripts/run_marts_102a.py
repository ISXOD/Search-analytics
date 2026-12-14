"""10.2a: validate pinned physical plan, generate SQL locally, dry-run batches. No DB calls."""
import argparse
import copy
import csv
import datetime as dt
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid
import marts_contract as C

A=C.A; B=C.B; P=A.P; need=A.need; ROOT=A.ROOT

def definitions_for_stats():
    return {n:dict(key=['build_id']+list(k),columns={**C.COMMON,**k,**v}) for n,(k,v) in C.J.items()}

def fixture_stats():
    import run_statistics_093 as I
    import run_statistics_094 as S
    import run_statistics_095 as E
    c=dict(record_id='M25',segment_type='result_size',entry_index=0,rule='pooled',component_ids=[0,1])
    d=I.diagnostic([20,1000,1000,1000,1,20,980]); peer=I.diagnostic([40,1000,1000,1000,1,40,960]); pooled=peer.copy()
    r=dict(comparison=c,segment_status='present',segment_key='1-5',selected=True,in_family=True,exclusion_reason=None,focal=d,peers=[dict(component_id=1,**peer)],population_denominator=2000,coverage_percent=50.,rate_percent=2.,reference_percent=4.,reference_n=40,reference_d=1000,gap_pp=2.,relative_gap_percent=50.,union_clusters=2000,pooled_reference=pooled,ci_pp=[.5,3.5],se_pp=.5,p_raw=.001,p_holm=.002,p_reason=None,holm_reject_exploratory=True,status='exploratory_delta',flags=[])
    selected=[dict(selection_order=1,record_id='M25',segment_type='result_size',entry_index=0)]
    inf=dict(analysis_status='exploratory',family_size=1,selected=selected,records=[r]); sc=list(S.SCOPES)+list(S.MODELS)
    rr=[S.compare(c,[(20,1000),(40,1000)],2000,x,2.) for x in sc]
    sm=dict(comparison=c,inference_status=r['status'],scenario_count=len(rr)-1,all_positive=True,any_undefined=False,any_small=False)
    sens=dict(selected=selected,records=rr,summaries=[sm]); plan=dict(selected=selected,family_size=1)
    screen,pick=E.evaluate(plan,inf,sens); need(pick is not None,'synthetic_candidate')
    exp=dict(experiment_status='not_run',screening=screen,design=E.design(pick),sample_size_scenarios=E.grid())
    idx=dict(component_order=[dict(component_id=0,segment_type='result_size',segment_status='present',segment_key='1-5',expected_n=20,expected_d=1000),dict(component_id=1,segment_type='result_size',segment_status='present',segment_key='6-20',expected_n=40,expected_d=1000)])
    return inf,sens,exp,idx

def check_batches(stream,defs,expected,build,limit=1000):
    audit=C.Audit(defs,build); payloads=0
    def validated():
        for name,r in stream:
            audit.feed(name,r); yield name,r
    for n,body,count in C.batches(validated(),max_rows=limit):
        # JSON decode roundtrip in Python only; actual ClickHouse roundtrip is 10.2b.
        rs=[json.loads(line) for line in body.split(b'\n') if line]; need(len(rs)==count and count<=limit,'batch_count')
        payload=C.insert_payload(n,defs[n],body,count); need(payload.endswith(body),'insert_payload')
        for r in rs: need(C.checked(r,defs[n])==r,'json_transport_type')
        payloads+=1
    audit.finish(expected); return payloads

def selftest():
    def reject(f):
        try: f()
        except (A.Guard,ValueError,TypeError,KeyError): return
        raise A.Guard('negative_not_rejected')
    defs=definitions_for_stats(); inp=fixture_stats(); build='synthetic_102a'
    def stream(data=inp):
        for n,k,f,r in C.project_stats(*data): yield n,C.checked({**C.common(build,'synthetic',f),**r},defs[n])
    data=list(stream()); expected={n:sum(t==n for t,r in data) for n in defs}
    need(all(expected.values()),'fixture_all_json_tables'); check_batches(iter(data),defs,expected,build,2)
    need(next(r for n,r in data if n=='mart_statistics')['p_reason'] is None,'nullable_p_reason')
    # Excluded comparison with no pooled reference and null uncertainty.
    a,b,e,i=copy.deepcopy(inp); r=a['records'][0]; r.update(selected=False,in_family=False,exclusion_reason='small_denominator',pooled_reference=None,ci_pp=None,p_raw=None,p_holm=None,se_pp=None,holm_reject_exploratory=None,p_reason='outside_family',status='outside_family'); a.update(family_size=0,selected=[]); b.update(records=[],summaries=[],selected=[])
    import run_statistics_095 as E
    e.update(screening=[],design=E.design(None)); empty=list(stream((a,b,e,i))); need(not any(n=='mart_experiment_screening' for n,r in empty),'empty_screening'); need(next(r for n,r in empty if n=='mart_experiment_design')['candidate_entry_index'] is None,'conditional_candidate')
    check_batches(iter(empty),defs,{n:sum(t==n for t,r in empty) for n in defs},build,2)
    reject(lambda:check_batches(iter(data+[data[0]]),defs,expected,build)); reject(lambda:check_batches(iter(data[:-1]),defs,expected,build)); reject(lambda:check_batches(iter([(data[0][0],dict(data[0][1],build_id='wrong'))]+data[1:]),defs,expected,build))
    reject(lambda:C.valid(2**128,'UInt128')); reject(lambda:C.valid(-1,'UInt64')); reject(lambda:C.valid(float('nan'),'Float64')); reject(lambda:C.valid(None,'String')); reject(lambda:C.valid('\\N','Date32')); reject(lambda:C.valid(True,'UInt64'))
    need(json.loads(C.encode({'large':2**100}))['large']==2**100,'uint128_json_precision')
    reject(lambda:list(C.batches(iter(data),max_bytes=1)))
    bad=copy.deepcopy(inp); bad[0]['records'][0]['peers'][0]['n']=41; reject(lambda:list(stream(bad)))
    # Test real TSV mapping, BOM, quoted string, NULL, exact sufficient components.
    with tempfile.TemporaryDirectory() as td:
        f=Path(td)/'snapshot.tsv'; header=['record_id','scope','date_basis','period_start','period_end','unit','numerator','denominator','value']; key=list(A.BASE)
        d={'key':['build_id']+key,'columns':{**C.COMMON,**{c:B.kind(c) if c in key and c not in B.NULL_KEY else C.nullable(B.kind(c)) for c in header}}}
        defs2={'mart_kpi':d}; v=['M09','snapshot','full_snapshot',A.NULL,A.NULL,'percent','1','2','50']
        def write(vals):
            with f.open('w',encoding='utf-8-sig',newline='') as h: w=csv.writer(h,delimiter='\t'); w.writerow(header); w.writerow(vals)
        write(v); result=list(C.tsv_rows(f,header,'mart_kpi',d,build,'06')); need(result[0]['period_start'] is None and result[0]['value']==50.,'tsv_null_roundtrip')
        check_batches(iter([('mart_kpi',result[0])]),defs2,{'mart_kpi':1},build)
        sql=C.ddl('mart_kpi',d); need('isNull(`period_start`)' in sql and "ifNull(`period_start`, toDate32('1970-01-01'))" in sql and 'ENGINE = MergeTree' in sql,'null_safe_order')
        badv=v.copy(); badv[-1]='51'; write(badv); reject(lambda:list(C.tsv_rows(f,header,'mart_kpi',d,build,'06')))
        write(v[:-1]); reject(lambda:list(C.tsv_rows(f,header,'mart_kpi',d,build,'06')))
    for n,d in defs.items(): need(C.ddl(n,d).startswith('CREATE TABLE analytics.`mart_'),'ddl_prefix')
    print('102a_synthetic_projection_transport_and_negative_guards: PASS; server_tested=false',flush=True)

def upstream_transport_test():
    from unittest.mock import patch
    original=B.inspect_tsv; build='synthetic_102a_upstream'
    def inspect(path,table,key,header,seen,dictionary):
        n=original(path,table,key,header,seen,dictionary)
        d={'key':['build_id']+list(key),'columns':{**C.COMMON,**{c:B.kind(c) if c in key and c not in B.NULL_KEY else C.nullable(B.kind(c)) for c in header}}}
        run=next(k for k,names in A.FILES.items() if path.name in names and B.spec(k,path.name)[0]==table)
        count=0
        for name,body,size in C.batches(((table,r) for r in C.tsv_rows(path,header,table,d,build,run)),max_rows=4):
            C.insert_payload(name,d,body,size); count+=size
        need(count==n,'upstream_transport_count')
        return n
    with patch.object(B,'inspect_tsv',inspect): B.fixture_roundtrip()
    print('102a_upstream_tsv_transport: PASS; server_tested=false',flush=True)

def prepare():
    start=time.monotonic(); need(A.git('rev-parse','HEAD').strip()==A.HEAD,'head'); status=A.git('status','--porcelain=v1','--untracked-files=normal'); need(not A.git('ls-files','--','data/'),'tracked_local_data')
    folder=P.MET/C.PIN; fp=P.Fingerprints(ROOT); fp.digest(folder/'manifest.json'); m=P.load(folder/'manifest.json'); need(m['stage']=='10.1b' and m['checks']=='PASS','design_manifest')
    pp=folder/'physical_plan.json'; fp.verify(pp,m['outputs_sha256']['physical_plan.json'],'design_plan_hash'); plan=P.load(pp); need(plan['head']==A.HEAD and plan['pinned_runs']==A.RUNS and plan['pinned_preflight']==B.PIN,'design_anchor')
    # Revalidate exact consumed inputs, not unused huge streams; do not mutate pinned files.
    previous=P.normalized(m['inputs_sha256']); g,_,inventory=A.source_gate()
    need(all(previous.get(k)==v for k,v in g.fp.hashes.items()),'source_chain_changed')
    for path,h in previous.items(): g.fp.verify(path,h,'design_input_hash')
    # Independently regenerate the local physical inventory from checked upstream sources.
    need(B.build_plan(g,inventory)==plan['tsv_tables'],'physical_plan_changed')
    need(B.stats_inventory(g)==plan['stats_tables'],'statistics_plan_changed')
    defs=C.schema(plan); expected={n:t['rows'] for n,t in {**plan['tsv_tables'],**plan['stats_tables']}.items()}; build='dry_run_102a'
    check_batches(C.rows(plan,defs,g.dirs,build),defs,expected,build)
    print('102a_pinned_plan_and_all_source_projections: PASS; writes=false',flush=True)
    # Generate schema-only DDL locally (not executed). No real values in SQL.
    text='-- Stage 10.2a: generated DDL ONLY; do not execute yet. No IF NOT EXISTS.\n\n'+'\n\n'.join(C.ddl(n,d) for n,d in sorted(defs.items()))+'\n'
    for p in (Path(__file__),Path(C.__file__)): g.fp.digest(p)
    g.fp.stable(); fp.stable(); need(A.git('rev-parse','HEAD').strip()==A.HEAD and A.git('status','--porcelain=v1','--untracked-files=normal')==status,'git_changed')
    run=P.MET/('marts_102a_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); rel=run.relative_to(ROOT).as_posix()
    for f in ('create_marts.sql','schema.json','manifest.json'): need(subprocess.run(['git','check-ignore','-q','--',rel+'/'+f],cwd=ROOT).returncode==0,'ignore')
    run.mkdir(exist_ok=False); (run/'create_marts.sql').write_bytes(text.encode('utf-8')); P.dump(run/'schema.json',defs)
    P.dump(run/'manifest.json',dict(stage='10.2a',checks='PASS',methodology_version='1.0',protocol_version='0.1',pinned_design=C.PIN,inputs_sha256={**g.fp.hashes,**fp.hashes},outputs_sha256={f:P.sha(run/f) for f in ('create_marts.sql','schema.json')},server_tested=False,ddl_executed=False,data_loaded=False,wall_seconds=time.monotonic()-start))
    print('102a_generated_21_facts_and_registry: PASS; ddl_executed=false',flush=True); print('local_run_directory: '+rel,flush=True); print('stage10_102a_prepare: PASS; server_tested=false; ddl_executed=false; data_loaded=false',flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser(); mode=ap.add_mutually_exclusive_group(required=True); mode.add_argument('--reference-only',action='store_true'); mode.add_argument('--prepare',action='store_true'); args=ap.parse_args()
    try:
        selftest(); B.selftest(); upstream_transport_test()
        if args.prepare: prepare()
    except (Exception,KeyboardInterrupt) as e:
        print('stage10_102a: STOP ('+(str(e) if isinstance(e,A.Guard) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
