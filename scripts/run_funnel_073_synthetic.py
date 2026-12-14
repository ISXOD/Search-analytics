"""Synthetic only. No production fact reads. Uses 07.1 helper functions."""
import argparse
import random
import sys
from run_funnel_071_synthetic import (SQL, B_FIELDS, Q_FIELDS, HEX, KNOWN, check, load,
    normalize, source, query, environment, compare, key)


def valid_time(r):
    return r['timestamp_valid']==1 and r['event_epoch_ms'] is not None


def valid_sku(v):
    return v is not None and bool(HEX.fullmatch(v))


def oracle(b,q):
    # Deliberately brute force on synthetic data, independent of SQL windows.
    out=[]
    for a in b:
        sid=a['session_id_hash']; sku=a['product_sku']; tm=a['event_epoch_ms']
        if not HEX.fullmatch(sid) or a['product_action_value'] not in ('add','purchase'):
            continue
        qs=[r for r in q if r['session_id_hash']==sid]
        positive=[r for r in qs if r['clicked_skus_status'] in KNOWN and r['clicked_skus']]
        outside=[r for r in positive if r['product_skus_status'] in KNOWN and not (set(r['clicked_skus']) & set(r['product_skus']))]
        matching=[r for r in qs if valid_time(a) and valid_sku(sku) and valid_time(r)
                  and r['clicked_skus_status'] in KNOWN and r['product_skus_status'] in KNOWN
                  and sku in r['clicked_skus'] and sku in r['product_skus']]
        eligible=[r for r in matching if r['event_epoch_ms']<tm]
        equal=[r for r in matching if r['event_epoch_ms']==tm]
        extreme=[r for r in eligible if r['event_epoch_ms']==max(x['event_epoch_ms'] for x in eligible)]
        win=extreme[0] if len(extreme)==1 else None
        out.append(dict(action_source_file_version=key(a)[0],action_source_row_number=key(a)[1],
            action_type=a['product_action_value'],session_id_hash=sid,product_sku=sku,action_epoch_ms=tm,
            model_id='last_touch',window_minutes=None,methodology_version='1.0',candidate_count=len(eligible),
            extreme_tie_count=len(extreme),attribution_status='attributed' if win else 'ambiguous_query_tie' if extreme else 'no_eligible_query',
            selected_query_source_file_version=key(win)[0] if win else None,selected_query_source_row_number=key(win)[1] if win else None,
            selected_query_epoch_ms=win['event_epoch_ms'] if win else None,
            invalid_action_time=int(not valid_time(a)),invalid_action_sku=int(not valid_sku(sku)),missing_action_sku=int(not sku),
            no_registered_search=int(not qs),has_unknown_lists=int(any(r['clicked_skus_status'] not in KNOWN or r['product_skus_status'] not in KNOWN for r in qs)),
            only_outside_result_clicks=int(bool(positive) and len(positive)==len(outside)),
            has_equal_time_query=int(bool(equal)),no_strict_predecessor=int(bool(matching) and not eligible),
            equal_time_query_count=len(equal),matching_query_count_any_time=len(matching)))
    return sorted(out,key=lambda r:(r['action_source_file_version'],r['action_source_row_number']))


def render(b,q):
    sql=(SQL/'07_attribution_last_touch.sql').read_text(encoding='utf-8')
    for marker,value in [('/*__B_SOURCE__*/',source(b,B_FIELDS)),('/*__Q_SOURCE__*/',source(q,Q_FIELDS)),
                         ('/*__FINAL_SELECT__*/','SELECT * FROM attribution_output ORDER BY action_source_file_version,action_source_row_number')]:
        check(sql.count(marker)==1,'template marker mismatch')
        sql=sql.replace(marker,value)
    return sql


def references(b,q,expected):
    out=oracle(b,q)
    a_ids={key(r):r['id'] for r in b}; q_ids={key(r):r['id'] for r in q}
    actual={}
    for r in out:
        a=a_ids[(r['action_source_file_version'],r['action_source_row_number'])]
        status=r['attribution_status']
        selected=q_ids[(r['selected_query_source_file_version'],r['selected_query_source_row_number'])] if status=='attributed' else 'ambiguous_query_tie' if status=='ambiguous_query_tie' else None
        actual[a]=selected
    check(actual==expected,'fixed selection reference mismatch')
    return out,actual


def run():
    p=argparse.ArgumentParser(); p.add_argument('--reference-only',action='store_true'); args=p.parse_args()
    b,q=normalize(load('metrics_synthetic_fixture.json'))
    expected=load('metrics_expected_results.json')
    base,actual=references(b,q,expected['attribution_last_touch'])
    # Compare M23/24/25/26 components to established fixture, without implementing KPI SQL.
    P=[r for r in base if r['action_type']=='purchase']; A=[r for r in base if r['action_type']=='add']
    wins=[r for r in P if r['attribution_status']=='attributed']; add_wins=[r for r in A if r['attribution_status']=='attributed']
    B={r['session_id_hash'] for r in b if HEX.fullmatch(r['session_id_hash'])}
    E=[r for r in q if r['session_id_hash'] in B and valid_time(r) and r['clicked_skus_status'] in KNOWN and r['product_skus_status'] in KNOWN]
    for mid,components in {'M23':[len(wins),len(P)],'M24':[len({r['session_id_hash'] for r in wins}),len(B)],'M25':[len({(r['selected_query_source_file_version'],r['selected_query_source_row_number']) for r in wins}),len(E)],'M26':[len(add_wins),len(A)]}.items():
        check(components==expected['ratio_components'][mid],mid+' reference mismatch')
    fixture=load('funnel_073_edges.json'); eb,eq=normalize(fixture)
    edge,_=references(eb,eq,{k:v[0] for k,v in fixture['expected_actions'].items()})
    bykey={key(r):r['id'] for r in eb}
    for r in edge:
        e=fixture['expected_actions'][bykey[(r['action_source_file_version'],r['action_source_row_number'])]]
        check([r['candidate_count'],r['extreme_tie_count'],r['equal_time_query_count']]==e[1:],'fixed edge counts mismatch')
    print('attribution_python_fixed_references: PASS')
    if args.reference_only: return
    environment()
    b71,q71=normalize(load('funnel_071_edges.json')); b72,q72=normalize(load('funnel_072_edges.json'))
    scenarios=[('base',b,q),('edges_071',b71,q71),('edges_072',b72,q72),('edges_073',eb,eq),('empty',[],[]),('no_search',eb,[]),('no_actions',[],eq)]
    for name,bs,qs in scenarios:
        exp=oracle(bs,qs)
        check(len({key(r) for r in bs})==len(bs) and len({key(r) for r in qs})==len(qs),'duplicate fixture keys')
        compare(query(render(bs,qs)),exp,name)
        print(f'{name}: PASS ({len(exp)} synthetic action rows, all fields)')
    rng=random.Random(73); bb=eb[:]; qq=eq[:]; rng.shuffle(bb); rng.shuffle(qq)
    compare(query(render(bb,qq)),edge,'shuffled'); compare(query(render(eb,eq)),edge,'repeat')
    print('attribution_order_and_repeat: PASS')
    print('funnel_073_synthetic: PASS; production: NOT_RUN')

if __name__=='__main__':
    try: run()
    except Exception as exc:
        print('funnel_073_synthetic: FAIL:',exc,file=sys.stderr); sys.exit(1)
