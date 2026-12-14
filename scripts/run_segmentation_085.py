"""08.5: selected calendar segment dynamics from verified compact inputs."""
import argparse
from collections import Counter, defaultdict
import datetime as dt
from pathlib import Path
import shutil, subprocess, sys, time, uuid
import run_segmentation_081_preflight as P
import run_segmentation_081_membership as M
import run_segmentation_082 as C
import run_segmentation_083 as R
import run_segmentation_084 as S

ROOT=P.ROOT; MET=P.MET; need=P.need
EPOCH=dt.date(1970,1,1); NULL=r'\N'
RUNS={'081c':'segmentation_081c_20261214T010732Z_873a474d','082':'segmentation_082_20261214T014638Z_d5a6bbf2','083':'segmentation_083_20261214T015055Z_b7edecd3','084':'segmentation_084_20261214T015944Z_4e640350'}

def monday(d): return None if d is None else d-(d+3)%7

def calendar(scope,day,basis):
    p=None if day is None else EPOCH+dt.timedelta(days=day)
    return dict(scope=scope,date_basis=basis,period_start=p.isoformat() if p else None,period_end=(p+dt.timedelta(days=1 if scope=='day' else 7)).isoformat() if p else None)

def day_of(r): return None if r['event_epoch_ms'] is None else r['event_epoch_ms']//S.DAY_MS

def date_order(k): return k is None,k or 0

def key(r): return (r['record_id'],r['model_id'],r['segment_type'],r['segment_status'],str(r['segment_key']) if r['segment_key'] is not None else NULL, str(r.get('stage',NULL)))

def text_key(r): return (r['record_id'],r['model_id'],r['segment_type'],r['segment_status'],r['segment_key'],r.get('stage',NULL))

def selected(dim,snapshot):
    ds={text_key(r):int(r['denominator']) for r in snapshot if r['record_id']=='M27'}
    candidates=[]; prices=[]
    for i,r in enumerate(dim):
        t,s,v=r['segment_type'],r['segment_status'],r['segment_key']
        if t=='price_bucket': prices.append(i)
        elif t=='category_l1' and s=='present':
            d=ds['M27','not_applicable',t,s,str(v),NULL]
            if d>0: candidates.append((-d,str(v),i))
    return sorted(prices+[i for _,_,i in sorted(candidates)[:5]])

def roll(raw,width):
    out=defaultdict(lambda:[0]*width)
    for (day,k),v in raw.items(): S.add(out[monday(day),k],v)
    return dict(out)

def query_primary(rows,ids,verbose=False):
    size=defaultdict(lambda:[0]*16); cat=defaultdict(lambda:[0]*4); pop=defaultdict(lambda:[0]*3); ids=set(ids); start=last=time.perf_counter()
    for r in rows:
        day=day_of(r); w=monday(day); l=r['result_size']; c=r['click_entries']; k=r['in_k']; e=r['in_e']; kr=l is not None; kc=c is not None; cp=int(kc and c>0)
        b=M.size_bucket(l) if kr else r['product_skus_status']
        S.add(size[day,b],(cp,int(kc),c or 0,int(kc),r['unique_clicked_skus'] or 0,int(kc),int(kc),1,int(kr),1,int(kr and l==0),int(kr),int(r['has_outside_click']==1),int(k and cp),int(bool(r['purchase'])),e))
        S.add(pop[day,0],(1,k,e))
        if k:
            for i in ids.intersection(r['result']):
                v=cat[w,i]; v[1]+=1; v[3]+=e
            for i in ids.intersection(r['matched_click']): cat[w,i][0]+=1
        if e:
            for i in ids.intersection(r['purchase']): cat[w,i][2]+=1
        if verbose: last=C.progress('query_dynamics_primary',start,last)
    return dict(size),dict(cat),dict(pop)

def query_control(rows,ids,verbose=False):
    # Independent primitive counts by calendar date, category membership daily first.
    raw=defaultdict(Counter); cats=defaultdict(Counter); pop=defaultdict(lambda:[0]*3); ids=set(ids); start=last=time.perf_counter()
    for r in rows:
        t=r['event_epoch_ms']; day=None if t is None else ((dt.datetime(1970,1,1,tzinfo=dt.timezone.utc)+dt.timedelta(milliseconds=t)).date()-EPOCH).days
        l=r['result_size']; c=r['click_entries']; b=r['product_skus_status'] if l is None else R.BINS[sum(l>=x for x in (1,6,21,51))]
        v=raw[day,b]; v['Q']+=1
        if l is not None: v['Kr']+=1; v['empty']+=not l
        if c is not None: v['Kc']+=1; v['cp']+=bool(c); v['click']+=c; v['unique']+=r['unique_clicked_skus']
        comparable=r['has_outside_click'] is not None
        if comparable: v['out']+=r['has_outside_click']; v['positive_comparable']+=bool(c)
        eligible=bool(comparable and r['in_h'] and r['timestamp_valid'])
        if eligible: v['E']+=1; v['P']+=bool(r['purchase'])
        S.add(pop[day,0],(1,int(comparable),int(eligible)))
        for flag,field,idx in ((comparable,'matched_click',0),(comparable,'result',1),(eligible,'purchase',2),(eligible,'result',3)):
            if flag:
                for i in r[field]:
                    if i in ids: cats[day,i][idx]+=1
        if verbose: last=C.progress('query_dynamics_control',start,last)
    size={k:[v['cp'],v['Kc'],v['click'],v['Kc'],v['unique'],v['Kc'],v['Kc'],v['Q'],v['Kr'],v['Q'],v['empty'],v['Kr'],v['out'],v['positive_comparable'],v['P'],v['E']] for k,v in raw.items()}
    cat=roll({k:[v[i] for i in range(4)] for k,v in cats.items()},4)
    return size,cat,dict(pop)

def query_records(data,dim,ids):
    daily,cat,pop=data
    for scope,sizes,pops in [('day',daily,pop),('week',roll(daily,16),roll(pop,3))]:
        for day in sorted({d for d,_ in sizes},key=date_order):
            counts=[sizes.get((day,b),[0]*16) for b in R.BINS]
            sizes_q=[v[7] for v in counts]
            for r in R.records((counts,sizes_q,None,None,None,None)):
                yield dict(r,**calendar(scope,day,'query_timestamp'))
    wp=roll(pop,3)
    for day in sorted({d for d,_ in wp},key=date_order):
        _,k,e=wp[day,0]
        for i in ids:
            kn,kd,en,ed=cat.get((day,i),[0]*4)
            need(0<=en<=kn<=kd<=k and 0<=en<=ed<=min(kd,e),'category_period_bounds')
            for m,model,n,d,p in [('M27','not_applicable',kn,kd,k),('M28','last_touch',en,ed,e)]:
                v=dim[i]; yield dict(record_id=m,model_id=model,**calendar('week',day,'query_timestamp'),segment_type=v['segment_type'],segment_status=v['segment_status'],segment_key=v['segment_key'],numerator=n,denominator=d,value=C.rate(n,d),unit='percent',population_denominator=p,coverage_percent=C.rate(d,p),denominator_status=S.status(d),methodology_version='1.0')

def session_groups(doc):
    need(tuple(doc['primitive_fields'])==S.PRIM,'session_primitive_schema'); daily={}
    for r in doc['rows']:
        t,k,day=r['segment_type'],r['segment_key'],r['cohort_epoch_day']; v=r['components']; need(t in S.BINS and k in S.BINS[t] and (day is None or type(day) is int) and len(v)==len(S.PRIM) and all(type(x) is int and x>=0 for x in v),'session_cohort_contract')
        need((day,(t,k)) not in daily,'session_cohort_duplicate'); daily[day,(t,k)]=v
    return daily

def session_records(daily):
    for scope,raw in [('day',daily),('week',roll(daily,len(S.PRIM)))]:
        for d in sorted({d for d,_ in raw},key=date_order):
            groups={t:{k:raw.get((d,(t,k)),S.zero()) for k in bins} for t,bins in S.BINS.items()}
            need(S.totals(groups['session_type'])==S.totals(groups['search_count']),'session_period_populations')
            yield [dict(r,**calendar(scope,d,'session_cohort_start')) for r in S.metrics(groups)],[dict(r,**calendar(scope,d,'session_cohort_start')) for r in S.funnels(groups)]

RATIO=('numerator','denominator','m08_search_numerator','m08_search_denominator','m08_nonsearch_numerator','m08_nonsearch_denominator')
FUNNEL=('sessions_count','d_h_known_empty','d_h_unknown')
def components(r,fields): return tuple(int(r[f]) if r.get(f) not in (NULL,None) else 0 for f in fields)

def check_rollup(rows,snapshot,fields,subset=False):
    expected={text_key(r):components(r,fields) for r in snapshot}; need(len(expected)==len(snapshot),'snapshot_duplicate')
    if not rows:
        need(all(not any(v) for v in expected.values()),'empty_calendar_nonzero_snapshot'); return
    for scope in ('day','week'):
        agg=defaultdict(lambda:[0]*len(fields)); seen=set()
        for r in rows:
            if r['scope']!=scope: continue
            k=key(r); pk=(k,r['period_start']); need(pk not in seen,'period_duplicate'); seen.add(pk); need(k in expected,'unexpected_segment'); S.add(agg[k],components(r,fields))
        required={k for k in expected if not subset or k[2]=='result_size' or k in agg}
        if scope=='day': required={k for k in required if k[2] not in ('category_l1','price_bucket')}
        need(set(agg)==required,'period_keys')
        need(all(tuple(v)==expected[k] for k,v in agg.items()),'period_snapshot_reconciliation')
    # Each day row maps to a week with the same components (excluding weekly-only category rows).
    a=defaultdict(lambda:[0]*len(fields)); b={}
    for r in rows:
        k=key(r); day=None if r['period_start'] is None else (dt.date.fromisoformat(r['period_start'])-EPOCH).days
        if k[2] in ('category_l1','price_bucket'): continue
        if r['scope']=='day': S.add(a[k,monday(day)],components(r,fields))
        else: b[k,day]=components(r,fields)
    need({k:tuple(v) for k,v in a.items()}==b,'day_week_reconciliation')

def check_prior(rows,prior,fields,segment_type):
    # Sparse upstream periods may omit zero metric components; missing != observed nonzero.
    got=defaultdict(lambda:[0]*len(fields)); expected={}
    for r in rows:
        if r['segment_type']==segment_type:
            k=(r['record_id'],r['model_id'],r['scope'],r['period_start'] or NULL,str(r.get('stage',NULL)))
            S.add(got[k],components(r,fields))
    metric_keys={(x[0],x[1],x[4]) for x in got}
    for r in prior:
        model=r.get('model_id','not_applicable'); k=(r['record_id'],model,r['scope'],r['period_start'],r.get('stage',NULL))
        if (k[0],k[1],k[4]) not in metric_keys: continue
        if r['scope'] not in ('day','week'): continue
        need(k not in expected,'prior_duplicate'); expected[k]=components(r,fields)
    z=(0,)*len(fields)
    need(all(tuple(got.get(k,z))==expected.get(k,z) for k in got.keys()|expected.keys()),'prior_period_reconciliation')

def selftest():
    import run_segmentation_081_synthetic as F
    rows,exp=R.synthetic_rows(); fixture=F.load('metrics_synthetic_fixture.json'); b,q=F.upstream.normalize(fixture)
    dim,ids,_,_,segments=M.prepare([dict(r,product_sku_hash=F.upstream.encode(r['product_sku_hash'],'sku')) for r in fixture['stg_products']]); dd=C.dictionary([dict(segment_id=i,segment_type=t,segment_status=s,segment_key=v) for i,(t,s,v) in enumerate(segments)])
    bm={r['id']:r for r in b}; purchases=defaultdict(set)
    for aid,qid in exp['attribution_last_touch'].items():
        if qid is not None and bm[aid]['product_action_value']=='purchase': purchases[qid].add(bm[aid]['product_sku'])
    bykey={r['source_row_number']:r for r in q}
    for r in rows:
        raw=bykey[r['query_source_row_number']]; ms=F.query_membership(raw,dim,purchases[raw['id']]); r.update({k:sorted(ids[x] for x in ms[k]) for k in C.KINDS})
    cs=list(C.records(dd,C.primary(rows,dd))); rs=list(R.records(R.primary(rows))); as_text=lambda rr:[{k:NULL if v is None else str(v) for k,v in r.items()} for r in rr]
    chosen=selected(dd,as_text(cs)); a=query_primary(rows,chosen); z=query_control(rows,chosen); need(a==z,'fixture_query_independent'); qr=list(query_records(a,dd,chosen)); check_rollup(qr,as_text(cs+rs),RATIO,True)
    need(C.serialize(qr)==C.serialize(query_records(query_primary(reversed(rows),chosen),dd,chosen)),'fixture_repeat')
    # Compare against a separately filtered fixture for each query calendar period.
    prior=[]
    for scope in ('day','week'):
        grouped=defaultdict(list)
        for r in rows:
            day=day_of(r); grouped[day if scope=='day' else monday(day)].append(r)
        for day,subset in grouped.items():
            for m,(n,d) in R.totals(R.primary(subset)).items():
                prior.append(dict(record_id=m,model_id='last_touch' if m=='M25' else 'not_applicable',**calendar(scope,day,'query_timestamp'),numerator=n,denominator=d))
    check_prior(qr,as_text(prior),RATIO,'result_size')
    bad=as_text(prior); bad[0]['numerator']=str(int(bad[0]['numerator'])+1)
    try: check_prior(qr,bad,RATIO,'result_size')
    except P.Stop: pass
    else: raise P.Stop('negative_prior_period_guard')

    need(monday(0)==-3 and monday(3)==-3 and monday(4)==4 and monday(None) is None,'week_boundary')
    # Sunday / Monday, invalid query time, empty known result, purchase credited to query date.
    edges=[dict(rows[0],event_epoch_ms=4*S.DAY_MS-1,timestamp_valid=1),dict(rows[1],event_epoch_ms=4*S.DAY_MS,timestamp_valid=1),dict(rows[5],event_epoch_ms=None,timestamp_valid=0,in_e=0,purchase=[])]
    x=query_primary(edges,chosen); need(x==query_control(edges,chosen),'calendar_edge_control'); need(set(k[0] for k in x[2])=={3,4,None} and set(k[0] for k in roll(x[2],3))=={-3,4,None},'calendar_edge_days')
    import run_funnel_074_synthetic as FF
    for name,b,q in FF.cases():
        g,d,_=S.accumulate(*S.synthetic_inputs(b,q)); doc=dict(primitive_fields=S.PRIM,rows=[dict(segment_type=k[0],segment_key=k[1],cohort_epoch_day=k[2],components=v) for k,v in d.items()]); daily=session_groups(doc); mr=[]; fr=[]
        for mm,ff in session_records(daily): mr.extend(mm); fr.extend(ff)
        check_rollup(mr,as_text(list(S.metrics(g))),RATIO); check_rollup(fr,as_text(list(S.funnels(g))),FUNNEL)
        need(all(r['value'] is None for r in mr if r['record_id']=='M08'),'fixture_M08')
    print('segmentation_085_synthetic: PASS; server_tested=false',flush=True)

def production():
    fp=P.Fingerprints(ROOT); rel=lambda f:f.resolve().relative_to(ROOT).as_posix(); dirs={k:MET/v for k,v in RUNS.items()}; mans={}
    specs={'081c':('query_membership.jsonl','segment_dictionary.json','source_metadata.tsv'),'082':('category_price_snapshot.tsv','source_metadata.tsv'),'083':('result_size_snapshot.tsv','source_metadata.tsv'),'084':('session_snapshot.tsv','session_funnel_snapshot.tsv','session_cohort_components.json','source_metadata.tsv')}
    for k,names in specs.items():
        mf=dirs[k]/'manifest.json'; fp.digest(mf); m=P.load(mf); need(m['checks']=='PASS' and m['methodology_version']=='1.0','prior_status'); mans[k]=m
        for n in names: fp.verify(dirs[k]/n,m['outputs_sha256'].get(n),'prior_output_hash')
        if k!='081c':
            anchor=P.normalized(m['inputs_sha256']); fp.verify(dirs['081c']/'manifest.json',anchor.get(rel(dirs['081c']/'manifest.json')),'membership_anchor')
            fp.verify(dirs['081c']/'query_membership.jsonl',anchor.get(rel(dirs['081c']/'query_membership.jsonl')),'membership_input_anchor')
            need(P.meta(P.tsv(dirs[k]/'source_metadata.tsv'))==P.meta(P.tsv(dirs['081c']/'source_metadata.tsv')),'source_consistency')
    # Upstream dynamics for independent global per-period reconciliation.
    base=MET/P.RUNS['06']; final=MET/P.RUNS['078']; anchor=P.normalized(mans['081c']['inputs_sha256']); fm=final/'manifest.json'; fp.verify(fm,anchor.get(rel(fm)),'final_anchor'); fman=P.load(fm); fa=P.normalized(fman['inputs_sha256']); need(fman['checks']=='PASS' and fman['methodology_version']=='1.0','final_status')
    bm=base/'manifest.json'; fp.verify(bm,fa.get(rel(bm)),'base_manifest_anchor'); bman=P.load(bm); need(bman['checks']==P.BASE_CHECKS and bman['methodology_version']=='1.0','base_status')
    for d,man,names in ((base,bman,['dynamics.tsv']),(final,fman,['attribution_dynamics.tsv','funnel_dynamics.tsv'])):
        for n in names: fp.verify(d/n,man['outputs_sha256'].get(n),'upstream_dynamics_hash')
    for p in (ROOT/'scripts').glob('run_segmentation_08*.py'): fp.digest(p)
    for p in (ROOT/'tests/fixtures').glob('*.json'): fp.digest(p)
    print('verified_dynamics_inputs: PASS',flush=True)
    dd=C.dictionary(P.load(dirs['081c']/'segment_dictionary.json')); cs=P.tsv(dirs['082']/'category_price_snapshot.tsv'); rs=P.tsv(dirs['083']/'result_size_snapshot.tsv'); chosen=selected(dd,cs); path=dirs['081c']/'query_membership.jsonl'
    def timed(fn):
        t=time.perf_counter(); c=time.process_time(); res=fn(); return res,dict(wall_seconds=time.perf_counter()-t,cpu_seconds=time.process_time()-c)
    a,t1=timed(lambda:query_primary(M.rows(path),chosen,True)); b,t2=timed(lambda:query_control(M.rows(path),chosen,True)); need(a==b,'independent_query_period_components')
    qr=list(query_records(a,dd,chosen)); need(C.serialize(qr)==C.serialize(query_records(b,dd,chosen)),'canonical_repeat'); check_rollup(qr,cs+rs,RATIO,True)
    print('query_dynamics_and_snapshot_reconciliation: PASS',flush=True)
    def session():
        mr=[]; fr=[]
        for mm,ff in session_records(session_groups(P.load(dirs['084']/'session_cohort_components.json'))): mr.extend(mm); fr.extend(ff)
        check_rollup(mr,P.tsv(dirs['084']/'session_snapshot.tsv'),RATIO); check_rollup(fr,P.tsv(dirs['084']/'session_funnel_snapshot.tsv'),FUNNEL)
        return mr,fr
    (mr,fr),t3=timed(session)
    prior=P.tsv(base/'dynamics.tsv'); attr=P.tsv(final/'attribution_dynamics.tsv'); ff=P.tsv(final/'funnel_dynamics.tsv')
    check_prior(qr,[r for r in prior+attr if r['date_basis']=='query_timestamp'],RATIO,'result_size'); check_prior(mr,[r for r in prior+attr if r['date_basis']=='session_cohort_start'],RATIO,'search_count'); check_prior(fr,[r for r in ff if r['date_basis']=='session_cohort_start'],FUNNEL,'search_count')
    print('session_and_prior_period_reconciliation: PASS',flush=True)
    run=MET/('segmentation_085_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); P.git_guard(run)
    names=('query_dynamics.tsv','session_dynamics.tsv','session_funnel_dynamics.tsv','selection.json','source_metadata.tsv','manifest.json')
    for n in names: need(subprocess.run(['git','check-ignore','-q',rel(run/n)],cwd=ROOT).returncode==0,'git_ignore_guard')
    run.mkdir(); (run/names[0]).write_bytes(C.serialize(qr)); (run/names[1]).write_bytes(S.serialize(mr)); (run/names[2]).write_bytes(S.serialize(fr)); P.dump(run/names[3],dict(rule='Top 5 present category_l1 by M27 snapshot denominator descending, ties by exact key ascending, positive denominators only; all price_bucket statuses; independent of outcome rates.',selected=[dd[i] for i in chosen],coverage='Within period and metric population; category membership overlaps. No empty calendar periods fabricated.'))
    shutil.copyfile(dirs['081c']/'source_metadata.tsv',run/names[4]); fp.stable(); P.dump(run/names[5],dict(methodology_version='1.0',checks='PASS',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=fp.hashes,outputs_sha256={f.name:P.sha(f) for f in run.iterdir()},performance={'query_primary':t1,'query_control':t2,'session_rollup':t3},note='Frozen 081c and 084 inputs; independent calendar query aggregation and upstream period checks; no attribution rerun or live DB verification.'))
    print('local_run_directory:',rel(run),flush=True)
    for label,t in [('query_primary',t1),('query_control',t2),('session_rollup',t3)]: print(f'{label}_profile: wall {t["wall_seconds"]:.2f}s; Python CPU {t["cpu_seconds"]:.2f}s',flush=True)
    print('segmentation_085_production: PASS',flush=True)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--approve-production',action='store_true'); a=p.parse_args(); selftest()
    if a.approve_production: production()
if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print('segmentation_085: STOP ('+(str(e) if isinstance(e,P.Stop) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
