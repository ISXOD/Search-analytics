"""Render whole-session boundary sensitivity SQL; standard library only."""
import argparse
from collections import defaultdict
from pathlib import Path
import render_dynamics_metrics as dm
import render_session_metrics as sm
import render_query_metrics as qm

ROOT = Path(__file__).resolve().parents[1]
HOUR = 3600000
SCENARIOS = {'baseline':(0,False),'exclude_1h':(HOUR,False),'exclude_24h':(24*HOUR,False),
             'exclude_log_1h':(HOUR,True),'exclude_log_24h':(24*HOUR,True)}
BASIS = 'full_snapshot_boundary_sensitivity'

def retained(b,q,scope):
    logs = [[r for r in rows if dm.good_id(r)] for rows in (b,q)]
    all_ids = {r['session_id_hash'] for rows in logs for r in rows}
    margin, per_log = SCENARIOS[scope]
    if not margin: return all_ids
    removed = set()
    for rows in logs if per_log else [logs[0]+logs[1]]:
        times = [r['event_epoch_ms'] for r in rows if dm.good_time(r)]
        if not times: continue
        lo,hi=min(times),max(times)
        removed.update(r['session_id_hash'] for r in rows if dm.good_time(r)
                       and (r['event_epoch_ms']-lo<=margin or hi-r['event_epoch_ms']<=margin))
    return all_ids-removed

def expected(b,q):
    groups = {}
    for scope in SCENARIOS:
        keep=retained(b,q,scope)
        bs,qs=([r for r in rows if r['session_id_hash'] in keep] for rows in (b,q))
        ex=dm.session_expected(bs,qs)
        for k,v in qm.expected(qs).items():
            if k=='D_INVALID_SESSION_ID_ROWS': continue
            if k in ex and ex[k]!=v: raise ValueError('reference mismatch')
            ex[k]=v
        if len(ex)!=50: raise ValueError('reference schema changed')
        groups[scope]=ex
    return groups

def assertion(name,groups):
    checks=[]
    for scope,ex in groups.items():
        for k,(n,d,v,u) in ex.items():
            terms=[f'scope={sm.lit(scope)}',f'record_id={sm.lit(k)}',f'date_basis={sm.lit(BASIS)}',
                   "methodology_version='1.0'",'isNull(period_start)','isNull(period_end)',
                   "record_type="+sm.lit("metric" if k.startswith("M") else "diagnostic"),
                   sm.eq('numerator',n),sm.eq('denominator',d),sm.eq('value',v,True),f'unit={sm.lit(u)}','quality_bad_rows=0']
            parts=(*ex['M06'][:2],*ex['M07'][:2]) if k=='M08' else (None,)*4
            terms.extend(sm.eq(c,p) for c,p in zip(dm.M08COLS,parts))
            checks.append('('+' AND '.join(terms)+')')
    cond=' OR\n'.join(checks); n=len(checks)
    return f'''SELECT {sm.lit(name)} AS test_case,count() AS result_rows_count,
        uniqExact(tuple(scope,record_id)) AS unique_record_ids,countIf({cond}) AS matching_rows,
        toUInt8(result_rows_count={n} AND unique_record_ids={n} AND matching_rows={n}) AS all_checks_pass FROM result_rows'''

def cases():
    base=dm.cases()
    b=[dm.b_row('b_lo',0),dm.b_row('b_hi',100*HOUR),dm.b_row('exact1',HOUR),dm.b_row('after1',HOUR+1),
       dm.b_row('exact24',24*HOUR),dm.b_row('after24',24*HOUR+1),dm.b_row('right24',76*HOUR),
       dm.b_row('before24',76*HOUR-1),dm.b_row('right1',99*HOUR),dm.b_row('before1',99*HOUR-1),
       dm.b_row('long',HOUR,'add'),dm.b_row('long',50*HOUR,'purchase'),dm.b_row('unknown',None,'purchase',0),
       dm.b_row('partial',50*HOUR,None),dm.b_row('partial',None,None,0)]
    q=[dm.q_row('q_lo',10*HOUR),dm.q_row('q_hi',90*HOUR),dm.q_row('long',50*HOUR,c='present',p='present',cs=['X','X','Y'],ps=['X']),
       dm.q_row('partial',50*HOUR),dm.q_row('unknown',None,0),dm.q_row('after24',50*HOUR)]
    b.append(dict(dm.b_row('bad',-100*HOUR),session_id_hash='bad'))
    q.append(dict(dm.q_row('bad',200*HOUR),session_id_hash='bad'))
    def has(scope,s): return sm.hex_id(s) in retained(b,q,scope)
    assert not has('exclude_1h','exact1') and has('exclude_1h','after1')
    assert not has('exclude_1h','right1') and has('exclude_1h','before1')
    assert not has('exclude_24h','exact24') and has('exclude_24h','after24')
    assert not has('exclude_24h','right24') and has('exclude_24h','before24')
    assert not has('exclude_1h','long') and has('exclude_24h','partial') and has('exclude_24h','unknown')
    assert has('exclude_1h','q_lo') and not has('exclude_log_1h','q_lo')
    assert expected(b,q)['exclude_1h']['D_PURCHASE_ROWS'][0] == 1
    return base+[('inclusive_edges_shifted_logs',b,q),
                 ('single_valid_timestamp',[dm.b_row('a',0)],[dm.q_row('b',None,0)]),
                 ('single_log_long_range',[],[dm.q_row('a',0),dm.q_row('b',50*HOUR),dm.q_row('c',100*HOUR)])]

def main():
    p=argparse.ArgumentParser(); p.add_argument('--mode',choices=['synthetic','production'],required=True); p.add_argument('--output',type=Path,required=True); a=p.parse_args()
    t=(ROOT/'sql/metrics/06_boundary_sensitivity.sql').read_text(encoding='utf-8-sig')
    if a.mode=='production':
        sql=sm.render(t,'SELECT '+', '.join(dm.BCOLS)+' FROM analytics.stg_browsing','SELECT '+', '.join(dm.QCOLS)+' FROM analytics.stg_search',
            "SELECT * EXCEPT(quality_bad_rows) FROM result_rows WHERE throwIf(quality_bad_rows != 0, 'Inconsistent staging array status or comparison flag')=0 ORDER BY scope,record_type,record_id")
    else:
        blocks=[]
        for name,b,q in cases():
            ex=expected(b,q)
            blocks.append(sm.render(t,dm.source(b,dm.BCOLS),dm.source(q,dm.QCOLS),assertion(name,ex)))
            print(f'{name}: expected rows={sum(map(len,ex.values()))}')
        sql='\n\n'.join(blocks)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open('x',encoding='utf-8',newline='\n') as f: f.write(sql+'\n')
    print('Rendered',a.mode,'SQL:',a.output)

if __name__=='__main__': main()
