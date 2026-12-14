"""Stage 07.1 synthetic-only runner. No production fact reads or writes."""
import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT / 'sql/metrics/funnels'
FIX = ROOT / 'tests/fixtures'
HEX = re.compile(r'[0-9a-fA-F]{64}\Z')
KNOWN = {'present', 'explicit_empty'}
B_FIELDS = [('session_id_hash','String'),('source_file_version','String'),('source_row_number','UInt64'),('product_action_value','Nullable(String)'),('product_sku','Nullable(String)'),('event_epoch_ms','Nullable(Int64)'),('timestamp_valid','UInt8')]
Q_FIELDS = [('session_id_hash','String'),('source_file_version','String'),('source_row_number','UInt64'),('event_epoch_ms','Nullable(Int64)'),('timestamp_valid','UInt8'),('clicked_skus_status','String'),('product_skus_status','String'),('clicked_skus','Array(String)'),('product_skus','Array(String)'),('lists_comparable','UInt8')]

def check(ok, label):
    if not ok:
        raise ValueError(label)

def load(name):
    return json.loads((FIX / name).read_text(encoding='utf-8-sig'))

def encode(value, domain):
    if value is None or value in ('bad-id','bad-sku') or HEX.fullmatch(value):
        return value
    return hashlib.sha256((domain + ':' + value).encode()).hexdigest()

def normalize(fixture):
    outputs = []
    for kind, version in [('stg_browsing','b'),('stg_search','a')]:
        rows = []
        for i, original in enumerate(fixture[kind], 1):
            r = dict(original)
            r['session_id_hash'] = encode(r.get('session_id_hash',r['session_id']), 'session')
            r.setdefault('source_file_version', version * 64)
            r.setdefault('source_row_number', i)
            if kind == 'stg_browsing':
                r['product_sku'] = encode(r['product_sku'], 'sku')
            else:
                for field in ('clicked_skus','product_skus'):
                    r[field] = [encode(x,'sku') for x in r[field]]
                r.setdefault('lists_comparable',int(r['clicked_skus_status'] in KNOWN and r['product_skus_status'] in KNOWN))
            rows.append(r)
        outputs.append(rows)
    return tuple(outputs)

def literal(v):
    if v is None: return 'NULL'
    if isinstance(v, str): return "'" + v.replace('\\','\\\\').replace("'","\\'") + "'"
    if isinstance(v, list): return '[' + ','.join(literal(x) for x in v) + ']'
    if isinstance(v, int): return str(v)
    raise TypeError(type(v))

def source(rows, fields):
    def one(r):
        return 'SELECT ' + ', '.join(f'CAST({literal(r[k])} AS {t}) AS {k}' for k,t in fields)
    if not rows:
        dummy = {k: [] if t.startswith('Array') else None if t.startswith('Nullable') else '' if t=='String' else 0 for k,t in fields}
        return one(dummy) + ' WHERE 0'
    return '\nUNION ALL\n'.join(one(r) for r in rows)

def render(b,q,final='SELECT * FROM funnel_output ORDER BY stage'):
    template = (SQL/'01_population_m13.sql').read_text(encoding='utf-8')
    for mark, value in [('/*__B_SOURCE__*/',source(b,B_FIELDS)),('/*__Q_SOURCE__*/',source(q,Q_FIELDS)),('/*__FINAL_SELECT__*/',final)]:
        check(template.count(mark)==1,'template marker mismatch')
        template = template.replace(mark,value)
    return template

def rate(n,d): return 100.0*n/d if d else None

def key(r): return (r['source_file_version'],r['source_row_number'])

def oracle(b,q):
    # Independent set algebra, not the SQL's UNION/GROUP BY algorithm.
    b = [r for r in b if HEX.fullmatch(r['session_id_hash'])]
    q = [r for r in q if HEX.fullmatch(r['session_id_hash'])]
    ids = lambda rows: {r['session_id_hash'] for r in rows}
    B,S = ids(b),ids(q)
    H = B & S
    A = [r for r in b if r['product_action_value']=='add']
    P = [r for r in b if r['product_action_value']=='purchase']
    Kc = {key(r) for r in q if r['clicked_skus_status'] in KNOWN}
    Kr = {key(r) for r in q if r['product_skus_status'] in KNOWN}
    K = Kc & Kr
    C = [r for r in q if key(r) in Kc and r['clicked_skus']]
    I = {key(r):set(r['clicked_skus']) & set(r['product_skus']) if key(r) in K else set() for r in q}
    E = [r for r in q if r['session_id_hash'] in H and key(r) in K and r['timestamp_valid']==1 and r['event_epoch_ms'] is not None]
    n2 = H & ids(C); n3 = n2 & ids(A); n4 = n3 & ids(P)
    empty = {s for s in H if all(r['clicked_skus_status']=='explicit_empty' for r in q if r['session_id_hash']==s)}
    unknown = H - n2 - empty
    counts = dict(d_u=len(B|S),d_b=len(B),d_s=len(S),d_h=len(H),d_b_rows=len(b),d_q=len(q),d_q_h=sum(r['session_id_hash'] in H for r in q),d_add_rows=len(A),d_purchase_rows=len(P),d_ba=len(ids(A)),d_bp=len(ids(P)),d_kc=len(Kc),d_kr=len(Kr),d_k=len(K),d_c_positive=len(C),d_e=len(E),d_i_queries=sum(bool(v) for v in I.values()),d_i_pairs=sum(map(len,I.values())),d_i_pairs_h=sum(len(I[key(r)]) for r in q if r['session_id_hash'] in H),d_h_matched_click=len(H & ids([r for r in q if I[key(r)]])),d_h_known_empty=len(empty),d_h_unknown=len(unknown),d_bad_array_rows=0)
    stages = [len(H),len(n2),len(n3),len(n4)]
    out = []
    for i,n in enumerate(stages):
        prev = stages[max(0,i-1)]
        out.append(dict(counts,record_id='M13',model_id='cooccurrence',scope='snapshot',date_basis='full_session_snapshot',period_start=None,period_end=None,methodology_version='1.0',stage=i+1,sessions_count=n,cumulative_denominator=len(H),step_denominator=prev,cumulative_rate=rate(n,len(H)),step_rate=rate(n,prev),loss_count=prev-n if i else None,loss_rate=rate(prev-n,prev) if i else None,known_empty_rate=rate(len(empty),len(H)),unknown_rate=rate(len(unknown),len(H))))
    return out, I

def command(args, sql=None, timeout=330):
    proc = subprocess.run(args,input=sql,encoding='utf-8',errors='replace',stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,cwd=ROOT)
    if proc.returncode:
        # Do not echo arbitrary stderr from live metadata/environment; no credentials printed.
        if sql is not None and 'system.columns' not in sql and 'SELECT version()' not in sql:
            print(proc.stderr[:3000],file=sys.stderr)  # synthetic SQL only
        raise RuntimeError(f'{args[0]} returned {proc.returncode}')
    return proc.stdout

CLIENT = ['docker','compose','exec','-T','clickhouse','sh','-c','exec clickhouse-client --user=analyst --database=analytics --password="$CLICKHOUSE_PASSWORD" --format=JSONEachRow --max_threads=1 --max_memory_usage=3221225472 --max_execution_time=300 --output_format_json_quote_64bit_integers=0']

def query(sql):
    return [json.loads(line) for line in command(CLIENT,sql).splitlines() if line.strip()]

def environment():
    print(command(['git','log','-1','--oneline']).strip())
    print('git status --short:\n'+(command(['git','status','--short']).strip() or '(clean)'))
    command(['git','check-ignore','data/metrics/funnel_071/probe.tsv'])
    check(not command(['git','ls-files','--','data/metrics/']).strip(),'tracked data/metrics files')
    print('git_data_guard: PASS')
    print(command(['docker','compose','ps','clickhouse']).strip())
    print(command(['docker','stats','--no-stream','--format','{{.MemUsage}}','search-analytics-db']).strip())
    print(command(['docker','compose','exec','-T','clickhouse','df','-h','/var/lib/clickhouse']).strip())
    print('Windows/root filesystem free GiB:',round(__import__('shutil').disk_usage(ROOT).free/2**30,2))
    ver=query('SELECT version() AS v, currentDatabase() AS db, currentUser() AS usr')
    check(ver==[{'v':'26.8.59.11','db':'analytics','usr':'analyst'}],'ClickHouse version/database/user mismatch')
    cols=query("SELECT table,name,type FROM system.columns WHERE database='analytics' AND table IN ('stg_browsing','stg_search','stg_products')")
    found={(r['table'],r['name']):r['type'] for r in cols}
    for table,fields in [('stg_browsing',B_FIELDS),('stg_search',Q_FIELDS),('stg_products',[('source_file_version','String'),('source_row_number','UInt64'),('product_sku_hash','String')])]:
        for field,typ in fields:
            actual=found.get((table,field))
            allowed={typ,'Bool'} if field in ('timestamp_valid','lists_comparable') else {typ}
            check(actual in allowed,f'schema mismatch: {table}.{field}: {actual}, expected {allowed}')
    print('environment_and_required_schema: PASS')

def compare(actual,expected,label):
    check(len(actual)==len(expected),label+': row count')
    for a,e in zip(actual,expected):
        check(a.keys()==e.keys(),label+': output columns')
        for k,v in e.items():
            x=a[k]
            ok=(x is not None and math.isfinite(float(x)) and abs(float(x)-v)<=1e-9) if isinstance(v,float) else (x==v)
            check(ok,f'{label}: {k}: {x!r} != {v!r}')

def run():
    parser=argparse.ArgumentParser(); parser.add_argument('--reference-only',action='store_true'); args=parser.parse_args()
    b,q=normalize(load('metrics_synthetic_fixture.json'))
    e=load('metrics_expected_results.json')
    eb,eq=normalize(load('funnel_071_edges.json'))
    edges=load('funnel_071_edges.json')
    base,base_i=oracle(b,q); edge,_=oracle(eb,eq)
    check([x['sessions_count'] for x in base]==e['funnels']['M13'],'base M13 reference mismatch')
    for field,v in [('d_u',e['session_counts']['union']),('d_b',e['session_counts']['browsing']),('d_s',e['session_counts']['search']),('d_h',e['session_counts']['both']),('d_q',e['ratio_components']['M02'][0]),('d_add_rows',e['ratio_components']['M26'][1]),('d_purchase_rows',e['ratio_components']['M23'][1]),('d_e',e['ratio_components']['M25'][1]),('d_h_known_empty',len(e['known_empty_click_sessions_in_both'])),('d_h_unknown',len(e['unknown_click_sessions_in_both']))]:
        check(base[0][field]==v,'base reference '+field)
    check([x['sessions_count'] for x in edge]==edges['expected_m13'],'edge M13 reference mismatch')
    for field in ('h_known_empty','h_unknown','e','h_matched_click'):
        check(edge[0]['d_'+field]==edges['expected_'+field],'edge reference '+field)
    scenarios=[('base',b,q),('edges',eb,eq),('empty',[],[]),('disjoint',b,[]),('query_only',[],q),('no_click',[r for r in eb if r['id']=='EB6'],[dict(r,clicked_skus_status='explicit_empty',clicked_skus=[]) for r in eq if r['id']=='EQ6']),('no_add',[r for r in eb if r['id']=='EB10'],[r for r in eq if r['id']=='EQ9']),('no_purchase',[r for r in eb if r['id']=='EB7'],[r for r in eq if r['id']=='EQ7'])]
    print('python_fixture_reference: PASS')
    if args.reference_only: return
    environment()
    key_template=(SQL/'00_exact_keys.sql').read_text(encoding='utf-8')
    for name,rows,fields in [('browsing',b,B_FIELDS),('search',q,Q_FIELDS),('duplicate_browsing',b+[b[0]],B_FIELDS),('duplicate_search',q+[q[0]],Q_FIELDS)]:
        r=query(key_template.replace('/*__SOURCE__*/',source(rows,fields)))[0]
        expected_duplicate=int(name.startswith('duplicate'))
        check(r['duplicate_key_groups']==expected_duplicate and r['invalid_keys']==0 and r['source_rows']==len(rows) and r['unique_keys']==len(rows)-expected_duplicate,'exact key guard '+name)
    print('synthetic_exact_keys_including_negative: PASS')
    for name,bs,qs in scenarios:
        expected,_=oracle(bs,qs)
        compare(query(render(bs,qs)),expected,name)
        print(f'{name}: PASS (4 stage rows, all components)')
    for name,bs,qs in [('base',b,q),('edges',eb,eq)]:
        _,mapping=oracle(bs,qs)
        actual=query(render(bs,qs,'SELECT source_file_version,source_row_number,arraySort(matched_skus) AS matched_skus FROM q_flags ORDER BY source_file_version,source_row_number'))
        expected=[dict(source_file_version=k[0],source_row_number=k[1],matched_skus=sorted(v)) for k,v in sorted(mapping.items())]
        compare(actual,expected,name+' I(q)')
    print('query_sku_exact_sets: PASS')
    for name,bs,qs in [('base',b,q),('edges',eb,eq)]:
        valid_b=[r for r in bs if HEX.fullmatch(r['session_id_hash'])]
        valid_q=[r for r in qs if HEX.fullmatch(r['session_id_hash'])]
        h={r['session_id_hash'] for r in valid_b} & {r['session_id_hash'] for r in valid_q}
        eligible=[r for r in valid_q if r['session_id_hash'] in h and r['clicked_skus_status'] in KNOWN and r['product_skus_status'] in KNOWN and r['timestamp_valid']==1 and r['event_epoch_ms'] is not None]
        expected=[dict(source_file_version=key(r)[0],source_row_number=key(r)[1]) for r in sorted(eligible,key=key)]
        compare(query(render(bs,qs,'SELECT source_file_version,source_row_number FROM eligible_queries ORDER BY source_file_version,source_row_number')),expected,name+' E keys')
        actions=[r for r in valid_b if r['product_action_value'] in ('add','purchase')]
        expected=[dict(source_file_version=key(r)[0],source_row_number=key(r)[1],product_action_value=r['product_action_value'],sku_valid=int(bool(r['product_sku'] and HEX.fullmatch(r['product_sku']))),time_valid=int(r['timestamp_valid']==1 and r['event_epoch_ms'] is not None)) for r in sorted(actions,key=key)]
        compare(query(render(bs,qs,'SELECT source_file_version,source_row_number,product_action_value,toUInt8(sku_valid) AS sku_valid,toUInt8(time_valid) AS time_valid FROM actions ORDER BY source_file_version,source_row_number')),expected,name+' action keys')
        _,mapping=oracle(bs,qs)
        expected=[dict(source_file_version=key(r)[0],source_row_number=key(r)[1],sku=sku) for r in sorted(valid_q,key=key) if r['session_id_hash'] in h for sku in sorted(mapping[key(r)])]
        compare(query(render(bs,qs,'SELECT source_file_version,source_row_number,sku FROM query_sku ORDER BY source_file_version,source_row_number,sku')),expected,name+' query SKU pairs')
    print('eligible_query_action_and_pair_keys: PASS')
    # Explicit quality-gate negative: inconsistent known status with empty array.
    bad=[dict(q[0],clicked_skus=[])] + q[1:]
    check(all(r['d_bad_array_rows']==1 for r in query(render(b,bad))),'bad array diagnostic not raised')
    print('array_quality_negative: PASS (one flagged row; reject in production validator)')
    compare(query(render(b,q)),base,'repeat base')
    print('synthetic_repeat: PASS')
    print('funnel_071_synthetic: PASS; production: NOT_RUN')

if __name__=='__main__':
    try: run()
    except Exception as exc:
        print(f'funnel_071: FAIL ({exc})',file=sys.stderr)
        sys.exit(1)
