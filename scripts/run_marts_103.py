"""10.3: load the first 10 frozen aggregate marts, no publication or DDL."""
import argparse
import datetime as dt
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
import uuid
from collections import defaultdict
import run_marts_102c as Z

I=Z.I; C=Z.C; A=Z.A; B=Z.B; P=Z.P; ROOT=Z.ROOT; need=Z.need
REG=Z.REG
PIN='marts_102c_20261214T045351Z_e55543b2'
TARGETS=tuple(sorted({'mart_kpi','mart_kpi_boundary_comparison','mart_funnel','mart_attribution','mart_attribution_coverage','mart_model_comparison','mart_model_coverage','mart_funnel_boundary_comparison','mart_population','mart_boundary_population'}))
MAX_SOURCE_BYTES=128*1024*1024
MAX_ROWS=100000
MAX_SERIALIZED_BYTES=64*1024*1024
BUILD_RE=r'marts_[0-9]{8}t[0-9]{6}z_[0-9a-f]{12}'
PARTS=tuple(A.M.COLS[-4:])


def pinned():
    defs,fp,s,old=Z.pinned()
    folder=P.MET/PIN; fp.digest(folder/'manifest.json'); m=P.load(folder/'manifest.json')
    need(m['stage']=='10.2c' and m['checks']=='PASS' and m['pinned_integration']==Z.PIN and m['pinned_prepare']==I.PIN and m['production_ddl'] is True and m['production_loaded'] is False and m['registry_empty'] is True and m['published'] is False and m['bi_views_created'] is False and m['table_count']==22,'create_manifest')
    need(set(m['outputs_sha256'])=={'production_objects.json'},'create_outputs')
    fp.verify(folder/'production_objects.json',m['outputs_sha256']['production_objects.json'],'create_objects_hash')
    for path,h in P.normalized(m['inputs_sha256']).items(): fp.verify(path,h,'create_input_hash')
    need(P.load(folder/'production_objects.json')==dict(tables=sorted(set(defs)-{REG})+[REG],pinned_integration=Z.PIN,operation='create_empty_only',registry=REG),'create_inventory')
    need(set(m['table_keys'])==set(defs),'create_key_inventory')
    pp=P.MET/C.PIN/'physical_plan.json'; plan=P.load(pp)
    need(set(TARGETS)=={n for n,t in plan['tsv_tables'].items() if all(x['run'] in ('06','078') for x in t['sources'])} and len(TARGETS)==10,'target_mapping')
    need(all(x['run'] in ('06','078') for n in TARGETS for x in plan['tsv_tables'][n]['sources']),'source_mapping')
    fp.digest(Path(__file__)); fp.stable()
    return defs,fp,s,old,m,plan


def schema_gate(defs,s,m):
    Z.namespace_guard(Z.objects(),defs,s,defs)
    for n,d in sorted(defs.items()): need(Z.metadata(n,d)==m['table_keys'][n],'production_keys_changed')


def live_sources(old):
    ref=P.meta(old['source_metadata']); live=[]
    for name in sorted(A.RAW_FIELDS):
        rows=A.query('SELECT source_file_version,count() AS n FROM analytics.'+C.ident('raw_'+name)+' GROUP BY source_file_version','103_source_'+name)
        need(len(rows)==1 and int(rows[0]['n'])==P.EXPECTED_ROWS[name],'source_count_changed')
        live.append(dict(source=name,source_file_version=rows[0]['source_file_version'],clickhouse_version='26.8.59.11'))
    need(P.meta(live)==ref,'source_version_changed')
    print('103_live_source_counts_and_versions: PASS; full_fingerprint=false',flush=True)


def source_rows(n,plan,defs,build):
    t=plan['tsv_tables'][n]; need(t['rows']<=MAX_ROWS and t['source_bytes']<=MAX_SOURCE_BYTES,'compact_input_limit')
    result=[]; keys=set(); size=0
    for spec in t['sources']:
        k=spec['run']; path=P.MET/A.RUNS[k]/spec['file']; count=0
        need(path.stat().st_size<=MAX_SOURCE_BYTES,'compact_file_limit')
        for row in C.tsv_rows(path,spec['header'],n,defs[n],build,k):
            key=tuple(row[c] for c in defs[n]['key']); need(key not in keys,'duplicate_input_key'); keys.add(key)
            count+=1; size+=len(C.encode(row)); need(len(result)<MAX_ROWS and size<=MAX_SERIALIZED_BYTES,'compact_memory_guard'); result.append(row)
        need(count==spec['rows'],'source_file_count')
    need(len(result)==t['rows'],'source_table_count')
    return result


def check_build(build): need(isinstance(build,str) and re.fullmatch(BUILD_RE,build) is not None,'production_build_id')


def ref(n):
    need(n in TARGETS,'103_target_allowlist'); return 'analytics.'+C.ident(n)


class Loader:
    def __init__(self,defs,build):
        check_build(build); self.defs=defs; self.build=build
    def read(self,n):
        d=self.defs[n]; fields=', '.join(C.ident(c) for c in d['columns'])
        return A.query(f'SELECT {fields} FROM {ref(n)} WHERE build_id={B.quote_sql(self.build)} LIMIT {MAX_ROWS+1}','103_read_'+n)
    def send(self,n,rs):
        ref(n); d=self.defs[n]; need(all(r['build_id']==self.build for r in rs),'mixed_build')
        for name,body,count in C.batches(((n,r) for r in rs)):
            payload=C.insert_payload(name,d,body,count); head,_,tail=payload.partition(b'\n'); need(tail==body,'transport_payload')
            client=A.CLIENT[:-1]+[A.CLIENT[-1]+' --query='+shlex.quote(head.decode('utf-8'))]
            A.run_command(client,'103_insert_'+n,body)
    def once(self,n,rs):
        ref(n); need(all(r['build_id']==self.build for r in rs),'mixed_build')
        current=self.read(n)
        if current:
            I.reconcile(rs,current,self.defs[n]); return 'reused'
        self.send(n,rs); I.reconcile(rs,self.read(n),self.defs[n]); return 'inserted' if rs else 'empty'


def aggregate_map(rows,key,fields):
    out={}
    for r in rows:
        k=tuple(r[c] for c in key); need(k not in out,'rollup_duplicate_key')
        vals=[]
        for f in fields:
            v=r[f]; need(type(v) is int and v>=0,'rollup_integer'); vals.append(v)
        out[k]=(tuple(vals),r['rate'])
    return out


def compare_rollup(expected,actual,key,fields):
    def normalize(r):
        r=dict(r)
        for f in fields:
            v=r[f]
            if isinstance(v,str): need(re.fullmatch(r'0|[1-9][0-9]*',v) is not None,'rollup_integer_text'); r[f]=int(v)
        if 'stage' in key: r['stage']=I.normalized({'stage':r['stage']},{'columns':{'stage':'UInt8'}})['stage']
        return r
    a=aggregate_map(expected,key,fields); b=aggregate_map((normalize(r) for r in actual),key,fields)
    need(bool(a) and a.keys()==b.keys(),'rollup_missing_or_extra_key')
    for k,(components,rate) in a.items():
        c,v=b[k]; need(components==c,'rollup_components'); need((rate is None and v is None) or (rate is not None and type(v) in (float,int) and abs(rate-v)<=1e-9),'rollup_rate')
    return len(a)


def daily_sql(table,build,record,basis,fields,model=None):
    check_build(build); need(table in ('mart_kpi','mart_funnel'),'rollup_table')
    allowed={('M05','session_cohort_start'),('M08','session_cohort_start'),('M09','query_timestamp'),('M15','session_cohort_start')}
    need((record,basis) in allowed and ((table=='mart_funnel')==(record=='M15')) and model==('last_touch' if record=='M15' else None),'rollup_slice')
    expected= ('sessions_count','cumulative_denominator','step_denominator') if model else PARTS if record=='M08' else ('numerator','denominator')
    need(tuple(fields)==tuple(expected),'rollup_fields')
    sums=[f'sum(toUInt128({C.ident(f)}))' for f in fields]
    ratio=lambda n,d:f'(100.0 * toFloat64({n}) / nullIf(toFloat64({d}), 0.0))'
    rate=ratio(sums[0],sums[1]); rate=rate+' - '+ratio(sums[2],sums[3]) if record=='M08' else rate
    # Compare unknown cohort separately as a NULL week key, not with snapshot.
    period='toString(subtractDays(period_start, toDayOfWeek(period_start)-1)) AS wk'
    sel=[period]+(['stage'] if model else [])+[f'toString({expr}) AS {C.ident("agg_"+f)}' for expr,f in zip(sums,fields)]+[rate+' AS rate']
    where=f'build_id={B.quote_sql(build)} AND scope=\'day\' AND record_id={B.quote_sql(record)} AND date_basis={B.quote_sql(basis)}'
    if model: where+=' AND model_id='+B.quote_sql(model)
    # All source components were checked non-NULL for these selected metrics.
    # Do not silently drop records in this independent rollup.
    return 'SELECT '+', '.join(sel)+' FROM '+ref(table)+' WHERE '+where+' GROUP BY wk'+(', stage' if model else '')


def synthetic_server_gate(s):
    # Reuse retained 102b data; exact new SQL is exercised before any production INSERT.
    dummy='marts_20261214t000000z_012345abcdef'
    for rec,basis,fields,components,value in (
        ('M09','query_timestamp',('numerator','denominator'),(140,1000),14.),
        ('M08','session_cohort_start',PARTS,(50,400,40,400),2.5)):
        q=daily_sql('mart_kpi',dummy,rec,basis,fields)
        q=I.rewrite(q,'mart_kpi',s.names['mart_kpi']).replace(B.quote_sql(dummy),B.quote_sql(I.GOOD),1)
        actual=A.query(q,'103_synthetic_rollup_'+rec)
        for row in actual:
            for f in fields: row[f]=row.pop('agg_'+f)
        compare_rollup([dict(wk='2020-01-06',**dict(zip(fields,components)),rate=value)],actual,('wk',),fields)
    q=daily_sql('mart_funnel',dummy,'M15','session_cohort_start',('sessions_count','cumulative_denominator','step_denominator'),'last_touch')
    q=I.rewrite(q,'mart_funnel',s.names['mart_funnel']).replace(B.quote_sql(dummy),B.quote_sql(I.GOOD),1)
    # The structural funnel fixture contains no actual M15 record. Verify parsing only.
    need(A.query(q,'103_synthetic_funnel_sql')==[],'synthetic_funnel_slice')
    k=s.ref(s.names['mart_kpi'])
    q=f"SELECT toString(subtractDays(period_start, toDayOfWeek(period_start)-1)) AS wk, count() AS n FROM {k} WHERE build_id='synthetic_complete' AND record_id='synthetic_null_key' GROUP BY wk"
    rs=A.query(q,'103_synthetic_unknown_week')
    need(len(rs)==2 and {r['wk']:int(r['n']) for r in rs}=={None:1,'1969-12-29':1},'synthetic_unknown_week')
    print('103_server_synthetic_rollup_preflight: PASS; writes=false',flush=True)


def controls(loader,kpis,funnels):
    results={}
    for rec,basis in [('M05','session_cohort_start'),('M08','session_cohort_start'),('M09','query_timestamp'),('M15','session_cohort_start')]:
        funnel=rec=='M15'; table='mart_funnel' if funnel else 'mart_kpi'; source=funnels if funnel else kpis; model='last_touch' if funnel else None
        fields=('sessions_count','cumulative_denominator','step_denominator') if funnel else PARTS if rec=='M08' else ('numerator','denominator')
        weekly=[r for r in source if r['scope']=='week' and r['record_id']==rec and r['date_basis']==basis and (not funnel or r['model_id']==model)]
        expected=[dict(wk=r['period_start'],**({'stage':r['stage']} if funnel else {}),**{f:r[f] for f in fields},rate=r['cumulative_rate' if funnel else 'value']) for r in weekly]
        key=('wk','stage') if funnel else ('wk',)
        rows=A.query(daily_sql(table,loader.build,rec,basis,fields,model),'103_rollup_'+rec)
        for row in rows:
            for f in fields: row[f]=row.pop('agg_'+f)
        results[rec]=compare_rollup(expected,rows,key,fields)
        # For funnel, independently compare linked denominators between stages.
        if funnel:
            groups=defaultdict(dict)
            for row in rows:
                i=int(row['stage']); groups[row['wk']][i]=tuple(int(row[f]) for f in fields)
            for stages in groups.values():
                need(set(stages)=={1,2,3,4},'funnel_stages'); first=stages[1][0]
                for i,(n,d,p) in stages.items(): need(d==first and p==stages[max(1,i-1)][0] and n<=p,'funnel_nested_rollup')
        print('103_day_to_week_'+rec+': PASS',flush=True)
    return results


def selftest():
    from unittest.mock import patch
    build='marts_20261214t000000z_012345abcdef'
    d={'columns':{'build_id':'String','k':'UInt64','v':'Nullable(Float64)'},'key':['build_id','k']}; r=dict(build_id=build,k=2**53+1,v=None); l=Loader({'mart_kpi':d},build)
    with patch.object(l,'read',side_effect=[[],[r],[r]]),patch.object(l,'send') as send:
        need(l.once('mart_kpi',[r])=='inserted' and l.once('mart_kpi',[r])=='reused' and send.call_count==1,'repeat_guard')
    for corrupted in ([r,r],[dict(r,k=2)],[dict(r,v=0.)]):
        with patch.object(l,'read',return_value=corrupted),patch.object(l,'send') as send:
            I.reject(lambda:l.once('mart_kpi',[r]),'partial_or_corrupt_not_rejected'); need(send.call_count==0,'corrupt_insert')
    with patch.object(A,'run_command',return_value='') as execute:
        l.send('mart_kpi',[r]); args,label,body=execute.call_args.args
        need(len(args)==len(A.CLIENT) and 'INSERT INTO analytics.' in args[-1] and body==C.encode(r) and label=='103_insert_mart_kpi','stdin_transport')
    I.reject(lambda:l.once('raw_search',[r]),'namespace_guard'); I.reject(lambda:l.once('mart_statistics',[r]),'phase_guard'); I.reject(lambda:l.once('mart_kpi',[dict(r,build_id='wrong')]),'build_guard')
    e=[dict(wk='2020-01-06',numerator=140,denominator=1000,rate=14.),dict(wk=None,numerator=0,denominator=0,rate=None)]; a=[dict(x,numerator=str(x['numerator']),denominator=str(x['denominator'])) for x in e]
    need(compare_rollup(e,a,('wk',),('numerator','denominator'))==2,'rollup_positive')
    for bad in (a[:-1],a+[a[0]], [dict(a[0],numerator='141'),a[1]],[a[0],dict(a[1],rate=0.)]): I.reject(lambda:compare_rollup(e,bad,('wk',),('numerator','denominator')),'rollup_negative')
    q=daily_sql('mart_kpi',build,'M08','session_cohort_start',PARTS); need('nullIf' in q and q.count('nullIf')==2 and 'AS `agg_m08_search_numerator`' in q and "scope='day'" in q and 'GROUP BY wk' in q,'rollup_sql')
    I.reject(lambda:daily_sql('mart_kpi',build,'M09','session_cohort_start',('numerator','denominator')),'basis_guard')
    print('103_offline_loader_and_rollup_guards: PASS; server_tested=false',flush=True)


def production():
    start=time.monotonic(); need(A.git('rev-parse','HEAD').strip()==A.HEAD,'head'); status=A.git('status','--porcelain=v1','--untracked-files=normal'); need(not A.git('ls-files','--','data/'),'tracked_local_data')
    defs,fp,s,old,m,plan=pinned(); print('103_pinned_create_and_input_hashes: PASS',flush=True)
    schema_gate(defs,s,m); Z.upstream_guard(old); synthetic_server_gate(s); live_sources(old)
    for n in defs: Z.empty(n)
    print('103_production_schema_and_empty_registry: PASS',flush=True)
    stamp=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ'); build='marts_'+stamp.lower()+'_'+uuid.uuid4().hex[:12]; check_build(build)
    # Validate all ten tables before any INSERT, bounded one table at a time.
    for n in TARGETS:
        rs=source_rows(n,plan,defs,build)
        for _,body,count in C.batches(((n,r) for r in rs)): C.insert_payload(n,defs[n],body,count)
        del rs
    fp.stable(); print('103_all_target_rows_and_batches_prevalidated: PASS',flush=True)
    run=P.MET/('marts_103_'+stamp+'_'+uuid.uuid4().hex[:8]); rel=run.relative_to(ROOT).as_posix()
    for f in ('build_intent.json','reconciliation.json','manifest.json'): need(subprocess.run(['git','check-ignore','-q','--',rel+'/'+f],cwd=ROOT).returncode==0,'ignore')
    run.mkdir(exist_ok=False); P.dump(run/'build_intent.json',dict(build_id=build,pinned_create=PIN,pinned_design=C.PIN,pinned_prepare=I.PIN,targets=list(TARGETS),published=False)); print('local_run_directory: '+rel,flush=True)
    loader=Loader(defs,build); checks={}
    for n in TARGETS:
        fp.stable(); Z.empty(n); rs=source_rows(n,plan,defs,build); t=time.monotonic()
        outcome=loader.once(n,rs); need(outcome in ('inserted','empty'),'unexpected_existing_build')
        # Count all rows, not just this build, and check no extra build IDs.
        actual=A.query('SELECT count() AS n FROM '+ref(n),'103_total_'+n); need(len(actual)==1 and int(actual[0]['n'])==len(rs),'unexpected_total_count')
        checks[n]=dict(rows=len(rs),status='PASS',wall_seconds=time.monotonic()-t); del rs
        print('103_'+n+': PASS; exact_keys_and_components=true',flush=True)
    # Targeted independent SQL rollups over the imported aggregate layer, not raw scans.
    control=controls(loader,source_rows('mart_kpi',plan,defs,build),source_rows('mart_funnel',plan,defs,build))
    for n in sorted(set(defs)-set(TARGETS)): Z.empty(n)
    for n in TARGETS:
        r=A.query('SELECT count() AS n FROM '+ref(n),'103_final_count_'+n); need(len(r)==1 and int(r[0]['n'])==checks[n]['rows'],'final_count_changed')
    fp.stable(); need(A.git('rev-parse','HEAD').strip()==A.HEAD and A.git('status','--porcelain=v1','--untracked-files=normal')==status,'git_changed')
    P.dump(run/'reconciliation.json',dict(build_id=build,tables=checks,sql_daily_weekly=control,float_abs_tolerance=1e-9,raw_kpi_recomputed=False,registry_empty=True,published=False))
    P.dump(run/'manifest.json',dict(stage='10.3',checks='PASS',build_id=build,pinned_create=PIN,pinned_prepare=I.PIN,pinned_design=C.PIN,inputs_sha256=fp.hashes,outputs_sha256={f:P.sha(run/f) for f in ('build_intent.json','reconciliation.json')},loaded_tables=list(TARGETS),source_counts_rechecked=True,full_raw_fingerprint=False,registry_empty=True,published=False,wall_seconds=time.monotonic()-start))
    print('103_remaining_tables_and_registry_empty: PASS',flush=True)
    print('stage10_103_load: PASS; loaded_tables=10; registry_empty=true; published=false',flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser(); mode=ap.add_mutually_exclusive_group(required=True); mode.add_argument('--reference-only',action='store_true'); mode.add_argument('--load',action='store_true'); args=ap.parse_args()
    try:
        selftest()
        if args.load: production()
    except (Exception,KeyboardInterrupt) as e:
        print('stage10_103: STOP ('+(str(e) if isinstance(e,A.Guard) else type(e).__name__)+'); no automatic cleanup or retry',file=sys.stderr,flush=True); sys.exit(1)
