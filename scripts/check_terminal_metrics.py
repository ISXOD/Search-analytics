"""Local M11 control; stdout contains only technical statuses."""
import argparse
import csv
import math
from pathlib import Path

NULL = r'\N'
PARTS = ('m08_search_numerator','m08_search_denominator','m08_nonsearch_numerator','m08_nonsearch_denominator')
FIELDS = {'record_id','record_type','scope','date_basis','period_start','period_end','numerator','denominator','value','unit','methodology_version',*PARTS}
KEYS = ('in_b','in_q','bad_time','search_priority','browsing_priority')
COUNTS = ('session_count','browsing_rows','query_rows')

def read(path, fields):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        r = csv.DictReader(stream, delimiter='\t', quoting=csv.QUOTE_NONE)
        if r.fieldnames is None or len(r.fieldnames)!=len(fields) or set(r.fieldnames)!=set(fields):
            raise ValueError('invalid header')
        rows=list(r)
        if any(None in row or any(v is None for v in row.values()) for row in rows):
            raise ValueError('invalid row')
        return rows

def status(label, ok):
    print(label+': '+('PASS' if ok else 'FAIL'))
    return ok

def nullable(v, fn):
    return None if v==NULL else fn(v)

def control_expected(rows):
    seen=set(); u=b=s=h=br=q=t=nt=tie=bad=0
    for row in rows:
        key=tuple(int(row[k]) for k in KEYS)
        ib,iq,bt,sp,bp=key
        n,nb,nq=(int(row[k]) for k in COUNTS)
        if (key in seen or any(v not in (0,1) for v in key) or not (ib or iq)
                or n<=0 or nb<0 or nq<0 or (nb>=n if ib else nb==0) is False
                or (nq>=n if iq else nq==0) is False or sp<bp
                or (not ib and (sp!=1 or bp!=1)) or (not iq and (sp!=0 or bp!=0))):
            raise ValueError('invalid control group')
        seen.add(key); u+=n; b+=ib*n; s+=iq*n; br+=nb; q+=nq
        if ib and iq:
            h+=n
            if bt: bad+=n
            elif sp!=bp: tie+=n
            elif sp: t+=n
            else: nt+=n
    eligible=t+nt
    out={}
    def put(k,n,d=None,unit='sessions'):
        out[k]=(n,d,float(n) if d is None else 100*n/d if d else None,unit)
    put('M11',t,eligible,'percent')
    for k,n in [('U',u),('B',b),('S',s),('H',h),('H_TERMINAL',t),('H_NONTERMINAL',nt),('H_TIE',tie),('H_INVALID_TIME',bad),('H_ELIGIBLE',eligible)]:
        put('D_'+k,n)
    put('D_B_ROWS',br,unit='rows'); put('D_Q',q,unit='queries')
    put('D_H_ELIGIBLE_COVERAGE',eligible,h,'percent')
    inv=(u==b+s-h and 0<=h<=min(b,s) and b<=br and s<=q and h==t+nt+tie+bad and 0<=t<=eligible<=h)
    return out,inv

def check(args):
    ex,inv=control_expected(read(args.control,set(KEYS+COUNTS)))
    rows=read(args.results,FIELDS); ids=[r['record_id'] for r in rows]
    if not status('result_schema_and_ids',len(ids)==len(ex) and len(set(ids))==len(ids) and set(ids)==set(ex)):
        return False
    ok=True
    for r in sorted(rows,key=lambda r:r['record_id']):
        k=r['record_id']; n,d,v,u=ex[k]; actual=nullable(r['value'],float)
        value_ok=actual is None if v is None else actual is not None and math.isfinite(actual) and abs(actual-v)<=1e-9
        good=(nullable(r['numerator'],int)==n and nullable(r['denominator'],int)==d and value_ok and r['unit']==u
              and r['record_type']==('metric' if k=='M11' else 'diagnostic') and r['scope']=='snapshot'
              and r['date_basis']=='full_session_snapshot' and r['methodology_version']=='1.0'
              and r['period_start']==r['period_end']==NULL and all(r[p]==NULL for p in PARTS))
        ok=status(k,good) and ok
    ok=status('independent_invariants',inv) and ok
    for path,keys,label,basis in [(args.session_results,('D_U','D_B','D_S','D_H','D_B_ROWS','D_Q'),'cross_stage_session_populations','full_session_snapshot'),(args.query_results,('D_Q',),'cross_stage_query_count','full_query_snapshot')]:
        prior=read(path,FIELDS)
        good=True
        for k in keys:
            found=[r for r in prior if r['record_id']==k]
            good &= (len(found)==1 and found[0]['scope']=='snapshot' and found[0]['date_basis']==basis
                     and found[0]['methodology_version']=='1.0' and found[0]['record_type']=='diagnostic'
                     and nullable(found[0]['numerator'],int)==ex[k][0] and found[0]['denominator']==NULL)
        ok=status(label,good) and ok
    return ok

def main():
    p=argparse.ArgumentParser()
    for name in ('results','control','session-results','query-results'):
        p.add_argument('--'+name,type=Path,required=True)
    try: ok=check(p.parse_args())
    except (OSError,ValueError,TypeError,KeyError,OverflowError,csv.Error):
        print('local_validation_input: FAIL (inspect local TSV files)'); ok=False
    status('terminal_metrics_validation',ok)
    return 0 if ok else 1

if __name__=='__main__': raise SystemExit(main())
