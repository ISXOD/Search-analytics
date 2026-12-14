"""M14 synthetic-only runner. Reuse 07.1 fixture encoding and client; no live fact reads."""
import argparse
import sys
import run_funnel_071_synthetic as syn


def valid_time(r):
    return r['timestamp_valid']==1 and r['event_epoch_ms'] is not None


def reference(b,q):
    # Independent exhaustive enumeration of coherent pairs/triples; synthetic only.
    b=[r for r in b if syn.HEX.fullmatch(r['session_id_hash'])]
    q=[r for r in q if syn.HEX.fullmatch(r['session_id_hash'])]
    B={r['session_id_hash'] for r in b}; S={r['session_id_hash'] for r in q}
    flags=[]; max_add=0
    for s in sorted(B|S):
        bs=[r for r in b if r['session_id_hash']==s]
        qs=[r for r in q if r['session_id_hash']==s]
        pos=[r for r in qs if r['clicked_skus_status'] in syn.KNOWN and r['clicked_skus']]
        qt=[r['event_epoch_ms'] for r in pos if valid_time(r)]
        at=[r['event_epoch_ms'] for r in bs if r['product_action_value']=='add' and valid_time(r)]
        pt=[r['event_epoch_ms'] for r in bs if r['product_action_value']=='purchase' and valid_time(r)]
        max_add=max(max_add,len(at))
        h=s in B and s in S
        n2=h and bool(pos)
        n3=n2 and any(x<y for x in qt for y in at)
        n4=n2 and any(x<y<z for x in qt for y in at for z in pt)
        w3=n2 and any(x<=y for x in qt for y in at)
        w4=n2 and any(x<=y<=z for x in qt for y in at for z in pt)
        flags.append(dict(session_id_hash=s,in_h=int(h),n2_flag=int(n2),n3_flag=int(n3),n4_flag=int(n4),weak_n3=int(w3),weak_n4=int(w4),tie_n3_only=int(w3 and not n3),tie_n4_only=int(w4 and not n4)))
    # Population reference from already verified 07.1 independent set oracle.
    m13,_=syn.oracle(b,q)
    common={k:m13[0][k] for k in ('d_u','d_b','d_s','d_h','d_b_rows','d_q','d_add_rows','d_purchase_rows','d_ba','d_bp','d_h_known_empty','d_h_unknown','known_empty_rate','unknown_rate')}
    count=lambda k:sum(r[k] for r in flags)
    ns=[count(k) for k in ('in_h','n2_flag','n3_flag','n4_flag')]
    prev13=[r['sessions_count'] for r in m13]
    syn.check(ns[:2]==prev13[:2] and all(x<=y for x,y in zip(ns,prev13)) and ns==sorted(ns,reverse=True),'M14 subset/monotonic')
    common.update(d_weak_n3=count('weak_n3'),d_weak_n4=count('weak_n4'),d_tie_n3_only=count('tie_n3_only'),d_tie_n4_only=count('tie_n4_only'),d_max_valid_add_rows_per_session=max_add)
    out=[]
    for i,n in enumerate(ns):
        p=ns[max(0,i-1)]
        out.append(dict(common,record_id='M14',model_id='sequential',scope='snapshot',date_basis='full_session_snapshot',period_start=None,period_end=None,methodology_version='1.0',stage=i+1,sessions_count=n,cumulative_denominator=ns[0],step_denominator=p,cumulative_rate=syn.rate(n,ns[0]),step_rate=syn.rate(n,p),loss_count=p-n if i else None,loss_rate=syn.rate(p-n,p) if i else None))
    return out,flags


def render(b,q,final='SELECT * FROM funnel_output ORDER BY stage'):
    template=(syn.SQL/'04_sequential_m14.sql').read_text(encoding='utf-8-sig')
    for marker,value in [('/*__B_SOURCE__*/',syn.source(b,syn.B_FIELDS)),('/*__Q_SOURCE__*/',syn.source(q,syn.Q_FIELDS)),('/*__FINAL_SELECT__*/',final)]:
        syn.check(template.count(marker)==1,'template marker mismatch')
        template=template.replace(marker,value)
    return template


def run():
    parser=argparse.ArgumentParser(); parser.add_argument('--reference-only',action='store_true'); args=parser.parse_args()
    b,q=syn.normalize(syn.load('metrics_synthetic_fixture.json'))
    eb,eq=syn.normalize(syn.load('funnel_071_edges.json'))
    extra=syn.load('funnel_072_edges.json'); xb,xq=syn.normalize(extra)
    expected=syn.load('metrics_expected_results.json')
    base,bflags=reference(b,q)
    syn.check([r['sessions_count'] for r in base]==expected['funnels']['M14'],'base M14 expected mismatch')
    _,xflags=reference(xb,xq)
    by_session={r['session_id_hash']:r for r in xflags if r['in_h']}
    keys=('n2_flag','n3_flag','n4_flag','tie_n3_only','tie_n4_only')
    pinned={syn.encode(s,'session'):v for s,v in extra['expected_h_flags'].items()}
    syn.check(set(by_session)==set(pinned),'extra H membership')
    for s,values in pinned.items():
        syn.check([by_session[s][k] for k in keys]==values,'pinned extra case mismatch')
    scenarios=[('base',b,q),('edges_071',eb,eq),('edges_072',xb,xq),('empty',[],[]),('browsing_only',b,[]),('search_only',[],q),('disjoint',[r for r in xb if r['session_id']=='b_only'],[r for r in xq if r['session_id']=='q_only'])]
    # Validate all reference scenarios before contacting ClickHouse.
    expected_cases=[(name,bs,qs,*reference(bs,qs)) for name,bs,qs in scenarios]
    print('m14_python_fixture_reference: PASS',flush=True)
    if args.reference_only: return
    syn.environment()
    flag_select='SELECT session_id_hash,'+','.join('toUInt8('+k+') AS '+k for k in ('in_h','n2_flag','n3_flag','n4_flag','weak_n3','weak_n4','tie_n3_only','tie_n4_only'))+' FROM classified ORDER BY session_id_hash'
    for name,bs,qs,out,flags in expected_cases:
        syn.compare(syn.query(render(bs,qs)),out,name+' aggregate')
        syn.compare(syn.query(render(bs,qs,flag_select)),flags,name+' session flags')
        print(name+': PASS (4 stage rows, exact session flags)',flush=True)
    syn.compare(syn.query(render(list(reversed(b)),list(reversed(q)))),base,'reversed input')
    syn.compare(syn.query(render(b,q)),base,'repeat base')
    print('m14_synthetic_order_and_repeat: PASS',flush=True)
    print('funnel_072_synthetic: PASS; production: NOT_RUN',flush=True)


if __name__=='__main__':
    try: run()
    except Exception as exc:
        print(f'funnel_072_synthetic: FAIL ({exc})',file=sys.stderr)
        sys.exit(1)
