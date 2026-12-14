"""Approved local-only 07.1. Run from repository; never print real results or SQL stderr."""
import argparse
import csv
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import uuid

import run_funnel_071_synthetic as syn

ROOT = syn.ROOT
SQL = syn.SQL
METRICS = ROOT / 'data/metrics'

class Failure(Exception):
    pass

def require(ok, label):
    if not ok:
        raise Failure(label)

def tsv(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f, delimiter='\t'))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def save_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True)+'\n', encoding='utf-8')

def save_tsv(path, rows):
    require(bool(rows), 'empty_result')
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter='\t', lineterminator='\n')
        writer.writeheader()
        for row in rows:
            writer.writerow({k: r'\N' if v is None else v for k,v in row.items()})

def source_meta(rows):
    require(all(set(r)=={'clickhouse_version','source','source_file_version'} for r in rows), 'source_metadata_schema')
    require(len(rows)==3 and {r['source'] for r in rows}=={'browsing','search','products'}, 'source_metadata_population')
    require(all(r['clickhouse_version']=='26.8.59.11' and syn.HEX.fullmatch(r['source_file_version']) for r in rows), 'source_metadata_values')
    return sorted(rows, key=lambda x:x['source'])

def baseline_counts(path):
    rows=tsv(path)
    mapping={}
    for r in rows:
        if r['scope']=='snapshot' and r['date_basis']=='full_session_snapshot':
            name=r['record_id']
            require(name not in mapping, 'baseline_duplicate_key')
            require(r['methodology_version']=='1.0', 'baseline_methodology')
            mapping[name]=r
    names=['D_U','D_B','D_S','D_H','D_Q','D_B_ROWS','D_ADD_ROWS','D_PURCHASE_ROWS','D_BA','D_BP']
    result={}
    for name in names:
        require(name in mapping,'baseline_missing_'+name)
        n=mapping[name]['numerator']
        require(n.isascii() and n.isdigit(), 'baseline_integer_'+name)
        result[name.lower()]=int(n)
    q=[r for r in rows if r['record_id']=='D_Q' and r['scope']=='snapshot' and r['date_basis']=='full_query_snapshot']
    require(len(q)==1 and q[0]['numerator']==str(result['d_q']), 'baseline_query_reconciliation')
    return result

def rendered():
    s=(SQL/'01_population_m13.sql').read_text(encoding='utf-8-sig')
    for marker, repl in [('/*__B_SOURCE__*/','SELECT '+','.join(k for k,t in syn.B_FIELDS)+' FROM analytics.stg_browsing'),('/*__Q_SOURCE__*/','SELECT '+','.join(k for k,t in syn.Q_FIELDS)+' FROM analytics.stg_search'),('/*__FINAL_SELECT__*/','SELECT * FROM funnel_output ORDER BY stage')]:
        require(s.count(marker)==1,'template_marker')
        s=s.replace(marker,repl)
    return s

def validate(rows, base, control, query_control):
    require(len(rows)==4 and [r['stage'] for r in rows]==[1,2,3,4], 'funnel_stage_keys')
    def eq(n,d,label):
        require(type(n) is int and n==d,label)
    def pct(actual,n,d,label):
        expected=100.0*n/d if d else None
        require((actual is None if expected is None else isinstance(actual,(int,float)) and math.isfinite(actual) and abs(actual-expected)<=1e-9),label)
    n=[r['sessions_count'] for r in rows]
    require(all(type(v) is int and v>=0 for v in n) and n==sorted(n,reverse=True),'funnel_monotonic')
    require(n==[control['d_h'],control['n2'],control['n3'],control['n4']], 'independent_funnel_control')
    for i,r in enumerate(rows):
        require(all(r[k]==v for k,v in dict(record_id='M13',model_id='cooccurrence',scope='snapshot',date_basis='full_session_snapshot',period_start=None,period_end=None,methodology_version='1.0').items()),'funnel_metadata')
        for k,v in base.items(): eq(r[k],v,'reconciliation_'+k)
        for k,v in {**control,**query_control}.items():
            if k not in ('n2','n3','n4'): eq(r[k],v,'independent_'+k)
        for k in r:
            if k.startswith('d_'):
                eq(r[k],rows[0][k],'repeated_diagnostic_'+k)
                require(r[k]>=0,'negative_diagnostic')
        eq(r['d_bad_array_rows'],0,'bad_array_rows')
        eq(r['d_u'],r['d_b']+r['d_s']-r['d_h'],'population_identity')
        eq(n[0],r['d_h'],'n1_h')
        eq(n[1]+r['d_h_known_empty']+r['d_h_unknown'],n[0],'click_class_partition')
        require(r['d_h_matched_click']<=n[1] and r['d_e']<=r['d_q_h']<=r['d_q'] and r['d_k']<=min(r['d_kc'],r['d_kr']) and r['d_i_pairs_h']<=r['d_i_pairs'],'population_subsets')
        prev=n[max(0,i-1)]
        eq(r['cumulative_denominator'],n[0],'cumulative_denominator')
        eq(r['step_denominator'],prev,'step_denominator')
        pct(r['cumulative_rate'],n[i],n[0],'cumulative_rate')
        pct(r['step_rate'],n[i],prev,'step_rate')
        pct(r['known_empty_rate'],r['d_h_known_empty'],n[0],'known_empty_rate')
        pct(r['unknown_rate'],r['d_h_unknown'],n[0],'unknown_rate')
        if i:
            eq(r['loss_count'],prev-n[i],'loss_count')
            pct(r['loss_rate'],prev-n[i],prev,'loss_rate')
        else: require(r['loss_count'] is None and r['loss_rate'] is None,'n1_no_loss')

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--base-final',required=True,type=Path,help='Verified stage-06 final directory')
    p.add_argument('--approve-production',action='store_true',required=True)
    args=p.parse_args()
    base=args.base_final.resolve()
    require(base.is_dir() and base.parent==METRICS.resolve() and base.name.startswith('final_'),'invalid_base_final_path')
    require((base/'snapshot.tsv').is_file() and (base/'source_metadata.tsv').is_file(),'missing_base_files')
    # No production read before a new synthetic PASS on the current code.
    proc=subprocess.run([sys.executable,str(ROOT/'scripts/run_funnel_071_synthetic.py')],cwd=ROOT)
    require(proc.returncode==0,'synthetic_gate')
    run=METRICS/('funnel_071_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8])
    require(subprocess.run(['git','check-ignore','-q',(run.relative_to(ROOT)/'probe.tsv').as_posix()],cwd=ROOT).returncode==0,'git_ignore_guard')
    run.mkdir(parents=True,exist_ok=False)
    print('local_run_directory:',run.relative_to(ROOT),flush=True)
    code=[SQL/'00_exact_keys.sql',SQL/'01_population_m13.sql',SQL/'02_control_m13.sql',SQL/'03_control_query_population.sql',ROOT/'sql/metrics/07_source_metadata.sql',Path(__file__),Path(syn.__file__),syn.FIX/'metrics_synthetic_fixture.json',syn.FIX/'metrics_expected_results.json',syn.FIX/'funnel_071_edges.json',ROOT/'docs/metrics_spec.md']
    inputs=[base/'snapshot.tsv',base/'source_metadata.tsv']
    fingerprints=lambda files:{str(f.relative_to(ROOT)):sha(f) for f in files}
    code_before=fingerprints(code); input_before=fingerprints(inputs)
    def query(label,sql):
        (run/(label+'.sql')).write_text(sql,encoding='utf-8')
        print(label+': RUN',flush=True)
        try:
            proc=subprocess.run(syn.CLIENT,input=sql,encoding='utf-8',errors='strict',stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=330,cwd=ROOT)
        except subprocess.TimeoutExpired as e:
            # Preserve stderr for local diagnosis only; do not print raw data.
            (run/(label+'.stderr.txt')).write_bytes((e.stderr or b'') if isinstance(e.stderr,bytes) else (e.stderr or '').encode())
            raise Failure(label+'_timeout')
        (run/(label+'.stderr.txt')).write_text(proc.stderr,encoding='utf-8')
        (run/(label+'.jsonl')).write_text(proc.stdout,encoding='utf-8')
        require(proc.returncode==0,label+'_sql_exit_'+str(proc.returncode))
        rows=[json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        print(label+': SQL_OK',flush=True)
        return rows
    def single(label,sql):
        rows=query(label,sql); require(len(rows)==1,label+'_row_count'); return rows[0]
    def read_sql(path): return path.read_text(encoding='utf-8-sig')
    try:
        baseline=baseline_counts(base/'snapshot.tsv')
        meta_sql=read_sql(ROOT/'sql/metrics/07_source_metadata.sql')
        before=source_meta(query('source_before',meta_sql))
        require(before==source_meta(tsv(base/'source_metadata.tsv')),'baseline_source_metadata_mismatch')
        print('baseline_source_metadata: PASS',flush=True)
        keys_sql=read_sql(SQL/'00_exact_keys.sql')
        require(keys_sql.count('/*__SOURCE__*/')==1,'key_template_marker')
        for fact in ('browsing','search','products'):
            row=single('exact_keys_'+fact,keys_sql.replace('/*__SOURCE__*/','SELECT source_file_version,source_row_number FROM analytics.stg_'+fact))
            require(row['source_rows']>0 and row['unique_keys']==row['source_rows'] and row['duplicate_key_groups']==0 and row['invalid_keys']==0,'exact_keys_'+fact)
            print('exact_keys_'+fact+': PASS',flush=True)
        result=query('population_m13',rendered())
        control=single('control_m13',read_sql(SQL/'02_control_m13.sql'))
        qc=single('control_query_population',read_sql(SQL/'03_control_query_population.sql'))
        validate(result,baseline,control,qc)
        print('independent_controls_and_stage06_reconciliation: PASS',flush=True)
        repeat=query('population_m13_repeat',rendered())
        validate(repeat,baseline,control,qc)
        require(result==repeat,'production_repeat_mismatch')
        print('production_repeat: PASS',flush=True)
        after=source_meta(query('source_after',meta_sql))
        require(before==after,'source_metadata_changed')
        require(code_before==fingerprints(code) and input_before==fingerprints(inputs),'code_or_input_changed')
        print('source_and_code_unchanged: PASS',flush=True)
        save_tsv(run/'funnel_m13.tsv',result)
        save_tsv(run/'source_metadata.tsv',after)
        output_hashes={p.name:sha(p) for p in sorted(run.iterdir()) if p.is_file()}
        save_json(run/'manifest.json',dict(methodology_version='1.0',checks='PASS',code_sha256=code_before,inputs_sha256=input_before,outputs_sha256=output_hashes,created_utc=dt.datetime.now(dt.timezone.utc).isoformat()))
        print('funnel_071_production: PASS',flush=True)
    except Exception:
        print('local_run_status: FAIL; do not use partial outputs',file=sys.stderr,flush=True)
        raise

if __name__=='__main__':
    try: main()
    except Failure as e:
        print('funnel_071_production: FAIL ('+str(e)+')',file=sys.stderr); sys.exit(1)
    except Exception as e:
        print('funnel_071_production: FAIL ('+type(e).__name__+')',file=sys.stderr); sys.exit(1)
