"""07.5 synthetic gate. No production fact reads. Five models, independent exhaustive oracle."""
import argparse
import sys
from collections import Counter
from itertools import product
import run_funnel_071_synthetic as syn
import run_funnel_073_synthetic as a73
import run_funnel_074_synthetic as m15
import run_funnel_072_synthetic as m14

MODELS={'last_touch':(False,None,False),'first_touch':(True,None,False),
        'last_touch_30m':(False,30,False),'last_touch_60m':(False,60,False),
        'relaxed_last_touch':(False,None,True)}
MAIN='14_attribution_models.sql'; AGG='15_model_snapshot.sql'
FINAL='SELECT * FROM attribution_output ORDER BY action_source_file_version,action_source_row_number'
sid=m15.sid; valid=m15.valid; vt=m15.vt; ak=m15.ak; qk=m15.qk

def pairs(q,relaxed):
    if q['clicked_skus_status'] not in syn.KNOWN: return set()
    cs={x for x in q['clicked_skus'] if a73.valid_sku(x)}
    if relaxed: return cs
    return cs & set(q['product_skus']) if m15.known(q) else set()

def eligible(q,relaxed):
    return vt(q) and q['clicked_skus_status'] in syn.KNOWN and (relaxed or q['product_skus_status'] in syn.KNOWN)

def substitute(file,replacements):
    s=(syn.SQL/file).read_text(encoding='utf-8-sig')
    for marker,value in replacements.items():
        marker='/*__'+marker+'__*/'; syn.check(s.count(marker)==1,'template marker '+marker); s=s.replace(marker,value)
    syn.check('/*__' not in s,'unresolved template marker'); return s

def render_attribution(model,b_source,q_source,final=FINAL):
    first,w,relaxed=MODELS[model]
    return substitute(MAIN,dict(B_SOURCE=b_source,Q_SOURCE=q_source,ELIGIBLE_LISTS='kc' if relaxed else 'kc AND kr',PAIR_ARRAY='clicked_unique' if relaxed else 'matched',EXTREME_FUNCTION='argMinIf' if first else 'argMaxIf',LOWER_BOUND=f'{w*60000} PRECEDING' if w else 'UNBOUNDED PRECEDING',MODEL_ID=syn.literal(model),WINDOW_MINUTES=f'toNullable(toUInt32({w}))' if w else 'CAST(NULL AS Nullable(UInt32))',FINAL_SELECT=final))

def render_snapshot(model,b_source,q_source,a_source,final):
    relaxed=MODELS[model][2]
    return substitute(AGG,dict(B_SOURCE=b_source,Q_SOURCE=q_source,A_SOURCE=a_source,MODEL_KR='1' if relaxed else 'kr',MODEL_KR_N2='1' if relaxed else 'kr',N2_ARRAY="arrayFilter(x -> match(x,'^[0-9a-fA-F]{64}$'),clicked_skus)" if relaxed else 'arrayIntersect(clicked_skus,product_skus)',MODEL_ID=syn.literal(model),METRIC_MODEL_ID=syn.literal(model),FINAL_SELECT=final))

def oracle(b,q,model):
    first,w,relaxed=MODELS[model]
    # 07.3 oracle only supplies source identity and model-independent quality flags.
    base=a73.oracle(b,q); out=[]
    for r in base:
        tm=r['action_epoch_ms']; sku=r['product_sku']
        matches=[x for x in q if sid(x)==sid(r) and eligible(x,relaxed) and not r['invalid_action_time'] and not r['invalid_action_sku'] and sku in pairs(x,relaxed)]
        prior=[x for x in matches if x['event_epoch_ms']<tm]
        candidates=[x for x in prior if w is None or tm-x['event_epoch_ms']<=w*60000]
        t=(min if first else max)(x['event_epoch_ms'] for x in candidates) if candidates else None
        tied=[x for x in candidates if x['event_epoch_ms']==t]; win=tied[0] if len(tied)==1 else None
        eq=sum(x['event_epoch_ms']==tm for x in matches)
        out.append(dict(r,model_id=model,window_minutes=w,candidate_count=len(candidates),extreme_tie_count=len(tied),
            attribution_status='attributed' if win else 'ambiguous_query_tie' if tied else 'no_eligible_query',
            selected_query_source_file_version=syn.key(win)[0] if win else None,selected_query_source_row_number=syn.key(win)[1] if win else None,
            selected_query_epoch_ms=t if win else None,has_equal_time_query=int(bool(eq)),equal_time_query_count=eq,
            matching_query_count_any_time=len(matches),no_strict_predecessor=int(bool(matches) and not prior)))
    return out

def snapshot(b,q,links,model):
    relaxed=MODELS[model][2]; b=[r for r in b if valid(r)]; q=[r for r in q if valid(r)]
    B={sid(r) for r in b}; S={sid(r) for r in q}; H=B&S
    expected_actions={syn.key(r) for r in b if r['product_action_value'] in ('add','purchase')}
    syn.check(len(links)==len(expected_actions) and {ak(r) for r in links}==expected_actions,'action identity/count')
    E={syn.key(r) for r in q if sid(r) in H and eligible(r,relaxed)}; F={syn.key(r) for r in q if sid(r) in H and eligible(r,False)}
    N2={sid(r) for r in q if sid(r) in H and pairs(r,relaxed)}
    wins=[r for r in links if r['attribution_status']=='attributed']; syn.check(all(qk(r) in E for r in wins),'winner subset E_model')
    flags=[]
    for s in sorted(B|S):
        bs=[r for r in b if sid(r)==s]; qs=[r for r in q if sid(r)==s]; ls=[r for r in links if sid(r)==s]
        aw=[r for r in wins if sid(r)==s and r['action_type']=='add']; pw=[r for r in wins if sid(r)==s and r['action_type']=='purchase']; pq={qk(r) for r in pw}
        pos=any(r['clicked_skus_status'] in syn.KNOWN and r['clicked_skus'] for r in qs)
        n3=s in N2 and bool(aw); n4=n3 and m15.pair_exists(aw,pw,True)
        flags.append(dict(session_id_hash=s,n1=int(s in H),n2=int(s in N2),n3=int(n3),n4=int(n4),b=int(s in B),q=len(qs),
            a=sum(r['product_action_value']=='add' for r in bs),p=sum(r['product_action_value']=='purchase' for r in bs),
            e=sum(syn.key(r) in E for r in qs),fixed_e=sum(syn.key(r) in F for r in qs),aw=len(aw),pw=len(pw),ps=int(bool(pw)),pq=len(pq),fixed_pq=len(pq&F),
            amb=sum(r['attribution_status']=='ambiguous_query_tie' for r in ls),noel=sum(r['attribution_status']=='no_eligible_query' for r in ls),
            known_empty=int(s in H and not pos and all(r['clicked_skus_status']=='explicit_empty' for r in qs)),unknown=int(s in H and not pos and any(r['clicked_skus_status'] not in syn.KNOWN for r in qs)),bad=0))
    keys='n1 n2 n3 n4 b q a p e fixed_e aw pw ps pq fixed_pq amb noel known_empty unknown bad'.split()
    t={k:sum(r[k] for r in flags) for k in keys}; ns=[t[f'n{i}'] for i in range(1,5)]
    _,seq_flags=m14.reference(b,q); by={sid(r):r for r in seq_flags}
    syn.check(all(r[f'n{i}']<=by[sid(r)][('in_h','n2_flag','n3_flag','n4_flag')[i-1]] for r in flags for i in range(1,5)),'model funnel subset M14')
    syn.check(ns==sorted(ns,reverse=True),'monotonicity'); syn.check(t['aw']+t['pw']+t['amb']+t['noel']==t['a']+t['p'],'status partition')
    common=dict(model_id=model,scope='snapshot',period_start=None,period_end=None,methodology_version='1.0')
    f=[]; m=[]
    for i,n in enumerate(ns):
        p=ns[max(0,i-1)]; f.append(dict(common,record_id='M15',date_basis='full_session_snapshot',stage=i+1,sessions_count=n,cumulative_denominator=ns[0],step_denominator=p,cumulative_rate=syn.rate(n,ns[0]),step_rate=syn.rate(n,p),loss_count=p-n if i else None,loss_rate=syn.rate(p-n,p) if i else None,d_h_known_empty=t['known_empty'],d_h_unknown=t['unknown'],known_empty_rate=syn.rate(t['known_empty'],ns[0]),unknown_rate=syn.rate(t['unknown'],ns[0])))
    for k,n,d,basis in [('M23','pw','p','full_action_snapshot'),('M24','ps','b','full_session_snapshot'),('M25','pq','e','full_query_snapshot'),('M26','aw','a','full_action_snapshot'),('D_M25_FIXED_E','fixed_pq','fixed_e','full_query_snapshot')]:
        m.append(dict(common,record_id=k,date_basis=basis,numerator=t[n],denominator=t[d],value=syn.rate(t[n],t[d]),unit='percent'))
    return flags,t,f,sorted(m,key=lambda r:r['record_id'])

def pinned(b,q,model,links,fixture):
    a_ids={syn.key(r):r['id'] for r in b}; q_ids={syn.key(r):r['id'] for r in q}
    actual={a_ids[ak(r)]:q_ids[qk(r)] if r['attribution_status']=='attributed' else 'ambiguous_query_tie' if r['attribution_status']=='ambiguous_query_tie' else None for r in links}
    if model in fixture: syn.check(actual==fixture[model],model+' pinned winners')
    return actual

def run():
    p=argparse.ArgumentParser(); p.add_argument('--reference-only',action='store_true'); args=p.parse_args()
    cases=m15.cases()+[('edges_075',*syn.normalize(syn.load('funnel_075_edges.json')))]
    exp=syn.load('metrics_expected_results.json'); edge=syn.load('funnel_075_edges.json'); expected=[]
    for name,b,q in cases:
        by_model={}
        for model in MODELS:
            links=oracle(b,q,model); snap=snapshot(b,q,links,model); by_model[model]=(links,snap); expected.append((name,b,q,model,links,snap))
            if name=='base':
                actual=pinned(b,q,model,links,{'last_touch':exp['attribution_last_touch'],'first_touch':exp['attribution_first_touch'],'last_touch_30m':exp['attribution_windows_minutes']['30'],'last_touch_60m':exp['attribution_windows_minutes']['60']})
                if model=='relaxed_last_touch': syn.check(actual['B11']=='Q9','relaxed outside click')
                if model=='first_touch': syn.check([r['sessions_count'] for r in snap[2]]==exp['first_touch_M15'],'first-touch M15')
                if model=='last_touch':
                    syn.check(links==a73.oracle(b,q),'baseline full rows')
                    syn.check([r['sessions_count'] for r in snap[2]]==exp['funnels']['M15'],'baseline funnel')
                    for r in snap[3]:
                        if r['record_id'] in exp['ratio_components']: syn.check([r['numerator'],r['denominator']]==exp['ratio_components'][r['record_id']],'baseline KPI')
            if name=='edges_075':
                actual=pinned(b,q,model,links,edge['expected_winners']); ids={syn.key(r):r['id'] for r in b}
                syn.check({ids[ak(r)]:[r['candidate_count'],r['extreme_tie_count']] for r in links}==edge['expected_counts'][model],model+' pinned counts')
        # Window candidate and winner subset of unbounded Last-touch; first-touch same candidate population.
        for l,first,w30,w60,rel in zip(*(by_model[m][0] for m in MODELS)):
            syn.check(l['candidate_count']==first['candidate_count'] and w30['candidate_count']<=w60['candidate_count']<=l['candidate_count']<=rel['candidate_count'],'model candidate nesting')
            for w in (w30,w60):
                if w['candidate_count']: syn.check(w['attribution_status']==l['attribution_status'] and qk(w)==qk(l),'window extreme consistency')
        syn.check(by_model['relaxed_last_touch'][1][1]['e']>=by_model['last_touch'][1][1]['e'],'relaxed denominator subset')
    print('alternative_python_fixed_references: PASS',flush=True)
    if args.reference_only: return
    syn.environment()
    for name,b,q,model,links,(flags,t,f,m) in expected:
        bs=syn.source(b,syn.B_FIELDS); qs=syn.source(q,syn.Q_FIELDS)
        actual=syn.query(render_attribution(model,bs,qs)); syn.compare(actual,links,name+' '+model+' links')
        aa=syn.source(actual,m15.LINK_FIELDS)
        for final,exp_rows in [('SELECT * FROM classified ORDER BY session_id_hash',flags),('SELECT * FROM totals',[t]),('SELECT * FROM funnel_output ORDER BY stage',f),('SELECT * FROM metric_output ORDER BY record_id',m)]:
            syn.compare(syn.query(render_snapshot(model,bs,qs,aa,final)),exp_rows,name+' '+model+' '+final)
        if name=='edges_075':
            syn.compare(syn.query(render_attribution(model,syn.source(b[::-1],syn.B_FIELDS),syn.source(q[::-1],syn.Q_FIELDS))),links,model+' reverse')
            syn.compare(syn.query(render_attribution(model,bs,qs)),links,model+' repeat')
        print(name+' / '+model+': PASS (exact links, flags, funnel and metrics)',flush=True)
    print('funnel_075_synthetic: PASS; production: NOT_RUN',flush=True)

if __name__=='__main__':
    try: run()
    except Exception as e:
        print('funnel_075_synthetic: FAIL ('+str(e)+')',file=sys.stderr); sys.exit(1)
