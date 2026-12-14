"""08.6: descriptive opportunity screening on certified aggregates only."""
import argparse, csv, datetime as dt, io, shutil, subprocess, sys, time, uuid
from collections import defaultdict
from fractions import Fraction
from statistics import median
import run_segmentation_081_preflight as P
import run_segmentation_085 as D

ROOT=P.ROOT; MET=P.MET; need=P.need; NULL=r'\N'
RUNS={**D.RUNS,'085':'segmentation_085_20261214T020643Z_7b0ec50f'}
FILES={'082':['category_price_snapshot.tsv'],'083':['result_size_snapshot.tsv'],'084':['session_snapshot.tsv','session_funnel_snapshot.tsv'],'085':['query_dynamics.tsv','session_dynamics.tsv','session_funnel_dynamics.tsv','selection.json']}
CAT={'category_l1','category_l2','category_path','price_bucket'}
# Low is adverse only for these descriptive rates. No ranking of coverage or means.
TARGETS={**{t:{'M27','M28'} for t in CAT},'result_size':{'M09','M25'},'search_count':{'M04','M05','M06','M24','M15'},'session_type':{'M06','M07'}}

def rat(n,d): return Fraction(n,d) if d else None

def pct(r): return float(100*r) if r is not None else None

def status(d): return 'empty' if not d else 'do_not_rank' if d<30 else 'small_warning' if d<100 else 'preliminary'

def near(v,expected):
    return v==NULL if expected is None else v!=NULL and abs(float(v)-float(expected))<=1e-9

def parse(rows,scope):
    out=[]; seen=set()
    for r in rows:
        t,m=r['segment_type'],r['record_id']
        if m not in TARGETS.get(t,set()) or r['scope']!=scope: continue
        funnel=m=='M15'
        if funnel and r['stage']!='4': continue
        model='last_touch' if m in {'M15','M24','M25','M28'} else 'not_applicable'
        need(r['model_id']==model and r['methodology_version']=='1.0','model_or_methodology')
        basis=('full_session_snapshot' if t in {'search_count','session_type'} else 'full_query_snapshot') if scope=='snapshot' else ('session_cohort_start' if t in {'search_count','session_type'} else 'query_timestamp')
        need(r['date_basis']==basis,'date_basis')
        if not funnel: need(r['unit']=='percent','unit')
        n,d,p=map(int,(r['sessions_count' if funnel else 'numerator'],r['cumulative_denominator' if funnel else 'denominator'],r['population_denominator']))
        need(0<=n<=d<=p and near(r['cumulative_rate' if funnel else 'value'],pct(rat(n,d))) and near(r['coverage_percent'],pct(rat(d,p))),'components_or_rate')
        need(r['cumulative_denominator_status' if funnel else 'denominator_status']==status(d),'denominator_status')
        k=(m,model,t,r['segment_status'],r['segment_key'], '4' if funnel else NULL); period=r['period_start']
        need((k,period) not in seen,'duplicate_segment_period'); seen.add((k,period))
        if scope=='snapshot': need(period==NULL and r['period_end']==NULL,'snapshot_period')
        elif period!=NULL:
            day=dt.date.fromisoformat(period); need(day.weekday()==0 and r['period_end']==(day+dt.timedelta(days=7)).isoformat(),'week_period')
        out.append(dict(key=k,period=period,basis=basis,n=n,d=d,p=p))
    return out

def eligible(r):
    m,_,t,s,k,_=r['key']
    # Exclude structural empty/unknown, and sessions with no search, from peer pools.
    return s=='present' and r['d']>=100 and t!='session_type' and not (t in {'result_size','search_count'} and k=='0')

def references(rows):
    groups=defaultdict(list)
    for r in rows: groups[(r['key'][:3],r['period'],r['basis'])].append(r)
    out={}
    for (g,period,basis),rr in groups.items():
        t=g[2]; pool=[r for r in rr if eligible(r)]
        # Same population for the same metric and period. Never pool overlapping memberships.
        need(len({r['p'] for r in rr})==1,'population_consistency')
        if t not in CAT: need(sum(r['d'] for r in rr)==rr[0]['p'],'partition_reconciliation')
        ordered=sorted((rat(r['n'],r['d']),r['key']) for r in pool)
        idx={k:i for i,(_,k) in enumerate(ordered)}; sn=sum(r['n'] for r in pool) if t not in CAT else 0; sd=sum(r['d'] for r in pool) if t not in CAT else 0
        for r in rr:
            k=r['key']; included=k in idx; count=len(pool)-int(included); ref=None; rn=rd=None
            if t=='session_type': rule='diagnostic_only_no_peer_reference'
            elif t in CAT:
                rule='leave_one_out_median_eligible_segment_rates'
                # Median of other segment rates, not a population-wide rate. Require >=2 peers.
                if count>=2:
                    skip=idx.get(k,len(ordered))
                    def at(i): return ordered[i+(i>=skip)][0]
                    ref=(at((count-1)//2)+at(count//2))/2
            else:
                rule='leave_one_out_pooled_eligible_nonzero_segments'
                if count>=1:
                    rn=sn-(r['n'] if included else 0); rd=sd-(r['d'] if included else 0); ref=rat(rn,rd)
            value=rat(r['n'],r['d']); gap=ref-value if ref is not None and value is not None else None
            opp=max(Fraction(0),gap)*r['d'] if gap is not None else None
            out[k,period]=dict(r,ref=ref,ref_n=rn,ref_d=rd,peer_count=count,rule=rule,gap=gap,opp=opp,rankable=eligible(r) and gap is not None and gap>0)
    return out

def independent_check(rows,computed):
    groups=defaultdict(list)
    for r in rows: groups[r['key'][:3],r['period'],r['basis']].append(r)
    for rr in groups.values():
        t=rr[0]['key'][2]; peers=[(r['key'],r['n'],r['d']) for r in rr if eligible(r)]
        for r in rr:
            other=[(n,d) for k,n,d in peers if k!=r['key']]
            ref=None
            if t in CAT and len(other)>=2: ref=median([Fraction(n,d) for n,d in other])
            elif t not in CAT and t!='session_type' and other: ref=Fraction(sum(n for n,d in other),sum(d for n,d in other))
            a=computed[r['key'],r['period']]; need(a['ref']==ref and a['peer_count']==len(other),'independent_reference')
            gap=None if ref is None or not r['d'] else ref-Fraction(r['n'],r['d'])
            opp=None if gap is None else max(Fraction(0),ref*r['d']-r['n'])
            need(a['gap']==gap and a['opp']==opp,'independent_opportunity')

def weekly_rows(weeks):
    for (k,period),r in sorted(references(weeks).items()):
        m,model,t,st,key,stage=k
        yield dict(record_id=m,model_id=model,scope='week',date_basis=r['basis'],period_start=None if period==NULL else period,segment_type=t,segment_status=st,segment_key=None if key==NULL else key,stage=None if stage==NULL else stage,numerator=r['n'],denominator=r['d'],value_percent=pct(rat(r['n'],r['d'])),population_denominator=r['p'],coverage_percent=pct(rat(r['d'],r['p'])),denominator_status=status(r['d']),reference_rule=r['rule'],reference_peer_count=r['peer_count'],reference_numerator=r['ref_n'],reference_denominator=r['ref_d'],reference_percent=pct(r['ref']),gap_pp=pct(r['gap']),eligible_for_weekly_screen=bool(period!=NULL and eligible(r) and r['gap'] is not None),methodology_version='1.0')

def analyze(snap,weeks):
    s=references(snap); w=references(weeks); independent_check(snap,s); independent_check(weeks,w); week_index=defaultdict(list)
    for (k,period),r in w.items(): week_index[k].append(r)
    bygroup=defaultdict(list); result=[]
    for (k,period),r in s.items():
        # Weekly peer pools use same rule, but selected L1 universe may be smaller.
        weekly=week_index[k]; known=[x for x in weekly if x['period']!=NULL and eligible(x) and x['gap'] is not None]
        below=sum(x['gap']>0 for x in known); dd=sum(x['d'] for x in known)
        need(dd<=r['d'],'weekly_denominator_overflow')
        support=len(known)>=2 and 2*below>len(known) and 2*dd>=r['d']
        if weekly: need(sum(x['n'] for x in weekly)==r['n'] and sum(x['d'] for x in weekly)==r['d'],'weekly_snapshot_reconciliation')
        m,model,t,st,key,stage=k
        rr=dict(record_id=m,model_id=model,scope='snapshot',date_basis=r['basis'],period_start=None,segment_type=t,segment_status=st,segment_key=None if key==NULL else key,stage=None if stage==NULL else stage,numerator=r['n'],denominator=r['d'],value_percent=pct(rat(r['n'],r['d'])),population_denominator=r['p'],coverage_percent=pct(rat(r['d'],r['p'])),denominator_status=status(r['d']),reference_rule=r['rule'],reference_peer_count=r['peer_count'],reference_numerator=r['ref_n'],reference_denominator=r['ref_d'],reference_percent=pct(r['ref']),gap_pp=pct(r['gap']),opportunity_count=float(r['opp']) if r['opp'] is not None else None,rank_within_group=None,weekly_comparable=len(known),weekly_below_reference=below,weekly_comparable_denominator=dd,weekly_comparable_coverage_percent=pct(rat(dd,r['d'])),weekly_status='descriptive_support' if support else 'not_available' if not weekly else 'insufficient_or_mixed',shortlist_family=None,methodology_version='1.0')
        result.append((k,rr,r))
        if r['rankable']: bygroup[k[:3]].append((k,rr,r))
    for rr in bygroup.values():
        for i,(_,x,_) in enumerate(sorted(rr,key=lambda v:(-v[2]['opp'],v[0])),1): x['rank_within_group']=i
    # Fixed slots, no cross-KPI scoring. Require descriptive weekly support for shortlist.
    families=[('result_size_purchase',[('result_size','M25')]),('product_mix_purchase',[('category_l1','M28'),('price_bucket','M28')]),('search_intensity_purchase',[('search_count','M06')])]
    chosen=[]
    for family,options in families:
        for t,m in options:
            pool=[(k,x,r) for k,x,r in result if k[0]==m and k[2]==t and x['rank_within_group'] is not None and x['weekly_status']=='descriptive_support']
            if pool:
                _,x,_=min(pool,key=lambda v:v[1]['rank_within_group']); x['shortlist_family']=family; chosen.append(x); break
    return [x for _,x,_ in sorted(result,key=lambda v:v[0])],chosen

def render(rows):
    need(bool(rows),'empty_output'); f=io.StringIO(newline=''); writer=csv.DictWriter(f,list(rows[0]),delimiter='\t',lineterminator='\n'); writer.writeheader(); writer.writerows({k:NULL if v is None else v for k,v in r.items()} for r in rows); return f.getvalue().encode('utf-8')

def selftest():
    def row(t,k,n,d,p,period=NULL,st='present',m='M25'):
        return dict(key=(m,'last_touch',t,st,k,NULL),period=period,basis='full_query_snapshot' if period==NULL else 'query_timestamp',n=n,d=d,p=p)
    # Disjoint 3 segments, zero and missing kept; reference excludes them and focal.
    s=[row('result_size','1-5',20,200,600),row('result_size','6-20',100,200,600),row('result_size','21-50',10,100,600),row('result_size','0',0,50,600),row('result_size',NULL,0,50,600,st='missing')]
    a=references(s); x=a[s[0]['key'],NULL]; need(x['ref']==Fraction(110,300) and x['opp']==Fraction(160,3),'fraction_units')
    need(not a[s[3]['key'],NULL]['rankable'] and not a[s[4]['key'],NULL]['rankable'],'unknown_zero_guard')
    # Overlapping membership counts exceed population; median of peer rates, not weighted.
    c=[row('category_l1','A',10,100,300,m='M28'),row('category_l1','B',100,200,300,m='M28'),row('category_l1','C',120,300,300,m='M28'),row('category_l1','D',0,29,300,m='M28')]
    q=references(c); x=q[c[0]['key'],NULL]; need(x['ref']==Fraction(45,100) and x['opp']==35 and x['ref_d'] is None,'overlap_median'); need(not q[c[-1]['key'],NULL]['rankable'],'small_guard')
    s=[row('result_size','1-5',20,400,800),row('result_size','6-20',200,400,800)]
    w=[row('result_size',k,n,d,400,p) for p in ('2026-01-05','2026-01-12') for k,n,d in [('1-5',10,200),('6-20',100,200)]]
    rr,chosen=analyze(s,w); need(len(chosen)==1 and chosen[0]['opportunity_count']==180 and chosen[0]['weekly_below_reference']==2,'weekly_shortlist'); need(render(rr)==render(analyze(list(reversed(s)),list(reversed(w)))[0]),'deterministic')
    bad=[dict(s[0],p=801),s[1]]
    try: references(bad)
    except P.Stop: pass
    else: raise P.Stop('negative_partition_guard')
    # Exercise physical input schema using upstream synthetic output, no real data.
    import run_segmentation_083 as R
    rows,_=R.synthetic_rows(); raw=list(R.records(R.primary(rows))); texts=[{k:NULL if v is None else str(v) for k,v in r.items()} for r in raw]; parsed=parse(texts,'snapshot'); need(len(parsed)==14,'fixture_parse'); need(not analyze(parsed,[])[1],'fixture_no_small_shortlist')
    # Full fixture through earlier session and calendar output generators.
    import run_funnel_074_synthetic as F
    import run_segmentation_084 as S
    def texts(rr): return [{k:NULL if v is None else str(v) for k,v in r.items()} for r in rr]
    for name,b,q in F.cases():
        g,d,_=S.accumulate(*S.synthetic_inputs(b,q)); doc=dict(primitive_fields=S.PRIM,rows=[dict(segment_type=k[0],segment_key=k[1],cohort_epoch_day=k[2],components=v) for k,v in d.items()]); daily=D.session_groups(doc)
        ss=parse(texts(list(S.metrics(g))+list(S.funnels(g))),'snapshot'); ww=[]
        for mm,ff in D.session_records(daily): ww.extend(mm+ff)
        aa,cc=analyze(ss,parse(texts(ww),'week')); need(len(aa)==36 and not cc,'fixture_session_opportunities')
    print('segmentation_086_synthetic: PASS; server_tested=false',flush=True)

def production():
    start=time.perf_counter(); cpu=time.process_time(); fp=P.Fingerprints(ROOT); rel=lambda f:f.resolve().relative_to(ROOT).as_posix(); dirs={k:MET/v for k,v in RUNS.items()}; mans={}
    for k in ('081c','082','083','084','085'):
        mf=dirs[k]/'manifest.json'; fp.digest(mf); man=P.load(mf); need(man['checks']=='PASS' and man['methodology_version']=='1.0','prior_status'); mans[k]=man
        for name in ['source_metadata.tsv',*FILES.get(k,[])]: fp.verify(dirs[k]/name,man['outputs_sha256'].get(name),'prior_output_hash')
        if k!='081c': need(P.meta(P.tsv(dirs[k]/'source_metadata.tsv'))==P.meta(P.tsv(dirs['081c']/'source_metadata.tsv')),'source_consistency')
    anchor=P.normalized(mans['085']['inputs_sha256'])
    for k in ('081c','082','083','084'):
        f=dirs[k]/'manifest.json'; fp.verify(f,anchor.get(rel(f)),'dynamics_manifest_anchor')
        for name in FILES.get(k,[]):
            f=dirs[k]/name; fp.verify(f,anchor.get(rel(f)),'dynamics_input_anchor')
    for f in (ROOT/'scripts').glob('run_segmentation_08*.py'): fp.digest(f)
    for f in (ROOT/'tests/fixtures').glob('*.json'): fp.digest(f)
    print('verified_opportunity_inputs: PASS',flush=True)
    snap=parse([r for k in ('082','083','084') for n in FILES[k] for r in P.tsv(dirs[k]/n)],'snapshot'); weeks=parse([r for n in FILES['085'] if n.endswith('.tsv') for r in P.tsv(dirs['085']/n)],'week')
    print('opportunity_analysis: RUN',flush=True)
    rr,chosen=analyze(snap,weeks); need(render(rr)==render(analyze(list(reversed(snap)),list(reversed(weeks)))[0]),'canonical_repeat')
    print('reference_opportunity_and_weekly_reconciliation: PASS',flush=True)
    print('independent_reference_and_canonical_repeat: PASS',flush=True)
    run=MET/('segmentation_086_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); P.git_guard(run)
    names=['opportunity_snapshot.tsv','shortlist.json','source_metadata.tsv','manifest.json','weekly_reference.tsv']
    for n in names: need(subprocess.run(['git','check-ignore','-q',rel(run/n)],cwd=ROOT).returncode==0,'git_ignore_guard')
    run.mkdir(); (run/names[0]).write_bytes(render(rr)); wr=list(weekly_rows(weeks)); need(bool(wr),'empty_weekly_output'); (run/names[4]).write_bytes(render(wr)); P.dump(run/names[1],dict(candidates=chosen,rule='Fixed three families; category L1 preferred over price only if supported; rank within metric and segment type only. No causal inference; weekly screen is descriptive, not statistical.',limitations=['Overlapping categories and price membership; do not sum opportunities.','Weekly L1 reference pool restricted to selected top 5 by M27 volume; may differ from snapshot peer pool.','Shortlist requires at least two comparable weeks, strict majority below their peer reference, and at least half the snapshot denominator represented.','No alternative attribution or boundary sensitivity performed in this block; assess in 08.7/09 if warranted.','No ranking of missing/invalid, empty arrays or no-search sessions.']))
    shutil.copyfile(dirs['081c']/'source_metadata.tsv',run/names[2]); fp.stable(); P.dump(run/names[3],dict(methodology_version='1.0',checks='PASS',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=fp.hashes,outputs_sha256={f.name:P.sha(f) for f in run.iterdir()},performance={'wall_seconds':time.perf_counter()-start,'cpu_seconds':time.process_time()-cpu},note='Certified compact aggregates only; no live DB check, statistical significance, boundary or model sensitivity.'))
    print('local_run_directory:',rel(run),flush=True); print(f'opportunity_profile: wall {time.perf_counter()-start:.2f}s; Python CPU {time.process_time()-cpu:.2f}s',flush=True); print('segmentation_086_production: PASS',flush=True)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--approve-production',action='store_true'); a=p.parse_args(); selftest()
    if a.approve_production: production()
if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print('segmentation_086: STOP ('+(str(e) if isinstance(e,P.Stop) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
