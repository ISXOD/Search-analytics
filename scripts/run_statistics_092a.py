"""09.2a: streaming full-session contributions; no inference or database writes."""
import argparse
from collections import Counter, defaultdict
import datetime as dt
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

import run_statistics_091b as B
import run_segmentation_081_preflight as P
import run_segmentation_081_membership as M

ROOT=P.ROOT; MET=P.MET; need=P.need
PRE='statistics_091b_20261214T025556Z_02f3e5e5'
FILES=('session_contributions.jsonl','component_index.json','component_diagnostics.json','source_metadata.tsv','manifest.json')
KNOWN={'present','explicit_empty'}; STAT=KNOWN|{'missing','invalid'}


def layout(plan, dictionary):
    """One global component index for every frozen entry, including excluded rows."""
    need([(g['record_id'],g['segment_type']) for g in plan['family_groups']]==list(B.FAMILIES),'family_order')
    lookup={}; ids={}; entries=[]; dims=B.dictionary(dictionary)
    family_count=0; selected=[]
    for g in plan['family_groups']:
        m,t=g['record_id'],g['segment_type']; pool=[]; chosen=[]
        need(g['model_id']==('not_applicable' if m=='M06' else 'last_touch'),'family_model')
        for j,e in enumerate(g['entries']):
            k=(t,e['segment_status'],e['segment_key']); i=len(entries)
            n,d,p=(e[x] for x in ('n','d','population_denominator'))
            need(k not in lookup and all(type(x) is int for x in (n,d,p)) and 0<=n<=d<=p,'component_index')
            lookup[k]=i
            if m=='M28':
                sid=e['segment_id']; need(type(sid) is int and dims.get(k)==sid and sid not in ids,'component_dictionary'); ids[sid]=i
            else: need(e['segment_id'] is None,'unexpected_membership_id')
            entries.append(dict(component_id=i,record_id=m,segment_type=t,segment_status=k[1],segment_key=k[2],entry_index=j,expected_n=n,expected_d=d,population_denominator=p))
            if e['peer_eligible']: pool.append(j)
            if e['in_family']: family_count+=1
            if e['selected']: chosen.append((m,t,j))
        need(pool==g['peer_pool_entry_indices'],'frozen_peer_pool'); selected.extend(chosen)
    need(family_count==plan['family_size'] and set(selected)=={(r['record_id'],r['segment_type'],r['entry_index']) for r in plan['selected']} and len(selected)==len(plan['selected'])<=2,'frozen_selection')
    need(set(ids)=={v for k,v in dims.items() if k[0] in ('category_l1','price_bucket')},'full_dictionary_projection')
    need({k[2] if k[1]=='present' else k[1] for k in lookup if k[0]=='result_size'}==set(M.SIZES),'size_domain')
    need({k[2] for k in lookup if k[0]=='search_count' and k[1]=='present'}==set(M.COUNTS),'count_domain')
    return entries,lookup,ids,len(dims)


def aggregate(sessions,queries,config,emit,version,limit,verbose=False):
    entries,lookup,ids,L=config; stats=[[0]*7 for _ in entries]; pop=Counter(); seen=bytearray(limit+1); last_sid=None
    # Input q groups are already sorted by the certified session ID. Check this
    # again, plus globally unique query key and matching full-session counts.
    def groups():
        from itertools import groupby
        last=None
        for sid,rs in groupby(queries,lambda r:r['session_id_hash']):
            need(P.S.HEX.fullmatch(sid) and (last is None or sid>last),'query_session_order'); last=sid
            rows=[]; membership_count=0
            for r in rs:
                rows.append(r); membership_count+=sum(len(r[k]) for k in M.KINDS)
                need(len(rows)<=100000 and membership_count<=2000000,'query_group_resource_guard')
            yield sid,rows
    qit=iter(groups()); current=next(qit,None); start=progress=time.perf_counter(); ordinal=0
    for s in sessions:
        sid=s['sid']; need(set(s)==B.S_FIELDS and P.S.HEX.fullmatch(sid) and (last_sid is None or sid>last_sid),'session_order_schema'); last_sid=sid
        need(all(type(s[k]) is int and s[k]>=0 for k in M.SF),'session_integer')
        nb,nq,na,np=(s[k] for k in M.SF[:4]); h=int(bool(nb and nq))
        need(nb+nq>0 and na+np<=nb and max(s[k] for k in M.SF[4:])<=nq,'session_bounds')
        need(current is None or current[0]>=sid,'orphan_query_session'); qs=[]
        if current is not None and current[0]==sid: qs=current[1]; current=next(qit,None)
        need(len(qs)==nq,'session_query_count')
        pop['d_u']+=1; pop['d_b']+=bool(nb); pop['d_s']+=bool(nq); pop['d_h']+=h; pop['d_q']+=nq
        pop['d_bp']+=bool(np); pop['d_ba']+=bool(na); pop['d_b_rows']+=nb; pop['d_add_rows']+=na; pop['d_purchase_rows']+=np
        contrib=defaultdict(lambda:[0,0]); sc=[0]*4
        if h:
            j=lookup[('search_count','present',M.count_bucket(nq))]; contrib[j]=[int(np>0),1]; pop['M06_n']+=bool(np); pop['M06_d']+=1
        for q in qs:
            need(set(q)==B.Q_FIELDS,'query_schema')
            v,i=q['query_source_file_version'],q['query_source_row_number']
            need(v==version and type(i) is int and 1<=i<=limit and not seen[i],'query_key_unique_version'); seen[i]=1
            rs,cs=q['product_skus_status'],q['clicked_skus_status']; need(rs in STAT and cs in STAT,'array_status')
            for st,sz,u in ((rs,q['result_size'],q['result_unique_size']),(cs,q['click_entries'],q['unique_clicked_skus'])):
                if st in KNOWN: need(type(sz) is int and type(u) is int and 0<=u<=sz and (sz>0)==(u>0)==(st=='present'),'known_length')
                else: need(sz is None and u is None,'unknown_length')
            k,e,hh,t=(q[x] for x in ('in_k','in_e','in_h','timestamp_valid'))
            need(all(type(x) is int and x in (0,1) for x in (k,e,hh,t)) and hh==h and k==int(rs in KNOWN and cs in KNOWN) and e==int(bool(k and h and t)) and q['session_query_count']==nq and (type(q['event_epoch_ms']) is int)==bool(t),'query_population')
            a,b,c,p=(q[x] for x in M.KINDS)
            sets=[]
            for arr in (a,b,c,p):
                need(isinstance(arr,list) and all(type(x) is int and 0<=x<L for x in arr),'membership_ids'); st=set(arr); need(len(st)==len(arr),'membership_duplicate'); sets.append(st)
            aa,bb,cc,pp=sets
            need(pp<=cc<=aa and cc<=bb and (k or not c) and (e or not p),'membership_subset')
            need(bool(a)==(rs=='present') and bool(b)==(cs=='present') and (not p or (q['click_entries']>0 and q['result_size']>0)),'membership_length')
            outside=q['has_outside_click']; need((type(outside) is int and outside in (0,1) and (not outside or bool(q['click_entries']))) if k else outside is None,'outside_contract')
            sc[0]+=bool(c); sc[1]+=bool(k and t); sc[2]+=bool(q['click_entries']); sc[3]+=cs=='explicit_empty'
            if not e: continue
            pop['M25_d']+=1; pop['M25_n']+=bool(p)
            j=lookup[('result_size','present',M.size_bucket(q['result_size']))]; val=contrib[j]; val[0]+=bool(p); val[1]+=1
            for x in a:
                j=ids.get(x)
                if j is not None: val=contrib[j]; val[0]+=x in pp; val[1]+=1
        need(sc==[s[x] for x in ('i_rows','e_rows','c_rows','empty_rows')],'query_session_components')
        if contrib:
            need(h==1,'contribution_outside_H'); ordinal+=1
            row=[ordinal,[[j,n,d] for j,(n,d) in sorted(contrib.items())]]
            for j,n,d in row[1]:
                need(0<=n<=d and d>0,'contribution_bounds'); z=stats[j]
                z[0]+=n; z[1]+=d; z[2]+=1; z[3]+=d*d; z[4]=max(z[4],d); z[5]+=n>0; z[6]+=d>n
            emit(row)
        if verbose and time.perf_counter()-progress>=10:
            progress=time.perf_counter(); need(shutil.disk_usage(MET).free>=2*2**30,'disk_guard_during_write'); print(f'092a full_session_stream: RUN (elapsed {progress-start:.1f}s)',flush=True)
    need(current is None and ordinal==pop['d_h'] and pop['d_q']==sum(seen),'complete_stream')
    return stats,dict(pop),ordinal


def repeat(rows,width,verbose=False):
    """Independent compact read: separate additive counters; no upstream rescan."""
    n=Counter(); d=Counter(); g=Counter(); sq=Counter(); mx=Counter(); ev=Counter(); fail=Counter(); last=0; start=progress=time.perf_counter()
    for i,triples in rows:
        need(type(i) is int and i==last+1 and bool(triples),'compact_ordinal'); last=i; prev=-1
        for j,a,b in triples:
            need(all(type(x) is int for x in (j,a,b)) and prev<j<width and 0<=a<=b and b>0,'compact_triplet'); prev=j
            n[j]+=a; d[j]+=b; g[j]+=1; sq[j]+=b**2; mx[j]=max(mx[j],b); ev[j]+=int(a!=0); fail[j]+=int(a!=b)
        if verbose and time.perf_counter()-progress>=10:
            progress=time.perf_counter(); print(f'092a compact_repeat: RUN (elapsed {progress-start:.1f}s)',flush=True)
    return [[c[j] for c in (n,d,g,sq,mx,ev,fail)] for j in range(width)],last


def reconcile(stats,pop,entries,profile=None):
    for e,z in zip(entries,stats):
        need(z[:2]==[e['expected_n'],e['expected_d']],'frozen_component_mismatch')
        need(0<=z[5]<=z[2]<=z[1] and 0<=z[6]<=z[2] and z[4]<=z[1] and z[3]>=z[1],'cluster_diagnostics_bounds')
        m=e['record_id']; base=pop.get('M06_d' if m=='M06' else 'M25_d',0)
        need(e['population_denominator']==base,'frozen_population_mismatch')
    for m in ('M06','M25'):
        z=[s for e,s in zip(entries,stats) if e['record_id']==m]
        need([sum(a[i] for a in z) for i in (0,1)]==[pop.get(m+'_n',0),pop.get(m+'_d',0)],'partition_total')
    if profile is not None:
        for k in ('d_u','d_b','d_s','d_h','d_q','d_bp','d_ba','d_b_rows','d_add_rows','d_purchase_rows'):
            need(pop.get(k,0)==profile['population'][k],'profile_population')
        for k in ('M25_n','M25_d'): need(pop.get(k,0)==profile['query_components'][k],'profile_M25')


def selftest():
    # Synthetic sessions: overlap in category, multiple queries in one cluster,
    # known empty, unknown lists, search-only, browsing-only, H with no E.
    dim=[dict(segment_id=i,segment_type=t,segment_status='present',segment_key=k) for i,(t,k) in enumerate([('category_l1','A'),('category_l1','B'),('price_bucket',0),('price_bucket',1)])]
    def q(s,i,nq,size,res=(),p=(),h=1,missing=False):
        c=list(p); rs='missing' if missing else 'present' if size else 'explicit_empty'; cs='missing' if missing else 'present' if c else 'explicit_empty'; k=int(not missing)
        return dict(session_id_hash=f'{s:064x}',query_source_file_version='a'*64,query_source_row_number=i,event_epoch_ms=i,timestamp_valid=1,in_h=h,in_k=k,in_e=h*k,clicked_skus_status=cs,product_skus_status=rs,result_size=None if missing else size,result_unique_size=None if missing else size,click_entries=None if missing else len(c),unique_clicked_skus=None if missing else len(c),has_outside_click=0 if k else None,session_query_count=nq,result=list(res),click=c,matched_click=c,purchase=c)
    qs=[q(1,1,3,2,[0,1,2,3],[0,2]),q(1,2,3,8,[0,2]),q(1,3,3,0),q(2,4,1,2,[1,3],[1,3]),q(3,5,1,0,h=0),q(5,6,1,0,missing=True)]
    def s(i,b,n,p,counts): return dict(sid=f'{i:064x}',b_rows=b,q_rows=n,a_rows=0,p_rows=p,**dict(zip(('i_rows','e_rows','c_rows','empty_rows'),counts)))
    ss=[s(1,3,3,1,[1,3,1,2]),s(2,2,1,1,[1,1,1,0]),s(3,0,1,0,[0,1,0,1]),s(4,1,0,1,[0,0,0,0]),s(5,1,1,0,[0,0,0,0])]
    # Expected pairs are hand enumerated, including purchase membership vs query outcome.
    expected={('result_size','0'):(0,1),('result_size','1-5'):(2,2),('result_size','6-20'):(0,1),('category_l1','A'):(1,2),('category_l1','B'):(1,2),('price_bucket','0'):(1,2),('price_bucket','1'):(1,2),('search_count','1'):(1,2),('search_count','2-3'):(1,1)}
    groups=[]
    for m,t in B.FAMILIES:
        ks=M.SIZES if t=='result_size' else M.COUNTS if t=='search_count' else ('A','B') if t=='category_l1' else ('0','1')
        es=[]
        for key in ks:
            st=key if key in ('missing','invalid') else 'present'; sk=key if st=='present' else None; nd=expected.get((t,key),(0,0))
            sid=next((x['segment_id'] for x in dim if x['segment_type']==t and str(x['segment_key'])==key),None)
            es.append(dict(segment_status=st,segment_key=sk,segment_id=sid,n=nd[0],d=nd[1],population_denominator=3 if m=='M06' else 4,peer_eligible=False,in_family=False,selected=False))
        groups.append(dict(record_id=m,segment_type=t,model_id='not_applicable' if m=='M06' else 'last_touch',entries=es,peer_pool_entry_indices=[]))
    cfg=layout(dict(family_groups=groups,family_size=0,selected=[]),dim); rows=[]; st,pop,G=aggregate(ss,qs,cfg,rows.append,'a'*64,6); reconcile(st,pop,cfg[0]); need(G==3 and repeat(rows,len(st))==(st,G),'synthetic_repeat')
    idx=cfg[1]; a=idx[('category_l1','present','A')]; b=idx[('category_l1','present','B')]; z=idx[('result_size','present','1-5')]; need(st[a]==[1,2,1,4,2,1,1] and st[b]==[1,2,2,2,1,1,1] and st[z]==[2,2,2,2,1,2,0],'synthetic_cluster_diagnostics')
    need({j:(n,d) for j,n,d in rows[0][1]}[a]==(1,2) and len(rows[2][1])==1,'synthetic_joint_membership')
    def reject(f):
        try: f()
        except P.Stop: return
        raise P.Stop('synthetic_negative_guard')
    reject(lambda:aggregate(ss,qs+[qs[-1]],cfg,lambda r:None,'a'*64,6))
    bad=list(qs); bad[1]=dict(bad[1],query_source_row_number=1); reject(lambda:aggregate(ss,bad,cfg,lambda r:None,'a'*64,6))
    bad=list(qs); bad[0]=dict(bad[0],purchase=[0,0]); reject(lambda:aggregate(ss,bad,cfg,lambda r:None,'a'*64,6))
    reject(lambda:repeat([rows[0],rows[0]],len(st)))
    # Serialized compact round-trip, not just Python objects.
    with tempfile.TemporaryDirectory() as td:
        path=Path(td)/'rows.jsonl'; path.write_bytes(b''.join(M.line(r) for r in rows)); need(repeat(M.rows(path),len(st))==(st,G),'serialized_repeat')
    print('092a synthetic_session_overlap_exact_components_and_diagnostics: PASS',flush=True)
    print('092a synthetic_compact_repeat_and_negative_guards: PASS',flush=True)
    print('stage09_092a_synthetic: PASS; server_tested=false',flush=True)


def production():
    start=time.perf_counter(); cpu=time.process_time(); pre=MET/PRE; pm=P.load(pre/'manifest.json'); fp=P.Fingerprints(ROOT); fp.digest(pre/'manifest.json')
    need(pm['checks']=='PASS' and pm['methodology_version']=='1.0' and pm['protocol_version']=='0.1','preflight_manifest'); expected=P.normalized(pm['inputs_sha256'])
    def anchored(path):
        key=path.relative_to(ROOT).as_posix(); fp.verify(path,expected.get(key),'preflight_input_hash'); return path
    def out(name):
        path=pre/name; fp.verify(path,pm['outputs_sha256'].get(name),'preflight_output_hash'); return path
    plan=P.load(out('comparison_plan.json')); meta=out('source_metadata.tsv'); need(plan['pinned_runs']==B.RUNS and plan['status']=='frozen_before_new_inference' and plan['protocol_version']=='0.1' and plan['methodology_version']=='1.0','frozen_plan_contract')
    protocol=anchored(ROOT/'docs/statistics_protocol.md'); need(fp.digest(protocol)==plan['protocol_sha256'],'protocol_hash')
    for path in (ROOT/'scripts/run_statistics_091b.py',ROOT/'scripts/run_statistics_091a_synthetic.py',ROOT/'scripts/run_segmentation_081_preflight.py',ROOT/'scripts/run_segmentation_081_membership.py',ROOT/'scripts/run_segmentation_081_synthetic.py'): anchored(path)
    fp.digest(Path(__file__)); fp.digest(ROOT/'sql/metrics/statistics/CONTRIBUTIONS_092A.md')
    dirs={k:MET/v for k,v in plan['pinned_runs'].items()}
    def previous(k,name):
        manifest=P.load(anchored(dirs[k]/'manifest.json')); need(manifest['checks']=='PASS' and manifest['methodology_version']=='1.0','upstream_manifest')
        path=anchored(dirs[k]/name); need(fp.digest(path)==manifest['outputs_sha256'].get(name),'upstream_output_anchor'); return path
    q=previous('081c','query_membership.jsonl'); s=previous('074','session_input.jsonl'); dd=previous('081c','segment_dictionary.json'); profile=previous('081c','distribution_profile.json'); original=anchored(dirs['06']/'source_metadata.tsv')
    need(P.meta(P.tsv(meta))==P.meta(P.tsv(original)),'source_metadata'); version=next(x['source_file_version'] for x in P.tsv(meta) if x['source']=='search')
    cfg=layout(plan,P.load(dd)); entries=cfg[0]; prof=P.load(profile); need(shutil.disk_usage(MET).free>=2*2**30,'disk_guard')
    run=MET/('statistics_092a_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); P.git_guard(run)
    for name in FILES: need(subprocess.run(['git','check-ignore','-q',(run/name).relative_to(ROOT).as_posix()],cwd=ROOT).returncode==0,'git_ignore_guard')
    fp.stable(); run.mkdir(exist_ok=False); print('092a pinned_plan_inputs_and_dictionary: PASS',flush=True)
    t0=time.perf_counter(); c0=time.process_time(); written=hashlib.sha256(); dest=run/FILES[0]
    with dest.open('wb') as f:
        def emit(r):
            data=M.line(r); f.write(data); written.update(data)
        stats,pop,G=aggregate(M.rows(s),M.rows(q),cfg,emit,version,P.EXPECTED_ROWS['search'],True)
    stream_wall=time.perf_counter()-t0; stream_cpu=time.process_time()-c0
    reconcile(stats,pop,entries,prof); print('092a full_session_components_and_upstream_reconciliation: PASS',flush=True)
    t1=time.perf_counter(); c1=time.process_time(); read=hashlib.sha256(); signature=P.signature(dest)
    def reread():
        with dest.open('rb') as f:
            for raw in f:
                read.update(raw); yield json.loads(raw)
    need(repeat(reread(),len(entries),True)==(stats,G),'compact_repeat_mismatch')
    need(read.hexdigest()==written.hexdigest() and P.signature(dest)==signature,'compact_readback_hash'); repeat_wall=time.perf_counter()-t1; repeat_cpu=time.process_time()-c1
    print('092a independent_compact_repeat: PASS',flush=True)
    P.dump(run/FILES[1],dict(schema_version='1.0',protocol_version='0.1',component_order=entries,row_format=['H_session_ordinal','sorted_triplets_component_id_n_d'],plan_sha256=fp.digest(pre/'comparison_plan.json')))
    fields=['n','d','contributing_clusters','sum_d_squared','max_d','event_clusters','failure_clusters']; P.dump(run/FILES[2],dict(fields=fields,components=stats,session_clusters=G,population=pop,note='Marginal component diagnostics only. For pooled peers compute joint per-session diagnostics, not sum of component cluster counts.'))
    shutil.copyfile(meta,run/FILES[3]); fp.stable(); need(P.signature(dest)==signature,'compact_output_changed'); perf=dict(stream_wall_seconds=stream_wall,stream_cpu_seconds=stream_cpu,repeat_wall_seconds=repeat_wall,repeat_cpu_seconds=repeat_cpu,wall_seconds=time.perf_counter()-start,cpu_seconds=time.process_time()-cpu)
    P.dump(run/FILES[4],dict(methodology_version='1.0',protocol_version='0.1',checks='PASS',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=fp.hashes,outputs_sha256={name:(written.hexdigest() if name==FILES[0] else P.sha(run/name)) for name in FILES[:-1]},performance=perf,note='One sparse row per H session; all other clusters have zero contribution to the frozen family. No inference, no DB access. Compact repeat only.'))
    print('local_run_directory:',run.relative_to(ROOT).as_posix(),flush=True)
    print(f'092a profile: stream wall {stream_wall:.2f}s / CPU {stream_cpu:.2f}s; compact repeat wall {repeat_wall:.2f}s / CPU {repeat_cpu:.2f}s; total wall {time.perf_counter()-start:.2f}s',flush=True)
    print('stage09_092a_production: PASS; inference_tested=false; server_tested=false',flush=True)


def main():
    p=argparse.ArgumentParser(); p.add_argument('--approve-production',action='store_true'); a=p.parse_args(); selftest()
    if a.approve_production: production()

if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print('stage09_092a: STOP ('+(str(e) if isinstance(e,P.Stop) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
