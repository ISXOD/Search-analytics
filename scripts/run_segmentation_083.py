"""08.3: disjoint result-size segments from certified compact query membership."""
import argparse
from collections import Counter
import datetime as dt
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid
import run_segmentation_081_preflight as P
import run_segmentation_081_membership as M
import run_segmentation_081_synthetic as S
import run_segmentation_082 as C

ROOT=P.ROOT; MET=P.MET; need=P.need
BINS=M.SIZES; INDEX={b:i for i,b in enumerate(BINS)}
METRICS=('M09','M12','M19','M18','M21','M20','M22','M25')
MEANS={'M12','M19'}

def primary(rows,version=None,limit=None,verbose=False):
    seen=bytearray(limit+1) if limit is not None else set()
    counts=[[0]*16 for _ in BINS]; sizes=[0]*len(BINS); exact=Counter(); unique=Counter(); statuses=Counter(); keys=Counter(); start=last=time.perf_counter()
    for r in rows:
        v,i=r['query_source_file_version'],r['query_source_row_number']
        need(isinstance(v,str) and S.HEX.fullmatch(v) and type(i) is int and i>0,'query_key')
        if limit is not None:
            need(v==version and i<=limit and not seen[i],'query_key_duplicate_or_version'); seen[i]=1
        else:
            need((v,i) not in seen,'query_key_duplicate'); seen.add((v,i))
        rs,cs=r['product_skus_status'],r['clicked_skus_status']; need(rs in S.STATUSES and cs in S.STATUSES,'list_status')
        kr,kc=rs in S.KNOWN,cs in S.KNOWN
        l,u,c,cu=(r[x] for x in ('result_size','result_unique_size','click_entries','unique_clicked_skus'))
        for status,n,un in ((rs,l,u),(cs,c,cu)):
            if status in S.KNOWN:
                need(type(n) is int and type(un) is int and 0<=un<=n and (n>0)==(un>0)==(status=='present'),'known_length_contract')
            else: need(n is None and un is None,'unknown_length_contract')
        k,e,h,t=(r[x] for x in ('in_k','in_e','in_h','timestamp_valid'))
        need(all(type(x) is int and x in (0,1) for x in (k,e,h,t)) and k==int(kr and kc) and e==int(bool(k and h and t)),'population_contract')
        need((type(r['event_epoch_ms']) is int)==bool(t),'timestamp_contract')
        outside=r['has_outside_click']; need((type(outside) is int and outside in (0,1) and (not outside or c>0)) if k else outside is None,'outside_contract')
        p=r['purchase']; need(isinstance(p,list) and (not p or (e and c>0 and l>0 and r['matched_click'])),'purchase_contract')
        bucket=M.size_bucket(l) if kr else rs; j=INDEX[bucket]; sizes[j]+=1
        if kr: exact[l]+=1; unique[u]+=1
        statuses['result:'+rs]+=1; statuses['click:'+cs]+=1
        keys['K']+=k; keys['E']+=e
        cp=int(kc and c>0)
        vals=(cp,int(kc),c if kc else 0,int(kc),cu if kc else 0,int(kc),int(kc),1,int(kr),1,int(rs=='explicit_empty'),int(kr),int(k and outside==1),int(k and cp),int(bool(p)),e)
        dst=counts[j]
        for a,x in enumerate(vals): dst[a]+=x
        if verbose: last=C.progress('result_size_aggregate',start,last)
    return counts,sizes,dict(exact),dict(unique),dict(statuses),dict(keys)

def independent(rows,verbose=False):
    # Separate classification by threshold crossings; count primitive predicates,
    # then derive denominators/metrics from these sufficient statistics.
    raw={b:Counter() for b in BINS}; exact=Counter(); unique=Counter(); statuses=Counter(); keys=Counter(); start=last=time.perf_counter()
    for r in rows:
        rs,cs=r['product_skus_status'],r['clicked_skus_status']; l=r['result_size']; c=r['click_entries']; u=r['result_unique_size']
        b=rs if l is None else BINS[sum(l>=x for x in (1,6,21,51))]
        d=raw[b]; d['Q']+=1
        if l is not None:
            d['Kr']+=1; exact[l]+=1; unique[u]+=1; d['empty']+=l==0
        if c is not None:
            d['Kc']+=1; d['positive']+=c>0; d['click_sum']+=c; d['unique_sum']+=r['unique_clicked_skus']
        if r['has_outside_click'] is not None:
            d['comparable_positive']+=c>0; d['outside']+=r['has_outside_click']
        if r['in_e']: d['E']+=1; d['purchase']+=bool(r['purchase'])
        statuses['result:'+rs]+=1; statuses['click:'+cs]+=1
        keys['K']+=r['has_outside_click'] is not None; keys['E']+=r['in_e']
        if verbose: last=C.progress('result_size_independent',start,last)
    counts=[]
    for b in BINS:
        d=raw[b]; counts.append([d['positive'],d['Kc'],d['click_sum'],d['Kc'],d['unique_sum'],d['Kc'],d['Kc'],d['Q'],d['Kr'],d['Q'],d['empty'],d['Kr'],d['outside'],d['comparable_positive'],d['purchase'],d['E']])
    return counts,[raw[b]['Q'] for b in BINS],dict(exact),dict(unique),dict(statuses),dict(keys)

def totals(result):
    return {m:[sum(r[2*i] for r in result[0]),sum(r[2*i+1] for r in result[0])] for i,m in enumerate(METRICS)}

def reconcile(result,profile):
    counts,sizes,exact,unique,statuses,keys=result; p=profile['query_components']
    need(dict(zip(BINS,sizes))==profile['result_size_segments'] and sum(sizes)==profile['population']['d_q'],'result_size_population')
    need({str(k):v for k,v in exact.items()}==profile['result_size_exact'],'result_size_exact')
    need(sum(exact.values())==sum(unique.values()) and keys['K']==p['K_n'] and keys['E']==p['M25_d'],'result_size_known_population')
    for m,(n,d) in totals(result).items(): need([n,d]==[p[m+'_n'],p[m+'_d']],'upstream_'+m)

def records(result):
    tt=totals(result)
    for b,row,q in zip(BINS,result[0],result[1]):
        for i,m in enumerate(METRICS):
            n,d=row[2*i:2*i+2]; pop=tt[m][1]
            need(0<=d<=q and d<=pop and n>=0 and (m in MEANS or n<=d) and (d>0 or n==0),'segment_component_bounds')
            status=b if b in ('missing','invalid') else 'present'; mean=m in MEANS
            yield dict(record_id=m,model_id='last_touch' if m=='M25' else 'not_applicable',scope='snapshot',date_basis='full_query_snapshot',period_start=None,period_end=None,segment_type='result_size',segment_status=status,segment_key=b if status=='present' else None,numerator=n,denominator=d,value=(n/d if mean else C.rate(n,d)) if d else None,unit='entries_per_query' if mean else 'percent',population_denominator=pop,coverage_percent=C.rate(d,pop),denominator_status='empty' if d==0 else 'do_not_rank' if d<30 else 'small_warning' if d<100 else 'preliminary',methodology_version='1.0')

def synthetic_rows():
    f=S.load('metrics_synthetic_fixture.json'); exp=S.load('metrics_expected_results.json'); b,q=S.upstream.normalize(f); H={r['session_id_hash'] for r in b}&{r['session_id_hash'] for r in q}; bm={r['id']:r for r in b}; purchased={qid for aid,qid in exp['attribution_last_touch'].items() if bm[aid]['product_action_value']=='purchase' and qid in {r['id'] for r in q}}
    out=[]
    for r in q:
        rs,cs=r['product_skus_status'],r['clicked_skus_status']; a,c=r['product_skus'],r['clicked_skus']; kr,kc=rs in S.KNOWN,cs in S.KNOWN; k=int(kr and kc); h=int(r['session_id_hash'] in H); t=r['timestamp_valid']
        out.append(dict(query_source_file_version=r['source_file_version'],query_source_row_number=r['source_row_number'],event_epoch_ms=r['event_epoch_ms'],timestamp_valid=t,in_h=h,in_k=k,in_e=int(bool(k and h and t)),product_skus_status=rs,clicked_skus_status=cs,result_size=len(a) if kr else None,result_unique_size=len(set(a)) if kr else None,click_entries=len(c) if kc else None,unique_clicked_skus=len(set(c)) if kc else None,has_outside_click=int(bool(set(c)-set(a))) if k else None,purchase=[1] if r['id'] in purchased else [],matched_click=[1] if k and set(a)&set(c) else []))
    return out,exp

def selftest():
    rows,exp=synthetic_rows(); a=primary(rows); b=independent(rows); need(a==b,'synthetic_independent')
    need(dict(zip(BINS,a[1]))==exp['result_size_segments_query_counts'],'fixture_bins')
    need(totals(a)=={m:exp['ratio_components'][m] for m in METRICS},'fixture_components')
    rr=list(records(a)); need(len(rr)==56 and all((r['value'] is None)==(r['denominator']==0) for r in rr),'fixture_output')
    # Explicit fixture key sets for each bin and direct population sets per metric.
    f=S.load('metrics_synthetic_fixture.json'); bs,qs=S.upstream.normalize(f); bykey={q['source_row_number']:q['id'] for q in qs}; expected={'0':{'Q6'},'missing':set(),'invalid':{'Q13'}}
    # Raw fixture identifies the unknown result row, not a guessed ID.
    expected['missing']={q['id'] for q in qs if q['product_skus_status']=='missing'}
    expected['1-5']=set(bykey.values())-expected['0']-expected['missing']-expected['invalid']
    for b in BINS:
        subset=[r for r in rows if (M.size_bucket(r['result_size']) if r['result_size'] is not None else r['product_skus_status'])==b]
        need({bykey[r['query_source_row_number']] for r in subset}==expected.get(b,set()),'fixture_membership_keys')
        raw=[q for q in qs if q['id'] in expected.get(b,set())]
        kc=[q for q in raw if q['clicked_skus_status'] in S.KNOWN]; kr=[q for q in raw if q['product_skus_status'] in S.KNOWN]
        comparable=[q for q in kc if q in kr and q['clicked_skus']]; eligible=[q for q in kc if q in kr and q['timestamp_valid'] and q['session_id_hash'] in {z['session_id_hash'] for z in bs}]
        purchase_ids={exp['attribution_last_touch'].get(z['id']) for z in bs if z['product_action_value']=='purchase'}
        oracle=[sum(bool(q['clicked_skus']) for q in kc),len(kc),sum(len(q['clicked_skus']) for q in kc),len(kc),sum(len(set(q['clicked_skus'])) for q in kc),len(kc),len(kc),len(raw),len(kr),len(raw),sum(not q['product_skus'] for q in kr),len(kr),sum(bool(set(q['clicked_skus'])-set(q['product_skus'])) for q in comparable),len(comparable),sum(q['id'] in purchase_ids for q in eligible),len(eligible)]
        need(oracle==a[0][INDEX[b]],'fixture_segment_components')
        for i,m in enumerate(METRICS):
            n,d=oracle[2*i:2*i+2]; actual=rr[INDEX[b]*len(METRICS)+i]['value']
            expected_value=n/d*(1 if m in MEANS else 100) if d else None
            need(actual is None if expected_value is None else abs(actual-expected_value)<=1e-9,'fixture_segment_value')
    # Fixed adjacent boundaries, duplicate result entries, invalid time still in M09,
    # missing result but known click, outside click, empty denominators.
    edge=[]
    for i,n in enumerate((0,1,5,6,20,21,50,51),1):
        edge.append(dict(rows[0],query_source_row_number=i,result_size=n,result_unique_size=int(n>0),product_skus_status='present' if n else 'explicit_empty',click_entries=1,unique_clicked_skus=1,clicked_skus_status='present',in_k=1,in_e=0,in_h=1,timestamp_valid=0,event_epoch_ms=None,has_outside_click=int(n==0),purchase=[],matched_click=[]))
    x=primary(edge); need(x==independent(edge) and x[1]==[1,2,2,2,1,0,0],'edge_bins'); need(totals(x)['M09']==[8,8] and totals(x)['M25']==[0,0] and totals(x)['M22']==[1,8],'edge_components')
    need(C.serialize(records(a))==C.serialize(records(primary(reversed(rows)))),'fixture_determinism')
    for bad in (rows+[rows[0]], [dict(rows[0],product_skus_status='missing',result_size=0)], [dict(rows[0],in_k=0)], [dict(rows[0],result_unique_size=1000000)]):
        try: primary(bad)
        except P.Stop: pass
        else: raise P.Stop('synthetic_negative_guard')
    print('segmentation_083_synthetic: PASS; server_tested=false',flush=True)

def production(up):
    up=up.resolve(); need(up.parent==MET.resolve() and up.name.startswith('segmentation_081c_'),'membership_run_path')
    fp=P.Fingerprints(ROOT); mf=up/'manifest.json'; fp.digest(mf); m=P.load(mf); need(m['checks']=='PASS' and m['methodology_version']=='1.0','membership_manifest_status')
    for name in ('query_membership.jsonl','distribution_profile.json','source_metadata.tsv'): fp.verify(up/name,m['outputs_sha256'].get(name),'membership_output_hash')
    path=up/'query_membership.jsonl'; prof=P.load(up/'distribution_profile.json'); version=next(r['source_file_version'] for r in P.meta(P.tsv(up/'source_metadata.tsv')) if r['source']=='search')
    anchor=P.normalized(m['inputs_sha256']); base=MET/P.RUNS['06']/'snapshot.tsv'; final=MET/P.RUNS['078']/'attribution_snapshot.tsv'
    for f in (base,final): fp.verify(f,anchor.get(f.relative_to(ROOT).as_posix()),'prior_snapshot_hash')
    for name in ('run_segmentation_083.py','run_segmentation_082.py','run_segmentation_081_membership.py','run_segmentation_081_preflight.py','run_segmentation_081_synthetic.py','run_funnel_071_synthetic.py'): fp.digest(ROOT/'scripts'/name)
    for name in ('metrics_synthetic_fixture.json','metrics_expected_results.json'): fp.digest(ROOT/'tests/fixtures'/name)
    print('verified_membership_and_snapshot_inputs: PASS',flush=True)
    def timed(fn):
        t=time.perf_counter(); c=time.process_time(); res=fn(); return res,dict(wall_seconds=time.perf_counter()-t,cpu_seconds=time.process_time()-c)
    a,t1=timed(lambda:primary(M.rows(path),version,P.EXPECTED_ROWS['search'],True)); reconcile(a,prof)
    bm={r['record_id']:r for r in P.tsv(base) if r['scope']=='snapshot' and r['date_basis']=='full_query_snapshot'}; fm={r['record_id']:r for r in P.tsv(final) if r['scope']=='snapshot' and r['model_id']=='last_touch'}
    for name,nd in totals(a).items():
        r=(fm if name=='M25' else bm)[name]; need(nd==[int(r['numerator']),int(r['denominator'])],'snapshot_'+name)
        value=None if nd[1]==0 else nd[0]/nd[1]*(1 if name in MEANS else 100)
        need((r['value']=='\\N') if value is None else abs(float(r['value'])-value)<=1e-9,'snapshot_value_'+name)
    print('result_size_snapshot_reconciliation: PASS',flush=True)
    b,t2=timed(lambda:independent(M.rows(path),True)); need(a==b,'independent_components'); data=C.serialize(records(a)); need(data==C.serialize(records(b)),'canonical_repeat')
    print('independent_components_and_canonical_repeat: PASS',flush=True)
    run=MET/('segmentation_083_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); P.git_guard(run)
    for name in ('result_size_snapshot.tsv','result_size_control.json','source_metadata.tsv','manifest.json'):
        need(subprocess.run(['git','check-ignore','-q',str((run/name).relative_to(ROOT))],cwd=ROOT).returncode==0,'git_ignore_guard')
    run.mkdir(); (run/'result_size_snapshot.tsv').write_bytes(data)
    P.dump(run/'result_size_control.json',dict(query_counts=dict(zip(BINS,a[1])),result_size_exact=a[2],result_unique_size_exact=a[3],list_status_counts=a[4],population=a[5],global_components=totals(a),note='Lengths of registered lists, not total result count or impressions; unique lengths diagnostic only.'))
    shutil.copyfile(up/'source_metadata.tsv',run/'source_metadata.tsv'); fp.stable()
    P.dump(run/'manifest.json',dict(methodology_version='1.0',checks='PASS',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=fp.hashes,outputs_sha256={f.name:P.sha(f) for f in run.iterdir()},performance={'primary':t1,'independent':t2},note='Frozen 081c compact membership. Independent primitive aggregation, no full upstream recomputation.'))
    print('local_run_directory:',run.relative_to(ROOT).as_posix(),flush=True)
    for name,t in [('primary',t1),('independent',t2)]: print(f'{name}_profile: wall {t["wall_seconds"]:.2f}s; Python CPU {t["cpu_seconds"]:.2f}s',flush=True)
    print('segmentation_083_production: PASS',flush=True)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--approve-production',action='store_true'); p.add_argument('--membership-run',type=Path); a=p.parse_args(); selftest()
    if a.approve_production:
        need(a.membership_run is not None,'membership_run_required'); production(a.membership_run)

if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print('segmentation_083: STOP ('+(str(e) if isinstance(e,P.Stop) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
