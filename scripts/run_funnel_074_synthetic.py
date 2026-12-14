"""Synthetic-only tests for snapshot M15/M23–M26. No production fact reads."""
import argparse
import sys
from collections import Counter
from itertools import product
import run_funnel_071_synthetic as syn
import run_funnel_072_synthetic as m14
import run_funnel_073_synthetic as attr

MAIN='10_m15_attributed_metrics.sql'
LINK_FIELDS=[('session_id_hash','String'),('action_source_file_version','String'),('action_source_row_number','UInt64'),('action_type','String'),('product_sku','Nullable(String)'),('action_epoch_ms','Nullable(Int64)'),('attribution_status','String'),('selected_query_source_file_version','Nullable(String)'),('selected_query_source_row_number','Nullable(UInt64)'),('selected_query_epoch_ms','Nullable(Int64)')]
FLAGS=('in_h','n2_flag','n3_flag','n4_flag','tie_n3_only','tie_inclusive_n4_only','tie_fixed_n4_only','tie_n4_only')

def sid(r): return r['session_id_hash']
def valid(r): return bool(syn.HEX.fullmatch(sid(r)))
def vt(r): return r['timestamp_valid']==1 and r['event_epoch_ms'] is not None
def known(r): return r['clicked_skus_status'] in syn.KNOWN and r['product_skus_status'] in syn.KNOWN
def ak(r): return (r['action_source_file_version'],r['action_source_row_number'])
def qk(r): return (r['selected_query_source_file_version'],r['selected_query_source_row_number'])
def project(rows): return [{k:r[k] for k,_ in LINK_FIELDS} for r in rows]

def inclusive_reference(b,q):
    """Independent brute-force weak counterfactual, allowing q time == action time."""
    out=[]
    for a in b:
        if not valid(a) or a['product_action_value'] not in ('add','purchase'): continue
        sku=a['product_sku']; tm=a['event_epoch_ms']
        matches=[x for x in q if sid(x)==sid(a) and vt(x) and known(x) and vt(a)
                 and isinstance(sku,str) and syn.HEX.fullmatch(sku) and sku in x['clicked_skus'] and sku in x['product_skus'] and x['event_epoch_ms']<=tm]
        extreme=[x for x in matches if x['event_epoch_ms']==max(v['event_epoch_ms'] for v in matches)]
        w=extreme[0] if len(extreme)==1 else None
        out.append(dict(session_id_hash=sid(a),action_source_file_version=syn.key(a)[0],action_source_row_number=syn.key(a)[1],action_type=a['product_action_value'],product_sku=sku,action_epoch_ms=tm,
            attribution_status='attributed' if w else 'ambiguous_query_tie' if extreme else 'no_eligible_query',selected_query_source_file_version=syn.key(w)[0] if w else None,selected_query_source_row_number=syn.key(w)[1] if w else None,selected_query_epoch_ms=w['event_epoch_ms'] if w else None))
    return sorted(out,key=ak)

def pair_exists(adds,purchases,strict):
    return any(sid(a)==sid(p) and qk(a)==qk(p) and a['product_sku']==p['product_sku'] and
               (a['selected_query_epoch_ms']<a['action_epoch_ms']<p['action_epoch_ms'] if strict else a['selected_query_epoch_ms']<=a['action_epoch_ms']<=p['action_epoch_ms'])
               for a,p in product(adds,purchases))

def reference(b,q):
    """Set algebra and exhaustive action pairs, independent of SQL grouping."""
    b=[r for r in b if valid(r)]; q=[r for r in q if valid(r)]
    B={sid(r) for r in b}; S={sid(r) for r in q}; H=B&S
    E={syn.key(r) for r in q if sid(r) in H and known(r) and vt(r)}
    N2={sid(r) for r in q if sid(r) in H and known(r) and set(r['clicked_skus'])&set(r['product_skus'])}
    strict=attr.oracle(b,q); weak=inclusive_reference(b,q)
    aw=[r for r in strict if r['attribution_status']=='attributed' and r['action_type']=='add']
    pw=[r for r in strict if r['attribution_status']=='attributed' and r['action_type']=='purchase']
    wa=[r for r in weak if r['attribution_status']=='attributed' and r['action_type']=='add']
    wp=[r for r in weak if r['attribution_status']=='attributed' and r['action_type']=='purchase']
    syn.check(all(qk(r) in E for r in aw+pw),'strict winners subset E')
    flags=[]
    for s in sorted(B|S):
        a=[r for r in aw if sid(r)==s]; p=[r for r in pw if sid(r)==s]; aa=[r for r in wa if sid(r)==s]; pp=[r for r in wp if sid(r)==s]
        n3=s in N2 and bool(a); n4=n3 and pair_exists(a,p,True)
        t3=s in N2 and bool(aa) and not n3
        ti=s in N2 and pair_exists(aa,pp,False) and not n4
        tf=s in N2 and pair_exists(a,p,False) and not n4
        flags.append(dict(zip(('session_id_hash',*FLAGS),(s,*map(int,(s in H,s in N2,n3,n4,t3,ti,tf,ti or tf))))))
    count=lambda k:sum(r[k] for r in flags)
    ns=[count(k) for k in FLAGS[:4]]
    base,_=syn.oracle(b,q); seq,seq_flags=m14.reference(b,q)
    seq_by={r['session_id_hash']:r for r in seq_flags}
    syn.check(all(r[k]<=seq_by[r['session_id_hash']][k] for r in flags for k in FLAGS[:4]),'M15 per-session subset of M14')
    syn.check(ns==sorted(ns,reverse=True) and ns[0]==base[0]['d_h'] and all(x<=y['sessions_count'] for x,y in zip(ns,seq)),'M15 monotonic/subset')
    empty=base[0]['d_h_known_empty']; unknown=base[0]['d_h_unknown']
    A=sum(r['product_action_value']=='add' for r in b); P=sum(r['product_action_value']=='purchase' for r in b)
    pw_s=len({sid(r) for r in pw}); pw_q=len({qk(r) for r in pw})
    common=dict(model_id='last_touch',scope='snapshot',period_start=None,period_end=None,methodology_version='1.0')
    diagnostics=dict(d_tie_n3_only=count('tie_n3_only'),d_tie_n4_only=count('tie_n4_only'),d_tie_inclusive_n4_only=count('tie_inclusive_n4_only'),d_tie_fixed_n4_only=count('tie_fixed_n4_only'))
    funnel=[]
    for i,n in enumerate(ns):
        prev=ns[max(0,i-1)]
        funnel.append(dict(common,record_id='M15',date_basis='full_session_snapshot',stage=i+1,sessions_count=n,cumulative_denominator=ns[0],step_denominator=prev,cumulative_rate=syn.rate(n,ns[0]),step_rate=syn.rate(n,prev),loss_count=prev-n if i else None,loss_rate=syn.rate(prev-n,prev) if i else None,d_h_known_empty=empty,d_h_unknown=unknown,known_empty_rate=syn.rate(empty,len(H)),unknown_rate=syn.rate(unknown,len(H)),**diagnostics))
    components={'M23':(len(pw),P,'full_action_snapshot'),'M24':(pw_s,len(B),'full_session_snapshot'),'M25':(pw_q,len(E),'full_query_snapshot'),'M26':(len(aw),A,'full_action_snapshot')}
    metrics=[dict(common,record_id=k,date_basis=basis,numerator=n,denominator=d,value=syn.rate(n,d),unit='percent') for k,(n,d,basis) in components.items()]
    status=Counter(r['attribution_status'] for r in strict)
    totals=dict(d_b=len(B),d_h=len(H),d_q=len(q),d_add_rows=A,d_purchase_rows=P,d_e=len(E),d_h_known_empty=empty,d_h_unknown=unknown,n2=ns[1],n3=ns[2],n4=ns[3],**diagnostics,d_attributed_add=len(aw),d_attributed_purchase=len(pw),d_attributed_purchase_sessions=pw_s,d_attributed_purchase_queries=pw_q,d_ambiguous_rows=status['ambiguous_query_tie'],d_no_eligible_rows=status['no_eligible_query'],d_bad_action_sessions=0)
    return funnel,metrics,flags,totals,project(strict),weak

def render(b,q,a,w,final):
    text=(syn.SQL/MAIN).read_text(encoding='utf-8-sig')
    for marker,value in [('/*__B_SOURCE__*/',syn.source(b,syn.B_FIELDS)),('/*__Q_SOURCE__*/',syn.source(q,syn.Q_FIELDS)),('/*__A_SOURCE__*/',syn.source(a,LINK_FIELDS)),('/*__W_SOURCE__*/',syn.source(w,LINK_FIELDS)),('/*__FINAL_SELECT__*/',final)]:
        syn.check(text.count(marker)==1,'template marker mismatch'); text=text.replace(marker,value)
    return text

def sql_links(b,q):
    sql=attr.render(b,q)
    a=project(syn.query(sql))
    old='AND 1 PRECEDING'; syn.check(sql.count(old)==1,'weak counterfactual template changed')
    # Only for diagnostics: keep identical query/SKU rules and tie policy, allow q=a.
    w=project(syn.query(sql.replace(old,'AND CURRENT ROW')))
    return sorted(a,key=ak),sorted(w,key=ak)

def cases():
    b,q=syn.normalize(syn.load('metrics_synthetic_fixture.json'))
    out=[('base',b,q)]
    for i in (71,72,73,74):
        bs,qs=syn.normalize(syn.load(f'funnel_0{i}_edges.json')); out.append((f'edges_0{i}',bs,qs))
    out.extend([('empty',[],[]),('browsing_only',b,[]),('search_only',[],q),('disjoint',b,[dict(r,session_id_hash='F'*64) for r in q])])
    return out

def run():
    p=argparse.ArgumentParser(); p.add_argument('--reference-only',action='store_true'); args=p.parse_args()
    all_cases=[(name,b,q,reference(b,q)) for name,b,q in cases()]
    base=all_cases[0][3]; pinned=syn.load('metrics_expected_results.json')
    syn.check([r['sessions_count'] for r in base[0]]==pinned['funnels']['M15'],'M15 fixed base')
    for r in base[1]: syn.check([r['numerator'],r['denominator']]==pinned['ratio_components'][r['record_id']],'fixed base metric '+r['record_id'])
    edges=next(ref for name,b,q,ref in all_cases if name=='edges_074'); fixture=syn.load('funnel_074_edges.json')
    by_sid={r['session_id_hash']:r for r in edges[2] if r['in_h']}
    syn.check(set(by_sid)=={syn.encode(k,'session') for k in fixture['expected_h_flags']},'pinned H population')
    for name,v in fixture['expected_h_flags'].items(): syn.check([by_sid[syn.encode(name,'session')][k] for k in FLAGS[1:]]==v,'fixed edge '+name)
    for r in edges[1]: syn.check([r['numerator'],r['denominator']]==fixture['expected_components'][r['record_id']],'fixed edge metric '+r['record_id'])
    print('m15_and_attribution_metrics_python_fixed_references: PASS',flush=True)
    if args.reference_only: return
    syn.environment()
    flags='SELECT session_id_hash,'+','.join('toUInt8('+k+') AS '+k for k in FLAGS)+' FROM classified ORDER BY session_id_hash'
    for name,b,q,(f,m,fl,t,a,w) in all_cases:
        actual_a,actual_w=sql_links(b,q)
        syn.compare(actual_a,a,name+' strict links'); syn.compare(actual_w,w,name+' inclusive diagnostic links')
        for final,exp in [('SELECT * FROM funnel_output ORDER BY stage',f),('SELECT * FROM metric_output ORDER BY record_id',m),(flags,fl),('SELECT * FROM totals',[t])]:
            syn.compare(syn.query(render(b,q,actual_a,actual_w,final)),exp,name+' '+final)
        print(name+': PASS (4 funnel rows, 4 KPI rows, exact session flags and components)',flush=True)
    name,b,q,(f,m,fl,t,a,w)=next(x for x in all_cases if x[0]=='edges_074')
    for final,exp in [('SELECT * FROM funnel_output ORDER BY stage',f),('SELECT * FROM metric_output ORDER BY record_id',m),(flags,fl)]:
        syn.compare(syn.query(render(b[::-1],q[::-1],a[::-1],w[::-1],final)),exp,'reversed input')
        syn.compare(syn.query(render(b,q,a,w,final)),exp,'repeat')
    print('m15_order_and_repeat: PASS',flush=True)
    # Deliberately duplicate an input action. Per-session count guard must flag it.
    bad=syn.query(render(b,q,a+[a[0]],w,'SELECT d_bad_action_sessions FROM totals'))
    syn.check(bad==[{'d_bad_action_sessions':1}],'duplicate input action guard')
    print('m15_action_count_negative: PASS',flush=True)
    print('funnel_074_synthetic: PASS; production: NOT_RUN',flush=True)

if __name__=='__main__':
    try: run()
    except Exception as e:
        print('funnel_074_synthetic: FAIL ('+str(e)+')',file=sys.stderr); sys.exit(1)
