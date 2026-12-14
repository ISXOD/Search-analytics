"""10.1a: frozen compact source and read-only inventory. No DDL or data loads."""
import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

import run_statistics_091b as B
import run_statistics_096 as R
import finalize_statistics_097 as F
import finalize_base_metrics as M
from run_funnel_071_synthetic import CLIENT

P = B.P
ROOT = P.ROOT
HEAD = 'b39089bfcd8e57ed400df95942584386237f2e86'
RUNS = {**B.RUNS, **{k: v[0] for k, v in F.RUNS.items()}}
FILES = {
    '06': ('snapshot.tsv','dynamics.tsv','boundary.tsv','boundary_comparison.tsv'),
    '078': ('funnel_snapshot.tsv','attribution_snapshot.tsv','funnel_dynamics.tsv','attribution_dynamics.tsv','attribution_coverage_dynamics.tsv','session_population_dynamics.tsv','model_comparison.tsv','model_coverage.tsv','funnel_boundary.tsv','attribution_boundary.tsv','attribution_coverage_boundary.tsv','boundary_populations.tsv','boundary_comparison.tsv','action_artifact_index.json'),
    '081c': ('segment_dictionary.json','distribution_profile.json'),
    '082': ('category_price_snapshot.tsv',), '083': ('result_size_snapshot.tsv',),
    '084': ('session_snapshot.tsv','session_funnel_snapshot.tsv'),
    '085': ('query_dynamics.tsv','session_dynamics.tsv','session_funnel_dynamics.tsv','selection.json'),
    '086': ('opportunity_snapshot.tsv','weekly_reference.tsv','shortlist.json'),
    '091b': ('comparison_plan.json',),
    '092a': ('component_index.json','component_diagnostics.json'),
    '092b': ('benchmark.json',), '093': ('inference.json','simulation.json'),
    '094': ('sensitivity.json',), '095': ('experiment_design.json',),
    '096': ('report_validation.json',),
}
EDGES = {
    '078': tuple(k for k in P.RUNS if k != '078'),
    '081b': ('06','074','078'), '081c': ('081b','06','074','078'),
    '082': ('081c',), '083': ('081c',), '084': ('081c','078'),
    '085': ('081c','082','083','084'), '086': ('081c','082','083','084','085'),
    '087': ('081c','082','083','084','085','086'),
    '091b': tuple(B.RUNS), '092a': ('091b',), '092b': ('092a',),
    '093': ('091b','092a','092b'), '094': ('091b','092a','093'),
    '095': ('091b','093','094'), '096': ('091b','093','094','095'),
}
BASE = ('record_id','scope','date_basis','period_start')
FUN = BASE + ('model_id',)
SEG = FUN + ('segment_type','segment_status','segment_key')
NULL = r'\N'

class Guard(Exception): pass

def need(ok, label):
    if not ok: raise Guard(label)

def git(*args):
    p = subprocess.run(['git', *args],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60)
    need(p.returncode == 0,'git_command')
    return p.stdout.decode('utf-8',errors='replace')

def run_command(args, label, inp=None, timeout=330):
    start=time.monotonic()
    with subprocess.Popen(args,cwd=ROOT,stdin=subprocess.PIPE if inp is not None else subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as p:
        try:
            while True:
                try:
                    out, _ = p.communicate(input=inp,timeout=min(8,max(.1,timeout-(time.monotonic()-start))))
                    break
                except subprocess.TimeoutExpired:
                    inp=None
                    need(time.monotonic()-start < timeout,label+'_timeout')
                    print(label+': RUN',flush=True)
        except BaseException:
            p.kill(); p.communicate(); raise
    need(p.returncode==0,label+'_exit')
    return out.decode('utf-8')

def query(sql, label):
    # Existing connection mechanism; secret expanded inside container. Readonly setting for every query.
    client=CLIENT[:-1]+[CLIENT[-1]+' --readonly=1']
    return [json.loads(x) for x in run_command(client,label,sql.encode('utf-8')).splitlines() if x.strip()]

def tsv_inventory(path, keys=(), expected=None):
    with path.open(encoding='utf-8-sig',newline='') as f:
        rd=csv.DictReader(f,delimiter='\t',quoting=csv.QUOTE_NONE)
        fields=rd.fieldnames or []
        need(bool(fields) and all(fields) and len(fields)==len(set(fields)),'tsv_header')
        need(set(keys)<=set(fields),'tsv_key_columns')
        if expected is not None: need(tuple(fields)==tuple(expected),'tsv_exact_header')
        seen=set(); count=0
        for row in rd:
            need(None not in row and None not in row.values(),'tsv_row_width')
            if keys:
                key=tuple(row[k] for k in keys)
                need(key not in seen,'tsv_duplicate_key'); seen.add(key)
            count+=1
    return {'header':fields,'rows':count,'key_checked':list(keys)}

def keys_for(k,name):
    if k=='06': return ('scope','record_id') if name=='boundary_comparison.tsv' else BASE
    if k=='078':
        if name.startswith('funnel_'): return FUN+('stage',)
        if name in ('attribution_snapshot.tsv','attribution_dynamics.tsv','attribution_boundary.tsv','session_population_dynamics.tsv'): return FUN
    if k in ('082','083','084','085') and name.endswith('.tsv'): return SEG+ (('stage',) if 'funnel' in name else ())
    if k=='086': return SEG+('stage',)
    return () # remaining 078 diagnostics: exact schema/key review in 10.1b

def source_gate():
    dirs={k:P.MET/v for k,v in RUNS.items()}; g=B.Gate(ROOT,dirs)
    for k in dirs:
        print('manifest_'+k+': RUN',flush=True)
        g.manifest(k,P.BASE_CHECKS if k=='06' else 'PASS')
        if k.startswith('09'): need(g.m[k].get('protocol_version')=='0.1','protocol_version_'+k)
    for child,parents in EDGES.items():
        for parent in parents: g.anchor(child,dirs[parent]/'manifest.json')
    ref=P.meta(P.tsv(g.output('06','source_metadata.tsv')))
    for k in dirs: need(P.meta(P.tsv(g.output(k,'source_metadata.tsv')))==ref,'metadata_chain_'+k)
    print('pinned_manifests_and_metadata: PASS',flush=True)
    for k in ('06','078','081b','081c','082','083','084','085','086','087','091b','092a','092b','093','094','095','096'):
        print('code_hash_'+k+': RUN',flush=True)
        g.code(k)
        print('code_hash_'+k+': PASS',flush=True)
    inventory={}; docs={}; selected={}
    for k,names in FILES.items():
        print('compact_outputs_'+k+': RUN',flush=True)
        for name in names:
            f=g.output(k,name); rel=g.rel(f); selected[rel]=f
            try:
                if name.endswith('.tsv'):
                    inventory[rel]=tsv_inventory(f,keys_for(k,name),M.COLS if k=='06' and name!='boundary_comparison.tsv' else None)
                else:
                    doc=P.load(f); docs[k,name]=doc
                    inventory[rel]={'json_type':type(doc).__name__,'root_fields':sorted(doc) if isinstance(doc,dict) else None,'bytes':f.stat().st_size}
            except Guard as e: raise Guard(k+'_'+name+'_'+str(e)) from None
        print('compact_outputs_'+k+': PASS',flush=True)
    # Every explicit child anchor for a selected input must agree with the verified bytes.
    for k,m in g.m.items():
        a=P.normalized(m.get('inputs_sha256',{}))
        for rel,f in selected.items():
            if rel in a: g.fp.verify(f,a[rel],'selected_input_anchor_'+k)
    # Explicit statistics content links and compact existing validator (no resampling).
    plan=docs['091b','comparison_plan.json']; inf=docs['093','inference.json']; sens=docs['094','sensitivity.json']; exp=docs['095','experiment_design.json']; idx=docs['092a','component_index.json']
    need(plan['pinned_runs']==B.RUNS,'frozen_plan_runs')
    digest=lambda k,n:g.fp.digest(dirs[k]/n)
    need(inf['plan_sha256']==sens['plan_sha256']==exp['plan_sha256']==idx['plan_sha256']==digest('091b','comparison_plan.json'),'plan_artifact_chain')
    need(exp['inference_sha256']==sens['inference_sha256']==digest('093','inference.json') and exp['sensitivity_sha256']==digest('094','sensitivity.json'),'inference_artifact_chain')
    B.dictionary(docs['081c','segment_dictionary.json'])
    R.validate(plan,inf,sens,exp,docs['092b','benchmark.json'],docs['093','simulation.json'],idx)
    rv=docs['096','report_validation.json']; need(rv['checks']=='PASS' and rv['analysis_status']=='exploratory' and rv['experiment_status']=='not_run','report_validation')
    print('compact_statistics_and_dictionary: PASS',flush=True)
    # No large JSONL streams are consumed by this aggregate-first inventory.
    g.fp.stable()
    return g,ref,inventory

RAW_FIELDS={
 'browsing':('session_id_hash','event_type','product_action','product_sku_hash','server_timestamp_epoch_ms','hashed_url'),
 'search':('session_id_hash','query_vector','clicked_skus_hash','product_skus_hash','server_timestamp_epoch_ms'),
 'products':('product_sku_hash','description_vector','category_hash','image_vector','price_bucket'),
}

def db_inventory(ref):
    env=query('SELECT currentDatabase() AS db,currentUser() AS usr,version() AS ver, getSetting(\'readonly\') AS ro','environment')
    need(len(env)==1 and env[0]['db']=='analytics' and env[0]['usr']=='analyst' and env[0]['ver']=='26.8.59.11' and int(env[0]['ro'])==1,'environment_guard')
    objects=query("SELECT name,engine FROM system.tables WHERE database='analytics' ORDER BY name",'objects')
    by={x['name']:x['engine'] for x in objects}
    expected={**{'raw_'+s:'MergeTree' for s in RAW_FIELDS},**{'stg_'+s:'View' for s in RAW_FIELDS},'int_session_population':'View'}
    need(all(by.get(k)==v for k,v in expected.items()),'required_object_engine')
    need(not any(k.startswith(('mart_','bi_')) for k in by),'existing_mart_objects_review_required')
    ddls={}; schemas={}; live=[]
    for name in expected:
        ddls[name]=query('SHOW CREATE TABLE analytics.'+name,'show_create_'+name)
        schemas[name]=query('DESCRIBE TABLE analytics.'+name,'describe_'+name)
        need(bool(ddls[name]) and bool(schemas[name]),'empty_schema_inventory')
        if name.startswith('raw_'):
            s=name[4:]; cols=[(r['name'],r['type']) for r in schemas[name]]
            need(cols==[(x,'String') for x in (*RAW_FIELDS[s],'source_file_version')]+[('source_row_number','UInt64')],'raw_columns_'+s)
            rr=query('SELECT source_file_version,count() AS n FROM analytics.'+name+' GROUP BY source_file_version','source_'+s)
            need(len(rr)==1 and int(rr[0]['n'])==P.EXPECTED_ROWS[s],'raw_count_'+s)
            live.append(dict(source=s,source_file_version=rr[0]['source_file_version'],clickhouse_version=env[0]['ver']))
        print('schema_inventory_'+name+': PASS',flush=True)
    need(P.meta(live)==ref,'live_source_version_mismatch')
    grants=query('SHOW GRANTS','grants')
    settings=query("SELECT name,value,changed FROM system.settings WHERE name IN ('readonly','max_threads','max_memory_usage','max_execution_time','max_bytes_before_external_group_by','max_bytes_before_external_sort') ORDER BY name",'settings')
    # No grant or DDL text printed. Inspection of view expressions/grants is a separate review gate.
    print('live_counts_versions_and_inventory: PASS',flush=True)
    return dict(environment=env,objects=objects,show_create=ddls,describe=schemas,grants=grants,settings=settings,source_metadata=live)

def selftest():
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'fixture.tsv'; p.write_text('id\tvalue\nA\t\\N\nB\t0\n',encoding='utf-8')
        need(tsv_inventory(p,('id',),('id','value'))['rows']==2,'selftest_good')
        def reject(fn):
            try: fn()
            except (Guard,P.Stop): return
            raise Guard('selftest_negative')
        p.write_text('id\tvalue\nA\t0\nA\t1\n',encoding='utf-8'); reject(lambda:tsv_inventory(p,('id',)))
        p.write_text('id\tvalue\nA\n',encoding='utf-8'); reject(lambda:tsv_inventory(p,('id',)))
        p.write_text('id\tid\nA\tB\n',encoding='utf-8'); reject(lambda:tsv_inventory(p,('id',)))
        p.write_text('id\tvalue\nA\t0\n',encoding='utf-8'); fp=P.Fingerprints(Path(d)); fp.verify(p,P.sha(p),'selftest_hash'); reject(lambda:fp.verify(p,'0'*64,'selftest_bad_hash'))
    print('101a_synthetic_inventory_guards: PASS; server_tested=false',flush=True)

def production():
    start=time.monotonic(); need(git('rev-parse','HEAD').strip()==HEAD,'unexpected_HEAD'); status=git('status','--porcelain=v1','--untracked-files=normal')
    need(not git('ls-files','--','data/'),'tracked_local_data')
    run=P.MET/('marts_101a_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); rel=run.relative_to(ROOT).as_posix()
    for name in ('inventory.json','manifest.json'):
        p=subprocess.run(['git','check-ignore','-q','--',rel+'/'+name],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); need(p.returncode==0,'ignore_guard')
    need(shutil.disk_usage(P.MET).free>=2*2**30,'disk_guard')
    print('git_HEAD_and_ignore: PASS; working_tree_not_modified_by_runner',flush=True)
    g,ref,inventory=source_gate()
    db=db_inventory(ref)
    resources={'logical_cpu':os.cpu_count(),'disk_free_bytes':shutil.disk_usage(P.MET).free}
    for key,args in [('docker_limits',['docker','inspect','--format','{{.HostConfig.Memory}} {{.HostConfig.NanoCpus}} {{.HostConfig.CpuQuota}} {{.HostConfig.CpuPeriod}}','search-analytics-db']),('docker_memory',['docker','stats','--no-stream','--format','{{.MemUsage}}','search-analytics-db'])]:
        resources[key]=run_command(args,key,timeout=60).strip()
    if os.name=='nt': resources['host_ram_bytes']=int(run_command(['powershell.exe','-NoProfile','-NonInteractive','-Command','(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory'],'host_ram',timeout=60).strip())
    g.fp.stable(); need(git('rev-parse','HEAD').strip()==HEAD and git('status','--porcelain=v1','--untracked-files=normal')==status,'git_changed_during_run')
    g.fp.digest(Path(__file__)); g.fp.stable()
    run.mkdir(exist_ok=False)
    P.dump(run/'inventory.json',dict(head=HEAD,git_status=status,inputs=inventory,db=db,resources=resources,limitations=['Aggregate inputs only; no full raw fingerprint','SHOW CREATE and grants captured; semantic DDL/grant review pending','Some diagnostics and full typed TSV validation pending 10.1b/10.2','No DDL or INSERT; no BI benchmark']))
    P.dump(run/'manifest.json',dict(checks='PASS',stage='10.1a',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),methodology_version='1.0',protocol_version='0.1',inputs_sha256=g.fp.hashes,outputs_sha256={'inventory.json':P.sha(run/'inventory.json')},wall_seconds=time.monotonic()-start))
    print('local_run_directory: '+rel,flush=True)
    print('stage10_101a_preflight: PASS; ddl_executed=false; data_loaded=false; schema_review_pending=true',flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser(); mode=ap.add_mutually_exclusive_group(required=True); mode.add_argument('--reference-only',action='store_true'); mode.add_argument('--inventory',action='store_true'); a=ap.parse_args()
    try:
        selftest()
        if a.inventory: production()
    except (Exception,KeyboardInterrupt) as e:
        # Never echo third-party exception contents, real values, SQL errors or secrets.
        print('stage10_101a: STOP ('+(str(e) if isinstance(e,Guard) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
