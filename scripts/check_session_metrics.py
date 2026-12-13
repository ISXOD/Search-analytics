"""Compare local full-snapshot SQL results with independent control outputs.
Only safe statuses go to stdout. Never prints metric values or source rows.
"""
import argparse
import csv
import math
from pathlib import Path


def read_tsv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream, delimiter='\t', quoting=csv.QUOTE_NONE))


def controls(path, fields):
    rows = read_tsv(path)
    if len(rows) != 1 or set(rows[0]) != set(fields):
        raise ValueError('bad control shape')
    out = {k: int(rows[0][k]) for k in fields}
    if any(v < 0 for v in out.values()):
        raise ValueError('negative count')
    return out


def nullable(v, convert):
    return None if v == r'\N' else convert(v)


def ratio(n, d, scale=1):
    return scale * n / d if d else None


def check(args):
    c = controls(args.browsing, ('b','h','n','ba','bp','bp_h','bp_n','browsing_total','add_total','purchase_total'))
    c.update(controls(args.search, ('q','s')))
    b,h,n,ba,bp,ph,pn,br,ar,pr,q,s = (c[k] for k in ('b','h','n','ba','bp','bp_h','bp_n','browsing_total','add_total','purchase_total','q','s'))
    u,so = b+s-h,s-h
    pairs = {'M01':(s,u,'percent'),'M02':(q,u,'queries_per_session'),'M03':(q,s,'queries_per_session'),
             'M04':(ba,b,'percent'),'M05':(bp,b,'percent'),'M06':(ph,h,'percent'),'M07':(pn,n,'percent'),
             'D_ADOPTION_B':(h,b,'percent')}
    expected = {k:(a,d,ratio(a,d,100 if unit=='percent' else 1),unit) for k,(a,d,unit) in pairs.items()}
    expected['M08'] = (None,None,100*(ph/h-pn/n) if h and n else None,'percentage_points')
    diag = {'D_U':(u,'sessions'),'D_B':(b,'sessions'),'D_S':(s,'sessions'),'D_H':(h,'sessions'),
            'D_N':(n,'sessions'),'D_SEARCH_ONLY':(so,'sessions'),'D_Q':(q,'queries'),'D_B_ROWS':(br,'rows'),
            'D_BA':(ba,'sessions'),'D_BP':(bp,'sessions'),'D_ADD_ROWS':(ar,'rows'),'D_PURCHASE_ROWS':(pr,'rows')}
    expected.update({k:(v,None,float(v),unit) for k,(v,unit) in diag.items()})
    rows = read_tsv(args.results)
    ids = [r['record_id'] for r in rows]
    shape_ok = len(rows)==len(expected) and len(ids)==len(set(ids)) and set(ids)==set(expected)
    if not shape_ok:
        print('result_schema_and_ids: FAIL')
        return False
    print('result_schema_and_ids: PASS')
    ok = True
    for r in rows:
        k = r['record_id']
        en,ed,ev,eu = expected[k]
        v = nullable(r['value'],float)
        value_ok = v is None if ev is None else v is not None and math.isfinite(v) and abs(v-ev)<=1e-9
        good = (nullable(r['numerator'],int)==en and nullable(r['denominator'],int)==ed and value_ok and r['unit']==eu
                and r['record_type']==('metric' if k.startswith('M') else 'diagnostic') and r['scope']=='snapshot'
                and r['date_basis']=='full_session_snapshot' and r['methodology_version']=='1.0'
                and r['period_start']==r'\N' and r['period_end']==r'\N')
        parts = tuple(nullable(r[x],int) for x in ('m08_search_numerator','m08_search_denominator','m08_nonsearch_numerator','m08_nonsearch_denominator'))
        good &= parts == ((ph,h,pn,n) if k=='M08' else (None,)*4)
        print(f'{k}: {"PASS" if good else "FAIL"}')
        ok &= good
    invariants = (0<=h<=min(b,s) and n+h==b and so+h==s and n+h+so==u and ph+pn==bp
                  and 0<=ba<=b and 0<=bp<=b and 0<=ph<=h and 0<=pn<=n
                  and b<=br and s<=q and ba<=ar<=br and bp<=pr<=br and ar+pr<=br)
    print(f'independent_invariants: {"PASS" if invariants else "FAIL"}')
    return ok and invariants


def main():
    p=argparse.ArgumentParser()
    for key in ('results','browsing','search'):
        p.add_argument('--'+key,type=Path,required=True)
    args=p.parse_args()
    try:
        ok=check(args)
    except (OSError,ValueError,TypeError,KeyError,OverflowError,csv.Error):
        print('local_validation_input: FAIL (inspect local TSV files)')
        ok=False
    print('session_metrics_validation: '+('PASS' if ok else 'FAIL'))
    return 0 if ok else 1

if __name__=='__main__':
    raise SystemExit(main())
