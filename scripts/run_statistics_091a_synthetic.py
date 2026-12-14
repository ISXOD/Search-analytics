"""Stage 09.1a: small independent statistical arithmetic oracle; stdlib only.
No database, local production files, writes, or third-party packages.
"""
from fractions import Fraction as F
from itertools import product
import math
from statistics import median, NormalDist


def require(ok, label):
    if not ok:
        raise AssertionError(label)


def validate(rows):
    require(bool(rows) and len(rows[0]) >= 2, 'empty_or_missing_reference')
    width = len(rows[0])
    for row in rows:
        require(len(row) == width, 'width')
        for n, d in row:
            require(type(n) is int and type(d) is int and 0 <= n <= d, 'invalid_components')
        require(any(d for n, d in row), 'noncontributing_cluster')


def components(rows, weights=None):
    validate(rows)
    if weights is None:
        weights = [1] * len(rows)
    require(len(weights) == len(rows) and all(type(w) is int and w >= 0 for w in weights), 'weights')
    return [(sum(w * r[j][0] for w, r in zip(weights, rows)),
             sum(w * r[j][1] for w, r in zip(weights, rows))) for j in range(len(rows[0]))]


def gap_from_totals(totals, rule):
    require(rule in ('pooled', 'median'), 'rule')
    n, d = totals[0]
    if not d:
        return None
    if rule == 'pooled':
        rn, rd = map(sum, zip(*totals[1:]))
        ref = F(rn, rd) if rd else None
    else:
        require(len(totals) >= 3, 'median_peer_count')
        ref = median(F(a, b) for a, b in totals[1:]) if all(b for a, b in totals[1:]) else None
    return None if ref is None else ref - F(n, d)


def delta(rows):
    """Direct centered contributions. Arithmetic only, no inference guard here."""
    validate(rows)
    totals = components(rows)
    nf, df = totals[0]
    nr, dr = map(sum, zip(*totals[1:]))
    g = gap_from_totals(totals, 'pooled')
    if g is None or len(rows) < 2:
        return g, None
    rf, rr = nf / df, nr / dr
    u = []
    for row in rows:
        a, b = row[0]
        c, d = map(sum, zip(*row[1:]))
        u.append((c - rr*d)/dr - (a - rf*b)/df)
    require(math.isclose(math.fsum(u), 0.0, abs_tol=1e-12), 'centered_scores')
    return g, len(rows)/(len(rows)-1) * math.fsum(x*x for x in u)


def exact_variance_oracle(rows):
    """Independent exact rational covariance using raw cross moments."""
    xs = [(r[0][0], r[0][1], sum(n for n, d in r[1:]), sum(d for n, d in r[1:])) for r in rows]
    nf, df, nr, dr = map(sum, zip(*xs))
    if not df or not dr or len(xs) < 2:
        return None
    a = (-F(1, df), F(nf, df*df), F(1, dr), -F(nr, dr*dr))
    return F(len(xs), len(xs)-1) * sum(a[j]*a[k]*sum(x[j]*x[k] for x in xs) for j in range(4) for k in range(4))


def expanded_draw_oracle(rows, draw, rule):
    """Explicitly expand synthetic query outcomes within sampled clusters."""
    groups = [[] for _ in rows[0]]
    for i in draw:
        for j, (n, d) in enumerate(rows[i]):
            groups[j].extend([1]*n + [0]*(d-n))
    if not groups[0]:
        return None
    focal = F(sum(groups[0]), len(groups[0]))
    if rule == 'pooled':
        ref = [x for group in groups[1:] for x in group]
        return F(sum(ref), len(ref))-focal if ref else None
    if any(not x for x in groups[1:]):
        return None
    vals = sorted(F(sum(x), len(x)) for x in groups[1:])
    return (vals[(len(vals)-1)//2]+vals[len(vals)//2])/2-focal


def holm(ps):
    """None occupies a family slot at p=1 but remains None in outputs."""
    require(all(p is None or 0 <= p <= 1 for p in ps), 'p_domain')
    order = sorted(range(len(ps)), key=lambda i: (1 if ps[i] is None else ps[i], i))
    out = [None]*len(ps)
    running = 0.0
    for rank, i in enumerate(order):
        p = 1 if ps[i] is None else ps[i]
        running = max(running, min(1.0, (len(ps)-rank)*p))
        if ps[i] is not None:
            out[i] = running
    return out


def must_fail(fn, label):
    try:
        fn()
    except AssertionError:
        return
    raise AssertionError(label)


def selftest():
    # Artificial clustered query counts. A session can contribute to both sides.
    rows = [[(2, 3), (0, 1), (1, 2)], [(0, 4), (2, 2), (0, 0)],
            [(1, 1), (0, 0), (0, 3)], [(0, 0), (1, 1), (1, 1)]]
    require(components(rows) == [(3, 8), (3, 4), (2, 6)], 'exact_totals')
    require(gap_from_totals(components(rows), 'pooled') == F(1, 8), 'pooled_gap')
    require(gap_from_totals(components(rows), 'median') == F(1, 6), 'median_gap')
    for fixture in (rows, list(reversed(rows)), [[(1,1),(1,1)],[(0,1),(0,1)]], [[(0,1),(0,1)],[(0,2),(0,3)]]):
        _, var = delta(fixture)
        require(math.isclose(var, float(exact_variance_oracle(fixture)), rel_tol=1e-12, abs_tol=1e-15), 'covariance_oracle')
    require(delta([[(1,1),(1,1)],[(0,1),(0,1)]])[1] == 0, 'paired_zero_variance')
    # Exhaust all 4^4 equally likely draws, use identical weights in all groups.
    # Fixture also exercises overlapping memberships, undefined peers and median ties.
    for fixture in (rows, [[(1,2),(1,2),(0,0)],[(0,1),(0,1),(0,1)],[(0,0),(0,0),(1,2)],[(1,1),(1,1),(1,1)]]):
        for rule in ('pooled','median'):
            for draw in product(range(len(fixture)), repeat=len(fixture)):
                weights = [draw.count(i) for i in range(len(fixture))]
                require(gap_from_totals(components(fixture, weights),rule) == expanded_draw_oracle(fixture,draw,rule), 'bootstrap_draw_oracle')
    require(gap_from_totals([(0,0),(1,1)],'pooled') is None, 'zero_focal_denominator')
    require(gap_from_totals([(1,2),(0,0)],'pooled') is None, 'zero_reference_denominator')
    require(gap_from_totals([(0,2),(0,2)],'pooled') == 0, 'zero_events_not_missing')
    require(gap_from_totals([(1,2),(1,2),(2,4)],'median') == 0, 'median_tie')
    require(gap_from_totals([(1,2),(1,2),(0,0)],'median') is None, 'undefined_peer')
    require(holm([.01,.04,None,.03]) == [.04,.09,None,.09], 'holm_missing_slots')
    require(holm([.02,.02,.9]) == [.06,.06,.9], 'holm_ties')
    require(math.isclose(NormalDist().inv_cdf(.975),1.959963984540054,abs_tol=1e-12), 'normal_quantile')
    require(math.isclose(math.erfc(1.959963984540054/math.sqrt(2)),.05,abs_tol=1e-12), 'two_sided_normal_p')
    must_fail(lambda: components([[(2,1),(0,1)]]),'negative_invalid_n')
    must_fail(lambda: components([[(0,0),(0,0)]]),'negative_zero_cluster')
    must_fail(lambda: components(rows,[1,-1,1,1]),'negative_weight')
    must_fail(lambda: gap_from_totals([(1,2),(1,2)],'median'),'negative_peer_count')
    print('091a exact_components_reference: PASS')
    print('091a delta_covariance_oracle: PASS')
    print('091a exhaustive_joint_bootstrap_oracle: PASS (1024 synthetic draw-comparisons)')
    print('091a zero_missing_ties_holm_negative_guards: PASS')
    print('stage09_091a_synthetic: PASS; server_tested=false; production_tested=false')


if __name__ == '__main__':
    selftest()
