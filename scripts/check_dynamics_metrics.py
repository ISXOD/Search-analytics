"""Stage 06.5: reconcile daily/weekly components and validated snapshots locally.
No data values, dates or file contents are printed. Python standard library only.
"""
import argparse
import csv
import math
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

NULL = r'\N'
PARTS = ('m08_search_numerator','m08_search_denominator','m08_nonsearch_numerator','m08_nonsearch_denominator')
FIELDS = {'record_id','record_type','scope','date_basis','period_start','period_end','numerator','denominator','value','unit','methodology_version',*PARTS}
SESSION = set('M01 M02 M03 M04 M05 M06 M07 M08 D_U D_B D_S D_H D_N D_SEARCH_ONLY D_Q D_B_ROWS D_BA D_BP D_ADD_ROWS D_PURCHASE_ROWS D_ADOPTION_B'.split())
TERMINAL = set('M11 D_U D_B D_S D_H D_Q D_B_ROWS D_H_TERMINAL D_H_NONTERMINAL D_H_TIE D_H_INVALID_TIME D_H_ELIGIBLE D_H_ELIGIBLE_COVERAGE'.split())
QUERY = set('M09 M12 M18 M19 M20 M21 M22 D_Q D_INVALID_SESSION_ID_ROWS D_BAD_ARRAY_ROWS D_CLICK_PRESENT D_CLICK_EXPLICIT_EMPTY D_CLICK_MISSING D_CLICK_INVALID D_RESULT_PRESENT D_RESULT_EXPLICIT_EMPTY D_RESULT_MISSING D_RESULT_INVALID D_COMPARABLE_COVERAGE D_COMPARABLE_CLICK_COVERAGE D_CLICK_POSITIVE_LOWER D_CLICK_POSITIVE_UPPER D_RESULT_POSITIVE_LOWER D_RESULT_POSITIVE_UPPER'.split())
COUNTS = {'sessions','queries','rows'}
TOL = 1e-9

def require(ok):
    if not ok: raise ValueError('validation failed')

def parse(v, fn): return None if v == NULL else fn(v)

def count(v):
    n = int(v); require(n >= 0); return n

def near(a,b):
    return a is None if b is None else a is not None and math.isfinite(a) and abs(a-b)<=TOL

def read(path, basis, scopes):
    groups = defaultdict(dict)
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)
        require(reader.fieldnames is not None and len(reader.fieldnames)==len(FIELDS) and set(reader.fieldnames)==FIELDS)
        for r in reader:
            require(None not in r and all(v is not None for v in r.values()))
            k,scope=r['record_id'],r['scope']; unit=r['unit']
            require(r['date_basis']==basis and scope in scopes and r['methodology_version']=='1.0')
            require(r['record_type']==('metric' if k.startswith('M') else 'diagnostic'))
            d=parse(r['period_start'],date.fromisoformat); end=parse(r['period_end'],date.fromisoformat)
            if scope=='snapshot' or d is None: require(d is None and end is None)
            else:
                require(end==d+timedelta(days=1 if scope=='day' else 7))
                if scope=='week': require(d.weekday()==0)
            n,den=(parse(r[c],count) for c in ('numerator','denominator'))
            parts=tuple(parse(r[c],count) for c in PARTS)
            v=parse(r['value'],float)
            if k=='M08':
                require(unit=='percentage_points' and n is None and den is None and all(x is not None for x in parts))
                a,b,c,e=parts; require(a<=b and c<=e)
                expected=100*(a/b-c/e) if b and e else None
            else:
                require(parts==(None,)*4 and n is not None)
                if unit in COUNTS: require(den is None); expected=float(n)
                else:
                    require(unit in {'percent','queries_per_session','entries_per_query'} and den is not None)
                    if unit=='percent': require(n<=den)
                    if den==0: require(n==0)
                    expected=n*(100 if unit=='percent' else 1)/den if den else None
            require(near(v,expected)); key=(scope,d)
            require(k not in groups[key]); groups[key][k]=(n,den,parts,unit)
    return dict(groups)

def snapshot(path,basis,ids):
    g=read(path,basis,{'snapshot'}); require(set(g)=={('snapshot',None)})
    out=g['snapshot',None]; require(set(out)==ids); return out

def check_group(g, ref, kind):
    require(set(g)==set(ref) and all(g[k][3]==ref[k][3] for k in g))
    def n(k): return g[k][0]
    def d(k): return g[k][1]
    def pair(k,a,b): require((n(k),d(k))==(a,b))
    if kind=='session':
        u,b,s,h,ns,so,q,br,ba,bp,ar,pr=(n('D_'+k) for k in ('U','B','S','H','N','SEARCH_ONLY','Q','B_ROWS','BA','BP','ADD_ROWS','PURCHASE_ROWS'))
        require(u==b+s-h and b==h+ns and s==h+so and b<=br and s<=q and ba<=min(b,ar) and bp<=min(b,pr) and ar+pr<=br)
        pair('M01',s,u); pair('M02',q,u); pair('M03',q,s); pair('M04',ba,b); pair('M05',bp,b)
        pair('M06',n('M06'),h); pair('M07',n('M07'),ns); require(n('M06')+n('M07')==bp)
        require(g['M08'][2]==(n('M06'),h,n('M07'),ns)); pair('D_ADOPTION_B',h,b)
        t,nt,tie,invalid,eligible=(n('D_H_'+k) for k in ('TERMINAL','NONTERMINAL','TIE','INVALID_TIME','ELIGIBLE'))
        require(h==t+nt+tie+invalid and eligible==t+nt)
        pair('M11',t,eligible); pair('D_H_ELIGIBLE_COVERAGE',eligible,h)
    else:
        q=n('D_Q'); cp,ce,cm,ci=(n('D_CLICK_'+k) for k in ('PRESENT','EXPLICIT_EMPTY','MISSING','INVALID'))
        rp,re,rm,ri=(n('D_RESULT_'+k) for k in ('PRESENT','EXPLICIT_EMPTY','MISSING','INVALID'))
        require(cp+ce+cm+ci==rp+re+rm+ri==q and n('D_BAD_ARRAY_ROWS')==0)
        for k in ('CLICK','RESULT'):
            for status in ('PRESENT','EXPLICIT_EMPTY','MISSING','INVALID'): require(d('D_'+k+'_'+status)==q)
        kc,kr=cp+ce,rp+re
        pair('M09',cp,kc); pair('M18',kc,q); pair('M20',re,kr); pair('M21',kr,q)
        require(d('M12')==d('M19')==kc and cp<=n('M19')<=n('M12'))
        comp=n('D_COMPARABLE_COVERAGE'); pos=n('D_COMPARABLE_CLICK_COVERAGE')
        pair('D_COMPARABLE_COVERAGE',comp,q); pair('D_COMPARABLE_CLICK_COVERAGE',pos,cp)
        require(max(0,kc+kr-q)<=comp<=min(kc,kr) and max(0,cp+kr-q)<=pos<=min(comp,cp))
        pair('M22',n('M22'),pos)
        pair('D_CLICK_POSITIVE_LOWER',cp,q); pair('D_CLICK_POSITIVE_UPPER',cp+cm+ci,q)
        pair('D_RESULT_POSITIVE_LOWER',rp,q); pair('D_RESULT_POSITIVE_UPPER',rp+rm+ri,q)

def combine(groups, ref):
    out={}
    for k,(n,d,p,u) in ref.items():
        cells=[g[k] for g in groups]
        def s(idx, template):
            return None if template is None else sum(c[idx] for c in cells)
        parts=tuple(None if x is None else sum(c[2][i] for c in cells) for i,x in enumerate(p))
        out[k]=(s(0,n),s(1,d),parts,u)
    return out

def verify(groups, ref, kind):
    day={d:g for (s,d),g in groups.items() if s=='day'}
    week={d:g for (s,d),g in groups.items() if s=='week'}
    for (scope,d),g in groups.items():
        check_group(g,ref,kind)
        if kind=='session':
            require(g['D_H_INVALID_TIME'][0]==(g['D_H'][0] if d is None else 0))
        # No artificial empty calendar periods.
        require(g['D_U'][0]>0 if kind=='session' else g['D_Q'][0]+g['D_INVALID_SESSION_ID_ROWS'][0]>0)
    buckets=defaultdict(list)
    for d,g in day.items(): buckets[None if d is None else d-timedelta(days=d.weekday())].append(g)
    return {
        'period_schema_and_invariants': True,
        'daily_to_snapshot': combine(list(day.values()),ref)==ref,
        'weekly_to_snapshot': combine(list(week.values()),ref)==ref,
        'daily_to_each_week': set(buckets)==set(week) and all(combine(gs,ref)==week[d] for d,gs in buckets.items()),
        'unknown_daily_weekly': (None in day)==(None in week) and (None not in day or day[None]==week[None]),
    }

def check(a):
    s=snapshot(a.session_results,'full_session_snapshot',SESSION)
    t=snapshot(a.terminal_results,'full_session_snapshot',TERMINAL)
    q=snapshot(a.query_results,'full_query_snapshot',QUERY)
    require(all(s[k]==t[k] for k in s.keys() & t.keys()))
    require(s['D_Q']==q['D_Q']); ref={**s,**t}
    print('snapshot_references: PASS')
    sg=read(a.session_dynamics,'session_cohort_start',{'day','week'})
    qg=read(a.query_dynamics,'query_timestamp',{'day','week'})
    ok=True
    for kind,g,r in [('session',sg,ref),('query',qg,q)]:
        for label,result in verify(g,r,kind).items():
            print(f'{kind}_{label}: '+('PASS' if result else 'FAIL')); ok &= result
    # Across bases compare total queries, not individual calendar dates.
    for scope in ('day','week'):
        same=sum(g['D_Q'][0] for (s,_),g in sg.items() if s==scope)==sum(g['D_Q'][0] for (s,_),g in qg.items() if s==scope)
        print(f'cross_basis_{scope}_query_total: '+('PASS' if same else 'FAIL')); ok &= same
    return ok

def main():
    p=argparse.ArgumentParser()
    for name in ('session-dynamics','query-dynamics','session-results','query-results','terminal-results'):
        p.add_argument('--'+name,type=Path,required=True)
    try: ok=check(p.parse_args())
    except (OSError,ValueError,TypeError,KeyError,OverflowError,csv.Error):
        print('local_validation_input_or_invariants: FAIL (inspect local files)'); ok=False
    print('dynamics_metrics_validation: '+('PASS' if ok else 'FAIL'))
    return 0 if ok else 1

if __name__=='__main__': raise SystemExit(main())
