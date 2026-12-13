"""Stage 06.7/8: revalidate and assemble local results. Stdlib only."""
import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from check_dynamics_metrics import FIELDS, PARTS, SESSION, TERMINAL, QUERY, require

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / 'data' / 'metrics'
COLS = ('record_id','record_type','scope','date_basis','period_start','period_end',
        'numerator','denominator','value','unit','methodology_version',*PARTS)
METRICS = set('M01 M02 M03 M04 M05 M06 M07 M08 M09 M11 M12 M18 M19 M20 M21 M22'.split())

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def local_path(path):
    p = path.resolve()
    require(p.is_relative_to(LOCAL.resolve()) and p != LOCAL.resolve())
    return p

def ignored(path):
    return subprocess.run(['git','check-ignore','-q','--',str(path.relative_to(ROOT))],cwd=ROOT).returncode == 0

def rows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f,delimiter='\t',quoting=csv.QUOTE_NONE)
        require(r.fieldnames is not None and len(r.fieldnames)==len(FIELDS) and set(r.fieldnames)==FIELDS)
        out=list(r)
    require(all(None not in a and None not in a.values() for a in out))
    return out

def key(r):
    return tuple(r[k] for k in ('scope','date_basis','period_start','record_id'))

def write(path, data):
    with path.open('x',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=COLS,delimiter='\t',lineterminator='\n')
        w.writeheader(); w.writerows(sorted(data,key=key))

def assemble(paths, out):
    snap={}
    for name in ('session','terminal','query'):
        for r in rows(paths[name]):
            k=key(r)
            require(k not in snap or snap[k]==r)
            snap[k]=r
    # D_Q is intentionally retained under each distinct date_basis.
    sr=list(snap.values())
    require(len(sr)==len(SESSION|TERMINAL)+len(QUERY))
    require({r['record_id'] for r in sr if r['record_type']=='metric'}==METRICS)
    require(sum(r['record_type']=='metric' for r in sr)==16)
    dyn=rows(paths['session_dynamics'])+rows(paths['query_dynamics'])
    bnd=rows(paths['boundary'])
    require(len(bnd)==250)
    allrows=sr+dyn+bnd
    require(len({key(r) for r in allrows})==len(allrows))
    require(all(r['record_id'] in METRICS for r in allrows if r['record_type']=='metric'))
    for name,data in [('snapshot.tsv',sr),('dynamics.tsv',dyn),('boundary.tsv',bnd)]:
        write(out/name,data)
    print('unified_schema_unique_keys: PASS')
    print('metric_scope_no_blocked_kpis: PASS')

def validator(script, pairs):
    cmd=[sys.executable,str(ROOT/'scripts'/script)]
    for k,v in pairs.items(): cmd.extend(['--'+k,str(v)])
    # The validators print statuses only. Capture output; never leak unexpected exceptions/data.
    p=subprocess.run(cmd,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    ok=p.returncode==0
    print(script.removesuffix('.py')+'_recheck: '+('PASS' if ok else 'FAIL'))
    require(ok)

def run(a):
    dirs={k:local_path(getattr(a,k+'_dir')) for k in ('session','query','terminal','dynamics','boundary')}
    out=local_path(a.output); require(not out.exists() and out.parent.is_dir() and ignored(out/'snapshot.tsv'))
    s,q,t,d,b=(dirs[k] for k in ('session','query','terminal','dynamics','boundary'))
    paths={'session':s/'session_metrics.tsv','browsing_control':s/'control_browsing.tsv','search_control':s/'control_search.tsv',
           'query':q/'query_metrics.tsv','query_control':q/'control_query.tsv','terminal':t/'terminal_metrics.tsv',
           'terminal_control':t/'control_terminal.tsv','session_dynamics':d/'session_dynamics.tsv','query_dynamics':d/'query_dynamics.tsv',
           'boundary':b/'boundary_metrics.tsv','comparison':b/'boundary_comparison.tsv',
           'source_metadata':local_path(a.source_metadata)}
    sqls=[s/'session_metrics.sql',q/'query_metrics.sql',t/'terminal_metrics.sql',d/'session_dynamics.sql',d/'query_dynamics.sql',b/'boundary_metrics.sql']
    inputs=list(paths.values())+sqls
    require(all(p.is_file() and p.stat().st_size>0 and ignored(local_path(p)) for p in inputs))
    with paths['source_metadata'].open(encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f,delimiter='\t'); require(r.fieldnames==['clickhouse_version','source','source_file_version'])
        meta=list(r)
    require({r['source'] for r in meta}=={'browsing','search','products'} and len({r['clickhouse_version'] for r in meta})==1)
    require(all(re.fullmatch('[0-9a-fA-F]{64}',r['source_file_version']) and re.fullmatch(r'\d+(?:\.\d+)+',r['clickhouse_version']) for r in meta))
    print('current_source_metadata: PASS')
    initial={str(p.relative_to(ROOT)):digest(p) for p in inputs}
    refs={'session-results':paths['session'],'query-results':paths['query'],'terminal-results':paths['terminal']}
    validator('check_session_metrics.py',{'results':paths['session'],'browsing':paths['browsing_control'],'search':paths['search_control']})
    validator('check_query_metrics.py',{'results':paths['query'],'control':paths['query_control'],'session-results':paths['session']})
    validator('check_terminal_metrics.py',{'results':paths['terminal'],'control':paths['terminal_control'],'session-results':paths['session'],'query-results':paths['query']})
    validator('check_dynamics_metrics.py',{'session-dynamics':paths['session_dynamics'],'query-dynamics':paths['query_dynamics'],**refs})
    tmp=Path(tempfile.mkdtemp(prefix='.assemble_',dir=out.parent))
    try:
        validator('check_boundary_metrics.py',{'results':paths['boundary'],**refs,'comparison':tmp/'boundary_comparison.tsv'})
        require(digest(tmp/'boundary_comparison.tsv')==digest(paths['comparison']))
        print('boundary_comparison_reproduced: PASS')
        assemble(paths,tmp)
        shutil.copyfile(paths['source_metadata'],tmp/'source_metadata.tsv')
        require(initial=={str(p.relative_to(ROOT)):digest(p) for p in inputs})
        files=list((ROOT/'sql/metrics').glob('*.sql'))+list((ROOT/'scripts').glob('render_*metrics.py'))+list((ROOT/'scripts').glob('check_*metrics.py'))+[Path(__file__),ROOT/'tests/fixtures/metrics_synthetic_fixture.json',ROOT/'tests/fixtures/metrics_expected_results.json',ROOT/'docs/metrics_spec.md']
        # Hash only existing, specifically selected code/spec files; no secrets.
        require(all(p.is_file() for p in files))
        manifest={'created_utc':datetime.now(timezone.utc).isoformat(),'methodology_version':'1.0',
                  'source_metadata_note':'Captured at assembly time; not a historical fingerprint of every run.',
                  'inputs_sha256':initial,'code_sha256':{str(p.relative_to(ROOT)):digest(p) for p in sorted(set(files))},
                  'outputs_sha256':{p.name:digest(p) for p in sorted(tmp.iterdir())},
                  'checks':'All five existing validators rerun; comparison reproduced; keys and metric IDs checked.',
                  'execution_limits_note':'Historical commands used 3 GiB and 300 s limits; SQL templates specify one thread and 512 MiB external aggregation/sort where applicable. No historical query-log resource measurements captured here.'}
        (tmp/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
        require(not out.exists()); tmp.rename(out)
    finally:
        if tmp.exists(): shutil.rmtree(tmp)
    print('local_artifact_manifest: PASS')

def main():
    p=argparse.ArgumentParser()
    for name in ('session-dir','query-dir','terminal-dir','dynamics-dir','boundary-dir','source-metadata','output'):
        p.add_argument('--'+name,type=Path,required=True)
    try: run(p.parse_args())
    except (OSError,ValueError,KeyError,TypeError,OverflowError,csv.Error,subprocess.SubprocessError):
        print('final_metrics_assembly: FAIL (inspect local inputs and last status)'); return 1
    print('final_metrics_assembly: PASS'); return 0

if __name__=='__main__': raise SystemExit(main())
