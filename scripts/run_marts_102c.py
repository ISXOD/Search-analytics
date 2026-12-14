"""10.2c: create only new empty production marts; no INSERT or publication."""
import argparse
import datetime as dt
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid
import run_marts_102b as I
C=I.C; A=I.A; B=I.B; P=I.P; ROOT=I.ROOT; need=I.need
PIN='marts_102b_20261214T044335Z_f055d0b95dd1'
TOKEN='f055d0b95dd1'
REG=I.REG


def pinned():
    defs,fp=I.pinned()
    folder=P.MET/PIN
    fp.digest(folder/'manifest.json'); m=P.load(folder/'manifest.json')
    need(m['stage']=='10.2b' and m['checks']=='PASS' and m['pinned_prepare']==I.PIN and m['server_tested'] is True and m['synthetic_only'] is True and m['production_ddl'] is False and m['production_loaded'] is False and m['objects_retained'] is True,'integration_manifest')
    need(set(m['outputs_sha256'])=={'test_objects.json'},'integration_outputs')
    fp.verify(folder/'test_objects.json',m['outputs_sha256']['test_objects.json'],'integration_objects_hash')
    inputs=P.normalized(m['inputs_sha256'])
    for path,h in inputs.items(): fp.verify(path,h,'integration_input_hash')
    for p in (P.MET/I.PIN/'manifest.json',P.MET/I.PIN/'schema.json',P.MET/I.PIN/'create_marts.sql',Path(I.__file__)):
        need(p.resolve().relative_to(ROOT).as_posix() in inputs,'integration_anchor')
    s=I.Server(defs,TOKEN)
    need(P.load(folder/'test_objects.json')==dict(prefix=s.prefix,tables=s.names,view=s.view,synthetic_only=True),'integration_namespace_anchor')
    prev=P.MET/B.PIN
    fp.digest(prev/'manifest.json'); man=P.load(prev/'manifest.json')
    need(man['stage']=='10.1a' and man['checks']=='PASS','preflight_manifest')
    fp.verify(prev/'inventory.json',man['outputs_sha256']['inventory.json'],'preflight_inventory_hash')
    old=P.load(prev/'inventory.json')['db']; fp.digest(Path(__file__)); fp.stable()
    return defs,fp,s,old


def objects():
    rows=A.query("SELECT name,engine FROM system.tables WHERE database='analytics'",'production_inventory')
    by={r['name']:r['engine'] for r in rows}; need(len(rows)==len(by),'object_inventory_duplicate'); return by


def namespace_guard(by,defs,s,created=()):
    expected={**{n:'MergeTree' for n in s.names.values()},s.view:'View',**{n:'MergeTree' for n in created}}
    need(set(created)<=set(defs),'created_allowlist')
    need({n:v for n,v in by.items() if n.startswith(('mart_','bi_'))}==expected,'unexpected_mart_namespace_or_collision')
    for n in A.RAW_FIELDS:
        need(by.get('raw_'+n)=='MergeTree' and by.get('stg_'+n)=='View','upstream_engine')
    need(by.get('int_session_population')=='View','upstream_engine')


def upstream_guard(old):
    env=A.query('SELECT currentDatabase() AS db,currentUser() AS usr,version() AS ver','production_identity')
    need(env==[dict(db='analytics',usr='analyst',ver='26.8.59.11')],'server_identity')
    expected={'raw_'+s for s in A.RAW_FIELDS}|{'stg_'+s for s in A.RAW_FIELDS}|{'int_session_population'}
    need(set(old['show_create'])==set(old['describe'])==expected,'upstream_allowlist')
    for n in sorted(expected):
        need(A.query('SHOW CREATE TABLE analytics.'+C.ident(n),'upstream_ddl')==old['show_create'][n],'upstream_ddl_changed')
        need(A.query('DESCRIBE TABLE analytics.'+C.ident(n),'upstream_schema')==old['describe'][n],'upstream_schema_changed')
    need(A.query('SHOW GRANTS','upstream_grants')==old['grants'],'upstream_grants_changed')
    B.review_grants()
    print('102c_live_upstream_schema_and_grants: PASS; source_counts_deferred_to_103',flush=True)


def metadata(n,d):
    ref='analytics.'+C.ident(n)
    rows=A.query('DESCRIBE TABLE '+ref,'describe_'+n)
    need([(r['name'],r['type']) for r in rows]==list(d['columns'].items()),'column_schema_mismatch')
    need(all(not r.get('default_type') and not r.get('default_expression') for r in rows),'unexpected_column_default')
    rows=A.query("SELECT engine,sorting_key,primary_key,partition_key,sampling_key FROM system.tables WHERE database='analytics' AND name="+B.quote_sql(n),'keys_'+n)
    need(len(rows)==1 and rows[0]['engine']=='MergeTree' and not rows[0]['partition_key'] and not rows[0]['sampling_key'] and rows[0]['primary_key']==rows[0]['sorting_key'] and bool(rows[0]['sorting_key']),'engine_or_keys')
    return rows[0]


def empty(n):
    rows=A.query('SELECT count() AS n FROM analytics.'+C.ident(n),'empty_'+n)
    need(len(rows)==1 and str(rows[0]['n'])=='0','production_table_not_empty')


def create_sql(n,defs):
    need(n in defs and n.startswith('mart_') and not n.startswith('mart_test_'),'production_target')
    return C.ddl(n,defs[n])


def selftest():
    defs={'mart_kpi':{'key':['build_id','period_start'],'columns':{'build_id':'String','period_start':'Nullable(Date32)'}},REG:{'key':['build_id'],'columns':{'build_id':'String'}}}
    s=I.Server(defs,TOKEN)
    by={**{'raw_'+x:'MergeTree' for x in A.RAW_FIELDS},**{'stg_'+x:'View' for x in A.RAW_FIELDS},'int_session_population':'View',**{n:'MergeTree' for n in s.names.values()},s.view:'View'}
    namespace_guard(by,defs,s); namespace_guard(dict(by,mart_kpi='MergeTree'),defs,s,['mart_kpi'])
    I.reject(lambda:namespace_guard(dict(by,mart_kpi='MergeTree'),defs,s),'collision_not_detected')
    I.reject(lambda:namespace_guard(dict(by,mart_unknown='MergeTree'),defs,s),'unknown_not_detected')
    I.reject(lambda:namespace_guard({k:v for k,v in by.items() if k!=s.view},defs,s),'missing_test_not_detected')
    I.reject(lambda:namespace_guard(dict(by,raw_search='View'),defs,s),'raw_engine_not_detected')
    I.reject(lambda:create_sql('raw_search',defs),'target_not_detected')
    I.reject(lambda:create_sql(s.names['mart_kpi'],defs),'test_target_not_detected')
    q=create_sql('mart_kpi',defs); need(q.startswith('CREATE TABLE analytics.`mart_kpi`') and 'isNull(`period_start`)' in q and 'IF NOT EXISTS' not in q,'ddl_shape')
    from unittest.mock import patch
    d=defs['mart_kpi']; descriptions=[dict(name=k,type=t,default_type='',default_expression='') for k,t in d['columns'].items()]
    keys=dict(engine='MergeTree',sorting_key='build_id, isNull(period_start)',primary_key='build_id, isNull(period_start)',partition_key='',sampling_key='')
    with patch.object(A,'query',side_effect=[descriptions,[keys]]): need(metadata('mart_kpi',d)==keys,'metadata_positive')
    with patch.object(A,'query',return_value=descriptions[:-1]): I.reject(lambda:metadata('mart_kpi',d),'schema_negative')
    with patch.object(A,'query',side_effect=[descriptions,[dict(keys,partition_key='period_start')]]): I.reject(lambda:metadata('mart_kpi',d),'partition_negative')
    with patch.object(A,'query',return_value=[{'n':0}]): empty('mart_kpi')
    with patch.object(A,'query',return_value=[{'n':1}]): I.reject(lambda:empty('mart_kpi'),'nonempty_negative')
    print('102c_offline_namespace_and_ddl_guards: PASS; server_tested=false',flush=True)


def production():
    start=time.monotonic(); need(A.git('rev-parse','HEAD').strip()==A.HEAD,'head'); status=A.git('status','--porcelain=v1','--untracked-files=normal'); need(not A.git('ls-files','--','data/'),'tracked_local_data')
    defs,fp,s,old=pinned(); need(len(defs)==22 and REG in defs,'production_inventory_size'); print('102c_pinned_prepare_and_integration: PASS',flush=True)
    namespace_guard(objects(),defs,s); upstream_guard(old)
    need(shutil.disk_usage(P.MET).free>=2*2**30,'disk_guard')
    # Compare production key metadata to the tested equivalent, before and after each CREATE.
    tested={n:metadata(s.names[n],d) for n,d in sorted(defs.items())}
    print('102c_test_schema_and_namespace: PASS',flush=True)
    fp.stable(); namespace_guard(objects(),defs,s)
    run=P.MET/('marts_102c_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); rel=run.relative_to(ROOT).as_posix()
    for f in ('production_objects.json','manifest.json'): need(subprocess.run(['git','check-ignore','-q','--',rel+'/'+f],cwd=ROOT).returncode==0,'ignore')
    run.mkdir(exist_ok=False); order=sorted(set(defs)-{REG})+[REG]
    P.dump(run/'production_objects.json',dict(tables=order,pinned_integration=PIN,operation='create_empty_only',registry=REG)); print('local_run_directory: '+rel,flush=True)
    actual={}
    for n in order:
        # No IF NOT EXISTS, no modification of existing objects, no automatic recovery.
        A.run_command(A.CLIENT,'create_'+n,create_sql(n,defs).encode('utf-8'))
        actual[n]=metadata(n,defs[n]); need(actual[n]==tested[n],'test_production_keys_mismatch'); empty(n)
        print('102c_'+n+': PASS; empty=true',flush=True)
    namespace_guard(objects(),defs,s,order)
    for n in order: empty(n)
    rows=A.query("SELECT count() AS n FROM analytics.`mart_kpi` WHERE build_id IN (SELECT build_id FROM analytics.`mart_build_registry` WHERE status='PASS')",'empty_registry_gate'); need(len(rows)==1 and str(rows[0]['n'])=='0','empty_registry_gate')
    print('102c_all_tables_empty_and_registry_unpublished: PASS',flush=True)
    fp.stable(); need(A.git('rev-parse','HEAD').strip()==A.HEAD and A.git('status','--porcelain=v1','--untracked-files=normal')==status,'git_changed')
    P.dump(run/'manifest.json',dict(stage='10.2c',checks='PASS',pinned_integration=PIN,pinned_prepare=I.PIN,inputs_sha256=fp.hashes,outputs_sha256={'production_objects.json':P.sha(run/'production_objects.json')},production_ddl=True,production_loaded=False,registry_empty=True,published=False,bi_views_created=False,source_counts_rechecked=False,table_count=len(defs),table_keys=actual,wall_seconds=time.monotonic()-start))
    print('stage10_102c_create: PASS; production_ddl=true; production_loaded=false; registry_empty=true; published=false',flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser(); mode=ap.add_mutually_exclusive_group(required=True); mode.add_argument('--reference-only',action='store_true'); mode.add_argument('--create',action='store_true'); args=ap.parse_args()
    try:
        selftest()
        if args.create: production()
    except (Exception,KeyboardInterrupt) as e:
        print('stage10_102c: STOP ('+(str(e) if isinstance(e,A.Guard) else type(e).__name__)+'); no automatic cleanup or retry',file=sys.stderr,flush=True); sys.exit(1)
