"""Local-only production Last-touch. Streaming, independent per-session bisect control."""
import argparse
from bisect import bisect_left, bisect_right
from collections import defaultdict, Counter
import datetime as dt
import hashlib
from itertools import groupby, zip_longest
import json
from pathlib import Path
import shutil
import subprocess
import sys
import uuid
import run_funnel_071_synthetic as syn
import run_funnel_071_production as prev
import run_funnel_072_production as m14prod
import run_funnel_073_synthetic as ref

ROOT, SQL, METRICS = prev.ROOT, prev.SQL, prev.METRICS
require = prev.require
CONTROL='09_attribution_control_stream.sql'
RESOURCE='08_attribution_resource_preflight.sql'
MAIN='07_attribution_last_touch.sql'
FINAL='SELECT * FROM attribution_output ORDER BY session_id_hash,action_source_file_version,action_source_row_number'
SID=lambda r:r['session_id_hash']
AK=lambda r:(SID(r),r['action_source_file_version'],r['action_source_row_number'])
KEY=syn.key
MAX_ROWS=100000
MAX_ENTRIES=500000
MAX_PARTITION=200000
MAX_STREAM=20000000


def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()


def rows(path):
    with path.open(encoding='utf-8-sig') as f:
        for line in f:
            if line.strip(): yield json.loads(line)


def render(name,b=None,q=None,final=None):
    return m14prod.render(name,b,q,final)


def valid_time(r): return r['timestamp_valid']==1 and r['event_epoch_ms'] is not None

def sku_valid(s): return isinstance(s,str) and bool(syn.HEX.fullmatch(s))


def arrays(r):
    c,rp=r['clicked_skus_status'],r['product_skus_status']
    cs,rs=r['clicked_skus'],r['product_skus']
    require(c in syn.KNOWN|{'missing','invalid'} and rp in syn.KNOWN|{'missing','invalid'},'array_status')
    require((c=='present')==bool(cs) and (rp=='present')==bool(rs),'array_status_content')
    require(r['lists_comparable']==int(c in syn.KNOWN and rp in syn.KNOWN),'array_comparability')
    require(all(sku_valid(x) for x in cs) and all(sku_valid(x) for x in rs),'array_sku_format')
    return c in syn.KNOWN,rp in syn.KNOWN,set(cs),set(rs)


def session_control(group,stats):
    """Independent index over unique query keys by SKU, not SQL temporal groups."""
    actions=[]; pairs=defaultdict(list); qn=unknown=positive=outside=entries=ip=vp=0
    for r in group:
        require(sku_valid(SID(r)),'control_invalid_session_id')
        if r['record_kind']=='action':
            require(r['product_action_value'] in ('add','purchase'),'control_action_type')
            actions.append(r); stats[r['product_action_value']]+=1
        elif r['record_kind']=='query':
            qn+=1; kc,kr,cs,rs=arrays(r); entries+=len(r['clicked_skus'])+len(r['product_skus'])
            unknown+=not(kc and kr); positive+=bool(kc and cs)
            matched=cs & rs if kc and kr else set()
            outside+=bool(kc and cs and kr and not matched); ip+=len(matched)
            if valid_time(r):
                vp+=len(matched)
                for sku in matched: pairs[sku].append((r['event_epoch_ms'],*KEY(r)))
        else: raise prev.Failure('control_record_kind')
        require(qn+len(actions)<=MAX_ROWS and entries<=MAX_ENTRIES,'control_session_resource_guard')
    stats['query_rows']+=qn; stats['all_query_sku_pairs']+=ip; stats['valid_query_sku_pairs']+=vp; stats['array_entries']+=entries
    stats['max_control_session_rows']=max(stats['max_control_session_rows'],qn+len(actions))
    stats['max_session_array_entries']=max(stats['max_session_array_entries'],entries)
    stats['max_window_partition_upper']=max(stats['max_window_partition_upper'],len(actions)+vp)
    stats['window_stream_rows_upper']+=len(actions)+vp
    stats['candidate_pairs_upper']+=len(actions)*vp
    index={}
    for sku, seq in pairs.items():
        seq.sort(); index[sku]=([x[0] for x in seq],seq)
    for a in sorted(actions,key=KEY):
        sku=a['product_sku']; tm=a['event_epoch_ms']; vt=valid_time(a); vs=sku_valid(sku)
        times,seq=index.get(sku,([],[])) if vt and vs else ([],[])
        n=bisect_left(times,tm) if times else 0
        equal=bisect_right(times,tm)-n if times else 0
        tie=n-bisect_left(times,times[n-1],0,n) if n else 0
        win=seq[n-1] if tie==1 else None
        result=dict(action_source_file_version=KEY(a)[0],action_source_row_number=KEY(a)[1],
            action_type=a['product_action_value'],session_id_hash=SID(a),product_sku=sku,action_epoch_ms=tm,
            model_id='last_touch',window_minutes=None,methodology_version='1.0',candidate_count=n,extreme_tie_count=tie,
            attribution_status='attributed' if win else 'ambiguous_query_tie' if tie else 'no_eligible_query',
            selected_query_source_file_version=win[1] if win else None,selected_query_source_row_number=win[2] if win else None,
            selected_query_epoch_ms=win[0] if win else None,invalid_action_time=int(not vt),invalid_action_sku=int(not vs),
            missing_action_sku=int(not sku),no_registered_search=int(qn==0),has_unknown_lists=int(unknown>0),
            only_outside_result_clicks=int(positive>0 and positive==outside),has_equal_time_query=int(equal>0),
            no_strict_predecessor=int(bool(times) and n==0),equal_time_query_count=equal,matching_query_count_any_time=len(times))
        stats['status_'+result['attribution_status']]+=1
        stats['status_'+result['action_type']+'_'+result['attribution_status']]+=1
        stats['candidate_count_sum']+=n
        for k,v in result.items():
            if k.startswith(('invalid_action_','missing_action_','no_registered_','has_unknown_','only_outside_','has_equal_','no_strict_')): stats[k]+=v
        yield result


def expected_stream(records,stats):
    last=None
    for sid,group in groupby(records,key=SID):
        require(last is None or sid>last,'control_session_order'); last=sid
        yield from session_control(group,stats)


def compare_stream(actual,expected):
    sentinel=object(); last=None; count=0
    for a,e in zip_longest(actual,expected,fillvalue=sentinel):
        require(a is not sentinel and e is not sentinel,'action_output_row_count')
        require(set(a)==set(e) and all(type(a[k]) is type(v) and a[k]==v for k,v in e.items()),'exact_attribution_row_mismatch')
        k=AK(a); require(last is None or k>last,'action_output_key_order_or_duplicate'); last=k; count+=1
    return count


def resource_check(r,baseline,m13):
    # UInt128 may be JSON-quoted; retain exact integer arithmetic.
    for k in r:
        if isinstance(r[k],str) and r[k].isascii() and r[k].isdigit(): r[k]=int(r[k])
        require(type(r[k]) is int and r[k]>=0,'resource_integer')
    for k,d in [('add_rows','d_add_rows'),('purchase_rows','d_purchase_rows'),('query_rows','d_q')]: require(r[k]==baseline[d],'resource_stage06_'+k)
    require(r['all_query_sku_pairs']==m13['d_i_pairs'] and r['bad_array_rows']==0,'query_pair_and_array_reconciliation')
    require(r['valid_query_sku_pairs']<=r['all_query_sku_pairs']<=r['array_entries'],'pair_subset')
    require(r['window_stream_rows_upper']==r['add_rows']+r['purchase_rows']+r['valid_query_sku_pairs'],'stream_cardinality')
    require(r['max_control_session_rows']<=MAX_ROWS and r['max_session_array_entries']<=MAX_ENTRIES and r['max_window_partition_upper']<=MAX_PARTITION and r['window_stream_rows_upper']<=MAX_STREAM,'resource_guard_stop')


def expected_resource(stats):
    return dict(add_rows=stats['add'],purchase_rows=stats['purchase'],query_rows=stats['query_rows'],
        all_query_sku_pairs=stats['all_query_sku_pairs'],valid_query_sku_pairs=stats['valid_query_sku_pairs'],array_entries=stats['array_entries'],bad_array_rows=0,
        **{k:stats[k] for k in ('max_control_session_rows','max_session_array_entries','max_window_partition_upper','window_stream_rows_upper','candidate_pairs_upper')})


def synthetic_controls(reference_only=False):
    b,q=syn.normalize(syn.load('metrics_synthetic_fixture.json')); eb,eq=syn.normalize(syn.load('funnel_073_edges.json'))
    b71,q71=syn.normalize(syn.load('funnel_071_edges.json')); b72,q72=syn.normalize(syn.load('funnel_072_edges.json'))
    for bs,qs in [(b,q),(b71,q71),(b72,q72),(eb,eq),([],[]),(eb,[]),([],eq)]:
        stream=sorted([dict(r,record_kind='action') for r in bs if syn.HEX.fullmatch(SID(r)) and r['product_action_value'] in ('add','purchase')]+[dict(r,record_kind='query') for r in qs if syn.HEX.fullmatch(SID(r))],key=SID)
        stats=Counter(); oracle=sorted(ref.oracle(bs,qs),key=AK)
        compare_stream(oracle,expected_stream(stream,stats))
        base,_=syn.oracle(bs,qs); r=expected_resource(stats); resource_check(r,base[0],base[0])
        if not reference_only:
            rs=syn.query(render(RESOURCE,bs,qs)); require(len(rs)==1,'resource_synthetic_rows'); resource_check(rs[0],base[0],base[0]); require(rs[0]==r,'resource_synthetic_exact')
            stream=syn.query(render(CONTROL,bs,qs)); stats2=Counter(); compare_stream(oracle,expected_stream(stream,stats2)); require(stats2==stats,'control_synthetic_counts')
    # Negative comparator: a changed winner count and a missing row must be rejected.
    oracle=sorted(ref.oracle(b,q),key=AK)
    for bad in ([dict(oracle[0],candidate_count=oracle[0]['candidate_count']+1)]+oracle[1:],oracle[:-1]):
        try: compare_stream(bad,oracle)
        except prev.Failure: pass
        else: raise prev.Failure('negative_control_not_rejected')
    print('attribution_independent_python_reference: PASS',flush=True)
    if not reference_only: print('attribution_control_and_resource_sql_synthetic: PASS',flush=True)


def main():
    p=argparse.ArgumentParser(); p.add_argument('--base-final',type=Path); p.add_argument('--m13-run',type=Path); p.add_argument('--m14-run',type=Path); p.add_argument('--approve-production',action='store_true'); p.add_argument('--reference-only',action='store_true'); a=p.parse_args()
    if a.reference_only: synthetic_controls(True); return
    require(a.approve_production and all((a.base_final,a.m13_run,a.m14_run)),'approval_and_paths_required')
    base,old,m14=(x.resolve() for x in (a.base_final,a.m13_run,a.m14_run))
    for path,prefix in [(base,'final_'),(old,'funnel_071_'),(m14,'funnel_072_')]: require(path.is_dir() and path.parent==METRICS.resolve() and path.name.startswith(prefix),'input_directory')
    require(subprocess.run([sys.executable,str(ROOT/'scripts/run_funnel_073_synthetic.py')],cwd=ROOT).returncode==0,'synthetic_gate'); synthetic_controls()
    run=METRICS/('funnel_073_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); require(subprocess.run(['git','check-ignore','-q',(run.relative_to(ROOT)/'probe.tsv').as_posix()],cwd=ROOT).returncode==0,'ignore_guard'); run.mkdir(parents=True,exist_ok=False)
    # Check actual output suffixes, not only the generic ignore probe.
    for suffix in ('jsonl','json','sql','txt','tsv'): require(subprocess.run(['git','check-ignore','-q',(run.relative_to(ROOT)/('probe.'+suffix)).as_posix()],cwd=ROOT).returncode==0,'ignore_guard_'+suffix)
    print('local_run_directory:',run.relative_to(ROOT),flush=True)
    inputs=[base/'snapshot.tsv',base/'source_metadata.tsv',old/'manifest.json',old/'population_m13.jsonl',old/'source_metadata.tsv',m14/'manifest.json',m14/'sequential_m14.jsonl',m14/'source_metadata.tsv']
    code=[Path(__file__),Path(syn.__file__),Path(ref.__file__),Path(prev.__file__),Path(m14prod.__file__),ROOT/'scripts/run_funnel_072_synthetic.py',SQL/'00_exact_keys.sql',SQL/MAIN,SQL/CONTROL,SQL/RESOURCE,ROOT/'sql/metrics/07_source_metadata.sql',ROOT/'docs/metrics_spec.md',*[syn.FIX/n for n in ('metrics_synthetic_fixture.json','metrics_expected_results.json','funnel_071_edges.json','funnel_072_edges.json','funnel_073_edges.json')]]
    rel=lambda f:f.resolve().relative_to(ROOT).as_posix()
    fingerprint=lambda paths:{rel(f):sha(f) for f in paths}
    cb,ib=fingerprint(code),fingerprint(inputs)
    for folder,files in [(old,inputs[3:5]),(m14,inputs[6:8])]:
        man=json.loads((folder/'manifest.json').read_text(encoding='utf-8-sig'))
        require(man['checks']=='PASS' and man['methodology_version']=='1.0','prior_manifest_status')
        for f in files: require(man['outputs_sha256'].get(f.name)==sha(f),'prior_output_hash')
        prior_inputs={k.replace('\\','/'):v for k,v in man['inputs_sha256'].items()}
        for f in inputs[:2]: require(prior_inputs.get(rel(f))==sha(f),'base_input_hash')
        if folder==m14:
            for f in inputs[2:5]: require(prior_inputs.get(rel(f))==sha(f),'m14_m13_input_hash')
    print('prior_manifest_inputs: PASS',flush=True)
    baseline=prev.baseline_counts(base/'snapshot.tsv'); m13_rows=list(rows(old/'population_m13.jsonl')); m14_rows=list(rows(m14/'sequential_m14.jsonl'))
    require(len(m13_rows)==len(m14_rows)==4 and all(all(x[k]==v for k,v in baseline.items()) for x in m13_rows+m14_rows),'prior_population_reconciliation')
    def execute(label,sql):
        sqlfile=run/(label+'.sql'); sqlfile.write_text(sql,encoding='utf-8'); out=run/(label+'.jsonl'); err=run/(label+'.stderr.txt'); print(label+': RUN',flush=True)
        # File-backed stdin/stdout/stderr, no large PIPE result or real stderr in console.
        try:
            with sqlfile.open('rb') as si,out.open('wb') as so,err.open('wb') as se:
                proc=subprocess.run(syn.CLIENT,stdin=si,stdout=so,stderr=se,cwd=ROOT,timeout=330)
        except subprocess.TimeoutExpired: raise prev.Failure(label+'_timeout')
        require(proc.returncode==0,label+'_sql_exit_'+str(proc.returncode)); print(label+': SQL_OK',flush=True); return out
    def single(label,sql):
        rr=list(rows(execute(label,sql))); require(len(rr)==1,label+'_row_count'); return rr[0]
    meta=(ROOT/'sql/metrics/07_source_metadata.sql').read_text(encoding='utf-8-sig'); before=prev.source_meta(list(rows(execute('source_before',meta))))
    require(all(before==prev.source_meta(prev.tsv(d/'source_metadata.tsv')) for d in (base,old,m14)),'source_reconciliation'); print('source_reconciliation_06_071_072: PASS',flush=True)
    keys=(SQL/'00_exact_keys.sql').read_text(encoding='utf-8-sig')
    for fact in ('browsing','search','products'):
        r=single('exact_keys_'+fact,keys.replace('/*__SOURCE__*/','SELECT source_file_version,source_row_number FROM analytics.stg_'+fact)); require(r['source_rows']>0 and r['unique_keys']==r['source_rows'] and r['duplicate_key_groups']==0 and r['invalid_keys']==0,'exact_keys_'+fact); print('exact_keys_'+fact+': PASS',flush=True)
    r=single('attribution_resource_preflight',render(RESOURCE)); resource_check(r,baseline,m13_rows[0])
    # Estimate uncompressed local outputs, not a CH memory guarantee. Extra 2 GiB safety margin.
    disk_est=2*1024**3+80*r['array_entries']+1000*r['query_rows']+5000*(r['add_rows']+r['purchase_rows'])
    require(shutil.disk_usage(run).free>=disk_est,'local_disk_guard_stop'); print('attribution_resource_and_disk_guard: PASS',flush=True)
    main_sql=render(MAIN,final=FINAL); actual=execute('attribution_last_touch',main_sql); control=execute('attribution_control_stream',render(CONTROL))
    stats=Counter(); n=compare_stream(rows(actual),expected_stream(rows(control),stats)); require(n==baseline['d_add_rows']+baseline['d_purchase_rows'],'action_population_reconciliation')
    require(expected_resource(stats)==r,'independent_resource_reconciliation')
    require(sum(stats['status_'+s] for s in ('attributed','ambiguous_query_tie','no_eligible_query'))==n and stats['candidate_count_sum']<=r['candidate_pairs_upper'],'status_partition_and_candidate_bound')
    print('independent_full_action_rows_and_reconciliation: PASS',flush=True)
    repeat=execute('attribution_last_touch_repeat',main_sql); require(sha(actual)==sha(repeat),'production_repeat_mismatch'); print('production_repeat: PASS',flush=True)
    after=prev.source_meta(list(rows(execute('source_after',meta)))); require(before==after and cb==fingerprint(code) and ib==fingerprint(inputs),'source_code_or_input_changed'); print('source_code_and_inputs_unchanged: PASS',flush=True)
    prev.save_tsv(run/'source_metadata.tsv',after); prev.save_json(run/'attribution_diagnostics.json',dict(stats)); prev.save_json(run/'manifest.json',dict(methodology_version='1.0',checks='PASS',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=ib,code_sha256=cb,outputs_sha256={f.name:sha(f) for f in sorted(run.iterdir()) if f.is_file()}))
    print('funnel_073_production: PASS',flush=True)

if __name__=='__main__':
    try: main()
    except prev.Failure as e: print('funnel_073_production: FAIL ('+str(e)+'); do not use partial outputs',file=sys.stderr); sys.exit(1)
    except Exception as e: print('funnel_073_production: FAIL ('+type(e).__name__+'); do not use partial outputs',file=sys.stderr); sys.exit(1)
