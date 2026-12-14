"""Stage 08.1a: pure stdlib catalog and membership contract, synthetic only."""
from collections import Counter, defaultdict
from pathlib import Path
import json
import re
import sys

import run_funnel_071_synthetic as upstream

ROOT = Path(__file__).resolve().parents[1]
KNOWN = {'present', 'explicit_empty'}
STATUSES = KNOWN | {'missing', 'invalid'}
TYPES = ('category_l1', 'category_l2', 'category_path', 'price_bucket')
HEX = re.compile(r'[0-9a-fA-F]{64}\Z')


def require(ok, code):
    if not ok:
        raise ValueError(code)


def key(row):
    v, n = row['source_file_version'], row['source_row_number']
    require(isinstance(v, str) and HEX.fullmatch(v) and type(n) is int and n > 0, 'technical_key')
    return v, n


def catalog(rows):
    """Unique exact SKU dictionary; never normalize case or hide duplicates."""
    out, seen = {}, set()
    for r in rows:
        k = key(r)
        require(k not in seen, 'duplicate_catalog_key')
        seen.add(k)
        sku = r['product_sku_hash']
        require(isinstance(sku, str) and HEX.fullmatch(sku), 'invalid_catalog_sku')
        require(sku not in out, 'duplicate_catalog_sku')
        path = r['category_path']
        require(path is None or (isinstance(path, str) and all(path.split('/'))), 'category_path_contract')
        status, val = r['price_bucket_status'], r['price_bucket_value']
        require(status in {'present', 'missing', 'invalid'}, 'price_status')
        require((type(val) is int and 0 <= val <= 10) if status == 'present' else val is None, 'price_value')
        parts = path.split('/') if path is not None else []
        out[sku] = (
            ('category_l1', 'present' if parts else 'null_category', parts[0] if parts else None),
            ('category_l2', 'present' if len(parts) >= 2 else ('missing_level' if parts else 'null_category'), '/'.join(parts[:2]) if len(parts) >= 2 else None),
            ('category_path', 'present' if parts else 'null_category', path),
            ('price_bucket', status, val),
        )
    return out


def segments(dim, skus):
    missing = tuple((t, 'catalog_missing', None) for t in TYPES)
    return {s for sku in skus for s in dim.get(sku, missing)}


def query_membership(q, dim, purchase_skus=()):
    """One query -> distinct segment sets, before K/E filters. Purchase links are already selected."""
    key(q)
    require(isinstance(q['session_id_hash'], str) and HEX.fullmatch(q['session_id_hash']), 'query_session_id')
    rs, cs = q['product_skus_status'], q['clicked_skus_status']
    r, c = q['product_skus'], q['clicked_skus']
    for status, arr in ((rs, r), (cs, c)):
        require(status in STATUSES and isinstance(arr, list) and ((status == 'present') == bool(arr)), 'array_contract')
        require(all(isinstance(s, str) and HEX.fullmatch(s) for s in arr), 'array_sku')
    comparable = rs in KNOWN and cs in KNOWN
    require(q['lists_comparable'] == int(comparable), 'comparability')
    matched = set(r).intersection(c) if comparable else set()
    p = set(purchase_skus)
    require(p <= matched, 'purchase_not_matched')
    require(not p or (q['timestamp_valid'] == 1 and q['event_epoch_ms'] is not None), 'purchase_query_time')
    return dict(result=segments(dim, r), click=segments(dim, c), matched_click=segments(dim, matched), purchase=segments(dim, p))


def load(name):
    return json.loads((ROOT / 'tests/fixtures' / name).read_text(encoding='utf-8-sig'))


def selftest():
    fixture = load('metrics_synthetic_fixture.json')
    exp = load('metrics_expected_results.json')
    b, qs = upstream.normalize(fixture)
    dim = catalog([dict(r, product_sku_hash=upstream.encode(r['product_sku_hash'], 'sku')) for r in fixture['stg_products']])
    bmap = {r['id']: r for r in b}
    qmap = {r['id']: r for r in qs}
    h = {r['session_id_hash'] for r in b} & {r['session_id_hash'] for r in qs}
    purchases = defaultdict(list)
    for aid, qid in exp['attribution_last_touch'].items():
        a = bmap[aid]
        if a['product_action_value'] == 'purchase' and qid in qmap:
            q = qmap[qid]
            require(a['session_id_hash'] == q['session_id_hash'] and q['event_epoch_ms'] < a['event_epoch_ms'], 'fixture_link')
            purchases[qid].append(a['product_sku'])
    memberships = {q['id']: query_membership(q, dim, purchases[q['id']]) for q in qs}
    # Independent exact oracle: explicitly enumerate the base fixture L1 keys.
    expected = {
        'result': {'X': 'Q1 Q2 Q3 Q4 Q10 Q11', 'Y': 'Q1 Q3 Q5 Q14 Q15', 'Z': 'Q7 Q8 Q9'},
        'click': {'X': 'Q1 Q2 Q4 Q10 Q11', 'Y': 'Q3 Q9 Q12 Q14', 'Z': 'Q7 Q8'},
        'matched_click': {'X': 'Q1 Q2 Q4 Q10 Q11', 'Y': 'Q3 Q14', 'Z': 'Q7 Q8'},
        'purchase': {'X': 'Q2 Q11', 'Y': 'Q14'},
    }
    for kind, groups in expected.items():
        actual = {(qid, s[2]) for qid, m in memberships.items() for s in m[kind] if s[0] == 'category_l1'}
        oracle = {(qid, segment) for segment, ids in groups.items() for qid in ids.split()}
        require(actual == oracle, 'exact_l1_membership_'+kind)
    print('exact_base_membership_sets: PASS')
    # Independently use literal fixture oracle components from stage 05, not recomputed attribution.
    K = {q['id'] for q in qs if q['lists_comparable'] == 1}
    E = {q['id'] for q in qs if q['id'] in K and q['session_id_hash'] in h and q['timestamp_valid'] == 1}
    def pair(seg, kind, population):
        d = {qid for qid in population if seg in memberships[qid]['result']}
        n = {qid for qid in population if seg in memberships[qid][kind]}
        require(n <= d, 'numerator_subset')
        return [len(n), len(d)]
    for s, values in exp['category_l1'].items():
        seg = ('category_l1', 'present', s)
        require(pair(seg, 'matched_click', K) == values['M27'] and pair(seg, 'purchase', E) == values['M28'], 'category_reference')
    for s, values in exp['price_bucket'].items():
        seg = ('price_bucket', 'present', int(s))
        require(pair(seg, 'matched_click', K) == values['matched_ctr'] and pair(seg, 'purchase', E) == values['attributed_conversion'], 'price_reference')
    print('category_and_price_reference_components: PASS')
    # Added isolated edge cases: category level, missing catalog, NULL and invalid price,
    # exact case-sensitive SKU, multiple SKU per category and repeated purchases.
    def sku(ch): return ch * 64
    def row(i, ch, path, status, val):
        return dict(source_file_version='e'*64, source_row_number=i, product_sku_hash=sku(ch), category_path=path, price_bucket_status=status, price_bucket_value=val)
    edge_rows = [row(1,'a','X/A','present',0), row(2,'b','X/B','present',0), row(3,'c','X','missing',None), row(4,'d',None,'invalid',None)]
    ed = catalog(edge_rows)
    q = dict(qmap['Q1'], product_skus=[sku(x) for x in 'aabccdA'], clicked_skus=[sku(x) for x in 'abbAdf'])
    m = query_membership(q, ed, [sku('a'), sku('a'), sku('b')])
    require(m['result'] == {('category_l1','present','X'), ('category_l2','present','X/A'), ('category_l2','present','X/B'), ('category_l2','missing_level',None), ('category_path','present','X/A'), ('category_path','present','X/B'), ('category_path','present','X'), ('category_l1','null_category',None), ('category_l2','null_category',None), ('category_path','null_category',None), ('price_bucket','present',0), ('price_bucket','missing',None), ('price_bucket','invalid',None)} | {(t,'catalog_missing',None) for t in TYPES}, 'edge_exact_result')
    require(m['purchase'] == {('category_l1','present','X'), ('category_l2','present','X/A'), ('category_l2','present','X/B'), ('category_path','present','X/A'), ('category_path','present','X/B'), ('price_bucket','present',0)}, 'edge_exact_purchase')
    require(m['purchase'] <= m['matched_click'] <= m['result'], 'edge_subset')
    require(query_membership(dict(q, product_skus_status='missing', product_skus=[], lists_comparable=0), ed)['matched_click'] == set(), 'unknown_result')
    require(query_membership(dict(q, clicked_skus_status='invalid', clicked_skus=[], lists_comparable=0), ed)['matched_click'] == set(), 'unknown_click')
    require(query_membership(dict(q, timestamp_valid=0, event_epoch_ms=None), ed)['matched_click'] == m['matched_click'], 'non_temporal_membership')
    def reject(fn, code):
        try: fn()
        except ValueError as e: require(str(e) == code, 'wrong_guard')
        else: raise ValueError('missing_guard')
    reject(lambda: catalog(edge_rows+[edge_rows[0]]), 'duplicate_catalog_key')
    reject(lambda: catalog(edge_rows+[dict(edge_rows[0], source_row_number=9)]), 'duplicate_catalog_sku')
    reject(lambda: catalog([dict(edge_rows[0], price_bucket_value=None)]), 'price_value')
    reject(lambda: query_membership(q, ed, [sku('f')]), 'purchase_not_matched')
    reject(lambda: query_membership(dict(q, timestamp_valid=0, event_epoch_ms=None), ed, [sku('a')]), 'purchase_query_time')
    require(query_membership(q, ed, [sku('b'),sku('a')]) == m, 'repeat_membership')
    print('edge_cases_and_negative_guards: PASS')
    print('segmentation_081_synthetic: PASS; server_tested=false')


if __name__ == '__main__':
    try: selftest()
    except Exception as e:
        print('segmentation_081_synthetic: FAIL ('+ (str(e) if type(e) is ValueError else type(e).__name__) +')', file=sys.stderr)
        sys.exit(1)
