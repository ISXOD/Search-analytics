"""Stage 06.3: generate SQL from a shared template; no database access."""
import argparse
import hashlib
import json
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
COLS = ('session_id_hash','clicked_skus_status','product_skus_status','clicked_skus','product_skus','lists_comparable','has_click_outside_results')
STATUSES = ('present','explicit_empty','missing','invalid')
KNOWN = set(STATUSES[:2])

def lit(s):
    return "'" + s.replace('\\','\\\\').replace("'","\\'") + "'"

def h(s):
    return hashlib.sha256(s.encode()).hexdigest()

def make(sid,c,r,cs,rs):
    comparable=int(c in KNOWN and r in KNOWN)
    return dict(zip(COLS,(sid,c,r,cs,rs,comparable,int(bool(set(cs)-set(rs))) if comparable else None)))

def source(rows):
    if not rows:
        return "SELECT '' AS session_id_hash, '' AS clicked_skus_status, '' AS product_skus_status, CAST([] AS Array(String)) AS clicked_skus, CAST([] AS Array(String)) AS product_skus, toUInt8(0) AS lists_comparable, CAST(NULL AS Nullable(UInt8)) AS has_click_outside_results WHERE 0"
    def arr(a): return 'CAST(['+','.join(map(lit,a))+'] AS Array(String))'
    tuples=[]
    for r in rows:
        vals=[lit(r[c]) for c in COLS[:3]]+[arr(r[c]) for c in COLS[3:5]]+[f"toUInt8({r[COLS[5]]})",f"CAST({r[COLS[6]] if r[COLS[6]] is not None else 'NULL'} AS Nullable(UInt8))"]
        tuples.append('tuple('+','.join(vals)+')')
    return 'SELECT '+', '.join(f'tupleElement(x,{i}) AS {c}' for i,c in enumerate(COLS,1))+' FROM (SELECT arrayJoin(['+',\n'.join(tuples)+']) AS x) AS input_q'

def expected(rows):
    # Independent reference: Python sets and status counters; no SQL execution.
    import re
    bad=0
    for r in rows:
        c,p=r['clicked_skus_status'],r['product_skus_status']; cs,ps=r['clicked_skus'],r['product_skus']
        comparable=c in KNOWN and p in KNOWN
        bad+=int(c not in STATUSES or p not in STATUSES or (c=='present')!=bool(cs) or (p=='present')!=bool(ps) or r['lists_comparable']!=comparable or r['has_click_outside_results']!=(int(bool(set(cs)-set(ps))) if comparable else None))
    valid=[r for r in rows if re.fullmatch('[0-9a-fA-F]{64}',r['session_id_hash'])]
    q=len(valid); c=Counter(r['clicked_skus_status'] for r in valid); p=Counter(r['product_skus_status'] for r in valid)
    kc=[r for r in valid if r['clicked_skus_status'] in KNOWN]; kr=[r for r in valid if r['product_skus_status'] in KNOWN]
    pos=[r for r in kc if r['clicked_skus']]; comparable=[r for r in kc if r['product_skus_status'] in KNOWN]; cp=[r for r in comparable if r['clicked_skus']]
    out={}
    def put(k,n,d,u='percent'):
        out[k]=(n,d,float(n) if d is None else n/d*(100 if u=='percent' else 1) if d else None,u)
    put('M09',len(pos),len(kc)); put('M12',sum(len(r['clicked_skus']) for r in kc),len(kc),'entries_per_query'); put('M18',len(kc),q)
    put('M19',sum(len(set(r['clicked_skus'])) for r in kc),len(kc),'entries_per_query'); put('M20',p['explicit_empty'],len(kr)); put('M21',len(kr),q)
    put('M22',sum(bool(set(r['clicked_skus'])-set(r['product_skus'])) for r in cp),len(cp))
    put('D_Q',q,None,'queries'); put('D_INVALID_SESSION_ID_ROWS',len(rows)-q,None,'rows'); put('D_BAD_ARRAY_ROWS',bad,None,'rows')
    for prefix,counts in [('CLICK',c),('RESULT',p)]:
        for status in STATUSES: put('D_'+prefix+'_'+status.upper(),counts[status],q)
    put('D_COMPARABLE_COVERAGE',len(comparable),q); put('D_COMPARABLE_CLICK_COVERAGE',len(cp),len(pos))
    put('D_CLICK_POSITIVE_LOWER',len(pos),q); put('D_CLICK_POSITIVE_UPPER',len(pos)+c['missing']+c['invalid'],q)
    put('D_RESULT_POSITIVE_LOWER',p['present'],q); put('D_RESULT_POSITIVE_UPPER',p['present']+p['missing']+p['invalid'],q)
    return out

def eq(col,v,fp=False):
    if v is None: return f'isNull({col})'
    return f'ifNull(abs({col}-{v!r})<=1e-9,0)' if fp else f'ifNull({col}={v},0)'

def assertion(name,ex):
    good=' OR\n'.join('('+' AND '.join([f'record_id={lit(k)}',eq('numerator',n),eq('denominator',d),eq('value',v,True),f'unit={lit(u)}'])+')' for k,(n,d,v,u) in ex.items())
    return f'SELECT {lit(name)} AS test_case, count() AS result_rows_count, uniqExact(record_id) AS unique_record_ids, countIf({good}) AS matching_rows, toUInt8(result_rows_count={len(ex)} AND unique_record_ids={len(ex)} AND matching_rows={len(ex)}) AS all_checks_pass FROM result_rows'

def render(template,src,final):
    for marker,value in [('/*__Q_SOURCE__*/',src),('/*__FINAL_SELECT__*/',final)]:
        if template.count(marker)!=1: raise ValueError('Template marker mismatch: '+marker)
        template=template.replace(marker,value)
    return template

def main():
    p=argparse.ArgumentParser(); p.add_argument('--mode',choices=['synthetic','production'],required=True); p.add_argument('--output',type=Path,required=True); a=p.parse_args()
    t=(ROOT/'sql/metrics/03_query_level.sql').read_text(encoding='utf-8-sig')
    if a.mode=='production':
        # Abort on inconsistent arrays/flags, rather than emit misleading KPIs.
        sql=render(t,'SELECT '+', '.join(COLS)+' FROM analytics.stg_search', 'SELECT * EXCEPT(quality_bad_rows) FROM result_rows WHERE throwIf(quality_bad_rows != 0, \'Inconsistent staging array status or comparison flag\')=0 ORDER BY record_type,record_id')
    else:
        f=json.loads((ROOT/'tests/fixtures/metrics_synthetic_fixture.json').read_text(encoding='utf-8-sig')); e=json.loads((ROOT/'tests/fixtures/metrics_expected_results.json').read_text(encoding='utf-8-sig'))
        main_rows=[{**{k:r[k] for k in COLS},'session_id_hash':h(r['session_id_hash']),'clicked_skus':list(map(h,r['clicked_skus'])),'product_skus':list(map(h,r['product_skus']))} for r in f['stg_search']]
        ref=expected(main_rows)
        for k in ('M09','M12','M18','M19','M20','M21','M22'):
            if list(ref[k][:2])!=e['ratio_components'][k] or ref[k][3]!=e['ratio_unit'][k]: raise ValueError('Fixture differs from agreed reference: '+k)
        sid=h('edge'); x,y=h('sku_x'),h('sku_y')
        cases=[('main_fixture',main_rows),('empty_population',[]),('all_unknown',[make(sid,'missing','invalid',[],[]),make(sid,'invalid','missing',[],[])]),('explicit_empty',[make(sid,'explicit_empty','explicit_empty',[],[])]),('duplicates_and_outside',[make(sid,'present','present',[x,x,y],[x,x]),make(sid,'present','missing',[y],[]),make(sid,'present','present',[x,x,y],[x,x])]),('invalid_session_id',[make('bad','present','present',[x],[x]),make(sid,'explicit_empty','present',[],[x])])]
        sql='\n\n'.join(render(t,source(rs),assertion(name,expected(rs))) for name,rs in cases)
        # Separate negative test: use the same production guard, expect the server to reject this file.
        bad=make(sid,'present','explicit_empty',[],[])
        negative=render(t,source([bad]),"SELECT * EXCEPT(quality_bad_rows) FROM result_rows WHERE throwIf(quality_bad_rows != 0, 'Inconsistent staging array status or comparison flag')=0 ORDER BY record_type,record_id")
        negpath=a.output.with_name(a.output.stem+'_negative.sql')
    a.output.parent.mkdir(parents=True,exist_ok=True)
    if a.mode=='synthetic' and negpath.exists(): raise FileExistsError(negpath)
    with a.output.open('x',encoding='utf-8',newline='\n') as f: f.write(sql+'\n')
    if a.mode=='synthetic':
        with negpath.open('x',encoding='utf-8',newline='\n') as f: f.write(negative+'\n')
        print('Rendered negative guard SQL:',negpath)
    print('Rendered',a.mode,'SQL:',a.output)

if __name__=='__main__': main()
