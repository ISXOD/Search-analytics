"""08.1c: frozen-input, bounded session streaming. No database access."""
import argparse
from collections import Counter, defaultdict
import datetime as dt
import hashlib
from itertools import groupby
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import run_segmentation_081_preflight as P
import run_segmentation_081_synthetic as S
from run_funnel_074_production import source_sessions
from run_funnel_073_production import expected_stream
from run_funnel_071_production import baseline_counts

ROOT=P.ROOT; MET=P.MET; need=P.need
KINDS=('result','click','matched_click','purchase')
SF=('b_rows','q_rows','a_rows','p_rows','i_rows','e_rows','c_rows','empty_rows')
SIZES=('0','1-5','6-20','21-50','51+','missing','invalid')
COUNTS=('0','1','2-3','4-5','6-10','11+')

def rows(path):
    with path.open(encoding='utf-8-sig') as f:
        for line in f:
            yield json.loads(line)

def line(obj): return (json.dumps(obj,ensure_ascii=False,separators=(',',':'),sort_keys=True)+'\n').encode('utf-8')

def size_bucket(n): return '0' if n==0 else '1-5' if n<=5 else '6-20' if n<=20 else '21-50' if n<=50 else '51+'
def count_bucket(n): return str(n) if n<=1 else '2-3' if n<=3 else '4-5' if n<=5 else '6-10' if n<=10 else '11+'

def grouped(path):
    last=None
    for sid,g in groupby(rows(path),key=lambda r:r['session_id_hash']):
        need(S.HEX.fullmatch(sid) and (last is None or sid>last),'stream_session_order')
        last=sid; out=[]; entries=0
        for r in g:
            out.append(r); entries+=len(r.get('product_skus',[]))+len(r.get('clicked_skus',[]))
            need(len(out)<=100000 and entries<=500000,'session_resource_guard')
        yield sid,out

class Cursor:
    def __init__(self,path): self.it=iter(grouped(path)); self.cur=next(self.it,None)
    def take(self,sid):
        need(self.cur is None or self.cur[0]>=sid,'orphan_stream_session')
        if self.cur is None or self.cur[0]!=sid: return []
        result=self.cur[1]; self.cur=next(self.it,None); return result
    def done(self): need(self.cur is None,'unconsumed_stream')

class Keys:
    def __init__(self,version,n): self.version=version; self.seen=bytearray(n+1); self.n=n
    def add(self,r):
        v,i=S.key(r); need(v==self.version and i<=self.n and not self.seen[i],'duplicate_or_invalid_global_key'); self.seen[i]=1

# Independent catalog projection, not S.catalog or S.segments.
def oracle_catalog(rr):
    result={}
    for r in rr:
        p=r['category_path']; parts=p.split('/') if p is not None else []
        seg=[]
        for typ,depth in [('category_l1',1),('category_l2',2),('category_path',None)]:
            if not parts: status,val='null_category',None
            elif depth is not None and len(parts)<depth: status,val='missing_level',None
            else: status,val='present','/'.join(parts[:depth]) if depth else p
            seg.append((typ,status,val))
        seg.append(('price_bucket',r['price_bucket_status'],r['price_bucket_value']))
        result[r['product_sku_hash']]=tuple(seg)
    return result

def segment_order(s): return (S.TYPES.index(s[0]),s[1],str(s[2]))

def prepare(rr):
    dim=S.catalog(rr); od=oracle_catalog(rr)
    need(dim==od,'independent_catalog_projection')
    missing=tuple((t,'catalog_missing',None) for t in S.TYPES)
    universe=set(missing)|{('price_bucket','present',i) for i in range(11)}
    universe.update(s for vv in dim.values() for s in vv)
    universe.update((t,'null_category',None) for t in S.TYPES[:-1]); universe.add(('category_l2','missing_level',None))
    universe.update(('price_bucket',s,None) for s in ('missing','invalid'))
    dictionary=sorted(universe,key=segment_order)
    ids={s:i for i,s in enumerate(dictionary)}
    # Compact integer IDs only within this run. Raw category values stay local.
    oracle_ids={sku:tuple(ids[s] for s in seg) for sku,seg in od.items()}
    return dim,ids,oracle_ids,tuple(ids[s] for s in missing),dictionary

def process(paths,prepared,versions,limits,emit):
    dim,ids,oracle_ids,missing,_=prepared
    ctrl=Cursor(paths['control']); links=Cursor(paths['links']); last=None
    qkeys=Keys(versions['search'],limits['search']); akeys=Keys(versions['browsing'],limits['browsing'])
    pop=Counter(); pairs=Counter(); sizes=Counter({s:0 for s in SIZES}); exact=Counter(); hist=Counter(); countbins=Counter({s:0 for s in COUNTS}); result_memberships=Counter(); kind_counts=Counter(); quality=Counter()
    for s in rows(paths['sessions']):
        sid=s['sid']; need(set(s)=={'sid',*SF} and S.HEX.fullmatch(sid) and (last is None or sid>last),'session_input_schema_order'); last=sid
        need(all(type(s[k]) is int and s[k]>=0 for k in SF),'session_input_integer')
        nb,nq,na,np=(s[k] for k in SF[:4]); h=bool(nb and nq)
        need(nb+nq>0 and na+np<=nb and max(s[k] for k in SF[4:])<=nq,'session_input_bounds')
        pop.update(dict(d_u=1,d_b=int(bool(nb)),d_s=int(bool(nq)),d_h=int(h),d_b_rows=nb,d_q=nq,d_add_rows=na,d_purchase_rows=np,d_ba=int(bool(na)),d_bp=int(bool(np))))
        hist[nq]+=1; countbins[count_bucket(nq)]+=1
        qmap={}; amap={}
        for r in ctrl.take(sid):
            if r['record_kind']=='query': qkeys.add(r); qmap[S.key(r)]=r
            elif r['record_kind']=='action': akeys.add(r); amap[S.key(r)]=r
            else: raise P.Stop('record_kind')
        need(len(qmap)==nq and len(amap)==na+np and sum(r['product_action_value']=='add' for r in amap.values())==na and sum(r['product_action_value']=='purchase' for r in amap.values())==np,'session_control_counts')
        purchases=defaultdict(set); link_keys=set()
        for a in links.take(sid):
            k=(a['action_source_file_version'],a['action_source_row_number']); need(k in amap and k not in link_keys,'action_link_key'); link_keys.add(k); raw=amap[k]
            need(a['model_id']=='last_touch' and a['methodology_version']=='1.0' and a['window_minutes'] is None and (a['action_type'],a['product_sku'],a['action_epoch_ms'])==(raw['product_action_value'],raw['product_sku'],raw['event_epoch_ms']),'action_link_payload')
            status=a['attribution_status']; qk=(a['selected_query_source_file_version'],a['selected_query_source_row_number']); qt=a['selected_query_epoch_ms']; quality['link_'+a['action_type']+'_'+status]+=1
            if status=='attributed':
                need(qk in qmap and a['candidate_count']>0 and a['extreme_tie_count']==1,'selected_query_key'); q=qmap[qk]; sku=a['product_sku']
                need(h and raw['timestamp_valid']==1 and q['timestamp_valid']==1 and qt==q['event_epoch_ms'] and type(qt) is int and type(a['action_epoch_ms']) is int and qt<a['action_epoch_ms'] and q['lists_comparable']==1 and sku in q['product_skus'] and sku in q['clicked_skus'],'selected_query_contract')
                if a['action_type']=='purchase': purchases[qk].add(sku)
            else:
                need(status in ('ambiguous_query_tie','no_eligible_query') and qk==(None,None) and qt is None,'unattributed_query_contract')
        need(link_keys==amap.keys(),'missing_action_link')
        sc=Counter()
        for k,q in sorted(qmap.items()):
            rs,cs=q['product_skus_status'],q['clicked_skus_status']; r,c=q['product_skus'],q['clicked_skus']; kc=cs in S.KNOWN; kr=rs in S.KNOWN; comparable=kc and kr
            need(q['timestamp_valid'] in (0,1) and ((type(q['event_epoch_ms']) is int) == bool(q['timestamp_valid'])),'query_timestamp_contract')
            e=bool(h and comparable and q['timestamp_valid']); p=purchases.get(k,set()); need(not p or e,'purchase_population')
            actual=S.query_membership(q,dim,p)
            # Independently expand the union of SKU sets, with explicit membership flags.
            # Compare exact integer segment key sets, not just sizes.
            sr,sclick=set(r),set(c); oracle={kind:set() for kind in KINDS}
            for sku in sr|sclick|p:
                vv=oracle_ids.get(sku,missing)
                if sku in sr: oracle['result'].update(vv)
                if sku in sclick: oracle['click'].update(vv)
                if comparable and sku in sr and sku in sclick: oracle['matched_click'].update(vv)
                if sku in p: oracle['purchase'].update(vv)
            coded={kind:{ids[x] for x in actual[kind]} for kind in KINDS}
            need(coded==oracle,'independent_exact_membership'); need(coded['purchase']<=coded['matched_click']<=coded['result'] and coded['matched_click']<=coded['click'],'membership_subset')
            for kind,vals in coded.items(): kind_counts[kind]+=len(vals)
            result_memberships.update(coded['result'])
            for typ in S.TYPES: quality[typ+'_queries_with_result_membership']+=any(x[0]==typ for x in actual['result'])
            bucket=size_bucket(len(r)) if kr else rs; sizes[bucket]+=1
            if kr: exact[len(r)]+=1
            sc.update(dict(q_rows=1,i_rows=int(bool(sr&sclick) and comparable),e_rows=int(comparable and q['timestamp_valid']),c_rows=int(kc and bool(c)),empty_rows=int(cs=='explicit_empty')))
            for name,n,d in [('M09',int(kc and bool(c)),int(kc)),('M12',len(c) if kc else 0,int(kc)),('M19',len(sclick) if kc else 0,int(kc)),('M18',int(kc),1),('M21',int(kr),1),('M20',int(rs=='explicit_empty'),int(kr)),('M22',int(comparable and bool(sclick-sr)),int(comparable and bool(c))),('M25',int(bool(p)),int(e)),('K',int(comparable),1)]:
                pairs[name+'_n']+=n; pairs[name+'_d']+=d
            emit(dict(query_source_file_version=k[0],query_source_row_number=k[1],session_id_hash=sid,event_epoch_ms=q['event_epoch_ms'],timestamp_valid=q['timestamp_valid'],in_h=int(h),in_k=int(comparable),in_e=int(e),clicked_skus_status=cs,product_skus_status=rs,result_size=len(r) if kr else None,result_unique_size=len(sr) if kr else None,click_entries=len(c) if kc else None,unique_clicked_skus=len(sclick) if kc else None,has_outside_click=int(bool(sclick-sr)) if comparable else None,session_query_count=nq,**{kind:sorted(vals) for kind,vals in coded.items()}))
        need(all(sc[k]==s[k] for k in ('q_rows','i_rows','e_rows','c_rows','empty_rows')),'session_query_component_reconciliation')
    ctrl.done(); links.done()
    need(sum(sizes.values())==pop['d_q'] and sum(hist.values())==pop['d_u'] and sum(k*v for k,v in hist.items())==pop['d_q'],'partition_reconciliation')
    return dict(population=dict(pop),query_components=dict(pairs),result_size_segments=dict(sizes),result_size_exact=dict(exact),session_count_histogram=dict(hist),session_count_segments=dict(countbins),result_membership_counts=dict(result_memberships),membership_counts=dict(kind_counts),quality=dict(quality))

def reference(paths,prepared,versions,limits):
    a=hashlib.sha256(); p=process(paths,prepared,versions,limits,lambda r:a.update(line(r))); return p,a.hexdigest()

def selftest():
    S.selftest(); fixture=S.load('metrics_synthetic_fixture.json'); exp=S.load('metrics_expected_results.json'); b,q=S.upstream.normalize(fixture)
    rr=[dict(r,product_sku_hash=S.upstream.encode(r['product_sku_hash'],'sku')) for r in fixture['stg_products']]; prep=prepare(rr)
    valid=lambda r:bool(S.HEX.fullmatch(r['session_id_hash']))
    stream=sorted([dict(r,record_kind='action') for r in b if valid(r) and r['product_action_value'] in ('add','purchase')]+[dict(r,record_kind='query') for r in q if valid(r)],key=lambda r:(r['session_id_hash'],r['record_kind'],S.key(r)))
    sessions=source_sessions(b,q); links=list(expected_stream(stream,Counter()))
    versions={k:rrr[0]['source_file_version'] for k,rrr in [('search',q),('browsing',b)]}; limits={k:max(r['source_row_number'] for r in rrr) for k,rrr in [('search',q),('browsing',b)]}
    with tempfile.TemporaryDirectory() as d:
        paths={k:Path(d)/(k+'.jsonl') for k in ('control','links','sessions')}
        for k,seq in [('control',stream),('links',links),('sessions',sessions)]: paths[k].write_bytes(b''.join(map(line,seq)))
        out=[]; profile=process(paths,prep,versions,limits,out.append)
        need(profile['result_size_segments']==exp['result_size_segments_query_counts'],'synthetic_size_segments')
        need({str(k):v for k,v in profile['session_count_histogram'].items()}==exp['search_count_histogram_union'],'synthetic_search_histogram')
        for name in ('M09','M12','M18','M19','M20','M21','M22','M25'):
            need([profile['query_components'][name+'_n'],profile['query_components'][name+'_d']]==exp['ratio_components'][name],'synthetic_metric_'+name)
        for seg,expected in exp['category_l1'].items():
            i=prep[1]['category_l1','present',seg]
            need([sum(r['in_k'] and i in r['matched_click'] for r in out),sum(r['in_k'] and i in r['result'] for r in out)]==expected['M27'],'synthetic_M27')
            need([sum(r['in_e'] and i in r['purchase'] for r in out),sum(r['in_e'] and i in r['result'] for r in out)]==expected['M28'],'synthetic_M28')
        for seg,expected in exp['price_bucket'].items():
            i=prep[1]['price_bucket','present',int(seg)]
            need([sum(r['in_k'] and i in r['matched_click'] for r in out),sum(r['in_k'] and i in r['result'] for r in out)]==expected['matched_ctr'],'synthetic_price_ctr')
            need([sum(r['in_e'] and i in r['purchase'] for r in out),sum(r['in_e'] and i in r['result'] for r in out)]==expected['attributed_conversion'],'synthetic_price_purchase')
        need(reference(paths,prep,versions,limits)==(profile,hashlib.sha256(b''.join(map(line,out))).hexdigest()),'synthetic_repeat')
        paths['links'].write_bytes(b''.join(map(line,links[:-1])))
        try: reference(paths,prep,versions,limits)
        except P.Stop: pass
        else: raise P.Stop('synthetic_missing_link_guard')
    need([size_bucket(i) for i in (0,1,5,6,20,21,50,51)]==['0','1-5','1-5','6-20','6-20','21-50','21-50','51+'],'size_boundaries')
    need([count_bucket(i) for i in (0,1,2,3,4,5,6,10,11)]==['0','1','2-3','2-3','4-5','4-5','6-10','6-10','11+'],'count_boundaries')
    # Reuse the pinned 07.4 edge fixture: includes invalid IDs/times, different
    # selected queries for add/purchase, duplicates, ties and purchase without add.
    edges=S.load('funnel_074_edges.json'); eb,eq=S.upstream.normalize(edges)
    es=sorted([dict(r,record_kind='action') for r in eb if valid(r) and r['product_action_value'] in ('add','purchase')]+[dict(r,record_kind='query') for r in eq if valid(r)],key=lambda r:(r['session_id_hash'],r['record_kind'],S.key(r)))
    ev={k:rrr[0]['source_file_version'] for k,rrr in [('search',eq),('browsing',eb)]}; el={k:max(r['source_row_number'] for r in rrr) for k,rrr in [('search',eq),('browsing',eb)]}
    with tempfile.TemporaryDirectory() as d:
        ep={k:Path(d)/(k+'.jsonl') for k in ('control','links','sessions')}
        for k,seq in [('control',es),('links',list(expected_stream(es,Counter()))),('sessions',source_sessions(eb,eq))]: ep[k].write_bytes(b''.join(map(line,seq)))
        prof,dig=reference(ep,prep,ev,el)
        need([prof['query_components']['M25_n'],prof['query_components']['M25_d']]==edges['expected_components']['M25'],'edge_M25')
        for name,nkey,dkey in [('M23','link_purchase_attributed','d_purchase_rows'),('M26','link_add_attributed','d_add_rows')]:
            need([prof['quality'].get(nkey,0),prof['population'][dkey]]==edges['expected_components'][name],'edge_'+name)
        need(reference(ep,prep,ev,el)==(prof,dig),'edge_repeat')
        ep['control'].write_bytes(b''.join(map(line,sorted(es+[es[0]],key=lambda r:(r['session_id_hash'],r['record_kind'],S.key(r))))))
        try: reference(ep,prep,ev,el)
        except P.Stop: pass
        else: raise P.Stop('synthetic_duplicate_key_guard')
    print('segmentation_081c_synthetic: PASS; server_tested=false',flush=True)

def production(preflight,repeat):
    need(shutil.disk_usage(MET).free>=4*2**30,'disk_guard'); fp=P.Fingerprints(ROOT); preflight=preflight.resolve(); need(preflight.parent==MET.resolve() and preflight.name.startswith('segmentation_081b_'),'preflight_path')
    mf=preflight/'manifest.json'; fp.digest(mf); m=P.load(mf); need(m['checks']=='PASS' and m['methodology_version']=='1.0','preflight_manifest_status')
    dirs={k:MET/v for k,v in P.RUNS.items()}; paths=dict(control=dirs['073']/'attribution_control_stream.jsonl',links=dirs['073']/'attribution_last_touch.jsonl',sessions=dirs['074']/'session_input.jsonl')
    base=dirs['06']/'snapshot.tsv'; final=dirs['078']/'attribution_snapshot.tsv'; cat=preflight/'catalog.jsonl'; meta=preflight/'source_metadata.tsv'
    rel=lambda p:p.resolve().relative_to(ROOT).as_posix()
    anchor=P.normalized(m['inputs_sha256'])
    for f in [*paths.values(),base,final,*(dirs[k]/'manifest.json' for k in ('06','073','074','078'))]: fp.verify(f,anchor.get(rel(f)),'preflight_input_hash')
    for f in (cat,meta,preflight/'catalog_profile.json'): fp.verify(f,m['outputs_sha256'].get(f.name),'preflight_catalog_hash')
    for k,v in P.normalized(m['code_sha256']).items(): fp.verify(k,v,'preflight_code_hash')
    for k in ('06','073','074','078'):
        f=dirs[k]/'source_metadata.tsv'; fp.verify(f,anchor.get(rel(f)),'preflight_source_hash'); need(P.meta(P.tsv(f))==P.meta(P.tsv(meta)),'source_version_chain')
    versions={r['source']:r['source_file_version'] for r in P.meta(P.tsv(meta))}
    print('preflight_manifest_and_frozen_inputs: PASS',flush=True)
    rr=list(rows(cat)); need(len(rr)==P.EXPECTED_ROWS['products'] and all(S.key(r)[0]==versions['products'] for r in rr),'catalog_count_version'); prepared=prepare(rr)
    run=MET/('segmentation_081c_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); P.git_guard(run)
    for name in ('query_membership.jsonl','segment_dictionary.json','distribution_profile.json','source_metadata.tsv'):
        need(subprocess.run(['git','check-ignore','-q',rel(run/name)],cwd=ROOT).returncode==0,'git_ignore_guard')
    run.mkdir(); print('local_run_directory:',rel(run),flush=True)
    for f in (Path(__file__), ROOT/'scripts/run_funnel_074_production.py',ROOT/'scripts/run_funnel_073_production.py',ROOT/'scripts/run_funnel_071_production.py',ROOT/'tests/fixtures/funnel_074_edges.json'): fp.digest(f)
    h=hashlib.sha256(); t=time.perf_counter(); cpu=time.process_time(); dest=run/'query_membership.jsonl'; n=0
    with dest.open('wb') as out:
        def emit(r):
            nonlocal n
            data=line(r); out.write(data); h.update(data); n+=1
            if n%100000==0:
                need(shutil.disk_usage(MET).free>=2*2**30,'disk_guard_during_write'); print('membership_stream: RUN (batch completed)',flush=True)
        profile=process(paths,prepared,versions,P.EXPECTED_ROWS,emit)
    wall=time.perf_counter()-t; pcpu=time.process_time()-cpu
    need(n==profile['population']['d_q'],'output_query_count')
    need(profile['population']==baseline_counts(base),'stage06_session_population')
    bm={r['record_id']:r for r in P.tsv(base) if r['scope']=='snapshot' and r['date_basis']=='full_query_snapshot'}
    for name in ('M09','M12','M18','M19','M20','M21','M22'):
        need([profile['query_components'][name+'_n'],profile['query_components'][name+'_d']]==[int(bm[name]['numerator']),int(bm[name]['denominator'])],'stage06_'+name)
    need(profile['query_components']['K_n']==int(bm['D_COMPARABLE_COVERAGE']['numerator']),'stage06_K')
    fm={r['record_id']:r for r in P.tsv(final) if r['scope']=='snapshot' and r['model_id']=='last_touch'}
    for name,nkey,dkey in [('M23','link_purchase_attributed','d_purchase_rows'),('M26','link_add_attributed','d_add_rows')]:
        need([profile['quality'].get(nkey,0),profile['population'][dkey]]==[int(fm[name]['numerator']),int(fm[name]['denominator'])],'stage07_'+name)
    need([profile['query_components']['M25_n'],profile['query_components']['M25_d']]==[int(fm['M25']['numerator']),int(fm['M25']['denominator'])],'stage07_M25')
    print('exact_membership_and_snapshot_reconciliation: PASS',flush=True)
    need(P.sha(dest)==h.hexdigest(),'output_readback_hash'); repeat_wall=None
    if repeat:
        t=time.perf_counter(); rp,digest=reference(paths,prepared,versions,P.EXPECTED_ROWS); need(rp==profile and digest==h.hexdigest(),'full_repeat_mismatch'); repeat_wall=time.perf_counter()-t
        print('full_stream_repeat: PASS',flush=True)
    else: print('full_stream_repeat: NOT_RUN (explicit opt-out)',flush=True)
    P.dump(run/'segment_dictionary.json',[dict(segment_id=i,segment_type=s[0],segment_status=s[1],segment_key=s[2]) for i,s in enumerate(prepared[-1])]); P.dump(run/'distribution_profile.json',profile); shutil.copyfile(meta,run/'source_metadata.tsv')
    fp.stable(); P.dump(run/'manifest.json',dict(methodology_version='1.0',checks='PASS' if repeat else 'PARTIAL_REPEAT_NOT_RUN',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=fp.hashes,outputs_sha256={f.name:P.sha(f) if f!=dest else h.hexdigest() for f in run.iterdir() if f.is_file()},performance=dict(stream_wall_seconds=wall,stream_python_cpu_seconds=pcpu,repeat_wall_seconds=repeat_wall),note='Frozen local inputs only; no live DB verification or attribution recomputation; independent exact per-query membership and full snapshot reconciliation.'))
    print(f'membership_stream_profile: wall {wall:.2f}s; Python CPU {pcpu:.2f}s',flush=True)
    print('segmentation_081c_production: '+('PASS' if repeat else 'PARTIAL_REPEAT_NOT_RUN'),flush=True)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--approve-production',action='store_true'); p.add_argument('--preflight-run',type=Path); p.add_argument('--skip-repeat',action='store_true'); a=p.parse_args(); selftest()
    if a.approve_production:
        need(a.preflight_run is not None,'preflight_run_required'); production(a.preflight_run,not a.skip_repeat)

if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print('segmentation_081c: STOP ('+(str(e) if isinstance(e,P.Stop) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
