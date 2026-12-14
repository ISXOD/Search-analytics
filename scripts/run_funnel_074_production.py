"""07.4: local-only aggregation of validated 07.3 links; SQLite + independent streaming control."""
import argparse
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
import datetime as dt
from itertools import groupby
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import uuid
import run_funnel_071_synthetic as syn
import run_funnel_071_production as prev
import run_funnel_073_production as attr
import run_funnel_074_synthetic as ref

ROOT,SQL,METRICS=prev.ROOT,prev.SQL,prev.METRICS
require=prev.require
sha=attr.sha
rows=attr.rows
SID=attr.SID
SESSION='11_m15_session_input.sql'
LOCAL='12_m15_local_sqlite.sql'
TOTAL='13_m15_local_totals.sql'
SF=('sid','b_rows','q_rows','a_rows','p_rows','i_rows','e_rows','c_rows','empty_rows')
LF=('session_id_hash','action_source_file_version','action_source_row_number','action_type','product_sku','action_epoch_ms','attribution_status','selected_query_source_file_version','selected_query_source_row_number','selected_query_epoch_ms')
STATUS=('attributed','ambiguous_query_tie','no_eligible_query')
BASE=('d_u','d_b','d_s','d_h','d_b_rows','d_q','d_add_rows','d_purchase_rows','d_ba','d_bp')

def chunks(iterable,n=5000):
    batch=[]
    for r in iterable:
        batch.append(r)
        if len(batch)==n: yield batch; batch=[]
    if batch: yield batch

def session_input(b=None,q=None):
    return attr.render(SESSION,b,q)

def inclusive_sql(b=None,q=None):
    sql=attr.render(attr.MAIN,b,q,attr.FINAL)
    old='AND 1 PRECEDING'; require(sql.count(old)==1,'inclusive_template_marker')
    return sql.replace(old,'AND CURRENT ROW')

def source_sessions(b,q):
    """Independent fixture-only input for local SQLite tests."""
    out={}
    for kind,rr in [('b',b),('q',q)]:
        for r in rr:
            if not ref.valid(r): continue
            sid=SID(r); s=out.setdefault(sid,dict(sid=sid,**{k:0 for k in SF[1:]}))
            if kind=='b':
                s['b_rows']+=1; s['a_rows']+=r['product_action_value']=='add'; s['p_rows']+=r['product_action_value']=='purchase'
            else:
                s['q_rows']+=1; s['i_rows']+=bool(ref.known(r) and set(r['clicked_skus'])&set(r['product_skus']))
                s['e_rows']+=bool(ref.known(r) and ref.vt(r)); s['c_rows']+=bool(r['clicked_skus_status'] in syn.KNOWN and r['clicked_skus']); s['empty_rows']+=r['clicked_skus_status']=='explicit_empty'
    return [out[s] for s in sorted(out)]

def connection(path):
    db=sqlite3.connect(path); db.row_factory=sqlite3.Row
    db.execute('PRAGMA temp_store=FILE'); db.execute('PRAGMA cache_size=-65536'); db.execute('PRAGMA mmap_size=0')
    db.executescript('''CREATE TABLE sessions(sid TEXT PRIMARY KEY,b_rows INTEGER NOT NULL,q_rows INTEGER NOT NULL,a_rows INTEGER NOT NULL,p_rows INTEGER NOT NULL,i_rows INTEGER NOT NULL,e_rows INTEGER NOT NULL,c_rows INTEGER NOT NULL,empty_rows INTEGER NOT NULL) WITHOUT ROWID;
    CREATE TABLE links(model INTEGER NOT NULL,sid TEXT NOT NULL,av TEXT NOT NULL,ar INTEGER NOT NULL,action TEXT NOT NULL,sku TEXT,tm INTEGER,status TEXT NOT NULL,qv TEXT,qr INTEGER,qt INTEGER,PRIMARY KEY(model,av,ar)) WITHOUT ROWID;''')
    return db

def load_db(db,sessions,strict,weak):
    def srows():
        last=None
        for s in sessions:
            require(set(s)==set(SF) and attr.sku_valid(s['sid']) and (last is None or s['sid']>last),'session_input_schema_order'); last=s['sid']
            require(all(type(s[k]) is int and s[k]>=0 for k in SF[1:]),'session_input_integer')
            require(s['b_rows']+s['q_rows']>0 and s['a_rows']+s['p_rows']<=s['b_rows'] and max(s['i_rows'],s['e_rows'],s['c_rows'],s['empty_rows'])<=s['q_rows'],'session_input_bounds')
            yield tuple(s[k] for k in SF)
    with db:
        for batch in chunks(srows()): db.executemany('INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?)',batch)
        for model,rr in enumerate((strict,weak)):
            def lrows():
                last=None
                for r in rr:
                    k=attr.AK(r); require(last is None or k>last,'link_key_order'); last=k
                    require(r['action_type'] in ('add','purchase') and r['attribution_status'] in STATUS and attr.sku_valid(SID(r)),'link_domain')
                    require(r['model_id']=='last_touch' and r['window_minutes'] is None and r['methodology_version']=='1.0','link_model')
                    yield (model,*(r[k] for k in LF))
            for batch in chunks(lrows()): db.executemany('INSERT INTO links VALUES (?,?,?,?,?,?,?,?,?,?,?)',batch)
        db.execute('CREATE INDEX links_sid ON links(sid,model)')
    require(db.execute('SELECT COUNT(*) FROM links l LEFT JOIN sessions s ON l.sid=s.sid WHERE s.sid IS NULL').fetchone()[0]==0,'orphan_link')

def calculate(db):
    db.execute('DROP TABLE IF EXISTS classified'); db.executescript((SQL/LOCAL).read_text(encoding='utf-8-sig'))
    t=dict(db.execute((SQL/TOTAL).read_text(encoding='utf-8-sig')).fetchone())
    require(all(type(v) is int and v>=0 for v in t.values()),'local_totals_integer')
    return t

def group_cursor(rr,key):
    groups=iter(groupby(rr,key=key)); current=next(groups,None)
    def take(s):
        nonlocal current
        require(current is None or current[0]>=s,'orphan_or_unsorted_stream_session')
        if current is None or current[0]!=s: return []
        out=[]
        for r in current[1]:
            out.append(r); require(len(out)<=attr.MAX_ROWS,'control_group_guard')
        current=next(groups,None); return out
    return take,lambda:require(current is None,'unconsumed_stream_session')

def inclusive_check(actions,queries,weak):
    """Independent bisect on individual query keys, no SQL time-group/window logic."""
    idx=defaultdict(list)
    for q in queries:
        kc,kr,cs,rs=attr.arrays(q)
        if ref.vt(q) and kc and kr:
            for sku in cs&rs: idx[sku].append((q['event_epoch_ms'],*syn.key(q)))
    for sku,rr in idx.items():
        rr.sort(); idx[sku]=([x[0] for x in rr],rr)
    require(len(actions)==len(weak),'weak_action_count')
    for a,w in zip(sorted(actions,key=syn.key),weak):
        require(syn.key(a)==ref.ak(w) and all(w[k]==a[v] for k,v in [('session_id_hash','session_id_hash'),('action_type','product_action_value'),('product_sku','product_sku'),('action_epoch_ms','event_epoch_ms')]),'weak_action_identity')
        tm=a['event_epoch_ms']; sku=a['product_sku']; times,rr=idx.get(sku,([],[])) if ref.vt(a) and attr.sku_valid(sku) else ([],[])
        n=bisect_right(times,tm) if times else 0; tie=n-bisect_left(times,times[n-1],0,n) if n else 0
        win=rr[n-1] if tie==1 else (None,None,None)
        require((w['candidate_count'],w['extreme_tie_count'])==(n,tie) and w['attribution_status']==('attributed' if tie==1 else 'ambiguous_query_tie' if tie else 'no_eligible_query'),'weak_candidate_mismatch')
        require((w['selected_query_epoch_ms'],*ref.qk(w))==win,'weak_winner_mismatch')

def chain(wins,strict):
    # Independent sweep: at equal time, process purchase first for strict; add first for weak.
    seen=set()
    for r in sorted(wins,key=lambda x:(x['action_epoch_ms'], (x['action_type']=='add') if strict else (x['action_type']=='purchase'))):
        k=(*ref.qk(r),r['product_sku'])
        if r['action_type']=='add': seen.add(k)
        elif k in seen: return True
    return False

def independent(db,control,strict,weak):
    takes=[]; finishes=[]
    for rr in (control,strict,weak):
        t,f=group_cursor(rr,SID); takes.append(t); finishes.append(f)
    counts=Counter(); population=Counter(); m13=Counter(); m14=Counter()
    for sqlrow in db.execute('SELECT * FROM classified ORDER BY sid'):
        s=dict(sqlrow); sid=s['sid']; stream,a,w=(t(sid) for t in takes)
        q=[r for r in stream if r['record_kind']=='query']; actions=[r for r in stream if r['record_kind']=='action']
        require(len(q)+len(actions)==len(stream),'control_kind')
        expected_q=dict(q_rows=len(q),i_rows=sum(bool(ref.known(r) and set(r['clicked_skus'])&set(r['product_skus'])) for r in q),e_rows=sum(ref.known(r) and ref.vt(r) for r in q),c_rows=sum(bool(r['clicked_skus_status'] in syn.KNOWN and r['clicked_skus']) for r in q),empty_rows=sum(r['clicked_skus_status']=='explicit_empty' for r in q),a_rows=sum(r['product_action_value']=='add' for r in actions),p_rows=sum(r['product_action_value']=='purchase' for r in actions))
        require(all(s[k]==v for k,v in expected_q.items()),'session_control_counts')
        # Reuse the already validated 07.3 independent strict control; check exact full rows.
        expected_strict=attr.session_control(iter(stream),Counter())
        attr.compare_stream(iter(a),expected_strict)
        inclusive_check(actions,q,w)
        h=int(s['b_rows']>0 and len(q)>0); n2=int(h and s['i_rows']>0)
        aw=[r for r in a if r['attribution_status']=='attributed']; ww=[r for r in w if r['attribution_status']=='attributed']
        a_win=sum(r['action_type']=='add' for r in aw); p_win=len(aw)-a_win; q_win=len({ref.qk(r) for r in aw if r['action_type']=='purchase'})
        E={syn.key(r) for r in q if h and ref.known(r) and ref.vt(r)}
        require(all(ref.qk(r) in E for r in aw),'selected_query_subset_E')
        n3=int(n2 and a_win>0); n4=int(n3 and chain(aw,True))
        t3=int(n2 and not n3 and any(r['action_type']=='add' for r in ww)); ti=int(n2 and not n4 and chain(ww,False)); tf=int(n2 and not n4 and chain(aw,False))
        status=Counter(r['attribution_status'] for r in a)
        vals=dict(in_h=h,n2_flag=n2,n3_flag=n3,n4_flag=n4,tie_n3_only=t3,tie_inclusive_n4_only=ti,tie_fixed_n4_only=tf,tie_n4_only=int(ti or tf),a_win=a_win,p_win=p_win,q_win=q_win,ambiguous_rows=status['ambiguous_query_tie'],no_eligible_rows=status['no_eligible_query'],bad_action_counts=0)
        require(all(s[k]==v for k,v in vals.items()),'exact_session_flags_or_components')
        pos=bool(h and s['c_rows']); co3=bool(pos and s['a_rows']); co4=bool(co3 and s['p_rows'])
        qt=[r['event_epoch_ms'] for r in q if ref.vt(r) and r['clicked_skus_status'] in syn.KNOWN and r['clicked_skus']]
        at=[r['event_epoch_ms'] for r in actions if ref.vt(r) and r['product_action_value']=='add']; pt=[r['event_epoch_ms'] for r in actions if ref.vt(r) and r['product_action_value']=='purchase']
        qmin=min(qt) if qt else None; after=[x for x in at if qmin is not None and x>qmin]
        se3=bool(h and after); se4=bool(se3 and pt and min(after)<max(pt))
        require(n2<=pos and n3<=se3 and n4<=se4,'per_session_m15_subset')
        for k,v in enumerate((h,pos,co3,co4),1): m13[k]+=v
        for k,v in enumerate((h,pos,se3,se4),1): m14[k]+=v
        population.update(dict(d_u=1,d_b=int(s['b_rows']>0),d_s=int(bool(q)),d_h=h,d_b_rows=s['b_rows'],d_q=len(q),d_add_rows=s['a_rows'],d_purchase_rows=s['p_rows'],d_ba=int(s['a_rows']>0),d_bp=int(s['p_rows']>0)))
        counts.update(dict(d_b=int(s['b_rows']>0),d_h=h,d_q=len(q),d_add_rows=s['a_rows'],d_purchase_rows=s['p_rows'],d_e=len(E),d_h_known_empty=int(h and not pos and s['empty_rows']==len(q)),d_h_unknown=int(h and not pos and s['empty_rows']<len(q)),n2=n2,n3=n3,n4=n4,d_tie_n3_only=t3,d_tie_n4_only=int(ti or tf),d_tie_inclusive_n4_only=ti,d_tie_fixed_n4_only=tf,d_attributed_add=a_win,d_attributed_purchase=p_win,d_attributed_purchase_sessions=int(p_win>0),d_attributed_purchase_queries=q_win,d_ambiguous_rows=status['ambiguous_query_tie'],d_no_eligible_rows=status['no_eligible_query'],d_bad_action_sessions=0))
    for f in finishes: f()
    return counts,population,m13,m14

def outputs(t):
    ns=[t['d_h'],t['n2'],t['n3'],t['n4']]; common=dict(model_id='last_touch',scope='snapshot',period_start=None,period_end=None,methodology_version='1.0')
    diag={k:v for k,v in t.items() if k.startswith('d_tie_')}; f=[]
    for i,n in enumerate(ns):
        p=ns[max(0,i-1)]; h=ns[0]
        f.append(dict(common,record_id='M15',date_basis='full_session_snapshot',stage=i+1,sessions_count=n,cumulative_denominator=h,step_denominator=p,cumulative_rate=syn.rate(n,h),step_rate=syn.rate(n,p),loss_count=p-n if i else None,loss_rate=syn.rate(p-n,p) if i else None,d_h_known_empty=t['d_h_known_empty'],d_h_unknown=t['d_h_unknown'],known_empty_rate=syn.rate(t['d_h_known_empty'],h),unknown_rate=syn.rate(t['d_h_unknown'],h),**diag))
    m=[]
    for k,n,d,basis in [('M23','d_attributed_purchase','d_purchase_rows','full_action_snapshot'),('M24','d_attributed_purchase_sessions','d_b','full_session_snapshot'),('M25','d_attributed_purchase_queries','d_e','full_query_snapshot'),('M26','d_attributed_add','d_add_rows','full_action_snapshot')]:
        m.append(dict(common,record_id=k,date_basis=basis,numerator=t[n],denominator=t[d],value=syn.rate(t[n],t[d]),unit='percent'))
    return f,m

def compare_counts(t,c):
    require(all(t[k]==c[k] for k in t) and not (set(c)-set(t)),'independent_totals')

def fixture_stream(b,q):
    return sorted([dict(r,record_kind='action') for r in b if ref.valid(r) and r['product_action_value'] in ('add','purchase')]+[dict(r,record_kind='query') for r in q if ref.valid(r)],key=SID)

def synthetic_controls(local_only=False):
    import run_funnel_073_synthetic as a_ref
    for name,b,q in ref.cases():
        f,m,flags,t,_,_=ref.reference(b,q)
        ss=source_sessions(b,q); a=sorted(a_ref.oracle(b,q),key=attr.AK)
        # Produce full inclusive rows, pinned projection from exhaustive reference.
        weak_proj=ref.inclusive_reference(b,q); by={ref.ak(r):r for r in weak_proj}; weak=[]
        for r in a:
            p=by[ref.ak(r)]; tm=r['action_epoch_ms']; sku=r['product_sku']
            cand=[x for x in q if SID(x)==SID(r) and ref.vt(x) and ref.known(x) and not r['invalid_action_time'] and attr.sku_valid(sku) and sku in x['clicked_skus'] and sku in x['product_skus'] and x['event_epoch_ms']<=tm]
            tie=sum(x['event_epoch_ms']==max(v['event_epoch_ms'] for v in cand) for x in cand)
            weak.append(dict(r,**{k:v for k,v in p.items() if k not in ('candidate_count','extreme_tie_count')},candidate_count=len(cand),extreme_tie_count=tie))
        if not local_only:
            syn.compare(syn.query(session_input(b,q)),ss,name+' compact input')
            sqlweak=syn.query(inclusive_sql(b,q)); require(len(sqlweak)==len(weak),'weak_synthetic_rows')
            for x,y in zip(sqlweak,weak): require(all(x[k]==y[k] for k in (*LF,'candidate_count','extreme_tie_count')),'weak_synthetic_exact')
            weak=sqlweak
        with connection(':memory:') as db:
            load_db(db,ss,a,weak); actual=calculate(db); require(actual==t,'local_sqlite_synthetic_totals')
            c,p,m13,m14=independent(db,iter(fixture_stream(b,q)),iter(a),iter(weak)); compare_counts(actual,c)
            ff,mm=outputs(actual); syn.compare(ff,f,name+' local funnel'); syn.compare(mm,m,name+' local KPI')
            require(calculate(db)==actual,'local_synthetic_repeat')
    # Fail closed on corrupted inputs. Run before production for both paths.
    b,q=next((b,q) for name,b,q in ref.cases() if name=='base')
    a=sorted(a_ref.oracle(b,q),key=attr.AK); ss=source_sessions(b,q)
    try:
        with connection(':memory:') as db: load_db(db,ss,a+[a[0]],[])
    except (prev.Failure,sqlite3.IntegrityError): pass
    else: raise prev.Failure('duplicate_action_not_rejected')
    try:
        inclusive_check([r for r in b if ref.valid(r) and r['product_action_value'] in ('add','purchase')],q,[])
    except prev.Failure: pass
    else: raise prev.Failure('missing_weak_rows_not_rejected')
    print('m15_local_sqlite_and_stream_reference: PASS',flush=True)
    if not local_only: print('m15_compact_and_inclusive_sql_synthetic: PASS',flush=True)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--base-final',type=Path); p.add_argument('--m13-run',type=Path); p.add_argument('--m14-run',type=Path); p.add_argument('--attribution-run',type=Path); p.add_argument('--approve-production',action='store_true'); p.add_argument('--reference-only',action='store_true'); args=p.parse_args()
    if args.reference_only: synthetic_controls(True); return
    require(args.approve_production and all((args.base_final,args.m13_run,args.m14_run,args.attribution_run)),'approval_and_paths_required')
    base,old,m14,a73=(x.resolve() for x in (args.base_final,args.m13_run,args.m14_run,args.attribution_run))
    for path,prefix in [(base,'final_'),(old,'funnel_071_'),(m14,'funnel_072_'),(a73,'funnel_073_')]: require(path.is_dir() and path.parent==METRICS.resolve() and path.name.startswith(prefix),'input_directory')
    require(subprocess.run([sys.executable,str(ROOT/'scripts/run_funnel_074_synthetic.py')],cwd=ROOT).returncode==0,'synthetic_gate'); synthetic_controls()
    run=METRICS/('funnel_074_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); run.mkdir(parents=True,exist_ok=False)
    for suffix in ('jsonl','json','sql','txt','tsv','sqlite3','sqlite3-journal'): require(subprocess.run(['git','check-ignore','-q',(run.relative_to(ROOT)/('probe.'+suffix)).as_posix()],cwd=ROOT).returncode==0,'ignore_guard_'+suffix)
    print('local_run_directory:',run.relative_to(ROOT),flush=True)
    rel=lambda f:f.resolve().relative_to(ROOT).as_posix()
    strict=a73/'attribution_last_touch.jsonl'; control=a73/'attribution_control_stream.jsonl'
    inputs=[base/'snapshot.tsv',base/'source_metadata.tsv',old/'manifest.json',old/'population_m13.jsonl',old/'source_metadata.tsv',m14/'manifest.json',m14/'sequential_m14.jsonl',m14/'source_metadata.tsv',a73/'manifest.json',strict,control,a73/'source_metadata.tsv',a73/'attribution_diagnostics.json',a73/'attribution_resource_preflight.jsonl']
    code=[Path(__file__),*[ROOT/'scripts'/n for n in ('run_funnel_071_synthetic.py','run_funnel_071_production.py','run_funnel_072_synthetic.py','run_funnel_072_production.py','run_funnel_073_synthetic.py','run_funnel_073_production.py','run_funnel_074_synthetic.py')],*[SQL/n for n in ('00_exact_keys.sql','01_population_m13.sql','04_sequential_m14.sql','07_attribution_last_touch.sql','10_m15_attributed_metrics.sql',SESSION,LOCAL,TOTAL)],ROOT/'sql/metrics/07_source_metadata.sql',ROOT/'docs/metrics_spec.md',*[syn.FIX/n for n in ('metrics_synthetic_fixture.json','metrics_expected_results.json','funnel_071_edges.json','funnel_072_edges.json','funnel_073_edges.json','funnel_074_edges.json')]]
    fingerprint=lambda paths:{rel(f):sha(f) for f in paths}; cb,ib=fingerprint(code),fingerprint(inputs)
    for folder,files,parents in [(old,inputs[3:5],inputs[:2]),(m14,inputs[6:8],inputs[:5]),(a73,inputs[9:14],inputs[:8])]:
        man=json.loads((folder/'manifest.json').read_text(encoding='utf-8-sig')); require(man['checks']=='PASS' and man['methodology_version']=='1.0','prior_manifest_status')
        for f in files: require(man['outputs_sha256'].get(f.name)==ib[rel(f)],'prior_output_hash')
        old_inputs={k.replace('\\','/'):v for k,v in man['inputs_sha256'].items()}
        for f in parents: require(old_inputs.get(rel(f))==ib[rel(f)],'prior_input_hash')
    print('prior_manifest_chain: PASS',flush=True)
    baseline=prev.baseline_counts(base/'snapshot.tsv'); m13_rows=list(rows(old/'population_m13.jsonl')); m14_rows=list(rows(m14/'sequential_m14.jsonl'))
    require(len(m13_rows)==len(m14_rows)==4 and all(all(x[k]==v for k,v in baseline.items()) for x in m13_rows+m14_rows),'prior_population')
    resource=list(rows(a73/'attribution_resource_preflight.jsonl')); require(len(resource)==1,'prior_resource_row_count'); attr.resource_check(resource[0],baseline,m13_rows[0]); print('verified_073_resource_guard: PASS',flush=True)
    # Conservative disk estimate for local JSONL + SQLite indexes/temp; no data truncation.
    disk_est=4*2**30+1200*baseline['d_u']+3000*(baseline['d_add_rows']+baseline['d_purchase_rows'])+strict.stat().st_size
    require(shutil.disk_usage(run).free>=disk_est,'local_disk_guard_stop'); print('local_disk_guard: PASS',flush=True)
    def execute(label,sql):
        sf=run/(label+'.sql'); sf.write_text(sql,encoding='utf-8'); out=run/(label+'.jsonl'); err=run/(label+'.stderr.txt'); print(label+': RUN',flush=True)
        try:
            with sf.open('rb') as si,out.open('wb') as so,err.open('wb') as se: proc=subprocess.run(syn.CLIENT,stdin=si,stdout=so,stderr=se,cwd=ROOT,timeout=330)
        except subprocess.TimeoutExpired: raise prev.Failure(label+'_timeout')
        require(proc.returncode==0,label+'_sql_exit_'+str(proc.returncode)); print(label+': SQL_OK',flush=True); return out
    meta=(ROOT/'sql/metrics/07_source_metadata.sql').read_text(encoding='utf-8-sig'); before=prev.source_meta(list(rows(execute('source_before',meta))))
    require(all(before==prev.source_meta(prev.tsv(d/'source_metadata.tsv')) for d in (base,old,m14,a73)),'source_reconciliation'); print('source_reconciliation_06_071_072_073: PASS',flush=True)
    keys=(SQL/'00_exact_keys.sql').read_text(encoding='utf-8-sig')
    for fact in ('browsing','search','products'):
        rr=list(rows(execute('exact_keys_'+fact,keys.replace('/*__SOURCE__*/','SELECT source_file_version,source_row_number FROM analytics.stg_'+fact)))); require(len(rr)==1,'key_check_row_count'); r=rr[0]
        require(r['source_rows']>0 and r['source_rows']==r['unique_keys'] and r['duplicate_key_groups']==r['invalid_keys']==0,'exact_keys_'+fact); print('exact_keys_'+fact+': PASS',flush=True)
    sessions=execute('session_input',session_input()); weak=execute('inclusive_diagnostic_links',inclusive_sql())
    # SQLite temporary files and all real outputs stay under ignored run folder.
    for k in ('SQLITE_TMPDIR','TMP','TEMP','TMPDIR'): os.environ[k]=str(run)
    dbpath=run/'m15_local.sqlite3'; print('local_sqlite_load: RUN',flush=True)
    db=connection(dbpath)
    try:
        load_db(db,rows(sessions),rows(strict),rows(weak)); print('local_sqlite_load: PASS',flush=True)
        t=calculate(db); print('local_sqlite_aggregation: PASS',flush=True)
        c,p,co,se=independent(db,rows(control),rows(strict),rows(weak)); compare_counts(t,c)
        require(all(p[k]==baseline[k] for k in BASE),'stage06_population')
        require([co[i] for i in range(1,5)]==[r['sessions_count'] for r in m13_rows] and [se[i] for i in range(1,5)]==[r['sessions_count'] for r in m14_rows],'prior_funnel_reconciliation')
        require(t['d_e']==m13_rows[0]['d_e'] and t['n2']==m13_rows[0]['d_h_matched_click'] and all(t[k]==m13_rows[0][k] for k in ('d_h_known_empty','d_h_unknown')),'eligible_and_click_population')
        stats=json.loads((a73/'attribution_diagnostics.json').read_text(encoding='utf-8-sig'))
        for k,v in [('d_attributed_add','status_add_attributed'),('d_attributed_purchase','status_purchase_attributed'),('d_ambiguous_rows','status_ambiguous_query_tie'),('d_no_eligible_rows','status_no_eligible_query')]: require(t[k]==stats.get(v,0),'stage073_status_reconciliation')
        require(t['d_bad_action_sessions']==0 and t['d_attributed_add']+t['d_attributed_purchase']+t['d_ambiguous_rows']+t['d_no_eligible_rows']==t['d_add_rows']+t['d_purchase_rows'],'action_status_partition')
        f,m=outputs(t); ns=[r['sessions_count'] for r in f]
        require(ns==sorted(ns,reverse=True) and all(r['numerator']<=r['denominator'] for r in m),'metric_bounds')
        print('independent_full_session_flags_and_reconciliation: PASS',flush=True)
        require(calculate(db)==t,'local_sql_repeat'); c2,_,_,_=independent(db,rows(control),rows(strict),rows(weak)); compare_counts(t,c2); print('production_repeat: PASS',flush=True)
    finally: db.close()
    # SQLite is an intermediate, no need to retain duplicate action links after checks.
    dbpath.unlink()
    after=prev.source_meta(list(rows(execute('source_after',meta)))); require(before==after and cb==fingerprint(code) and ib==fingerprint(inputs),'source_code_or_input_changed'); print('source_code_and_inputs_unchanged: PASS',flush=True)
    prev.save_tsv(run/'funnel_m15.tsv',f); prev.save_tsv(run/'attribution_metrics.tsv',m); prev.save_tsv(run/'source_metadata.tsv',after); prev.save_json(run/'m15_diagnostics.json',t)
    prev.save_json(run/'manifest.json',dict(methodology_version='1.0',checks='PASS',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),aggregation_engine='SQLite '+sqlite3.sqlite_version,inputs_sha256=ib,code_sha256=cb,outputs_sha256={f.name:sha(f) for f in sorted(run.iterdir()) if f.is_file()}))
    print('funnel_074_production: PASS',flush=True)

if __name__=='__main__':
    try: main()
    except prev.Failure as e: print('funnel_074_production: FAIL ('+str(e)+'); do not use partial outputs',file=sys.stderr); sys.exit(1)
    except Exception as e: print('funnel_074_production: FAIL ('+type(e).__name__+'); do not use partial outputs',file=sys.stderr); sys.exit(1)
