"""Stage 06.6: reconcile boundary scenarios with validated snapshots.
Requires the Stage 06.5 validator in scripts/. No business values on stdout.
"""
import argparse
import csv
from pathlib import Path
from check_dynamics_metrics import (
    read, snapshot, check_group, require, SESSION, TERMINAL, QUERY,
)

BASIS = 'full_snapshot_boundary_sensitivity'
SCOPES = ('baseline', 'exclude_1h', 'exclude_24h', 'exclude_log_1h', 'exclude_log_24h')
# Per-log edge exclusions contain the corresponding global edge exclusions.
SUBSETS = (('baseline','exclude_1h'), ('baseline','exclude_log_1h'),
           ('exclude_1h','exclude_24h'), ('exclude_log_1h','exclude_log_24h'),
           ('exclude_1h','exclude_log_1h'), ('exclude_24h','exclude_log_24h'))


def difference(parent, child):
    """Component-wise removed population (never subtract ratios)."""
    def sub(a,b):
        if a is None:
            require(b is None); return None
        require(b is not None and 0 <= b <= a)
        return a-b
    out={}
    for k,(n,d,p,u) in parent.items():
        cn,cd,cp,cu=child[k]; require(u==cu)
        out[k]=(sub(n,cn),sub(d,cd),tuple(sub(a,b) for a,b in zip(p,cp)),u)
    return out


def value(cell):
    n,d,p,u=cell
    if u=='percentage_points':
        a,b,c,e=p
        return 100*(a/b-c/e) if b and e else None
    if d is None: return n
    return n*(100 if u=='percent' else 1)/d if d else None


def write_comparison(path, groups):
    base=groups['baseline']; metrics=sorted(k for k in base if k.startswith('M'))
    # Exclusive creation: never replace an earlier report.
    with path.open('x',encoding='utf-8',newline='') as f:
        w=csv.writer(f,delimiter='\t',lineterminator='\n')
        w.writerow(('scope','record_id','unit','baseline_value','scenario_value','delta',
                    'delta_unit','excluded_sessions','excluded_queries','excluded_session_percent','excluded_query_percent'))
        for scope in SCOPES:
            g=groups[scope]; u=base['D_U'][0]; q=base['D_Q'][0]
            du=u-g['D_U'][0]; dq=q-g['D_Q'][0]
            for k in metrics:
                bv,sv=value(base[k]),value(g[k]); unit=g[k][3]
                delta=sv-bv if sv is not None and bv is not None else None
                row=(scope,k,unit,bv,sv,delta,'percentage_points' if unit=='percent' else unit,
                     du,dq,100*du/u if u else None,100*dq/q if q else None)
                w.writerow([r'\N' if x is None else x for x in row])


def check(a):
    s=snapshot(a.session_results,'full_session_snapshot',SESSION)
    t=snapshot(a.terminal_results,'full_session_snapshot',TERMINAL)
    q=snapshot(a.query_results,'full_query_snapshot',QUERY)
    require(all(s[k]==t[k] for k in s.keys() & t.keys()))
    require(s['D_Q']==q['D_Q']); sr={**s,**t}
    # Boundary output covers valid-ID populations only. Invalid-ID rows remain
    # in the original query snapshot's diagnostics, not in the scenarios.
    qr={k:v for k,v in q.items() if k!='D_INVALID_SESSION_ID_ROWS'}
    ref={**sr,**qr}; require(len(ref)==50)
    print('snapshot_references: PASS')
    raw=read(a.results,BASIS,set(SCOPES))
    require(set(raw)=={(x,None) for x in SCOPES})
    groups={x:raw[x,None] for x in SCOPES}
    def invariants(g):
        require(set(g)==set(ref))
        check_group({k:g[k] for k in sr},sr,'session')
        check_group({k:g[k] for k in qr},qr,'query')
    for scope,g in groups.items():
        invariants(g)
        print(scope+'_schema_and_invariants: PASS')
    require(groups['baseline']==ref)
    print('baseline_to_snapshot: PASS')
    for parent,child in SUBSETS:
        removed=difference(groups[parent],groups[child])
        invariants(removed)
        print(parent+'_to_'+child+'_component_reconciliation: PASS')
    print('nested_population_counts: PASS')
    print('excluded_population_invariants: PASS')
    if a.comparison is not None:
        write_comparison(a.comparison,groups)
        print('local_comparison_written: PASS')


def main():
    p=argparse.ArgumentParser()
    for name in ('results','session-results','query-results','terminal-results'):
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--comparison',type=Path)
    try:
        check(p.parse_args()); ok=True
    except (OSError,ValueError,TypeError,KeyError,OverflowError,csv.Error):
        print('local_validation_input_or_invariants: FAIL (inspect local files)'); ok=False
    print('boundary_metrics_validation: '+('PASS' if ok else 'FAIL'))
    return 0 if ok else 1


if __name__=='__main__': raise SystemExit(main())
