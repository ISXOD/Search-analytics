"""Validate local query KPI output against an independent grouped SQL profile.
Only technical statuses are printed; no real counts or metric values are emitted.
"""
import argparse
import csv
import math
from pathlib import Path

STATUSES = ('present', 'explicit_empty', 'missing', 'invalid')
KNOWN = set(STATUSES[:2])
NULL = r'\N'
CONTROL_FIELDS = ('query_rows','click_nonempty','result_nonempty','click_entries',
                  'unique_click_entries','outside_rows','comparable_true','comparable_false',
                  'outside_flag_null','outside_flag_true','outside_flag_false','outside_flag_matches')
PARTS = ('m08_search_numerator','m08_search_denominator','m08_nonsearch_numerator','m08_nonsearch_denominator')
RESULT_FIELDS = {'record_id','record_type','scope','date_basis','period_start','period_end',
                 'numerator','denominator','value','unit','methodology_version',*PARTS}

def read(path, fields):
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)
        if reader.fieldnames is None or len(reader.fieldnames) != len(fields) or set(reader.fieldnames) != set(fields):
            raise ValueError('invalid TSV header')
        rows = list(reader)
    if any(None in r or any(v is None for v in r.values()) for r in rows):
        raise ValueError('malformed TSV row')
    return rows

def parse_control(path):
    rows = read(path, {'valid_id','click_status','result_status',*CONTROL_FIELDS})
    seen = set(); valid = []; invalid_ids = 0; quality = True
    for row in rows:
        i = int(row['valid_id']); c = row['click_status']; r = row['result_status']
        if i not in (0,1) or (i,c,r) in seen:
            raise ValueError('invalid group key')
        seen.add((i,c,r))
        a = {k:int(row[k]) for k in CONTROL_FIELDS}; n = a['query_rows']
        if n <= 0 or any(v < 0 for v in a.values()):
            raise ValueError('invalid count')
        comp = c in KNOWN and r in KNOWN
        quality &= (c in STATUSES and r in STATUSES and
                    a['click_nonempty'] == (n if c == 'present' else 0) and
                    a['result_nonempty'] == (n if r == 'present' else 0) and
                    a['comparable_true'] == (n if comp else 0) and
                    a['comparable_false'] == (0 if comp else n) and
                    0 <= a['outside_rows'] <= a['click_nonempty'] <= n and
                    a['click_nonempty'] <= a['unique_click_entries'] <= a['click_entries'] and
                    (a['click_nonempty'] != 0 or a['click_entries'] == 0))
        if comp:
            quality &= (a['outside_flag_null']==0 and a['outside_flag_matches']==n and
                        a['outside_flag_true']==a['outside_rows'] and a['outside_flag_false']==n-a['outside_rows'])
        else:
            quality &= (a['outside_flag_null']==n and a['outside_flag_true']==0 and a['outside_flag_false']==0)
        if i: valid.append((c,r,a))
        else: invalid_ids += n
    return valid, invalid_ids, quality

def expected(valid, invalid_ids):
    def total(field, pred=lambda c,r: True):
        return sum(a[field] for c,r,a in valid if pred(c,r))
    def count(pred=lambda c,r: True): return total('query_rows', pred)
    q=count(); kc=count(lambda c,r:c in KNOWN); kr=count(lambda c,r:r in KNOWN)
    pos=count(lambda c,r:c=='present'); comp=count(lambda c,r:c in KNOWN and r in KNOWN)
    comp_pos=count(lambda c,r:c=='present' and r in KNOWN)
    outside=total('outside_rows',lambda c,r:c=='present' and r in KNOWN)
    entries=total('click_entries',lambda c,r:c in KNOWN)
    unique=total('unique_click_entries',lambda c,r:c in KNOWN)
    out={}
    def put(k,n,d=None,u='percent'):
        out[k]=(n,d,float(n) if d is None else n*(100 if u=='percent' else 1)/d if d else None,u)
    put('M09',pos,kc); put('M12',entries,kc,'entries_per_query'); put('M18',kc,q)
    put('M19',unique,kc,'entries_per_query'); put('M20',count(lambda c,r:r=='explicit_empty'),kr)
    put('M21',kr,q); put('M22',outside,comp_pos)
    put('D_Q',q,None,'queries'); put('D_INVALID_SESSION_ID_ROWS',invalid_ids,None,'rows'); put('D_BAD_ARRAY_ROWS',0,None,'rows')
    for status in STATUSES:
        put('D_CLICK_'+status.upper(),count(lambda c,r:c==status),q)
        put('D_RESULT_'+status.upper(),count(lambda c,r:r==status),q)
    put('D_COMPARABLE_COVERAGE',comp,q); put('D_COMPARABLE_CLICK_COVERAGE',comp_pos,pos)
    put('D_CLICK_POSITIVE_LOWER',pos,q); put('D_CLICK_POSITIVE_UPPER',pos+q-kc,q)
    rp=count(lambda c,r:r=='present')
    put('D_RESULT_POSITIVE_LOWER',rp,q); put('D_RESULT_POSITIVE_UPPER',rp+q-kr,q)
    inv=(0<=outside<=comp_pos<=min(comp,pos) and 0<=comp<=min(kc,kr)<=q and
         0<=pos<=kc<=q and pos<=unique<=entries and
         sum(out['D_CLICK_'+s.upper()][0] for s in STATUSES)==q and
         sum(out['D_RESULT_'+s.upper()][0] for s in STATUSES)==q and
         all(0<=n<=d for n,d,v,u in out.values() if u=='percent'))
    return out,inv

def status(label, ok):
    print(label+': '+('PASS' if ok else 'FAIL'))
    return ok

def nullable(v, fn): return None if v==NULL else fn(v)

def check(args):
    valid,invalid,quality=parse_control(args.control)
    if not status('independent_array_quality',quality): return False
    ex,inv=expected(valid,invalid)
    rows=read(args.results,RESULT_FIELDS); ids=[r['record_id'] for r in rows]
    if not status('result_schema_and_ids',len(ids)==len(ex) and len(ids)==len(set(ids)) and set(ids)==set(ex)): return False
    ok=True
    for r in sorted(rows,key=lambda x:x['record_id']):
        k=r['record_id']; n,d,v,u=ex[k]; actual=nullable(r['value'],float)
        value_ok=actual is None if v is None else actual is not None and math.isfinite(actual) and abs(actual-v)<=1e-9
        good=(nullable(r['numerator'],int)==n and nullable(r['denominator'],int)==d and value_ok and r['unit']==u and
              r['record_type']==('metric' if k.startswith('M') else 'diagnostic') and r['scope']=='snapshot' and
              r['date_basis']=='full_query_snapshot' and r['methodology_version']=='1.0' and
              r['period_start']==r['period_end']==NULL and all(r[p]==NULL for p in PARTS))
        ok=status(k,good) and ok
    ok=status('independent_invariants',inv) and ok
    if args.session_results:
        prior=read(args.session_results,RESULT_FIELDS)
        qrows=[r for r in prior if r['record_id']=='D_Q']
        same=(len(qrows)==1 and qrows[0]['scope']=='snapshot' and qrows[0]['methodology_version']=='1.0' and
              qrows[0]['date_basis']=='full_session_snapshot' and nullable(qrows[0]['numerator'],int)==ex['D_Q'][0])
        ok=status('cross_stage_query_count',same) and ok
    return ok

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--results',type=Path,required=True); p.add_argument('--control',type=Path,required=True)
    p.add_argument('--session-results',type=Path)
    try: ok=check(p.parse_args())
    except (OSError,ValueError,TypeError,KeyError,OverflowError,csv.Error):
        print('local_validation_input: FAIL (inspect local TSV files)'); ok=False
    status('query_metrics_validation',ok)
    return 0 if ok else 1

if __name__=='__main__': raise SystemExit(main())
