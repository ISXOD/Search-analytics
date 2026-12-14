"""08.1b: local provenance and catalog gate. No writes to ClickHouse."""
import argparse
from collections import Counter
import csv
import datetime as dt
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import run_segmentation_081_synthetic as S
from run_funnel_071_synthetic import CLIENT

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT / 'sql/metrics/segmentation'
MET = ROOT / 'data/metrics'
RUNS = {
    '06': 'final_20261213_191259',
    '071': 'funnel_071_20261213T193756Z_8732e41e',
    '072': 'funnel_072_20261213T200929Z_39f2b0e9',
    '073': 'funnel_073_20261213T202349Z_b33877af',
    '074': 'funnel_074_20261213T204403Z_14239167',
    '075': 'funnel_075_20261213T211746Z_76b41460',
    '076': 'funnel_076_20261213T230905Z_2d493a26',
    '077': 'funnel_077_20261214T001145Z_4fc19d4f',
    '078': 'funnel_final_20261214T003050Z_46979687',
}
FILES = {
    '06': ['snapshot.tsv','dynamics.tsv','boundary.tsv'],
    '071': ['population_m13.jsonl'], '072': ['sequential_m14.jsonl'],
    '073': ['attribution_control_stream.jsonl','attribution_last_touch.jsonl'],
    '074': ['session_input.jsonl','m15_diagnostics.json'], '075': [],
    '076': ['session_time_input.jsonl'], '077': ['boundary_components.json'],
    '078': ['funnel_snapshot.tsv','attribution_snapshot.tsv','funnel_dynamics.tsv','attribution_dynamics.tsv','action_artifact_index.json','boundary_components.json'],
}
BASE_CHECKS = 'All five existing validators rerun; comparison reproduced; keys and metric IDs checked.'
DQ = ROOT / 'data/quality/20261210T080934_144406Z'
EXPECTED_ROWS = {'browsing':36079307,'search':819516,'products':66386}
PRICE = re.compile(r'[+-]?(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+)(?:[eE][+-]?[0-9]+)?\Z')

class Stop(Exception): pass

def need(ok, label):
    if not ok: raise Stop(label)

def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def load(p): return json.loads(p.read_text(encoding='utf-8-sig'))

def dump(p,v): p.write_text(json.dumps(v,indent=2,sort_keys=True,ensure_ascii=False)+'\n',encoding='utf-8')

def price(s):
    if s == '': return 'missing',None
    if not isinstance(s,str) or len(s)>256 or not PRICE.fullmatch(s): return 'invalid',None
    try:
        d=Decimal(s)
        if d.is_finite() and 0<=d<=10 and d==d.to_integral_value(): return 'present',int(d)
    except (InvalidOperation, ValueError, OverflowError): pass
    return 'invalid',None

def signature(p):
    st=p.stat(); return st.st_size,st.st_mtime_ns

class Fingerprints:
    def __init__(self,root): self.root=root.resolve(); self.hashes={}; self.signatures={}
    def resolve(self,p):
        p=(self.root/p).resolve()
        need(p.is_relative_to(self.root) and p.is_file(),'missing_or_external_input')
        return p
    def digest(self,p):
        p=self.resolve(p); key=p.relative_to(self.root).as_posix()
        if key not in self.hashes:
            before=signature(p); self.hashes[key]=sha(p); need(signature(p)==before,'input_changed_during_hash'); self.signatures[key]=before
        return self.hashes[key]
    def verify(self,p,wanted,label):
        need(isinstance(wanted,str) and S.HEX.fullmatch(wanted) and self.digest(p)==wanted,label)
    def stable(self):
        for p,s in self.signatures.items(): need(signature(self.resolve(p))==s,'input_changed_during_run')

def normalized(m):
    need(isinstance(m,dict),'manifest_map')
    out={}
    for k,v in m.items():
        k=k.replace('\\','/'); need(k not in out,'manifest_duplicate_path'); out[k]=v
    return out

def meta(rows):
    need(len(rows)==3 and {r['source'] for r in rows}==set(EXPECTED_ROWS),'source_metadata_population')
    need(all(set(r)=={'source','clickhouse_version','source_file_version'} and r['clickhouse_version']=='26.8.59.11' and S.HEX.fullmatch(r['source_file_version']) for r in rows),'source_metadata_values')
    return sorted(rows,key=lambda r:r['source'])

def tsv(p):
    with p.open(encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f,delimiter='\t'))

def provenance(fp, dirs):
    rel=lambda p:p.relative_to(fp.root).as_posix()
    mans={}
    for k,d in dirs.items():
        fp.digest(d/'manifest.json'); m=load(d/'manifest.json')
        need(m['methodology_version']=='1.0' and m['checks']==(BASE_CHECKS if k=='06' else 'PASS'),'upstream_manifest_status_'+k)
        mans[k]=m
    anchor=normalized(mans['078']['inputs_sha256'])
    reference=None
    for k,d in dirs.items():
        if k!='078': fp.verify(d/'manifest.json',anchor.get(rel(d/'manifest.json')),'manifest_chain_'+k)
        for n in FILES[k]+['source_metadata.tsv']:
            f=d/n; expected=mans[k]['outputs_sha256'].get(n)
            fp.verify(f,expected,'upstream_output_hash_'+k)
            # Final assembly directly anchored all the consumed inputs, including 076/077 ancestry.
            if k!='078': fp.verify(f,anchor.get(rel(f)),'final_input_hash_'+k)
        md=meta(tsv(d/'source_metadata.tsv'))
        if reference is None: reference=md
        need(md==reference,'metadata_chain_'+k)
    # Code hash checks are point-in-time, not a claim that every historical file was unchanged before assembly.
    for k in ('06','078'):
        for p,v in normalized(mans[k]['code_sha256']).items(): fp.verify(p,v,'upstream_code_hash_'+k)
    link=load(dirs['078']/'action_artifact_index.json')['links']['last_touch']
    target=dirs['073']/'attribution_last_touch.jsonl'
    need(link['path'].replace('\\','/')==rel(target),'last_touch_index_path')
    fp.verify(target,link['sha256'],'last_touch_index_hash')
    return reference

def check_catalog(raw,staged,version,n,expected_price=None):
    need(len(raw)==len(staged)==n,'catalog_row_count')
    raw_by={S.key(r):r for r in raw}; staged_by={S.key(r):r for r in staged}
    need(len(raw_by)==len(staged_by)==n and raw_by.keys()==staged_by.keys(),'catalog_key_reconciliation')
    need(set(raw_by)=={(version,i) for i in range(1,n+1)},'catalog_key_range_version')
    dim=S.catalog(staged); need(len(dim)==n,'catalog_unique_sku')
    counts=Counter({'present':0,'missing':0,'explicit_empty':0,'invalid':0})
    for k,r in raw_by.items():
        s=staged_by[k]
        need(r['product_sku_hash']==s['product_sku_hash'] and (r['category_hash'] or None)==s['category_path'] and r['price_bucket']==s['price_bucket_raw'],'catalog_raw_staging_values')
        status,value=price(r['price_bucket']); counts[status]+=1
        need(status==s['price_bucket_status'] and value==s['price_bucket_value'],'catalog_decimal_mismatch')
    if expected_price is not None:
        need(dict(counts)==expected_price and counts['invalid']==0,'catalog_DQ_price_status_mismatch')
    return dict(counts)

def git_guard(run):
    need(subprocess.check_output(['git','ls-files','--','data/'],cwd=ROOT)==b'','tracked_local_data')
    for name in ('manifest.json','catalog.jsonl','catalog_profile.json','source_metadata.tsv','catalog.stderr.txt'):
        need(subprocess.run(['git','check-ignore','-q',str((run/name).relative_to(ROOT))],cwd=ROOT).returncode==0,'git_ignore_guard')

def query(run,label,sql):
    print(label+': RUN',flush=True)
    # Same connection and JSONEachRow format as the verified upstream runner; only fixed SELECTs.
    with (run/(label+'.stderr.txt')).open('wb') as err:
        p=subprocess.run(CLIENT,input=sql.encode('utf-8'),stdout=subprocess.PIPE,stderr=err,cwd=ROOT,timeout=330)
    need(p.returncode==0,label+'_sql_exit_'+str(p.returncode))
    return [json.loads(l) for l in p.stdout.decode('utf-8').splitlines() if l.strip()]

def phase(label,func):
    start=time.perf_counter(); result=func(); print(f'{label}: PASS (wall {time.perf_counter()-start:.2f}s)',flush=True); return result

def selftest():
    S.selftest()
    v='a'*64; sku='b'*64
    def raw(i,s,c,p): return dict(source_file_version=v,source_row_number=i,product_sku_hash=s,category_hash=c,price_bucket=p)
    rr=[raw(1,sku,'X/Y','0e0'),raw(2,'B'*64,'','')]
    ss=[dict(source_file_version=v,source_row_number=1,product_sku_hash=sku,category_path='X/Y',price_bucket_raw='0e0',price_bucket_status='present',price_bucket_value=0),dict(source_file_version=v,source_row_number=2,product_sku_hash='B'*64,category_path=None,price_bucket_raw='',price_bucket_status='missing',price_bucket_value=None)]
    expected={'present':1,'missing':1,'explicit_empty':0,'invalid':0}
    need(check_catalog(rr,ss,v,2,expected)==expected,'selftest_catalog')
    for s,w in [('0',('present',0)),('10.0',('present',10)),('1.0000000000000000000001',('invalid',None)),('NaN',('invalid',None)),('11',('invalid',None)),(' ',('invalid',None)),('',('missing',None))]: need(price(s)==w,'selftest_price')
    def reject(f):
        try: f()
        except (Stop,ValueError): return
        raise Stop('selftest_negative_guard')
    reject(lambda:check_catalog(rr,ss+[ss[0]],v,2,expected))
    reject(lambda:check_catalog(rr,[dict(ss[0],price_bucket_value=1),ss[1]],v,2,expected))
    reject(lambda:check_catalog(rr,[dict(ss[0],category_path='Y'),ss[1]],v,2,expected))
    reject(lambda:check_catalog(rr,ss,v,2,dict(expected,missing=0)))
    with tempfile.TemporaryDirectory() as t:
        p=Path(t)/'fixture.txt'; p.write_text('synthetic',encoding='utf-8'); f=Fingerprints(Path(t)); f.verify(p,sha(p),'selftest_hash'); reject(lambda:f.verify(p,'0'*64,'selftest_hash_guard')); p.write_text('different synthetic content',encoding='utf-8'); reject(f.stable)
    print('preflight_catalog_and_hash_guards: PASS; server_tested=false',flush=True)

def main():
    p=argparse.ArgumentParser(); mode=p.add_mutually_exclusive_group(required=True); mode.add_argument('--reference-only',action='store_true'); mode.add_argument('--approve-production',action='store_true'); a=p.parse_args()
    selftest()
    if a.reference_only:return
    need(shutil.disk_usage(MET).free>=4*2**30,'disk_guard')
    dirs={k:MET/v for k,v in RUNS.items()}
    run=MET/('segmentation_081b_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); git_guard(run)
    run.mkdir(exist_ok=False); print('local_run_directory:',run.relative_to(ROOT).as_posix(),flush=True)
    fp=Fingerprints(ROOT)
    reference=phase('prior_manifest_chain_and_selected_inputs',lambda:provenance(fp,dirs))
    code=[Path(__file__),Path(S.__file__),ROOT/'scripts/run_funnel_071_synthetic.py',SQL/'00_catalog_input.sql',SQL/'01_catalog_raw_control.sql',ROOT/'sql/metrics/07_source_metadata.sql',ROOT/'sql/quality/staging/01_create_products.sql',ROOT/'docs/metrics_spec.md',ROOT/'tests/fixtures/metrics_synthetic_fixture.json',ROOT/'tests/fixtures/metrics_expected_results.json']
    for f in code: fp.digest(f)
    for f in (DQ/'results.json',DQ/'staging_verification.json'): fp.digest(f)
    dq=load(DQ/'results.json'); ver=load(DQ/'staging_verification.json')
    need(len(dq)==38 and len({r['id'] for r in dq})==38 and Counter(r['status'] for r in dq)=={'PASS':23,'REVIEW':15},'DQ_status')
    need(ver['status']=='PASS' and set(ver['views'])=={'stg_browsing','stg_search','stg_products'},'DQ_staging_status')
    price_dq=next(r for r in next(r['rows'] for r in dq if r['id']=='23_full_python_parser') if r['table']=='products' and r['field']=='price_bucket')
    price_counts={k:int(price_dq[k]) for k in ('present','missing','explicit_empty','invalid')}
    need(price_counts==ver['price_status_counts'],'DQ_price_evidence')
    print('prior_DQ_evidence: PASS',flush=True)
    read=lambda p:p.read_text(encoding='utf-8-sig')
    meta_sql=read(ROOT/'sql/metrics/07_source_metadata.sql')
    before=meta(query(run,'source_before',meta_sql)); need(before==reference,'live_source_version_mismatch')
    objects=query(run,'environment',"SELECT currentDatabase() AS db,currentUser() AS usr,version() AS ver")
    need(objects==[{'db':'analytics','usr':'analyst','ver':'26.8.59.11'}],'environment_guard')
    views=query(run,'staging_objects',"SELECT name,engine FROM system.tables WHERE database='analytics' AND name IN ('stg_browsing','stg_search','stg_products')")
    need({r['name']:r['engine'] for r in views}=={f'stg_{k}':'View' for k in EXPECTED_ROWS},'staging_views')
    for name,n in EXPECTED_ROWS.items():
        r=query(run,'raw_count_'+name,f'SELECT count() AS n FROM analytics.raw_{name}')
        need(r==[{'n':n}],'raw_count_mismatch_'+name)
    print('live_source_metadata_and_counts: PASS',flush=True)
    raw=query(run,'catalog_raw',read(SQL/'01_catalog_raw_control.sql'))
    staged=query(run,'catalog_staging',read(SQL/'00_catalog_input.sql'))
    version=next(r['source_file_version'] for r in before if r['source']=='products')
    counts=phase('catalog_keys_sku_raw_and_decimal',lambda:check_catalog(raw,staged,version,EXPECTED_ROWS['products'],price_counts))
    dq_key=next(r for r in dq if r['id']=='10_catalog_key'); need(dq_key['status']=='PASS' and len(dq_key['rows'])==1,'DQ_catalog_key')
    expected_key={'valid_distinct_skus':len(staged),'valid_sku_rows':len(staged),'repeated_skus':0,'excess_rows':0,'conflicting_skus':0,'max_multiplicity':1}
    need({k:int(dq_key['rows'][0][k]) for k in expected_key}==expected_key,'DQ_catalog_key_reconciliation')
    print('catalog_DQ_reconciliation: PASS',flush=True)
    # Deterministic output from exact typed rows. Never expose the contents in console.
    with (run/'catalog.jsonl').open('w',encoding='utf-8',newline='\n') as f:
        for r in sorted(staged,key=S.key): f.write(json.dumps(r,sort_keys=True,separators=(',',':'),ensure_ascii=False)+'\n')
    dump(run/'catalog_profile.json',{'rows':len(staged),'price_status_counts':counts,'null_category':sum(r['category_path'] is None for r in staged),'category_depth_counts':dict(Counter(0 if r['category_path'] is None else len(r['category_path'].split('/')) for r in staged))})
    after=meta(query(run,'source_after',meta_sql)); need(after==before,'source_metadata_changed'); fp.stable()
    with (run/'source_metadata.tsv').open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['clickhouse_version','source','source_file_version'],delimiter='\t',lineterminator='\n'); w.writeheader(); w.writerows(after)
    code_keys={f.resolve().relative_to(ROOT).as_posix() for f in code}
    dump(run/'manifest.json',{'methodology_version':'1.0','checks':'PASS','created_utc':dt.datetime.now(dt.timezone.utc).isoformat(),'inputs_sha256':{k:v for k,v in fp.hashes.items() if k not in code_keys},'code_sha256':{k:v for k,v in fp.hashes.items() if k in code_keys},'outputs_sha256':{f.name:sha(f) for f in run.iterdir() if f.is_file()},'note':'Selected upstream artifacts and code, current source versions/counts, complete raw/staging catalog projection and Decimal. Not a full DB fingerprint or new attribution validation.'})
    print('local_catalog_and_manifest: PASS',flush=True); print('segmentation_081b_production: PASS',flush=True)

if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print('segmentation_081b: STOP ('+(str(e) if isinstance(e,Stop) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
