"""M14 local production gate, independent SQL control and stage-06/07.1 reconciliation."""
import argparse
import datetime as dt
import json
import math
from pathlib import Path
import subprocess
import sys
import uuid
import run_funnel_071_synthetic as syn
import run_funnel_071_production as prev
import run_funnel_072_synthetic as m14

ROOT, SQL, METRICS = prev.ROOT, prev.SQL, prev.METRICS
require = prev.require
CONTROL='05_control_m14.sql'
RESOURCE='06_m14_resource_preflight.sql'
CONTROL_FIELDS=('d_weak_n3','d_weak_n4','d_tie_n3_only','d_tie_n4_only','d_max_valid_add_rows_per_session')
COMMON_FIELDS=('d_h_known_empty','d_h_unknown')

def render(name, b=None, q=None, final=None):
    text=(SQL/name).read_text(encoding='utf-8-sig')
    for mark, fields, rows, fact in [('/*__B_SOURCE__*/',syn.B_FIELDS,b,'browsing'),('/*__Q_SOURCE__*/',syn.Q_FIELDS,q,'search')]:
        if mark in text:
            require(text.count(mark)==1,'template_marker')
            value=syn.source(rows,fields) if rows is not None else 'SELECT '+','.join(k for k,t in fields)+' FROM analytics.stg_'+fact
            text=text.replace(mark,value)
    if final is not None:
        require(text.count('/*__FINAL_SELECT__*/')==1,'final_marker')
        text=text.replace('/*__FINAL_SELECT__*/',final)
    require('/*__' not in text,'unresolved_template_marker')
    return text

def control_expected(rows):
    return dict(n3=rows[2]['sessions_count'],n4=rows[3]['sessions_count'],**{k:rows[0][k] for k in CONTROL_FIELDS})

def resource_expected(b):
    from collections import Counter
    counts=Counter(r['session_id_hash'] for r in b if syn.HEX.fullmatch(r['session_id_hash']) and r['product_action_value']=='add' and m14.valid_time(r))
    return dict(valid_add_rows=sum(counts.values()),max_valid_add_rows_per_session=max(counts.values(),default=0))

def validate(rows,base,m13_rows,control,resource):
    require(len(rows)==4 and len(m13_rows)==4,'stage_count')
    require([r['stage'] for r in rows]==[1,2,3,4] and [r['stage'] for r in m13_rows]==[1,2,3,4],'stage_keys')
    def eq(n,d,label): require(type(n) is int and n==d,label)
    def pct(x,n,d,label):
        e=syn.rate(n,d)
        require(x is None if e is None else isinstance(x,(int,float)) and math.isfinite(x) and abs(x-e)<=1e-9,label)
    ns=[r['sessions_count'] for r in rows]; old=[r['sessions_count'] for r in m13_rows]
    require(all(type(n) is int and n>=0 for n in ns) and ns==sorted(ns,reverse=True),'monotonic')
    require(ns[:2]==old[:2] and all(x<=y for x,y in zip(ns,old)),'m14_subset_m13')
    require(control_expected(rows)==control,'independent_window_control')
    eq(resource['max_valid_add_rows_per_session'],rows[0]['d_max_valid_add_rows_per_session'],'resource_max_reconciliation')
    require(0<=resource['max_valid_add_rows_per_session']<=resource['valid_add_rows']<=base['d_add_rows'],'resource_count_subset')
    for i,r in enumerate(rows):
        require(all(r[k]==v for k,v in dict(record_id='M14',model_id='sequential',scope='snapshot',date_basis='full_session_snapshot',period_start=None,period_end=None,methodology_version='1.0').items()),'metadata')
        for k,v in base.items(): eq(r[k],v,'base_'+k); eq(m13_rows[i][k],v,'m13_'+k)
        for k in COMMON_FIELDS: eq(r[k],m13_rows[i][k],'m13_'+k)
        for k in r:
            if k.startswith('d_'): eq(r[k],rows[0][k],'repeated_'+k); require(r[k]>=0,'negative_'+k)
        eq(ns[0],r['d_h'],'n1_h'); eq(ns[1]+r['d_h_known_empty']+r['d_h_unknown'],ns[0],'click_partition')
        require(ns[2]<=r['d_weak_n3']<=old[2] and ns[3]<=r['d_weak_n4']<=old[3] and r['d_weak_n4']<=r['d_weak_n3'],'weak_chain_subset')
        eq(r['d_tie_n3_only'],r['d_weak_n3']-ns[2],'tie3'); eq(r['d_tie_n4_only'],r['d_weak_n4']-ns[3],'tie4')
        p=ns[max(0,i-1)]; eq(r['step_denominator'],p,'step_denominator'); eq(r['cumulative_denominator'],ns[0],'cumulative_denominator')
        pct(r['step_rate'],ns[i],p,'step_rate'); pct(r['cumulative_rate'],ns[i],ns[0],'cumulative_rate')
        pct(r['known_empty_rate'],r['d_h_known_empty'],ns[0],'known_empty_rate'); pct(r['unknown_rate'],r['d_h_unknown'],ns[0],'unknown_rate')
        if i: eq(r['loss_count'],p-ns[i],'loss_count'); pct(r['loss_rate'],p-ns[i],p,'loss_rate')
        else: require(r['loss_count'] is None and r['loss_rate'] is None,'n1_loss')

def synthetic_controls(reference_only=False):
    b,q=syn.normalize(syn.load('metrics_synthetic_fixture.json'))
    eb,eq=syn.normalize(syn.load('funnel_071_edges.json')); xb,xq=syn.normalize(syn.load('funnel_072_edges.json'))
    for name,bs,qs in [('base',b,q),('edges071',eb,eq),('edges072',xb,xq),('empty',[],[]),('browsing_only',b,[]),('search_only',[],q),('disjoint',b,[dict(r,session_id_hash='F'*64) for r in q])]:
        rows,_=m14.reference(bs,qs); old,_=syn.oracle(bs,qs); base=prev_keys(old[0]); c=control_expected(rows); r=resource_expected(bs)
        validate(rows,base,old,c,r)
        if not reference_only:
            syn.compare(syn.query(render(CONTROL,bs,qs)),[c],name+' independent control')
            syn.compare(syn.query(render(RESOURCE,bs)),[r],name+' resource preflight')
    print('m14_production_validator_reference: PASS',flush=True)
    if not reference_only: print('m14_independent_sql_synthetic: PASS',flush=True)

def prev_keys(r):
    return {k:r[k] for k in ('d_u','d_b','d_s','d_h','d_q','d_b_rows','d_add_rows','d_purchase_rows','d_ba','d_bp')}

def main():
    p=argparse.ArgumentParser(); p.add_argument('--base-final',type=Path); p.add_argument('--m13-run',type=Path); p.add_argument('--approve-production',action='store_true'); p.add_argument('--reference-only',action='store_true'); a=p.parse_args()
    if a.reference_only: synthetic_controls(True); return
    require(a.approve_production and a.base_final is not None and a.m13_run is not None,'explicit_approval_and_paths_required')
    base,old=a.base_final.resolve(),a.m13_run.resolve()
    for path,prefix in [(base,'final_'),(old,'funnel_071_')]:
        require(path.is_dir() and path.parent==METRICS.resolve() and path.name.startswith(prefix),'input_directory')
    require(subprocess.run([sys.executable,str(ROOT/'scripts/run_funnel_072_synthetic.py')],cwd=ROOT).returncode==0,'synthetic_gate')
    synthetic_controls()
    run=METRICS/('funnel_072_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); require(subprocess.run(['git','check-ignore','-q',(run.relative_to(ROOT)/'probe.tsv').as_posix()],cwd=ROOT).returncode==0,'ignore_guard'); run.mkdir(parents=True,exist_ok=False)
    print('local_run_directory:',run.relative_to(ROOT),flush=True)
    inputs=[base/'snapshot.tsv',base/'source_metadata.tsv',old/'manifest.json',old/'population_m13.jsonl',old/'funnel_m13.tsv',old/'source_metadata.tsv']
    code=[Path(__file__),Path(m14.__file__),Path(syn.__file__),Path(prev.__file__),SQL/'00_exact_keys.sql',SQL/'04_sequential_m14.sql',SQL/CONTROL,SQL/RESOURCE,ROOT/'sql/metrics/07_source_metadata.sql',ROOT/'docs/metrics_spec.md',*[syn.FIX/n for n in ('metrics_synthetic_fixture.json','metrics_expected_results.json','funnel_071_edges.json','funnel_072_edges.json')]]
    fingerprint=lambda paths:{str(f.resolve().relative_to(ROOT)):prev.sha(f) for f in paths}
    cb,ib=fingerprint(code),fingerprint(inputs)
    manifest=json.loads((old/'manifest.json').read_text(encoding='utf-8-sig')); require(manifest['checks']=='PASS' and manifest['methodology_version']=='1.0','m13_manifest_status')
    for f in inputs[3:]: require(manifest['outputs_sha256'].get(f.name)==prev.sha(f),'m13_input_hash')
    # Path separators in the stage-07.1 manifest may be Windows-style.
    old_inputs={k.replace('\\','/'):v for k,v in manifest['inputs_sha256'].items()}
    for f in inputs[:2]: require(old_inputs.get(f.relative_to(ROOT).as_posix())==prev.sha(f),'base_input_hash')
    print('verified_071_manifest_inputs: PASS',flush=True)
    old_rows=[json.loads(line) for line in (old/'population_m13.jsonl').read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    baseline=prev.baseline_counts(base/'snapshot.tsv')
    def query(label,sql):
        (run/(label+'.sql')).write_text(sql,encoding='utf-8'); print(label+': RUN',flush=True)
        try: proc=subprocess.run(syn.CLIENT,input=sql,encoding='utf-8',errors='strict',stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=330,cwd=ROOT)
        except subprocess.TimeoutExpired as e:
            (run/(label+'.stderr.txt')).write_bytes((e.stderr or b'') if isinstance(e.stderr,bytes) else (e.stderr or '').encode()); raise prev.Failure(label+'_timeout')
        (run/(label+'.stderr.txt')).write_text(proc.stderr,encoding='utf-8'); (run/(label+'.jsonl')).write_text(proc.stdout,encoding='utf-8')
        require(proc.returncode==0,label+'_sql_exit_'+str(proc.returncode)); rows=[json.loads(line) for line in proc.stdout.splitlines() if line.strip()]; print(label+': SQL_OK',flush=True); return rows
    def single(label,sql):
        rows=query(label,sql); require(len(rows)==1,label+'_row_count'); return rows[0]
    meta=(ROOT/'sql/metrics/07_source_metadata.sql').read_text(encoding='utf-8-sig'); before=prev.source_meta(query('source_before',meta))
    require(before==prev.source_meta(prev.tsv(base/'source_metadata.tsv'))==prev.source_meta(prev.tsv(old/'source_metadata.tsv')),'source_reconciliation'); print('source_reconciliation_06_071: PASS',flush=True)
    keys=(SQL/'00_exact_keys.sql').read_text(encoding='utf-8-sig')
    for fact in ('browsing','search','products'):
        r=single('exact_keys_'+fact,keys.replace('/*__SOURCE__*/','SELECT source_file_version,source_row_number FROM analytics.stg_'+fact)); require(r['source_rows']>0 and r['unique_keys']==r['source_rows'] and r['duplicate_key_groups']==0 and r['invalid_keys']==0,'exact_keys_'+fact); print('exact_keys_'+fact+': PASS',flush=True)
    resource=single('resource_preflight',render(RESOURCE)); require(0<=resource['max_valid_add_rows_per_session']<=resource['valid_add_rows']<=baseline['d_add_rows'],'resource_counts')
    # Conservative engineering guard, not a CH memory bound. No truncation or filtering.
    require(resource['max_valid_add_rows_per_session']<=100000 and resource['valid_add_rows']<=16000000,'array_resource_guard_stop'); print('m14_array_resource_guard: PASS',flush=True)
    sql=render('04_sequential_m14.sql',final='SELECT * FROM funnel_output ORDER BY stage')
    rows=query('sequential_m14',sql); control=single('control_m14',render(CONTROL)); validate(rows,baseline,old_rows,control,resource); print('independent_control_and_reconciliation: PASS',flush=True)
    repeat=query('sequential_m14_repeat',sql); validate(repeat,baseline,old_rows,control,resource); require(rows==repeat,'repeat_mismatch'); print('production_repeat: PASS',flush=True)
    after=prev.source_meta(query('source_after',meta)); require(before==after and cb==fingerprint(code) and ib==fingerprint(inputs),'source_code_or_input_changed'); print('source_code_and_inputs_unchanged: PASS',flush=True)
    prev.save_tsv(run/'funnel_m14.tsv',rows); prev.save_tsv(run/'source_metadata.tsv',after)
    prev.save_json(run/'manifest.json',dict(methodology_version='1.0',checks='PASS',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=ib,code_sha256=cb,outputs_sha256={f.name:prev.sha(f) for f in sorted(run.iterdir()) if f.is_file()}))
    print('funnel_072_production: PASS',flush=True)

if __name__=='__main__':
    try: main()
    except prev.Failure as e: print('funnel_072_production: FAIL ('+str(e)+'); do not use partial outputs',file=sys.stderr); sys.exit(1)
    except Exception as e: print('funnel_072_production: FAIL ('+type(e).__name__+'); do not use partial outputs',file=sys.stderr); sys.exit(1)
