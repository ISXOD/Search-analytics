"""Render read-only M11 SQL; validate synthetic reference independently in Python."""
import argparse
import hashlib
import json
import re
from collections import defaultdict, Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def lit(s):
    return "'" + s.replace('\\', '\\\\').replace("'", "\\'") + "'"

def sid(s):
    return hashlib.sha256(s.encode()).hexdigest()

def row(s, t, valid=1):
    return (sid(s), t, valid)

def source(rows):
    if not rows:
        return "SELECT '' AS session_id_hash, CAST(NULL AS Nullable(Int64)) AS event_epoch_ms, toUInt8(0) AS timestamp_valid WHERE 0"
    vals = [f"tuple({lit(s)}, CAST({t if t is not None else 'NULL'} AS Nullable(Int64)), toUInt8({v}))" for s,t,v in rows]
    return ('SELECT tupleElement(x,1) AS session_id_hash, tupleElement(x,2) AS event_epoch_ms, '
            'tupleElement(x,3) AS timestamp_valid FROM (SELECT arrayJoin([' + ',\n'.join(vals) + ']) AS x) AS input_rows')

def expected(b_rows,q_rows):
    groups = []
    for rows in (b_rows,q_rows):
        g = defaultdict(list)
        for s,t,v in rows:
            if re.fullmatch('[0-9a-fA-F]{64}',s):
                g[s].append((t,v))
        groups.append(g)
    b,q = groups
    B,S = set(b),set(q)
    H = B & S
    classes = {}
    for s in H:
        if any(v != 1 or t is None for t,v in b[s]+q[s]):
            classes[s] = 'invalid_time'
        else:
            bm,qm = max(t for t,v in b[s]), max(t for t,v in q[s])
            classes[s] = 'terminal' if qm>bm else 'nonterminal' if qm<bm else 'tie'
    c=Counter(classes.values()); eligible=c['terminal']+c['nonterminal']
    out={}
    def put(k,n,d=None,u='sessions'):
        out[k]=(n,d,float(n) if d is None else 100*n/d if d else None,u)
    put('M11',c['terminal'],eligible,'percent')
    for k,n in [('U',len(B|S)),('B',len(B)),('S',len(S)),('H',len(H)),('H_TERMINAL',c['terminal']),('H_NONTERMINAL',c['nonterminal']),('H_TIE',c['tie']),('H_INVALID_TIME',c['invalid_time']),('H_ELIGIBLE',eligible)]:
        put('D_'+k,n)
    put('D_B_ROWS',sum(map(len,b.values())),u='rows')
    put('D_Q',sum(map(len,q.values())),u='queries')
    put('D_H_ELIGIBLE_COVERAGE',eligible,len(H),'percent')
    assert sum(c.values())==len(H)
    return out,classes

def eq(col,v,fp=False):
    if v is None: return f'isNull({col})'
    return f'ifNull(abs({col}-{v!r})<=1e-9,0)' if fp else f'ifNull({col}={v},0)'

def assertion(name,ex):
    good=' OR\n'.join('('+' AND '.join([f'record_id={lit(k)}',eq('numerator',n),eq('denominator',d),eq('value',v,True),f'unit={lit(u)}'])+')' for k,(n,d,v,u) in ex.items())
    return (f'SELECT {lit(name)} AS test_case, count() AS result_rows_count, uniqExact(record_id) AS unique_record_ids, '
            f'countIf({good}) AS matching_rows, toUInt8(result_rows_count={len(ex)} AND unique_record_ids={len(ex)} AND matching_rows={len(ex)}) AS all_checks_pass FROM result_rows')

def render(template,b,q,final):
    for marker,value in [('/*__B_SOURCE__*/',b),('/*__Q_SOURCE__*/',q),('/*__FINAL_SELECT__*/',final)]:
        if template.count(marker)!=1: raise ValueError('Template marker mismatch: '+marker)
        template=template.replace(marker,value)
    return template

def main():
    p=argparse.ArgumentParser(); p.add_argument('--mode',choices=['synthetic','production'],required=True); p.add_argument('--output',type=Path,required=True); a=p.parse_args()
    t=(ROOT/'sql/metrics/04_terminal_search.sql').read_text(encoding='utf-8-sig')
    if a.mode=='production':
        cols='SELECT session_id_hash, event_epoch_ms, timestamp_valid FROM analytics.'
        sql=render(t,cols+'stg_browsing',cols+'stg_search','SELECT * FROM result_rows ORDER BY record_type,record_id')
    else:
        f=json.loads((ROOT/'tests/fixtures/metrics_synthetic_fixture.json').read_text(encoding='utf-8-sig'))
        e=json.loads((ROOT/'tests/fixtures/metrics_expected_results.json').read_text(encoding='utf-8-sig'))
        def fixture(key): return [row(r['session_id_hash'],r['event_epoch_ms'],r['timestamp_valid']) for r in f[key]]
        b,q=fixture('stg_browsing'),fixture('stg_search'); ref,cls=expected(b,q)
        if list(ref['M11'][:2])!=e['ratio_components']['M11'] or ref['M11'][3]!=e['ratio_unit']['M11']: raise ValueError('M11 reference mismatch')
        for label,key in [('terminal','terminal_sessions'),('tie','terminal_tie_sessions')]:
            if {s for s,c in cls.items() if c==label}!={sid(s) for s in e[key]}: raise ValueError('Session classification mismatch: '+label)
        cases=[
            ('main_fixture',b,q,(2,8)),
            ('empty_population',[],[],(0,0)),
            ('disjoint_logs',[row('b',10)],[row('q',20)],(0,0)),
            ('all_tied',[row('a',10),row('a',20)],[row('a',20)],(0,0)),
            ('partial_invalid_time',[row('a',10),row('a',None,0),row('b',10),row('c',30)],[row('a',20),row('b',99,0),row('b',20),row('c',20)],(0,1)),
            ('strict_max_and_repeats',[row('a',20),row('a',10),row('a',20),row('b',30),row('c',-2000),row('d',-1)],[row('a',21),row('a',21),row('b',29),row('c',-1000),row('d',0)],(3,4)),
            ('invalid_session_ids',[('bad',10,1),row('a',10)],[('bad',20,1),row('a',20)],(1,1)),
            ('all_invalid_time',[row('a',None,0)],[row('a',None,0)],(0,0)),
        ]
        blocks=[]
        for name,b,q,manual in cases:
            ref,_=expected(b,q)
            if ref['M11'][:2]!=manual: raise ValueError('Edge case reference mismatch: '+name)
            blocks.append(render(t,source(b),source(q),assertion(name,ref)))
        sql='\n\n'.join(blocks)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open('x',encoding='utf-8',newline='\n') as f: f.write(sql+'\n')
    print('Rendered',a.mode,'SQL:',a.output)

if __name__=='__main__': main()
