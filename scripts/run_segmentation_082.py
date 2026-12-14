"""08.2: snapshot category and price KPIs, using verified 081c only."""
import argparse
from collections import Counter
import csv
import datetime as dt
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import time
import uuid
import run_segmentation_081_preflight as P
import run_segmentation_081_membership as M
import run_segmentation_081_synthetic as S

ROOT=P.ROOT; MET=P.MET; need=P.need
KINDS=M.KINDS
FIELDS=('record_id','model_id','scope','date_basis','period_start','period_end','segment_type','segment_status','segment_key','numerator','denominator','value','unit','population_denominator','coverage_percent','denominator_status','methodology_version')

def dictionary(rr):
    seen=set()
    for i,r in enumerate(rr):
        need(r['segment_id']==i and r['segment_type'] in S.TYPES,'dictionary_id_type')
        t,s,v=r['segment_type'],r['segment_status'],r['segment_key']; k=(t,s,v)
        need(k not in seen,'dictionary_duplicate'); seen.add(k)
        allowed={'present','catalog_missing','missing','invalid'} if t=='price_bucket' else {'present','catalog_missing','null_category'}|({'missing_level'} if t=='category_l2' else set())
        need(s in allowed,'dictionary_status')
        need((type(v) is int and 0<=v<=10 if t=='price_bucket' else isinstance(v,str) and bool(v)) if s=='present' else v is None,'dictionary_value')
    need(all(('price_bucket','present',v) in seen for v in range(11)),'dictionary_price_domain')
    return rr

def progress(label,start,last):
    now=time.perf_counter()
    if now-last>=10:
        print(f'{label}: RUN (elapsed {now-start:.1f}s)',flush=True); return now
    return last

def primary(rows,dim,version=None,limit=None,verbose=False):
    L=len(dim); rn=[0]*L; kd=[0]*L; kn=[0]*L; ed=[0]*L; en=[0]*L
    global_counts=Counter(); kinds=Counter(); seen=bytearray(limit+1) if limit is not None else set()
    start=last=time.perf_counter()
    for r in rows:
        key=(r['query_source_file_version'],r['query_source_row_number']); i=key[1]
        if limit is not None:
            need(key[0]==version and type(i) is int and 1<=i<=limit and not seen[i],'query_key'); seen[i]=1
        else:
            need(key not in seen,'query_key'); seen.add(key)
        k,e,h,t=(r[x] for x in ('in_k','in_e','in_h','timestamp_valid'))
        need(all(type(v) is int and v in (0,1) for v in (k,e,h,t)) and e==int(bool(k and h and t)),'population_flags')
        a,b,c,p=(r[x] for x in KINDS)
        for kind,arr in zip(KINDS,(a,b,c,p)):
            need(isinstance(arr,list) and all(type(x) is int and 0<=x<L for x in arr) and len(set(arr))==len(arr),'membership_array')
            kinds[kind]+=len(arr)
        sa,sb,sc,sp=map(set,(a,b,c,p))
        need(sp<=sc<=sa and sc<=sb and (k or not c) and (e or not p),'membership_subset')
        global_counts.update(Q=1,K=k,E=e,matched=int(bool(c)),purchased=int(bool(p)),K_with_result=int(bool(k and a)),E_with_result=int(bool(e and a)))
        for j in a:
            rn[j]+=1
            if k: kd[j]+=1
            if e: ed[j]+=1
        if k:
            for j in c: kn[j]+=1
        if e:
            for j in p: en[j]+=1
        if verbose: last=progress('aggregate_membership',start,last)
    return (rn,kd,kn,ed,en),dict(global_counts),dict(kinds)

def independent(rows,L,verbose=False):
    # Distinct memberships are certified by 081c and guarded in primary.
    # Independent aggregation: split by population, count each kind separately.
    counts=[Counter() for _ in range(5)]; g=Counter(); kinds=Counter()
    start=last=time.perf_counter()
    for r in rows:
        a,b,c,p=(r[x] for x in KINDS); k=r['in_k']; e=r['in_e']
        counts[0].update(a)
        if k:
            counts[1].update(a); counts[2].update(c)
        if e:
            counts[3].update(a); counts[4].update(p)
        g['Q']+=1; g['K']+=k; g['E']+=e; g['matched']+=bool(c); g['purchased']+=bool(p)
        g['K_with_result']+=bool(k and a); g['E_with_result']+=bool(e and a)
        for name,arr in zip(KINDS,(a,b,c,p)): kinds[name]+=len(arr)
        if verbose: last=progress('independent_compact_control',start,last)
    return tuple([counter[i] for i in range(L)] for counter in counts),dict(g),dict(kinds)

def rate(n,d): return 100.0*n/d if d else None

def records(dim,result):
    (rn,kd,kn,ed,en),g,_=result
    for i,r in enumerate(dim):
        need(0<=kn[i]<=kd[i]<=rn[i]<=g.get('Q',0) and 0<=en[i]<=ed[i]<=kd[i] and en[i]<=kn[i],'component_bounds')
        for metric,model,n,d,pop in [('M27','not_applicable',kn[i],kd[i],g.get('K',0)),('M28','last_touch',en[i],ed[i],g.get('E',0))]:
            need(d<=pop,'coverage_bounds')
            yield dict(record_id=metric,model_id=model,scope='snapshot',date_basis='full_query_snapshot',period_start=None,period_end=None,segment_type=r['segment_type'],segment_status=r['segment_status'],segment_key=r['segment_key'],numerator=n,denominator=d,value=rate(n,d),unit='percent',population_denominator=pop,coverage_percent=rate(d,pop),denominator_status='empty' if d==0 else 'do_not_rank' if d<30 else 'small_warning' if d<100 else 'preliminary',methodology_version='1.0')

def serialize(rr):
    f=io.StringIO(newline=''); w=csv.DictWriter(f,FIELDS,delimiter='\t',lineterminator='\n'); w.writeheader()
    for r in rr: w.writerow({k:'\\N' if v is None else v for k,v in r.items()})
    return f.getvalue().encode('utf-8')

def reconcile(result,profile):
    (rn,*_),g,kinds=result; p=profile['query_components']
    need(g['Q']==profile['population']['d_q'] and g['K']==p['K_n'] and g['E']==p['M25_d'] and g['purchased']==p['M25_n'],'population_reconciliation')
    need(kinds==profile['membership_counts'],'membership_kind_reconciliation')
    need({str(i):n for i,n in enumerate(rn) if n}=={str(i):n for i,n in profile['result_membership_counts'].items() if n},'result_membership_reconciliation')

def selftest():
    # Build compact rows from original fixture and pinned attribution map, not 081c production.
    fixture=S.load('metrics_synthetic_fixture.json'); exp=S.load('metrics_expected_results.json'); b,q=S.upstream.normalize(fixture)
    dim,ids,_,_,segments=M.prepare([dict(r,product_sku_hash=S.upstream.encode(r['product_sku_hash'],'sku')) for r in fixture['stg_products']])
    dd=dictionary([dict(segment_id=i,segment_type=t,segment_status=s,segment_key=v) for i,(t,s,v) in enumerate(segments)])
    H={r['session_id_hash'] for r in b}&{r['session_id_hash'] for r in q}; purchases={}; bm={r['id']:r for r in b}
    for aid,qid in exp['attribution_last_touch'].items():
        if bm[aid]['product_action_value']=='purchase' and qid is not None: purchases.setdefault(qid,set()).add(bm[aid]['product_sku'])
    rows=[]
    for r in q:
        k=r['lists_comparable']; h=int(r['session_id_hash'] in H); t=r['timestamp_valid']; ms=S.query_membership(r,dim,purchases.get(r['id'],set()))
        rows.append(dict(query_source_file_version=r['source_file_version'],query_source_row_number=r['source_row_number'],in_k=k,in_h=h,timestamp_valid=t,in_e=int(bool(k and h and t)),**{name:sorted(ids[x] for x in ms[name]) for name in KINDS}))
    a=primary(rows,dd); z=independent(rows,len(dd)); need(a==z,'synthetic_independent')
    out=list(records(dd,a)); lookup={(r['record_id'],r['segment_type'],r['segment_status'],r['segment_key']):r for r in out}
    for seg,expected in exp['category_l1'].items():
        for metric in ('M27','M28'):
            r=lookup[metric,'category_l1','present',seg]; need([r['numerator'],r['denominator']]==expected[metric],'category_fixture')
    for seg,expected in exp['price_bucket'].items():
        for metric,name in [('M27','matched_ctr'),('M28','attributed_conversion')]:
            r=lookup[metric,'price_bucket','present',int(seg)]; need([r['numerator'],r['denominator']]==expected[name],'price_fixture'); need((r['value'] is None)==(r['denominator']==0),'fixture_null')
    need(serialize(out)==serialize(records(dd,primary(list(reversed(rows)),dd))),'synthetic_determinism')
    # Independent expected memberships at every level/status, including zero/unknown.
    for j in range(len(dd)):
        for metric,flag,kind in [('M27','in_k','matched_click'),('M28','in_e','purchase')]:
            d={r['query_source_row_number'] for r in rows if r[flag] and j in r['result']}; n={r['query_source_row_number'] for r in rows if r[flag] and j in r[kind]}
            rr=lookup[metric,dd[j]['segment_type'],dd[j]['segment_status'],dd[j]['segment_key']]; need(n<=d and (rr['numerator'],rr['denominator'])==(len(n),len(d)),'exact_fixture_sets')
    need(sum(r['denominator'] for r in out if r['record_id']=='M27' and r['segment_type']=='category_l1')>a[1]['K'],'overlap_fixture')
    for bad in (rows+[rows[0]], [dict(rows[0],purchase=[len(dd)])], [dict(rows[0],in_e=0,purchase=rows[0]['result'])]):
        try: primary(bad,dd)
        except P.Stop: pass
        else: raise P.Stop('synthetic_negative_guard')
    print('segmentation_082_synthetic: PASS; server_tested=false',flush=True)

def production(up):
    up=up.resolve(); need(up.parent==MET.resolve() and up.name.startswith('segmentation_081c_'),'membership_run_path')
    fp=P.Fingerprints(ROOT); mf=up/'manifest.json'; fp.digest(mf); m=P.load(mf); need(m['checks']=='PASS' and m['methodology_version']=='1.0','membership_manifest_status')
    for name in ('query_membership.jsonl','segment_dictionary.json','distribution_profile.json','source_metadata.tsv'): fp.verify(up/name,m['outputs_sha256'].get(name),'membership_output_hash')
    path=up/'query_membership.jsonl'; dd=dictionary(P.load(up/'segment_dictionary.json')); prof=P.load(up/'distribution_profile.json'); version=next(r['source_file_version'] for r in P.meta(P.tsv(up/'source_metadata.tsv')) if r['source']=='search')
    for p in (Path(__file__),ROOT/'scripts/run_segmentation_081_preflight.py',ROOT/'scripts/run_segmentation_081_membership.py',ROOT/'scripts/run_segmentation_081_synthetic.py',ROOT/'scripts/run_funnel_071_synthetic.py',ROOT/'tests/fixtures/metrics_synthetic_fixture.json',ROOT/'tests/fixtures/metrics_expected_results.json'): fp.digest(p)
    print('verified_membership_inputs: PASS',flush=True)
    def timed(fn):
        t=time.perf_counter(); c=time.process_time(); res=fn(); return res,dict(wall_seconds=time.perf_counter()-t,cpu_seconds=time.process_time()-c)
    a,t1=timed(lambda:primary(M.rows(path),dd,version,P.EXPECTED_ROWS['search'],True)); reconcile(a,prof)
    print('snapshot_membership_reconciliation: PASS',flush=True)
    b,t2=timed(lambda:independent(M.rows(path),len(dd),True)); need(a==b,'independent_component_mismatch')
    data=serialize(records(dd,a)); need(data==serialize(records(dd,b)),'deterministic_output_mismatch'); print('independent_components_and_canonical_repeat: PASS',flush=True)
    run=MET/('segmentation_082_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); P.git_guard(run)
    for name in ('category_price_snapshot.tsv','category_price_control.json','source_metadata.tsv','manifest.json'):
        import subprocess
        need(subprocess.run(['git','check-ignore','-q',str((run/name).relative_to(ROOT))],cwd=ROOT).returncode==0,'git_ignore_guard')
    run.mkdir(); (run/'category_price_snapshot.tsv').write_bytes(data); P.dump(run/'category_price_control.json',dict(population=a[1],membership_counts=a[2],note='Overlapping segments; global matched counts are distinct queries, not sums of segment components.')); shutil.copyfile(up/'source_metadata.tsv',run/'source_metadata.tsv')
    fp.stable(); P.dump(run/'manifest.json',dict(methodology_version='1.0',checks='PASS',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=fp.hashes,outputs_sha256={f.name:P.sha(f) for f in run.iterdir()},performance={'primary':t1,'independent':t2},note='Frozen 081c membership; no attribution or live DB recomputation. Independent compact aggregate repeat; no heavy upstream repeat.'))
    print('local_run_directory:',run.relative_to(ROOT).as_posix(),flush=True)
    for name,t in [('primary',t1),('independent',t2)]: print(f'{name}_profile: wall {t["wall_seconds"]:.2f}s; Python CPU {t["cpu_seconds"]:.2f}s',flush=True)
    print('segmentation_082_production: PASS',flush=True)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--approve-production',action='store_true'); p.add_argument('--membership-run',type=Path); a=p.parse_args(); selftest()
    if a.approve_production:
        need(a.membership_run is not None,'membership_run_required'); production(a.membership_run)

if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print('segmentation_082: STOP ('+(str(e) if isinstance(e,P.Stop) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
