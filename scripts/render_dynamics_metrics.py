"""Render Stage 06.5 SQL and independent Python reference assertions (stdlib)."""
import argparse
import json
import re
from collections import defaultdict
from datetime import datetime, timezone, timedelta, date
from pathlib import Path
import render_session_metrics as sm
import render_query_metrics as qm
import render_terminal_metrics as tm

ROOT = Path(__file__).resolve().parents[1]
TIME = ('event_epoch_ms','timestamp_valid')
BCOLS = ('session_id_hash','product_action_value')+TIME
SCOLS = ('session_id_hash',)+TIME
QCOLS = qm.COLS+TIME
M08COLS = ('m08_search_numerator','m08_search_denominator','m08_nonsearch_numerator','m08_nonsearch_denominator')

def sqlval(c,v):
    if c in ('clicked_skus','product_skus'):
        return 'CAST(['+','.join(map(sm.lit,v))+'] AS Array(String))'
    if c=='product_action_value': return 'CAST('+('NULL' if v is None else sm.lit(v))+' AS Nullable(String))'
    if c=='event_epoch_ms': return f"CAST({v if v is not None else 'NULL'} AS Nullable(Int64))"
    if c=='has_click_outside_results': return f"CAST({v if v is not None else 'NULL'} AS Nullable(UInt8))"
    if c in ('timestamp_valid','lists_comparable'): return f'toUInt8({v})'
    return sm.lit(v)

def source(rows,cols):
    if not rows:
        defaults={'clicked_skus':[],'product_skus':[],'event_epoch_ms':None,'product_action_value':None,'has_click_outside_results':None,'timestamp_valid':0,'lists_comparable':0}
        return 'SELECT '+', '.join(sqlval(c,defaults.get(c,''))+' AS '+c for c in cols)+' WHERE 0'
    vals=['tuple('+','.join(sqlval(c,r[c]) for c in cols)+')' for r in rows]
    return 'SELECT '+', '.join(f'tupleElement(x,{i}) AS {c}' for i,c in enumerate(cols,1))+' FROM (SELECT arrayJoin(['+',\n'.join(vals)+']) AS x) AS input_rows'

def good_id(r): return bool(re.fullmatch('[0-9a-fA-F]{64}',r['session_id_hash']))
def good_time(r): return r['timestamp_valid']==1 and r['event_epoch_ms'] is not None

def day(ms): return (datetime(1970,1,1,tzinfo=timezone.utc)+timedelta(milliseconds=ms)).date() if ms is not None else None

def periods(d): return [('day',d),('week',d-timedelta(days=d.weekday()) if d is not None else None)]

def session_expected(b,q):
    B={r['session_id_hash'] for r in b}; S={r['session_id_hash'] for r in q}; H=B&S; N=B-S
    BA={r['session_id_hash'] for r in b if r['product_action_value']=='add'}
    BP={r['session_id_hash'] for r in b if r['product_action_value']=='purchase'}
    ex=sm.case_expected(len(B|S),len(B),len(S),len(H),len(N),len(S-B),len(q),len(b),len(BA),len(BP),sum(r['product_action_value']=='add' for r in b),sum(r['product_action_value']=='purchase' for r in b),len(BP&H),len(BP&N))
    tex,_=tm.expected(*[[(r['session_id_hash'],r['event_epoch_ms'],r['timestamp_valid']) for r in rows] for rows in (b,q)])
    for k,v in tex.items():
        if k in ex and ex[k]!=v: raise ValueError('Inconsistent references: '+k)
        ex[k]=v
    return ex

def session_groups(b,q):
    sessions=defaultdict(lambda:([],[]))
    for i,rows in enumerate((b,q)):
        for r in rows:
            if good_id(r): sessions[r['session_id_hash']][i].append(r)
    groups=defaultdict(lambda:([],[]))
    for bs,qs in sessions.values():
        events=bs+qs
        d=day(min(r['event_epoch_ms'] for r in events)) if all(map(good_time,events)) else None
        for key in periods(d):
            groups[key][0].extend(bs); groups[key][1].extend(qs)
    return {key:session_expected(*g) for key,g in groups.items()}

def query_groups(q):
    groups=defaultdict(list)
    for r in q:
        for key in periods(day(r['event_epoch_ms']) if good_time(r) else None): groups[key].append(r)
    return {key:qm.expected(g) for key,g in groups.items()}

def dateeq(col,d): return f'{col}=toDate32({sm.lit(str(d))})' if d is not None else f'isNull({col})'

def assertion(name,groups,basis):
    conditions=[]
    for (scope,d),ex in groups.items():
        end=d+timedelta(days=1 if scope=='day' else 7) if d is not None else None
        base=[f'scope={sm.lit(scope)}',f'date_basis={sm.lit(basis)}',dateeq('period_start',d),dateeq('period_end',end),"methodology_version='1.0'"]
        for k,(n,den,v,u) in ex.items():
            checks=base+[f'record_id={sm.lit(k)}',f"record_type='{ 'metric' if k.startswith('M') else 'diagnostic'}'",sm.eq('numerator',n),sm.eq('denominator',den),sm.eq('value',v,True),f'unit={sm.lit(u)}']
            parts=(*ex['M06'][:2],*ex['M07'][:2]) if k=='M08' else (None,)*4
            checks.extend(sm.eq(c,p) for c,p in zip(M08COLS,parts))
            if basis=='query_timestamp': checks.append('quality_bad_rows=0')
            conditions.append('('+' AND '.join(checks)+')')
    good=' OR\n'.join(conditions) or '0'
    count=len(conditions)
    return f'''SELECT {sm.lit(name)} AS test_case, count() AS result_rows_count,
        uniqExact(tuple(scope,period_start,record_id)) AS unique_record_ids,
        countIf({good}) AS matching_rows,
        toUInt8(result_rows_count={count} AND unique_record_ids={count} AND matching_rows={count}) AS all_checks_pass
    FROM result_rows'''

def render(t,kind,b,q,final,production=False):
    def src(rows,cols,table):
        return 'SELECT '+', '.join(cols)+' FROM analytics.'+table if production else source(rows,cols)
    qs=src(q,SCOLS if kind=='session' else QCOLS,'stg_search')
    if kind=='session': return sm.render(t,src(b,BCOLS,'stg_browsing'),qs,final)
    return qm.render(t,qs,final)

def timestamp(s): return int(datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()*1000)
def b_row(s,t,a=None,v=1): return dict(session_id_hash=sm.hex_id(s),event_epoch_ms=t,product_action_value=a,timestamp_valid=v)
def q_row(s,t,v=1,c='explicit_empty',p='explicit_empty',cs=None,ps=None):
    return dict(qm.make(sm.hex_id(s),c,p,cs or [],ps or []),event_epoch_ms=t,timestamp_valid=v)

def cases():
    f=json.loads((ROOT/'tests/fixtures/metrics_synthetic_fixture.json').read_text(encoding='utf-8-sig'))
    e=json.loads((ROOT/'tests/fixtures/metrics_expected_results.json').read_text(encoding='utf-8-sig'))
    b=[dict(r,session_id_hash=sm.hex_id(r['session_id_hash'])) for r in f['stg_browsing']]
    q=[dict(r,session_id_hash=sm.hex_id(r['session_id_hash'])) for r in f['stg_search']]
    allref={**session_expected(b,q),**qm.expected(q)}
    for k,(n,d) in e['ratio_components'].items():
        if k in allref and allref[k][:2]!=(n,d): raise ValueError('Fixture differs from approved reference: '+k)
    assert abs(allref['M08'][2]-e['M08_percentage_points'])<1e-9
    sun=timestamp('2020-01-05T23:50:00Z'); mon=timestamp('2020-01-06T00:00:00Z')
    edge_b=[b_row('a',sun+1,'add'),b_row('a',mon+3,'purchase'),b_row('b',mon,'purchase'),b_row('c',sun,None),b_row('d',None,None,0),b_row('e',mon,None)]
    edge_q=[q_row('a',sun),q_row('a',mon+2,c='present',p='present',cs=['X','X','Y'],ps=['X']),q_row('c',None,0),q_row('d',mon),q_row('e',mon),q_row('f',mon+1)]
    edge_q.append(dict(q_row('bad',mon),session_id_hash='bad'))
    sg=session_groups(edge_b,edge_q); qg=query_groups(edge_q)
    assert sg['day',date(2020,1,5)]['M02'][:2]==(2,1)
    assert sg['day',date(2020,1,5)]['M05'][:2]==(1,1)
    assert sg['day',None]['D_U'][0]==2 and sg['day',None]['D_H_INVALID_TIME'][0]==2
    assert sg['day',date(2020,1,6)]['D_H_TIE'][0]==1
    assert qg['day',date(2020,1,6)]['D_Q'][0]==4
    assert qg['day',None]['D_Q'][0]==1
    assert sg['week',date(2019,12,30)]['D_Q'][0]==2
    return [('main_fixture',b,q),('midnight_week_unknown',edge_b,edge_q),('empty_population',[],[]),('only_unknown',[b_row('a',None,'purchase',0)],[q_row('a',None,0)]),('single_log',[],[q_row('a',mon)])]

def main():
    p=argparse.ArgumentParser(); p.add_argument('--mode',choices=['synthetic','production'],required=True); p.add_argument('--kind',choices=['session','query'],required=True); p.add_argument('--output',type=Path,required=True); a=p.parse_args()
    t=(ROOT/f'sql/metrics/05_{a.kind}_dynamics.sql').read_text(encoding='utf-8-sig')
    if a.mode=='production':
        final='SELECT * FROM result_rows' if a.kind=='session' else "SELECT * EXCEPT(quality_bad_rows) FROM result_rows WHERE throwIf(quality_bad_rows != 0, 'Inconsistent staging array status or comparison flag')=0"
        sql=render(t,a.kind,[],[],final+' ORDER BY scope,period_start,record_type,record_id',True)
    else:
        blocks=[]
        for name,b,q in cases():
            groups=session_groups(b,q) if a.kind=='session' else query_groups(q)
            basis='session_cohort_start' if a.kind=='session' else 'query_timestamp'
            blocks.append(render(t,a.kind,b,q,assertion(name,groups,basis)))
            print(f'{a.kind}/{name}: expected rows={sum(map(len,groups.values()))}')
        sql='\n\n'.join(blocks)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open('x',encoding='utf-8',newline='\n') as f: f.write(sql+'\n')
    print('Rendered',a.mode,a.kind,'SQL:',a.output)

if __name__=='__main__': main()
