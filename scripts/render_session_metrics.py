"""Render read-only Stage 06.2 SQL from a single common template (stdlib only)."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IDS = [f'M{i:02}' for i in range(1, 9)]
UNITS = {m: 'percent' for m in IDS}
UNITS.update(M02='queries_per_session', M03='queries_per_session', M08='percentage_points')
DIAG = {'D_U':'sessions','D_B':'sessions','D_S':'sessions','D_H':'sessions','D_N':'sessions',
        'D_SEARCH_ONLY':'sessions','D_Q':'queries','D_B_ROWS':'rows','D_BA':'sessions',
        'D_BP':'sessions','D_ADD_ROWS':'rows','D_PURCHASE_ROWS':'rows','D_ADOPTION_B':'percent'}


def lit(s):
    return "'" + s.replace('\\', '\\\\').replace("'", "\\'") + "'"


def hex_id(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


def synthetic_sources(b, q):
    # b/q contain projected staging values; no production tables are referenced.
    b_values = ', '.join(f"tuple({lit(s)}, {('CAST(NULL AS Nullable(String))' if a is None else 'toNullable('+lit(a)+')')})" for s,a in b)
    q_values = ', '.join(lit(s) for s in q)
    bs = (f"SELECT tupleElement(x,1) AS session_id_hash, tupleElement(x,2) AS product_action_value FROM (SELECT arrayJoin([{b_values}]) AS x) AS input_b"
          if b else "SELECT CAST('' AS String) AS session_id_hash, CAST(NULL AS Nullable(String)) AS product_action_value WHERE 0")
    qs = (f"SELECT arrayJoin([{q_values}]) AS session_id_hash" if q else "SELECT CAST('' AS String) AS session_id_hash WHERE 0")
    return bs, qs


def expected(pairs, diag, gap):
    out = {}
    for m in IDS:
        if m == 'M08':
            out[m] = (None, None, gap, UNITS[m]); continue
        n,d = pairs[m]
        v = (n/d*(100 if UNITS[m]=='percent' else 1)) if d else None
        out[m] = (n,d,v,UNITS[m])
    for k,v in diag.items():
        out[k] = (v,None,float(v),DIAG[k])
    h, b = diag['D_H'], diag['D_B']
    out['D_ADOPTION_B'] = (h,b,100*h/b if b else None,'percent')
    return out


def case_expected(u,b,s,h,n,so,q,br,ba,bp,ar,pr,ph,pn):
    pairs = dict(M01=(s,u),M02=(q,u),M03=(q,s),M04=(ba,b),M05=(bp,b),M06=(ph,h),M07=(pn,n))
    diag = dict(zip([k for k in DIAG if k!='D_ADOPTION_B'],[u,b,s,h,n,so,q,br,ba,bp,ar,pr]))
    return expected(pairs,diag,100*(ph/h-pn/n) if h and n else None)


def eq(col, v, floating=False):
    if v is None:
        return f'isNull({col})'
    if floating:
        return f'ifNull(abs({col} - {float(v)!r}) <= 1e-9, 0)'
    return f'ifNull({col} = {v}, 0)'


def assertion_select(name, ex):
    conditions = []
    for k,(n,d,v,unit) in ex.items():
        checks = [f'record_id = {lit(k)}',eq('numerator',n),eq('denominator',d),eq('value',v,True),f'unit = {lit(unit)}']
        if k=='M08':
            for col, val in zip(['m08_search_numerator','m08_search_denominator','m08_nonsearch_numerator','m08_nonsearch_denominator'],[*ex['M06'][:2],*ex['M07'][:2]]):
                checks.append(eq(col,val))
        conditions.append('('+' AND '.join(checks)+')')
    good = ' OR\n        '.join(conditions)
    return f"""SELECT {lit(name)} AS test_case,
       count() AS result_rows_count,
       uniqExact(record_id) AS unique_record_ids,
       countIf({good}) AS matching_rows,
       toUInt8(result_rows_count = {len(ex)} AND unique_record_ids = {len(ex)} AND matching_rows = {len(ex)}) AS all_checks_pass
FROM result_rows"""


def render(template, bs, qs, final):
    for marker, value in [('/*__B_SOURCE__*/',bs),('/*__Q_SOURCE__*/',qs),('/*__FINAL_SELECT__*/',final)]:
        if template.count(marker)!=1: raise ValueError(f'Bad template marker: {marker}')
        template=template.replace(marker,value)
    return template


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--mode',choices=['synthetic','production'],required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    template=(ROOT/'sql/metrics/02_session_level.sql').read_text(encoding='utf-8-sig')
    if args.mode=='production':
        sql=render(template,'SELECT session_id_hash, product_action_value FROM analytics.stg_browsing','SELECT session_id_hash FROM analytics.stg_search','SELECT * FROM result_rows ORDER BY record_type, record_id')
    else:
        f=json.loads((ROOT/'tests/fixtures/metrics_synthetic_fixture.json').read_text(encoding='utf-8-sig'))
        e=json.loads((ROOT/'tests/fixtures/metrics_expected_results.json').read_text(encoding='utf-8-sig'))
        b=[(hex_id(r['session_id_hash']),r['product_action_value']) for r in f['stg_browsing']]
        q=[hex_id(r['session_id_hash']) for r in f['stg_search']]
        diag={'D_U':12,'D_B':11,'D_S':10,'D_H':9,'D_N':2,'D_SEARCH_ONLY':1,'D_Q':15,'D_B_ROWS':18,'D_BA':5,'D_BP':9,'D_ADD_ROWS':6,'D_PURCHASE_ROWS':10}
        ex=expected(e['ratio_components'],diag,e['M08_percentage_points'])
        a,z=hex_id('edge_a'),hex_id('edge_z')
        cases=[('main_fixture',b,q,ex),
               ('empty_population',[],[],case_expected(0,0,0,0,0,0,0,0,0,0,0,0,0,0)),
               ('search_only',[],[a,a],case_expected(1,0,1,0,0,1,2,0,0,0,0,0,0,0)),
               ('browsing_only_purchase_no_add',[(a,'purchase'),(a,'purchase')],[],case_expected(1,1,0,0,1,0,0,2,0,1,0,2,0,1)),
               ('invalid_ids_and_null_action',[(a,None),(z,'add'),('bad','purchase')],[a,'bad'],case_expected(2,2,1,1,1,0,1,2,1,0,1,0,0,0))]
        sql='\n\n'.join(render(template,*synthetic_sources(bi,qi),assertion_select(name,ei)) for name,bi,qi,ei in cases)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x',encoding='utf-8',newline='\n') as f: f.write(sql+'\n')
    print(f'Rendered {args.mode} SQL: {args.output}')

if __name__=='__main__': main()
