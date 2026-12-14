"""10.5a: read-only publication gate, repeat reconciliation and local benchmark."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time
import uuid
import run_marts_104 as Q
L=Q.L; A=Q.A; B=Q.B; C=Q.C; I=Q.I; Z=Q.Z; P=Q.P; ROOT=Q.ROOT; need=Q.need; REG=Q.REG
PIN='marts_104_20261214T050750Z_e0778f4c'
FACTS=tuple(sorted(set(Q.TARGETS)|set(L.TARGETS)))
SCOPES=('snapshot','day','week')
BOUNDARY=('baseline','exclude_1h','exclude_24h','exclude_log_1h','exclude_log_24h')
SEG_TYPES=('result_size','category_l1','category_l2','category_path','price_bucket','session_type','search_count')


def pinned():
    defs,fp,s,old,created,plan,build,prior=Q.pinned()
    folder=P.MET/PIN; fp.digest(folder/'manifest.json'); m=P.load(folder/'manifest.json')
    need(m['stage']=='10.4' and m['checks']=='PASS' and m['build_id']==build and m['pinned_load']==Q.PIN and m['pinned_create']==L.PIN and m['pinned_prepare']==I.PIN and m['pinned_design']==C.PIN and m['loaded_tables']==list(Q.TARGETS) and m['all_fact_tables']==list(FACTS) and m['registry_empty'] is True and m['published'] is False and m['source_counts_rechecked'] is True and m['full_raw_fingerprint'] is False,'104_manifest_anchor')
    need(set(m['outputs_sha256'])=={'build_intent.json','reconciliation.json'},'104_outputs')
    for f,h in m['outputs_sha256'].items(): fp.verify(folder/f,h,'104_output_hash')
    for path,h in P.normalized(m['inputs_sha256']).items(): fp.verify(path,h,'104_input_hash')
    need(P.load(folder/'build_intent.json')==dict(build_id=build,pinned_load=Q.PIN,targets=list(Q.TARGETS),published=False),'104_build_intent')
    r=P.load(folder/'reconciliation.json'); need(r['build_id']==build and r['registry_empty'] is True and r['published'] is False and r['raw_kpi_recomputed'] is False and r['statistics_recomputed'] is False and r['previous_tables_reconciled']==list(L.TARGETS) and set(r['tables'])==set(Q.TARGETS) and set(r['sql_segment_daily_weekly'])=={'M09','M25','M06','M15'},'104_reconciliation')
    for n in Q.TARGETS:
        t=plan['stats_tables' if n in C.J else 'tsv_tables'][n]; need(r['tables'][n]['status']=='PASS' and r['tables'][n]['rows']==t['rows'],'104_row_counts')
    fp.digest(Path(__file__)); fp.stable(); return defs,fp,s,old,created,plan,build,prior,r


def no_write_repeat(loader,n,expected):
    # Exercise same once() decision but prevent INSERT even if the table vanished.
    from unittest.mock import patch
    if not expected:
        need(loader.read(n)==[],'empty_repeat'); return 'empty'
    with patch.object(loader,'send',side_effect=A.Guard('repeat_attempted_write')) as send:
        need(loader.once(n,expected)=='reused' and send.call_count==0,'repeat_not_reused')
    return 'reused'


def visible_definition(d):
    return dict(columns={k:v for k,v in d['columns'].items() if k not in ('source_run','source_file')},key=d['key'])


def scopes_pred(scope):
    if scope=='boundary': return [('scope','in',list(BOUNDARY))]
    need(scope in SCOPES,'scope_selector'); return [('scope','eq',scope)]


def make_views(defs):
    out={}
    def add(name,n,conditions,mode):
        need(n in FACTS and name not in out,'view_identity')
        name='mart_bi_'+name; C.ident(name); need(name not in out,'view_duplicate')
        d=visible_definition(defs[n]); need(all(k in d['columns'] for k,_,_ in conditions),'view_filter_column')
        out[name]=dict(table=n,conditions=conditions,columns=d['columns'],key=d['key'],interaction=mode)
    for n in FACTS:
        short=n[5:]
        if n=='mart_kpi':
            for sc in (*SCOPES,'boundary'):
                for kind in ('metric','diagnostic'):
                    add('kpi_'+sc+'_'+kind,n,scopes_pred(sc)+[('record_type','eq' if kind=='metric' else 'ne','metric')], 'certified_period_components' if sc in ('day','week') and kind=='metric' else 'display_only')
        elif n in ('mart_funnel','mart_attribution','mart_attribution_coverage','mart_population'):
            for sc in (*SCOPES,'boundary'):
                add(short+'_'+sc,n,scopes_pred(sc),'certified_period_components' if sc in ('day','week') and n in ('mart_funnel','mart_attribution') else 'display_only')
        elif n in ('mart_segment_kpi','mart_segment_funnel'):
            types=SEG_TYPES if n=='mart_segment_kpi' else ('session_type','search_count')
            for typ in types:
                scopes=('snapshot',) if typ in ('category_l2','category_path') else ('snapshot','week') if typ in ('category_l1','price_bucket') else SCOPES
                for sc in scopes:
                    add(short+'_'+typ+'_'+sc,n,scopes_pred(sc)+[('segment_type','eq',typ)],'certified_period_components' if sc in ('day','week') and typ in ('result_size','session_type','search_count') else 'display_only')
        else: add(short,n,[],'display_only')
    need({v['table'] for v in out.values()}==set(FACTS),'view_fact_coverage')
    return out


def matches(r,conditions):
    for k,op,v in conditions:
        x=r[k]; need(x is not None,'view_null_selector')
        if op=='eq' and x!=v or op=='ne' and x==v or op=='in' and x not in v: return False
        need(op in ('eq','ne','in'),'view_operator')
    return True


def condition_sql(conditions):
    out=[]
    for k,op,v in conditions:
        key=C.ident(k)
        if op=='in':
            need(isinstance(v,list) and v and all(isinstance(x,str) for x in v),'view_filter_list'); out.append(key+' IN ('+', '.join(B.quote_sql(x) for x in v)+')')
        else:
            need(op in ('eq','ne') and isinstance(v,str),'view_operator'); out.append(key+(' = ' if op=='eq' else ' != ')+B.quote_sql(v))
    return out


def sql(v,build=None,registry=False):
    need(v['table'] in FACTS,'view_fact_guard'); fields=', '.join(C.ident(k) for k in v['columns']); filters=condition_sql(v['conditions'])
    if build is not None: L.check_build(build); filters.append('build_id='+B.quote_sql(build))
    if registry:
        filters.append("build_id IN (SELECT build_id FROM analytics.`mart_build_registry` GROUP BY build_id HAVING count()=1 AND countIf(status='PASS')=1)")
    need(filters,'unfiltered_view_or_query'); return 'SELECT '+fields+' FROM analytics.'+C.ident(v['table'])+' WHERE '+' AND '.join(filters)


def project(v,rs): return [{k:r[k] for k in v['columns']} for r in rs if matches(r,v['conditions'])]


def check_partition(views,data,defs):
    for n,rs in data.items():
        vs=[v for v in views.values() if v['table']==n]
        need(vs and all(sum(matches(r,v['conditions']) for v in vs)==1 for r in rs),'view_partition_missing_or_overlap')
        need(all(v['key']==defs[n]['key'] for v in vs),'view_key')


def read_views(views,data,build):
    counts={}
    for i,(name,v) in enumerate(sorted(views.items()),1):
        expected=project(v,data[v['table']]); got=A.query(sql(v,build),'105a_slice_'+name)
        I.reconcile(expected,got,v); counts[name]=len(expected)
        # Registry must exclude all real data until the complete build is registered.
        need(A.query(sql(v,build,True),'105a_unpublished_'+name)==[],'unregistered_visible')
        if i%5==0 or i==len(views): print(f'105a_semantic_slices_checked: {i}/{len(views)}',flush=True)
    return counts


def workload(views):
    # No hard-coded actual category keys, dates or statistical outcomes.
    names=('mart_bi_kpi_snapshot_metric','mart_bi_kpi_day_metric','mart_bi_funnel_snapshot','mart_bi_segment_kpi_result_size_snapshot','mart_bi_sensitivity')
    result={}
    for n in names:
        v=dict(views[n]); v['conditions']=list(v['conditions'])
        if n=='mart_bi_kpi_day_metric': v['conditions'] += [('record_id','eq','M09'),('date_basis','eq','query_timestamp')]
        if n=='mart_bi_funnel_snapshot': v['conditions'] += [('record_id','eq','M15'),('model_id','eq','last_touch')]
        if n=='mart_bi_segment_kpi_result_size_snapshot': v['conditions'] += [('record_id','eq','M09'),('model_id','eq','not_applicable')]
        result[n]=v
    return result


def bench_query(query,label,qid):
    need(qid.startswith('mart105a_') and qid[9:].isalnum() and query.startswith('SELECT '),'benchmark_query_guard')
    client=A.CLIENT[:-1]+[A.CLIENT[-1]+' --readonly=1 --query_id='+qid]
    t=time.monotonic(); raw=A.run_command(client,label,query.encode('utf-8')); elapsed=time.monotonic()-t
    return [json.loads(x) for x in raw.splitlines() if x.strip()],elapsed


def query_log(ids):
    # Only own generated IDs and numeric counters. No flush, SQL text or error logs.
    need(ids and all(i.startswith('mart105a_') and i[9:].isalnum() for i in ids),'query_id_guard')
    q="SELECT query_id,query_duration_ms,read_rows,read_bytes,memory_usage FROM system.query_log WHERE event_date >= today()-1 AND type='QueryFinish' AND query_id IN ("+', '.join(B.quote_sql(i) for i in ids)+')'
    try: rs=A.query(q,'105a_optional_query_log')
    except (A.Guard,ValueError,TypeError): return {},'unavailable'
    out={}
    for r in rs:
        i=r['query_id']; need(i in ids and i not in out,'query_log_duplicate_or_foreign'); out[i]={k:int(r[k]) for k in ('query_duration_ms','read_rows','read_bytes','memory_usage')}
    return out,'complete' if len(out)==len(ids) else 'partial_or_not_flushed'


def benchmark(views,data,build):
    tests={}; ids=[]
    for name,v in workload(views).items():
        expected=project(v,data[v['table']]); query=sql(v,build); trials=[]
        for i in range(5):
            qid='mart105a_'+uuid.uuid4().hex; got,elapsed=bench_query(query,'105a_bench_'+name,qid); I.reconcile(expected,got,v)
            ids.append(qid); trials.append(dict(query_id=qid,wall_seconds=elapsed,mode='first_observed' if i==0 else 'repeat'))
        times=[r['wall_seconds'] for r in trials[1:]]
        tests[name]=dict(sql=query,rows=len(expected),trials=trials,repeat_median_seconds=statistics.median(times),repeat_min_seconds=min(times),repeat_max_seconds=max(times))
        print('105a_benchmark_'+name+': PASS',flush=True)
    logs,status=query_log(ids)
    for v in tests.values():
        for trial in v['trials']: trial['server']=logs.get(trial['query_id'])
    return dict(workloads=tests,query_log_status=status,cache_state='uncontrolled; preceding validation has read tables; first observed is NOT cold',wall_scope='docker exec + client + query + transfer; no local JSON parse',max_threads=1,baseline='none; no claimed speedup',thread_sweep='not run: lightweight precomputed queries; fixed max_threads=1',published_view_overhead='not measured yet')


def resources():
    out=dict(logical_cpu=os.cpu_count(),disk_free_bytes=shutil.disk_usage(P.MET).free)
    for key,args in [('docker_limits',['docker','inspect','--format','{{.HostConfig.Memory}} {{.HostConfig.NanoCpus}} {{.HostConfig.CpuQuota}} {{.HostConfig.CpuPeriod}}','search-analytics-db']),('docker_memory',['docker','stats','--no-stream','--format','{{.MemUsage}}','search-analytics-db'])]:
        out[key]=A.run_command(args,key,timeout=60).strip()
    if os.name=='nt': out['host_ram_bytes']=int(A.run_command(['powershell.exe','-NoProfile','-NonInteractive','-Command','(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory'],'host_ram',timeout=60).strip())
    out['settings']=A.query("SELECT name,value FROM system.settings WHERE name IN ('readonly','max_threads','max_memory_usage','max_execution_time','max_bytes_before_external_group_by','max_bytes_before_external_sort') ORDER BY name",'105a_settings')
    return out


def size_inventory(data):
    names=','.join(B.quote_sql(x) for x in (*FACTS,REG)); q="SELECT table,sum(rows) AS n,sum(bytes_on_disk) AS bytes_on_disk,count() AS parts FROM system.parts WHERE active AND database='analytics' AND table IN ("+names+') GROUP BY table'
    rs=A.query(q,'105a_active_parts'); out={r['table']:{k:int(r[k]) for k in ('n','bytes_on_disk','parts')} for r in rs}; need(len(out)==len(rs) and set(out)<=set(FACTS)|{REG},'parts_inventory')
    for n in (*FACTS,REG):
        r=out.setdefault(n,dict(n=0,bytes_on_disk=0,parts=0)); need(r['n']==(0 if n==REG else len(data[n])) and r['bytes_on_disk']>=0,'parts_count')
    return out


def selftest():
    from unittest.mock import patch
    d={'columns':{'build_id':'String','source_run':'String','source_file':'String','scope':'String','record_type':'String','segment_type':'String','v':'Nullable(Float64)'},'key':['build_id','scope','record_type','segment_type']}
    defs={n:d for n in FACTS}; views=make_views(defs); build='marts_20261214t000000z_012345abcdef'
    r=dict(build_id=build,source_run='fixture',source_file='fixture',scope='snapshot',record_type='metric',segment_type='result_size',v=None)
    data={n:[dict(r,segment_type='search_count') if n=='mart_segment_funnel' else r] for n in FACTS}; check_partition(views,data,defs)
    v=views['mart_bi_kpi_snapshot_metric']; need('source_run' not in v['columns'] and len(project(v,[r]))==1 and 'countIf' in sql(v,build,True),'view_guard')
    I.reject(lambda:check_partition(views,dict(data,mart_segment_kpi=[dict(r,scope='day',segment_type='category_l2')]),defs),'invalid_category_period')
    I.reject(lambda:check_partition(dict(views,duplicate=v),data,defs),'duplicate_slice')
    I.reject(lambda:sql(dict(v,table='raw_search'),build),'raw_query_guard')
    I.reject(lambda:sql(v,'invalid'),'build_guard')
    loader=L.Loader({'mart_kpi':d},build)
    with patch.object(loader,'read',return_value=[r]): need(no_write_repeat(loader,'mart_kpi',[r])=='reused','repeat')
    with patch.object(loader,'read',return_value=[]): I.reject(lambda:no_write_repeat(loader,'mart_kpi',[r]),'repeat_no_insert')
    with patch.object(loader,'read',return_value=[]): need(no_write_repeat(loader,'mart_kpi',[])=='empty','empty_repeat')
    with patch.object(A,'query',return_value=[]): need(query_log(['mart105a_abc'])[1]=='partial_or_not_flushed','log_missing')
    I.reject(lambda:check_partition(views,dict(data,mart_kpi=[dict(r,scope='unexpected')]),defs),'unexpected_scope')
    with patch.object(A,'run_command',return_value='') as execute:
        need(bench_query('SELECT 1','fixture','mart105a_abc')[0]==[],'benchmark_transport'); need('--readonly=1 --query_id=mart105a_abc' in execute.call_args.args[0][-1],'benchmark_readonly')
    I.reject(lambda:bench_query('INSERT INTO foo','fixture','mart105a_abc'),'benchmark_write_guard')
    print('105a_offline_view_partition_repeat_and_benchmark_guards: PASS; server_tested=false',flush=True)



def upstream_slice_test():
    from unittest.mock import patch
    build='marts_20261214t000000z_012345abcdef'; d0={'columns':{'build_id':'String','scope':'String','record_type':'String','segment_type':'String'},'key':['build_id']}
    defs={n:d0 for n in FACTS}; rows={}; originals={}; old=B.inspect_tsv
    def inspect(path,table,key,header,seen,dictionary):
        n=old(path,table,key,header,seen,dictionary); d={'key':['build_id']+list(key),'columns':{**C.COMMON,**{c:B.kind(c) if c in key and c not in B.NULL_KEY else C.nullable(B.kind(c)) for c in header}}}
        run=next(k for k,names in A.FILES.items() if path.name in names and B.spec(k,path.name)[0]==table)
        rs=list(C.tsv_rows(path,header,table,d,build,run)); need(len(rs)==n,'fixture_count')
        originals.setdefault(table,[]).extend(rs)
        if table in rows:
            need(defs[table]['key']==d['key'],'fixture_keys'); defs[table]['columns'].update(d['columns'])
        else: defs[table]=d; rows[table]=[]
        return n
    with patch.object(B,'inspect_tsv',inspect): B.fixture_roundtrip()
    for table,rs in originals.items(): rows[table]=[C.checked({k:r.get(k) for k in defs[table]['columns']},defs[table]) for r in rs]
    views=make_views(defs); check_partition(views,rows,defs)
    for name,v in views.items():
        if v['table'] in rows: I.reconcile(project(v,rows[v['table']]),project(v,rows[v['table']]),v)
    print('105a_upstream_fixture_view_partitions: PASS; server_tested=false',flush=True)

def production():
    start=time.monotonic(); need(A.git('rev-parse','HEAD').strip()==A.HEAD,'head'); status=A.git('status','--porcelain=v1','--untracked-files=normal'); need(not A.git('ls-files','--','data/'),'tracked_local_data')
    t=time.monotonic(); defs,fp,s,old,created,plan,build,prior,last=pinned(); hash_seconds=time.monotonic()-t
    print('105a_pinned_full_build_and_hashes: PASS',flush=True)
    L.schema_gate(defs,s,created); Z.upstream_guard(old); L.live_sources(old); Z.empty(REG)
    expected={n:L.source_rows(n,plan,defs,build) for n in L.TARGETS}; expected.update(Q.prepare_rows(plan,defs,build)); need(sum(len(C.encode(r)) for rs in expected.values() for r in rs)<=Q.MAX_ALL_BYTES,'all_compact_memory_guard')
    actual={}; repeat={}
    for n in FACTS:
        loader=(L.Loader if n in L.TARGETS else Q.Loader)(defs,build); actual[n]=Q.read_exact(loader,n,expected[n]); repeat[n]=no_write_repeat(loader,n,expected[n]); print('105a_repeat_'+n+': PASS; writes=false',flush=True)
    need(Q.semantics(actual)==last['semantic_links'],'semantic_recheck')
    need(L.controls(L.Loader(defs,build),actual['mart_kpi'],actual['mart_funnel'])==prior['sql_daily_weekly'],'base_rollup_recheck')
    need(Q.rollups(actual,build)==last['sql_segment_daily_weekly'],'segment_rollup_recheck')
    views=make_views(defs); check_partition(views,actual,defs)
    run=P.MET/('marts_105a_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); rel=run.relative_to(ROOT).as_posix()
    names=('view_plan.json','benchmark.json','verification.json','manifest.json')
    for f in names: need(subprocess.run(['git','check-ignore','-q','--',rel+'/'+f],cwd=ROOT).returncode==0,'ignore')
    run.mkdir(exist_ok=False); print('local_run_directory: '+rel,flush=True)
    counts=read_views(views,actual,build); print('105a_semantic_slices_and_unpublished_visibility: PASS',flush=True)
    bench=benchmark(views,actual,build); bench['resources']=resources(); bench['parts']=size_inventory(actual); bench['input_hash_chain_wall_seconds']=hash_seconds
    bench['prior_load_wall_seconds']={**{n:prior['tables'][n]['wall_seconds'] for n in L.TARGETS},**{n:last['tables'][n]['wall_seconds'] for n in Q.TARGETS}}
    # Verify all 21 rows again after benchmark (not only counts); registry remains empty.
    for n in FACTS: Q.read_exact((L.Loader if n in L.TARGETS else Q.Loader)(defs,build),n,expected[n])
    Z.empty(REG); L.schema_gate(defs,s,created); fp.stable(); need(A.git('rev-parse','HEAD').strip()==A.HEAD and A.git('status','--porcelain=v1','--untracked-files=normal')==status,'git_changed')
    P.dump(run/'view_plan.json',dict(build_id=build,views={n:dict(v,select_sql=sql(v,registry=True)) for n,v in views.items()},status='proposed_not_created',build_filter_required=True))
    P.dump(run/'benchmark.json',bench)
    P.dump(run/'verification.json',dict(build_id=build,repeat=repeat,table_counts={n:len(rs) for n,rs in actual.items()},slice_counts=counts,registry_empty=True,published=False,semantic_partition='PASS',reconciliation='PASS',rollback_production_tested=False))
    P.dump(run/'manifest.json',dict(stage='10.5a',checks='PASS',build_id=build,pinned_complete=PIN,inputs_sha256=fp.hashes,outputs_sha256={f:P.sha(run/f) for f in names[:-1]},fact_count=len(FACTS),view_count=len(views),server_tested=True,registry_empty=True,published=False,ddl_executed=False,insert_executed=False,full_raw_fingerprint=False,wall_seconds=time.monotonic()-start))
    print('105a_all_21_reconciled_repeat_no_insert: PASS',flush=True)
    print('stage10_105a_review: PASS; ddl_executed=false; insert_executed=false; registry_empty=true; published=false',flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser(); mode=ap.add_mutually_exclusive_group(required=True); mode.add_argument('--reference-only',action='store_true'); mode.add_argument('--review',action='store_true'); args=ap.parse_args()
    try:
        selftest(); upstream_slice_test()
        if args.review: production()
    except (Exception,KeyboardInterrupt) as e:
        print('stage10_105a: STOP ('+(str(e) if isinstance(e,A.Guard) else type(e).__name__)+'); no database writes',file=sys.stderr,flush=True); sys.exit(1)
