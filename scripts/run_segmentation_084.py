"""08.4: full-session segmentation from frozen compact inputs; no DB calls."""
import argparse
from collections import Counter, defaultdict
import csv
import datetime as dt
import io
from itertools import groupby, zip_longest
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
BINS={'search_count':M.COUNTS,'session_type':('H','N','search_only')}
MODELS={'M13':'cooccurrence','M14':'sequential','M15':'last_touch'}
PRIM=('U','B','S','H','N','Q','BA','BP','BPH','BPN','PS','A','P','B_ROWS','AW','PW','PQ','E','KE','UNKNOWN',*(m+'_'+str(i) for m in MODELS for i in range(1,5)))
IX={k:i for i,k in enumerate(PRIM)}
METRICS={'M01':('S','U'),'M02':('Q','U'),'M03':('Q','S'),'M04':('BA','B'),'M05':('BP','B'),'M06':('BPH','H'),'M07':('BPN','N'),'M24':('PS','B')}
MEANS={'M02','M03'}
DAY_MS=86400000

def zero(): return [0]*len(PRIM)
def add(dst,src):
    for i,x in enumerate(src): dst[i]+=x

def keyed(rows):
    last=None
    for sid,g in groupby(rows,lambda r:r['session_id_hash']):
        need(S.HEX.fullmatch(sid) and (last is None or sid>last),'stream_order'); last=sid
        out=[]
        for r in g:
            out.append(r); need(len(out)<=100000,'session_resource_guard')
        yield sid,out

class Cursor:
    def __init__(self,rows): self.it=iter(keyed(rows)); self.cur=next(self.it,None)
    def take(self,sid):
        need(self.cur is None or self.cur[0]>=sid,'orphan_stream_session')
        if self.cur is None or self.cur[0]!=sid: return []
        out=self.cur[1]; self.cur=next(self.it,None); return out
    def done(self): need(self.cur is None,'unconsumed_stream')

def selected(r): return (r['selected_query_source_file_version'],r['selected_query_source_row_number'])
def qkey(r): return (r['query_source_file_version'],r['query_source_row_number'])

def flags(s,qs,ls):
    nb,nq,na,np=(s[k] for k in ('b_rows','q_rows','a_rows','p_rows')); b=int(nb>0); se=int(nq>0); h=b*se; n=b-h
    need(len(qs)==nq and len(ls)==na+np,'session_stream_counts')
    # Fast path for sessions without queries or target actions (no query/chain work).
    if not nq and not ls:
        need(nb>0 and not any(s[k] for k in ('i_rows','e_rows','c_rows','empty_rows')),'empty_session_contract')
        return [1,1,0,0,1,0,0,0,0,0,0,0,0,nb,0,0,0,0,0,0,*([0]*12)]
    # Compact query rows and all action links, already validated in 081c. No SKU list parsing.
    qm={qkey(q):q for q in qs}; need(len(qm)==nq,'query_key_duplicate')
    pos=empty=matched=eligible=0; qt=[]
    for q in qs:
        need(q['session_query_count']==nq and q['in_h']==h,'query_session_contract')
        cp=bool(q['click_entries']); pos+=cp; empty+=q['clicked_skus_status']=='explicit_empty'; matched+=bool(q['matched_click']); eligible+=bool(q['in_k'] and q['timestamp_valid'])
        if cp and q['timestamp_valid']: qt.append(q['event_epoch_ms'])
    need((pos,empty,matched,eligible)==(s['c_rows'],s['empty_rows'],s['i_rows'],s['e_rows']),'compact_query_counts')
    at=[]; pt=[]; aw=[]; pw=[]; ak=set(); ac=0
    for r in ls:
        a=(r['action_source_file_version'],r['action_source_row_number']); need(a not in ak,'action_key_duplicate'); ak.add(a)
        typ=r['action_type']; status=r['attribution_status']; tm=r['action_epoch_ms']; valid=not r['invalid_action_time']
        need(typ in ('add','purchase') and status in ('attributed','ambiguous_query_tie','no_eligible_query') and r['model_id']=='last_touch' and r['methodology_version']=='1.0','action_contract'); ac+=typ=='add'
        if valid:
            need(type(tm) is int,'action_time'); (at if typ=='add' else pt).append(tm)
        if status=='attributed':
            q=qm.get(selected(r)); need(h and valid and q is not None and q['in_e'] and q['matched_click'] and r['selected_query_epoch_ms']==q['event_epoch_ms']<tm,'winner_contract')
            (aw if typ=='add' else pw).append(r)
        else: need(selected(r)==(None,None),'unattributed_contract')
    need(ac==na,'action_type_counts')
    need({selected(r) for r in pw}=={qkey(q) for q in qs if q['purchase']},'purchase_query_reconciliation')
    n2=int(h and pos>0); c3=int(n2 and na>0); co=(h,n2,c3,int(c3 and np>0))
    earliest=min(qt) if qt else None
    follow=[v for v in at if v>earliest] if qt else []
    seq=(h,n2,int(h and bool(follow)),int(h and bool(follow) and bool(pt) and min(follow)<max(pt)))
    amin={}; pmax={}
    for r in aw:
        k=(*selected(r),r['product_sku']); v=r['action_epoch_ms']; amin[k]=min(amin.get(k,v),v)
    for r in pw:
        k=(*selected(r),r['product_sku']); v=r['action_epoch_ms']; pmax[k]=max(pmax.get(k,v),v)
    sku=(h,int(h and matched>0),int(bool(aw)),int(any(amin[k]<pmax[k] for k in amin.keys()&pmax.keys())))
    # Independent ordered scan: strict inequalities, including equal timestamp groups.
    if h:
        qseen=False; aseen=False; f3=False; f4=False
        for _,grp in groupby(sorted([(v,0) for v in qt]+[(v,1) for v in at]+[(v,2) for v in pt]),lambda x:x[0]):
            kinds={k for _,k in grp}; f4|=aseen and 2 in kinds; f3|=qseen and 1 in kinds; aseen|=qseen and 1 in kinds; qseen|=0 in kinds
        need(seq[2:]==(int(f3),int(f4)),'independent_M14_flags')
        seen=set(); complete=False
        # Purchase sorts before add at an equal timestamp, so equality cannot form a chain.
        for _,kind,k in sorted([(r['action_epoch_ms'],1,(*selected(r),r['product_sku'])) for r in aw]+[(r['action_epoch_ms'],0,(*selected(r),r['product_sku'])) for r in pw]):
            if kind: seen.add(k)
            elif k in seen: complete=True
        need(sku[3]==int(complete),'independent_M15_flags')
    need(all(tuple(sorted(x,reverse=True))==x for x in (co,seq,sku)) and all(x<=y<=z for x,y,z in zip(sku,seq,co)),'funnel_subset')
    ke=int(h and not pos and empty==nq); un=int(h and not pos and empty<nq)
    return [1,b,se,h,n,nq,int(na>0),int(np>0),int(h and np>0),int(n and np>0),int(bool(pw)),na,np,nb,len(aw),len(pw),len({selected(r) for r in pw}),eligible*h,ke,un,*co,*seq,*sku]

def accumulate(sessions,times,queries,links,verbose=False):
    qcur,lcur=Cursor(queries),Cursor(links); last=None; hist=Counter(); direct={t:{k:zero() for k in bins} for t,bins in BINS.items()}; daily=defaultdict(zero); start=progress=time.perf_counter(); count=0
    for s,t in zip_longest(sessions,times):
        need(s is not None and t is not None,'session_time_count'); sid=s['sid']; need(S.HEX.fullmatch(sid) and (last is None or sid>last) and set(s)=={'sid',*M.SF},'session_order'); last=sid
        need(all(type(s[k]) is int and s[k]>=0 for k in M.SF),'session_integer'); nb,nq,na,np=(s[k] for k in ('b_rows','q_rows','a_rows','p_rows'))
        need(nb+nq>0 and na+np<=nb and max(s[k] for k in M.SF[4:])<=nq,'session_bounds')
        need(t['sid']==sid and t['b_rows']==nb and t['q_rows']==nq,'time_session_alignment')
        bad=t['invalid_time_rows']; need(type(bad) is int and 0<=bad<=nb+nq,'cohort_invalid_count'); endpoints=[]
        for k,size in (('b',nb),('q',nq)):
            lo,hi=t[k+'_first_ms'],t[k+'_last_ms']; need((lo is None)==(hi is None) and (lo is None or (size>0 and type(lo) is int and type(hi) is int and lo<=hi)),'cohort_bounds')
            if lo is not None: endpoints.append(lo)
        need(bad or bool(endpoints),'cohort_endpoints_missing')
        need(t['cohort_ms']==(None if bad else min(endpoints)),'cohort_minimum'); day=None if bad else t['cohort_ms']//DAY_MS
        v=flags(s,qcur.take(sid),lcur.take(sid)); hist[nq]+=1; count+=1
        bucket=M.count_bucket(nq); typ='H' if nb and nq else 'N' if nb else 'search_only'
        # Alternate bin classifier, aggregate directly vs daily rollup.
        bi=M.COUNTS[sum(nq>=x for x in (1,2,4,6,11))]; ti=('search_only','N','H')[int(nb>0)+int(nb>0 and nq>0)]
        need((bucket,typ)==(bi,ti),'independent_segment_key')
        add(direct['search_count'][bi],v); add(direct['session_type'][ti],v)
        add(daily['search_count',bucket,day],v); add(daily['session_type',typ,day],v)
        if verbose and count%4096==0: progress=C.progress('session_segments',start,progress)
    qcur.done(); lcur.done()
    roll={t:{k:zero() for k in bins} for t,bins in BINS.items()}
    for (typ,k,_),v in daily.items(): add(roll[typ][k],v)
    need(roll==direct,'independent_rollup')
    # Compact canonical repeat, with a different traversal order; no reread of large sources.
    repeat={t:{k:zero() for k in bins} for t,bins in BINS.items()}
    for (typ,k,_),v in reversed(list(daily.items())): add(repeat[typ][k],v)
    need(serialize(metrics(repeat))==serialize(metrics(direct)) and serialize(funnels(repeat))==serialize(funnels(direct)),'compact_canonical_repeat')
    return direct,daily,dict(hist)

def totals(groups):
    t=zero()
    for v in groups.values(): add(t,v)
    return dict(zip(PRIM,t))

def status(d): return 'empty' if d==0 else 'do_not_rank' if d<30 else 'small_warning' if d<100 else 'preliminary'

def metrics(groups):
    for typ,segments in groups.items():
        total=totals(segments)
        for key,v in segments.items():
            c=dict(zip(PRIM,v)); common=dict(scope='snapshot',date_basis='full_session_snapshot',period_start=None,period_end=None,segment_type=typ,segment_status='present',segment_key=key,methodology_version='1.0')
            for m,(nk,dk) in METRICS.items():
                n,d=c[nk],c[dk]; value=n/d*(1 if m in MEANS else 100) if d else None
                yield dict(common,record_id=m,model_id='last_touch' if m=='M24' else 'not_applicable',numerator=n,denominator=d,value=value,unit='queries_per_session' if m in MEANS else 'percent',population_denominator=total[dk],coverage_percent=C.rate(d,total[dk]),denominator_status=status(d),m08_search_numerator=None,m08_search_denominator=None,m08_nonsearch_numerator=None,m08_nonsearch_denominator=None)
            yield dict(common,record_id='M08',model_id='not_applicable',numerator=None,denominator=None,value=100*(c['BPH']/c['H']-c['BPN']/c['N']) if c['H'] and c['N'] else None,unit='percentage_points',population_denominator=None,coverage_percent=None,denominator_status=status(min(c['H'],c['N'])),m08_search_numerator=c['BPH'],m08_search_denominator=c['H'],m08_nonsearch_numerator=c['BPN'],m08_nonsearch_denominator=c['N'])

def funnels(groups):
    for typ,segments in groups.items():
        total=totals(segments)
        for key,v in segments.items():
            c=dict(zip(PRIM,v))
            for m,model in MODELS.items():
                ns=[c[f'{m}_{i}'] for i in range(1,5)]; need(ns==sorted(ns,reverse=True) and ns[0]==c['H'],'aggregate_funnel')
                for i,n in enumerate(ns):
                    prev=ns[max(0,i-1)]; yield dict(record_id=m,model_id=model,scope='snapshot',date_basis='full_session_snapshot',period_start=None,period_end=None,segment_type=typ,segment_status='present',segment_key=key,stage=i+1,sessions_count=n,cumulative_denominator=ns[0],step_denominator=prev,cumulative_rate=C.rate(n,ns[0]),step_rate=C.rate(n,prev),loss_count=prev-n if i else None,loss_rate=C.rate(prev-n,prev) if i else None,d_h_known_empty=c['KE'],d_h_unknown=c['UNKNOWN'],known_empty_rate=C.rate(c['KE'],ns[0]),unknown_rate=C.rate(c['UNKNOWN'],ns[0]),population_denominator=total['H'],coverage_percent=C.rate(ns[0],total['H']),cumulative_denominator_status=status(ns[0]),step_denominator_status=status(prev),methodology_version='1.0')

def serialize(rows):
    rows=list(rows); out=io.StringIO(newline=''); w=csv.DictWriter(out,list(rows[0]),delimiter='\t',lineterminator='\n'); w.writeheader(); w.writerows({k:'\\N' if v is None else v for k,v in r.items()} for r in rows); return out.getvalue().encode('utf-8')

def synthetic_inputs(b,q):
    import run_funnel_074_production as F
    import run_funnel_073_synthetic as A
    import run_funnel_076 as T
    ls=A.oracle(b,q); links=[dict(r,model_id='last_touch',methodology_version='1.0') for r in ls]; purchased={selected(r) for r in links if r['attribution_status']=='attributed' and r['action_type']=='purchase'}
    sess=F.source_sessions(b,q); sm={s['sid']:s for s in sess}; qr=[]
    for r in q:
        sid=r['session_id_hash']
        if not S.HEX.fullmatch(sid): continue
        s=sm[sid]; k=S.key(r); c=r['clicked_skus']; h=int(s['b_rows']>0); known=r['lists_comparable']; qr.append(dict(session_id_hash=sid,query_source_file_version=k[0],query_source_row_number=k[1],session_query_count=s['q_rows'],in_h=h,in_k=known,in_e=int(bool(h and known and r['timestamp_valid'])),timestamp_valid=r['timestamp_valid'],event_epoch_ms=r['event_epoch_ms'],click_entries=len(c) if r['clicked_skus_status'] in S.KNOWN else None,clicked_skus_status=r['clicked_skus_status'],matched_click=[1] if known and set(c)&set(r['product_skus']) else [],purchase=[1] if k in purchased else []))
    return sess,T.fixture_times(b,q),sorted(qr,key=lambda r:r['session_id_hash']),sorted(links,key=lambda r:r['session_id_hash'])

def selftest():
    import run_funnel_074_synthetic as F
    import run_funnel_072_synthetic as T
    for name,b,q in F.cases():
        args=synthetic_inputs(b,q); groups,daily,hist=accumulate(*args); a=totals(groups['search_count']); need(a==totals(groups['session_type']),'fixture_disjoint_totals')
        f13,_=S.upstream.oracle(b,q); f14,fl14=T.reference(b,q); f15,m15,fl15,*_=F.reference(b,q)
        for m,fs in zip(MODELS,(f13,f14,f15)):
            need([a[f'{m}_{i}'] for i in range(1,5)]==[r['sessions_count'] for r in fs],'fixture_funnel_'+m)
        for r in m15:
            pair={'M23':('PW','P'),'M24':('PS','B'),'M25':('PQ','E'),'M26':('AW','A')}[r['record_id']]; need([a[x] for x in pair]==[r['numerator'],r['denominator']],'fixture_attribution')
        # Direct per-segment set/count oracle on raw fixture, including M13/14/15 stage memberships.
        for typ,segments in groups.items():
            for key,vals in segments.items():
                ss=[s for s in args[0] if (M.count_bucket(s['q_rows']) if typ=='search_count' else ('H' if s['b_rows'] and s['q_rows'] else 'N' if s['b_rows'] else 'search_only'))==key]; ids={s['sid'] for s in ss}; c=dict(zip(PRIM,vals))
                need(c['U']==len(ids) and c['Q']==sum(s['q_rows'] for s in ss),'fixture_segment_membership')
                bb=[r for r in b if r['session_id_hash'] in ids]; qq=[r for r in q if r['session_id_hash'] in ids]; co,_=S.upstream.oracle(bb,qq); seq,_=T.reference(bb,qq); sku,mm,*_=F.reference(bb,qq)
                for m,fs in zip(MODELS,(co,seq,sku)): need([c[f'{m}_{i}'] for i in range(1,5)]==[r['sessions_count'] for r in fs],'fixture_segment_funnel')
                for r in mm:
                    pair={'M23':('PW','P'),'M24':('PS','B'),'M25':('PQ','E'),'M26':('AW','A')}[r['record_id']]; need([c[x] for x in pair]==[r['numerator'],r['denominator']],'fixture_segment_attribution')
                B={r['session_id_hash'] for r in bb}; SS={r['session_id_hash'] for r in qq}; BP={r['session_id_hash'] for r in bb if r['product_action_value']=='purchase'}; BA={r['session_id_hash'] for r in bb if r['product_action_value']=='add'}
                need([c[x] for x in ('U','B','S','H','N','BA','BP','BPH','BPN')]==[len(x) for x in (B|SS,B,SS,B&SS,B-SS,BA,BP,BP&SS,BP-SS)],'fixture_segment_session_components')
        if name=='base':
            exp=S.load('metrics_expected_results.json'); need({str(k):v for k,v in hist.items()}=={str(k):v for k,v in exp['search_count_histogram_union'].items()},'fixture_histogram')
            for m,(n,d) in METRICS.items(): need([a[n],a[d]]==exp['ratio_components'][m],'fixture_pinned_'+m)
        need(all(r['value'] is None for r in metrics(groups) if r['record_id']=='M08'),'fixture_M08_null')
    need([M.count_bucket(n) for n in (0,1,2,3,4,5,6,10,11,12)]==['0','1','2-3','2-3','4-5','4-5','6-10','6-10','11+','11+'],'count_boundaries')
    b,q=S.upstream.normalize(S.load('metrics_synthetic_fixture.json')); ss,tt,qq,ll=synthetic_inputs(b,q)
    for args in ((ss+[ss[-1]],tt+[tt[-1]],qq,ll),(ss,tt,qq[:-1],ll),(ss,tt,qq,ll[:-1])):
        try: accumulate(*args)
        except P.Stop: pass
        else: raise P.Stop('negative_guard')
    print('segmentation_084_synthetic: PASS; server_tested=false',flush=True)

def production(up):
    hash_start=time.perf_counter(); up=up.resolve(); need(up.parent==MET.resolve() and up.name.startswith('segmentation_081c_'),'membership_path'); fp=P.Fingerprints(ROOT); rel=lambda f:f.resolve().relative_to(ROOT).as_posix()
    mf=up/'manifest.json'; fp.digest(mf); man=P.load(mf); need(man['checks']=='PASS' and man['methodology_version']=='1.0','membership_status'); anchor=P.normalized(man['inputs_sha256'])
    for n in ('query_membership.jsonl','distribution_profile.json','source_metadata.tsv'): fp.verify(up/n,man['outputs_sha256'].get(n),'membership_hash')
    dirs={k:MET/v for k,v in P.RUNS.items()}; final=dirs['078']/'manifest.json'; fp.verify(final,anchor.get(rel(final)),'final_anchor'); fm=P.load(final); fa=P.normalized(fm['inputs_sha256']); need(fm['checks']=='PASS' and fm['methodology_version']=='1.0','final_status')
    ses=dirs['074']/'session_input.jsonl'; links=dirs['073']/'attribution_last_touch.jsonl'; times=dirs['076']/'session_time_input.jsonl'; base=dirs['06']/'snapshot.tsv'; af=dirs['078']/'attribution_snapshot.tsv'; ff=dirs['078']/'funnel_snapshot.tsv'
    for f in (ses,links,base,af): fp.verify(f,anchor.get(rel(f)),'membership_ancestry')
    for f in (ses,links,base,times): fp.verify(f,fa.get(rel(f)),'final_ancestry')
    fp.verify(ff,fm['outputs_sha256'].get(ff.name),'final_funnel_hash'); fp.verify(af,fm['outputs_sha256'].get(af.name),'final_attribution_hash')
    for k in ('06','073','074','076','078'):
        p=dirs[k]/'source_metadata.tsv'; fp.verify(p, (fm['outputs_sha256'].get(p.name) if k=='078' else fa.get(rel(p))),'source_hash'); need(P.meta(P.tsv(p))==P.meta(P.tsv(up/'source_metadata.tsv')),'source_consistency')
    for name in ('run_segmentation_084.py','run_segmentation_081_preflight.py','run_segmentation_081_membership.py','run_segmentation_081_synthetic.py','run_segmentation_082.py','run_funnel_071_synthetic.py','run_funnel_072_synthetic.py','run_funnel_073_synthetic.py','run_funnel_074_synthetic.py','run_funnel_074_production.py','run_funnel_076.py','run_funnel_071_production.py','run_funnel_073_production.py','run_funnel_075_production.py','run_funnel_075_synthetic.py'): fp.digest(ROOT/'scripts'/name)
    for name in ('metrics_synthetic_fixture.json','metrics_expected_results.json',*(f'funnel_0{i}_edges.json' for i in (71,72,73,74))): fp.digest(ROOT/'tests/fixtures'/name)
    hash_wall=time.perf_counter()-hash_start
    print(f'verified_session_and_membership_inputs: PASS (wall {hash_wall:.2f}s)',flush=True)
    t=time.perf_counter(); cpu=time.process_time(); groups,daily,hist=accumulate(M.rows(ses),M.rows(times),M.rows(up/'query_membership.jsonl'),M.rows(links),True); timing=dict(wall_seconds=time.perf_counter()-t,cpu_seconds=time.process_time()-cpu)
    a=totals(groups['search_count']); need(a==totals(groups['session_type']),'disjoint_snapshot_totals'); profile=P.load(up/'distribution_profile.json'); need({str(k):v for k,v in hist.items()}=={str(k):v for k,v in profile['session_count_histogram'].items()},'membership_histogram')
    bm={r['record_id']:r for r in P.tsv(base) if r['scope']=='snapshot' and r['date_basis']=='full_session_snapshot'}; am={r['record_id']:r for r in P.tsv(af) if r['scope']=='snapshot' and r['model_id']=='last_touch'}
    for m,(n,d) in {**METRICS,'M23':('PW','P'),'M25':('PQ','E'),'M26':('AW','A')}.items():
        r=(am if m in ('M23','M24','M25','M26') else bm)[m]; need([a[n],a[d]]==[int(r['numerator']),int(r['denominator'])],'snapshot_'+m)
    for k,x in [('m08_search_numerator','BPH'),('m08_search_denominator','H'),('m08_nonsearch_numerator','BPN'),('m08_nonsearch_denominator','N')]: need(a[x]==int(bm['M08'][k]),'M08_snapshot_components')
    for x,k in [('U','D_U'),('B','D_B'),('S','D_S'),('H','D_H'),('N','D_N'),('Q','D_Q'),('BA','D_BA'),('BP','D_BP'),('A','D_ADD_ROWS'),('P','D_PURCHASE_ROWS'),('B_ROWS','D_B_ROWS')]: need(a[x]==int(bm[k]['numerator']),'snapshot_population')
    checked=set()
    for r in P.tsv(ff):
        m=r['record_id']; model=r['model_id'];
        if m not in MODELS or model!=MODELS[m]: continue
        i=int(r['stage']); need((m,i) not in checked and i in (1,2,3,4),'funnel_snapshot_key'); checked.add((m,i)); need(a[f'{m}_{i}']==int(r['sessions_count']) and a['KE']==int(r['d_h_known_empty']) and a['UNKNOWN']==int(r['d_h_unknown']),'snapshot_funnel_'+m)
    need(checked=={(m,i) for m in MODELS for i in range(1,5)},'funnel_snapshot_complete')
    print('session_snapshot_and_funnel_reconciliation: PASS',flush=True)
    print('independent_flags_and_daily_rollup: PASS',flush=True)
    run=MET/('segmentation_084_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); P.git_guard(run)
    names=('session_snapshot.tsv','session_funnel_snapshot.tsv','session_components.json','session_cohort_components.json','source_metadata.tsv','manifest.json')
    for n in names: need(subprocess.run(['git','check-ignore','-q',rel(run/n)],cwd=ROOT).returncode==0,'git_ignore_guard')
    run.mkdir(); (run/names[0]).write_bytes(serialize(metrics(groups))); (run/names[1]).write_bytes(serialize(funnels(groups)))
    P.dump(run/names[2],dict(primitive_fields=PRIM,groups=groups,search_count_histogram=hist,global_components=a)); P.dump(run/names[3],dict(primitive_fields=PRIM,rows=[dict(segment_type=k[0],segment_key=k[1],cohort_epoch_day=k[2],components=v) for k,v in sorted(daily.items(),key=lambda x:(x[0][0],x[0][1],x[0][2] is None,x[0][2] or 0))],note='Internal sufficient statistics for stage 085, UTC epoch days; null cohort is unknown.'))
    shutil.copyfile(up/'source_metadata.tsv',run/'source_metadata.tsv'); fp.stable(); P.dump(run/'manifest.json',dict(methodology_version='1.0',checks='PASS',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=fp.hashes,outputs_sha256={f.name:P.sha(f) for f in run.iterdir()},performance={'input_verification_wall_seconds':hash_wall,'session_stream':timing},note='Frozen compact session/query/action/time inputs, independent strict flag scans and direct-vs-cohort rollup, no raw recalculation.'))
    print('local_run_directory:',rel(run),flush=True); print(f'session_stream_profile: wall {timing["wall_seconds"]:.2f}s; Python CPU {timing["cpu_seconds"]:.2f}s',flush=True); print('segmentation_084_production: PASS',flush=True)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--approve-production',action='store_true'); p.add_argument('--membership-run',type=Path); a=p.parse_args(); selftest()
    if a.approve_production:
        need(a.membership_run is not None,'membership_run_required'); production(a.membership_run)

if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print('segmentation_084: STOP ('+(str(e) if isinstance(e,P.Stop) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
