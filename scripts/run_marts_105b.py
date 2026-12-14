"""10.5b: publish exactly the pinned reconciled build, no fact INSERT or cleanup."""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import shlex
import statistics
import subprocess
import sys
import time
import uuid
import run_marts_105a as V
Q=V.Q; L=V.L; A=V.A; B=V.B; C=V.C; I=V.I; Z=V.Z; P=V.P; ROOT=V.ROOT; need=V.need; REG=V.REG
PIN='marts_105a_20261214T051706Z_5c8397a5'
STATE='not_attempted'


def frozen_views(views):
    return json.loads(json.dumps({n:dict(v,select_sql=V.sql(v,registry=True)) for n,v in views.items()}))


def pinned():
    defs,fp,s,old,created,plan,build,prior,last=V.pinned()
    folder=P.MET/PIN; fp.digest(folder/'manifest.json'); m=P.load(folder/'manifest.json')
    need(m['stage']=='10.5a' and m['checks']=='PASS' and m['build_id']==build and m['pinned_complete']==V.PIN and m['fact_count']==21 and m['view_count']==59 and m['server_tested'] is True and m['registry_empty'] is True and m['published'] is False and m['ddl_executed'] is False and m['insert_executed'] is False and m['full_raw_fingerprint'] is False,'105a_manifest')
    need(set(m['outputs_sha256'])=={'view_plan.json','benchmark.json','verification.json'},'105a_outputs')
    for f,h in m['outputs_sha256'].items(): fp.verify(folder/f,h,'105a_output_hash')
    inputs=P.normalized(m['inputs_sha256'])
    for path,h in inputs.items(): fp.verify(path,h,'105a_input_hash')
    for path in (P.MET/V.PIN/'manifest.json',Path(V.__file__)):
        need(path.resolve().relative_to(ROOT).as_posix() in inputs,'105a_anchor')
    views=V.make_views(defs); need(len(views)==59,'view_count')
    need(P.load(folder/'view_plan.json')==dict(build_id=build,views=frozen_views(views),status='proposed_not_created',build_filter_required=True),'view_plan_changed')
    verified=P.load(folder/'verification.json')
    need(verified['build_id']==build and verified['registry_empty'] is True and verified['published'] is False and verified['semantic_partition']=='PASS' and verified['reconciliation']=='PASS' and verified['rollback_production_tested'] is False,'105a_verification')
    need(set(verified['table_counts'])==set(V.FACTS) and set(verified['repeat'])==set(V.FACTS) and set(verified['slice_counts'])==set(views),'105a_count_inventory')
    for n in V.FACTS:
        need(verified['table_counts'][n]==(plan['stats_tables'] if n in C.J else plan['tsv_tables'])[n]['rows'] and verified['repeat'][n] in ('empty','reused'),'105a_table_count')
    bench=P.load(folder/'benchmark.json'); need(set(bench['workloads'])==set(V.workload(views)) and bench['max_threads']==1 and all(len(w['trials'])==5 for w in bench['workloads'].values()),'105a_benchmark')
    fp.digest(Path(__file__)); fp.stable(); return defs,fp,s,old,created,plan,build,prior,last,views,verified,bench


def ref(n): return 'analytics.'+C.ident(n)


def namespace(defs,s,views=(),test=None):
    by=Z.objects(); extra={n:'View' for n in views}
    if test: extra.update({test['fact']:'MergeTree',test['registry']:'MergeTree',test['view']:'View'})
    need(all(by.get(n)==engine for n,engine in extra.items()),'new_objects_inventory')
    Z.namespace_guard({n:e for n,e in by.items() if n not in extra},defs,s,defs)


def fact_schema(defs,created):
    for n,d in sorted(defs.items()): need(Z.metadata(n,d)==created['table_keys'][n],'production_keys_changed')


def registry_rows(d):
    cols=', '.join(C.ident(k) for k in d['columns']); return A.query('SELECT '+cols+' FROM '+ref(REG),'105b_registry')


def insert_exact(n,d,row,allowed,label):
    need(n in allowed and n.startswith('mart_'),'insert_allowlist'); checked=C.checked(row,d); need(checked==row,'insert_type')
    fields=', '.join(C.ident(k) for k in d['columns']); sql=f'INSERT INTO {ref(n)} ({fields}) SETTINGS input_format_skip_unknown_fields=0, input_format_allow_errors_num=0, input_format_allow_errors_ratio=0, input_format_null_as_default=0 FORMAT JSONEachRow'
    A.run_command(A.CLIENT[:-1]+[A.CLIENT[-1]+' --query='+shlex.quote(sql)],label,C.encode(checked))


def marker(build,sh,ph,rh):
    need(all(isinstance(h,str) and len(h)==64 and all(c in '0123456789abcdef' for c in h) for h in (sh,ph,rh)),'marker_hash')
    return dict(build_id=build,schema_sha256=sh,input_plan_sha256=ph,reconciliation_sha256=rh,registered_utc=dt.datetime.now(dt.timezone.utc).isoformat(),status='PASS')


def view_select(name,v,views,build=None):
    need(name in views and name.startswith('mart_bi_'),'view_allowlist')
    base=views[name]; need(v['columns']==base['columns'] and v['table']==base['table'] and v['conditions'][:len(base['conditions'])]==base['conditions'],'view_workload_contract')
    fields=', '.join(C.ident(k) for k in v['columns']); filters=V.condition_sql(v['conditions'][len(base['conditions']):])
    if build is not None: L.check_build(build); filters.append('build_id='+B.quote_sql(build))
    return 'SELECT '+fields+' FROM '+ref(name)+(' WHERE '+' AND '.join(filters) if filters else '')


def create_view_sql(n,views):
    need(n in views and n.startswith('mart_bi_'),'view_create_allowlist'); return 'CREATE VIEW '+ref(n)+' AS '+V.sql(views[n],registry=True)


def verify_view(n,v):
    rows=A.query('DESCRIBE TABLE '+ref(n),'105b_describe_view')
    need([(r['name'],r['type']) for r in rows]==list(v['columns'].items()),'view_column_schema')
    actual=A.query('SHOW CREATE TABLE '+ref(n),'105b_show_view'); need(len(actual)==1,'show_view')
    need(B.canonical(B.select_body(actual[0]['statement']),'105b_actual_view_parse')==B.canonical(V.sql(v,registry=True),'105b_expected_view_parse'),'view_definition_mismatch')


def test_names(token):
    need(len(token)==12 and all(c in '0123456789abcdef' for c in token),'test_token'); pre='mart_test_105b_'+token+'_'
    return dict(fact=pre+'fact',registry=pre+'registry',view=pre+'visible')


def rollback_test(t,defs):
    # Use exact production registry predicate, isolated artificial fact with two valid builds.
    f={'columns':{'build_id':'String','value':'UInt64'},'key':['build_id']}; rd=defs[REG]
    need(not(set(t.values()) & set(Z.objects())),'test_collision')
    for k,d in [('fact',f),('registry',rd)]: A.run_command(A.CLIENT,'105b_test_create_'+k,C.ddl(t[k],d).encode())
    v=dict(table='mart_kpi',columns=f['columns'],key=f['key'],conditions=[])
    sql=V.sql(v,registry=True).replace(ref('mart_kpi'),ref(t['fact'])).replace(ref(REG),ref(t['registry']))
    A.run_command(A.CLIENT,'105b_test_create_view',('CREATE VIEW '+ref(t['view'])+' AS '+sql).encode())
    rows=[dict(build_id=k,value=i) for i,k in enumerate(('synthetic_old','synthetic_new','synthetic_partial','synthetic_duplicate','synthetic_failed'),1)]
    for r in rows: insert_exact(t['fact'],f,r,{t['fact']},'105b_test_fact')
    def read(b=None):
        return A.query('SELECT build_id,value FROM '+ref(t['view'])+(' WHERE build_id='+B.quote_sql(b) if b else ''),'105b_test_visible')
    need(read()==[],'synthetic_unpublished_visible')
    h=hashlib.sha256(b'synthetic_rollback_105b').hexdigest()
    for k in ('synthetic_old','synthetic_new','synthetic_duplicate','synthetic_duplicate','synthetic_failed'):
        r=marker(k,h,h,h)
        if k=='synthetic_failed': r['status']='FAIL'
        insert_exact(t['registry'],rd,r,{t['registry']},'105b_test_marker')
    I.reconcile(rows[:2],read(),f)
    I.reconcile([rows[1]],read('synthetic_new'),f); I.reconcile([rows[0]],read('synthetic_old'),f)
    for k in ('synthetic_partial','synthetic_duplicate','synthetic_failed'): need(read(k)==[],'synthetic_invalid_visible')
    print('105b_synthetic_two_build_selection_and_invalid_markers: PASS',flush=True)


def load_exact(defs,plan,build):
    expected={n:L.source_rows(n,plan,defs,build) for n in L.TARGETS}; expected.update(Q.prepare_rows(plan,defs,build))
    need(sum(len(C.encode(r)) for rs in expected.values() for r in rs)<=Q.MAX_ALL_BYTES,'all_compact_memory_guard')
    return {n:Q.read_exact((L.Loader if n in L.TARGETS else Q.Loader)(defs,build),n,expected[n]) for n in V.FACTS}


def benchmark(views,data,build):
    tests={}; ids=[]
    for name,v in V.workload(views).items():
        expected=V.project(v,data[v['table']]); queries={'direct':V.sql(v,build),'view':view_select(name,v,views,build)}; results={k:[] for k in queries}
        for i in range(5):
            for k in (('direct','view') if i%2==0 else ('view','direct')):
                qid='mart105a_'+uuid.uuid4().hex; got,elapsed=V.bench_query(queries[k],'105b_bench_'+k,qid); I.reconcile(expected,got,v); ids.append(qid)
                results[k].append(dict(query_id=qid,wall_seconds=elapsed,mode='first_observed' if i==0 else 'repeat'))
        t={}
        for k,rs in results.items():
            times=[r['wall_seconds'] for r in rs[1:]]; t[k]=dict(sql=queries[k],trials=rs,repeat_median_seconds=statistics.median(times),repeat_min_seconds=min(times),repeat_max_seconds=max(times))
        tests[name]=t; print('105b_paired_benchmark_'+name+': PASS',flush=True)
    logs,status=V.query_log(ids)
    for t in tests.values():
        for w in t.values():
            for r in w['trials']: r['server']=logs.get(r['query_id'])
    return dict(workloads=tests,query_log_status=status,cache_state='uncontrolled; not cold; alternating paired order',max_threads=1,wall_scope='docker exec + client + query + transfer; no local JSON parse',baseline='paired direct marts; no raw baseline',query_id_prefix='shared mart105a_ helper; fresh IDs')


def selftest():
    from unittest.mock import patch
    d={'columns':{'build_id':'String','source_run':'String','source_file':'String','scope':'String','record_type':'String','segment_type':'String','v':'Nullable(Float64)'},'key':['build_id','scope','record_type','segment_type']}
    views=V.make_views({n:d for n in V.FACTS}); need(len(views)==59,'fixture_views')
    n='mart_bi_kpi_snapshot_metric'; v=views[n]; build='marts_20261214t000000z_012345abcdef'
    need('countIf(status=' in create_view_sql(n,views) and 'source_run' not in create_view_sql(n,views),'registry_predicate')
    need('build_id='+B.quote_sql(build) in view_select(n,v,views,build),'explicit_build')
    need(' WHERE ' not in view_select(n,v,views),'full_view_scan')
    I.reject(lambda:create_view_sql('raw_search',views),'ddl_namespace'); I.reject(lambda:view_select(n,v,views,'synthetic'),'build_guard')
    I.reject(lambda:insert_exact('raw_search',d,{},set(),'bad'),'insert_guard')
    I.reject(lambda:test_names('bad'),'test_token'); I.reject(lambda:marker(build,'x','x','x'),'marker_hash')
    h='a'*64; m=marker(build,h,h,h); need(m['status']=='PASS' and m['build_id']==build,'marker')
    with patch.object(A,'run_command') as send:
        insert_exact(REG,{'columns':{k:'String' for k in m},'key':['build_id']},m,{REG},'fixture'); need(send.call_count==1 and json.loads(send.call_args.args[2])==m,'marker_transport')
    with patch.object(A,'query',return_value=[dict(name='wrong',type='String')]): I.reject(lambda:verify_view(n,v),'view_schema_guard')
    # Exercise both publication paths with a mock transport, not a ClickHouse server.
    t=test_names('012345abcdef'); rd={'columns':{k:'String' for k in m},'key':['build_id']}; stored={t['fact']:[],t['registry']:[]}; created=[]
    def mock_send(n,d,r,allowed,label):
        need(n in allowed and n in stored,'mock_target'); stored[n].append(C.checked(r,d))
    def mock_read(sql,label):
        need(sql.startswith('SELECT build_id,value FROM '+ref(t['view'])),'mock_view_query')
        admitted={r['build_id'] for r in stored[t['registry']] if r['status']=='PASS' and sum(x['build_id']==r['build_id'] for x in stored[t['registry']])==1}
        rs=[r for r in stored[t['fact']] if r['build_id'] in admitted]
        if ' WHERE build_id=' in sql: rs=[r for r in rs if sql.endswith(B.quote_sql(r['build_id']))]
        return rs
    with patch.object(Z,'objects',return_value={}),patch.object(A,'run_command',side_effect=lambda args,label,inp:created.append(inp.decode())),patch.object(A,'query',side_effect=mock_read),patch(__name__+'.insert_exact',side_effect=mock_send),patch('builtins.print'):
        rollback_test(t,{REG:rd})
    need(len(created)==3 and len(stored[t['fact']])==5 and len(stored[t['registry']])==5 and 'countIf' in created[-1],'mock_rollback_transport')
    # Full view reads must not have outer predicates. Workload variants add only
    # the explicit build and the workload-specific filters to the deployed view.
    ws=V.workload(views); vd=ws['mart_bi_kpi_day_metric']; q=view_select('mart_bi_kpi_day_metric',vd,views,build)
    need('record_id' in q and 'date_basis' in q and 'scope' not in q.split(' WHERE ')[-1],'paired_workload_filters')
    with patch.object(V,'bench_query',return_value=([],0.1)) as bench_call,patch.object(V,'query_log',return_value=({},'unavailable')),patch('builtins.print'):
        report=benchmark(views,{n:[] for n in V.FACTS},build)
    need(bench_call.call_count==50 and len(report['workloads'])==5 and report['query_log_status']=='unavailable','paired_benchmark_mock')
    print('105b_offline_view_registry_and_namespace_guards: PASS; server_tested=false',flush=True)
    print('105b_mock_rollback_transport_and_paired_benchmark: PASS; server_tested=false',flush=True)


def production():
    global STATE
    start=time.monotonic(); need(A.git('rev-parse','HEAD').strip()==A.HEAD,'head'); status=A.git('status','--porcelain=v1','--untracked-files=normal'); need(not A.git('ls-files','--','data/'),'tracked_local_data')
    defs,fp,s,old,created,plan,build,prior,last,views,verified,prior_bench=pinned(); print('105b_pinned_review_and_view_plan: PASS',flush=True)
    L.schema_gate(defs,s,created); Z.upstream_guard(old); L.live_sources(old); Z.empty(REG)
    data=load_exact(defs,plan,build); V.check_partition(views,data,defs)
    need(Q.semantics(data)==last['semantic_links'],'semantic_recheck')
    need({n:len(V.project(v,data[v['table']])) for n,v in views.items()}==verified['slice_counts'],'slice_count_changed')
    print('105b_all_21_reconciled_before_publication: PASS',flush=True)
    run=P.MET/('marts_105b_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); rel=run.relative_to(ROOT).as_posix(); t=test_names(uuid.uuid4().hex[:12])
    files=('publication_intent.json','create_bi_views.sql','prepublication.json','registry_marker.json','verification.json','benchmark.json','manifest.json')
    for f in files: need(subprocess.run(['git','check-ignore','-q','--',rel+'/'+f],cwd=ROOT).returncode==0,'ignore')
    run.mkdir(exist_ok=False); print('local_run_directory: '+rel,flush=True)
    P.dump(run/'publication_intent.json',dict(build_id=build,views=sorted(views),test_objects=t,pinned_review=PIN,registry=REG,no_automatic_retry=True))
    (run/'create_bi_views.sql').write_text('\n\n'.join(create_view_sql(n,views)+';' for n in sorted(views))+'\n',encoding='utf-8')
    fp.stable(); rollback_test(t,defs); namespace(defs,s,test=t)
    for i,(n,v) in enumerate(sorted(views.items()),1):
        A.run_command(A.CLIENT,'105b_create_view',create_view_sql(n,views).encode('utf-8')); verify_view(n,v)
        need(A.query(view_select(n,v,views),'105b_unpublished_view')==[],'unregistered_visible')
        if i%5==0 or i==len(views): print(f'105b_views_created_and_empty: {i}/{len(views)}',flush=True)
    namespace(defs,s,views,t); fact_schema(defs,created); Z.empty(REG)
    # Reconcile again immediately before publication. No fact writes in this runner.
    for n in V.FACTS: Q.read_exact((L.Loader if n in L.TARGETS else Q.Loader)(defs,build),n,data[n])
    fp.stable(); need(A.git('rev-parse','HEAD').strip()==A.HEAD and A.git('status','--porcelain=v1','--untracked-files=normal')==status,'git_changed')
    gate=dict(build_id=build,table_counts=verified['table_counts'],slice_counts=verified['slice_counts'],view_count=len(views),all_facts_reconciled=True,all_views_definition_and_schema_checked=True,all_views_empty=True,registry_empty=True,synthetic_rollback_selection='PASS',review_manifest_sha256=fp.digest(P.MET/PIN/'manifest.json'))
    P.dump(run/'prepublication.json',gate)
    m=marker(build,fp.digest(P.MET/I.PIN/'schema.json'),fp.digest(P.MET/C.PIN/'physical_plan.json'),P.sha(run/'prepublication.json')); P.dump(run/'registry_marker.json',m)
    fp.stable(); Z.empty(REG); STATE='insert_attempted_state_unknown'; insert_exact(REG,defs[REG],m,{REG},'105b_register_build'); I.reconcile([m],registry_rows(defs[REG]),defs[REG]); STATE='registered'
    print('105b_registry_single_pass_marker: PASS',flush=True)
    for i,(n,v) in enumerate(sorted(views.items()),1):
        ex=V.project(v,data[v['table']]); I.reconcile(ex,A.query(view_select(n,v,views),'105b_published_view'),v)
        if i%5==0 or i==len(views): print(f'105b_published_views_reconciled: {i}/{len(views)}',flush=True)
    bench=benchmark(views,data,build)
    I.reconcile([m],registry_rows(defs[REG]),defs[REG]); namespace(defs,s,views,t); fact_schema(defs,created)
    for n in V.FACTS: Q.read_exact((L.Loader if n in L.TARGETS else Q.Loader)(defs,build),n,data[n])
    fp.stable(); need(A.git('rev-parse','HEAD').strip()==A.HEAD and A.git('status','--porcelain=v1','--untracked-files=normal')==status,'git_changed')
    P.dump(run/'benchmark.json',bench)
    P.dump(run/'verification.json',dict(build_id=build,registry_marker=m,table_counts=verified['table_counts'],slice_counts=verified['slice_counts'],view_names=sorted(views),fact_reconciliation='PASS',view_reconciliation='PASS',registry_single_pass=True,synthetic_rollback_selection='PASS',rollback_production_tested=False,published=True,external_bi_connected=False))
    P.dump(run/'manifest.json',dict(stage='10.5b',checks='PASS',build_id=build,pinned_review=PIN,inputs_sha256=fp.hashes,outputs_sha256={f:P.sha(run/f) for f in files[:-1]},fact_count=21,view_count=len(views),production_fact_insert=False,production_registry_insert=True,published=True,server_tested=True,synthetic_rollback_selection=True,rollback_production_tested=False,wall_seconds=time.monotonic()-start))
    print('105b_all_facts_and_views_reconciled: PASS',flush=True)
    print('stage10_105b_publish: PASS; fact_tables=21; bi_views=59; registry_single_pass=true; published=true; production_rollback_tested=false',flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser(); g=ap.add_mutually_exclusive_group(required=True); g.add_argument('--reference-only',action='store_true'); g.add_argument('--publish',action='store_true'); args=ap.parse_args()
    try:
        selftest()
        if args.publish: production()
    except (Exception,KeyboardInterrupt) as e:
        print('stage10_105b: STOP ('+(str(e) if isinstance(e,A.Guard) else type(e).__name__)+'); registry_state='+STATE+'; no automatic cleanup or retry',file=sys.stderr,flush=True); sys.exit(1)
