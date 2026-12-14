"""09.5: select at most one exploratory candidate and design a future experiment."""
import argparse
import datetime as dt
import math
from pathlib import Path
import shutil
from statistics import NormalDist
import subprocess
import sys
import time
import uuid

import run_statistics_094 as S

P=S.P; ROOT=S.ROOT; MET=S.MET; need=P.need
PRE='statistics_094_20261214T032546Z_aed8c5c1'
FILES=('experiment_design.json','experiment_design.local.md','source_metadata.tsv','manifest.json')
ALPHA=.05; NORMAL=NormalDist()
MIN_GAP_PP=.1  # historical screening diagnostic only, not business threshold
MDE_PP=.5; MIN_USEFUL_PP=.25  # illustrative, to be agreed before actual launch


def power_at(n,p0,p1,alpha=ALPHA):
    """Independent normal power calculation with planning null variance at midpoint."""
    need(type(n) is int and n>0 and 0<p0<p1<1 and 0<alpha<1,'power_domain')
    midpoint=(p0+p1)/2
    cut=NORMAL.inv_cdf(1-alpha/2)*math.sqrt(2*midpoint*(1-midpoint)/n)
    sd=math.sqrt((p0*(1-p0)+p1*(1-p1))/n)
    delta=p1-p0
    return .5*math.erfc((cut-delta)/(sd*math.sqrt(2)))+.5*math.erfc((cut+delta)/(sd*math.sqrt(2)))


def sample_size(p0,delta,power,alpha=ALPHA):
    p1=p0+delta
    need(0<p0<p1<1 and .5<power<1 and 0<alpha<1,'planning_domain')
    m=(p0+p1)/2
    a=NORMAL.inv_cdf(1-alpha/2)*math.sqrt(2*m*(1-m))
    b=NORMAL.inv_cdf(power)*math.sqrt(p0*(1-p0)+p1*(1-p1))
    n=math.ceil(((a+b)/delta)**2)
    # Independent inversion of the two-tail normal approximation. The usual
    # formula ignores the remote tail, so it should be conservative here.
    lo,hi=0,n
    need(power_at(hi,p0,p1,alpha)>=power-1e-12,'planning_power_check')
    while hi-lo>1:
        mid=(lo+hi)//2
        if power_at(mid,p0,p1,alpha)>=power: hi=mid
        else: lo=mid
    return dict(baseline_percent=100*p0,treatment_percent=100*p1,mde_pp=100*delta,
                relative_mde_percent=100*delta/p0,alpha=alpha,power_target=power,
                n_per_arm=n,total_n=2*n,normal_approx_power=power_at(n,p0,p1,alpha),
                independent_power_inversion_n=hi,expected_control_events=n*p0,
                expected_treatment_events=n*p1)


def grid():
    return [sample_size(p,d,w) for p in (.01,.03,.05,.10) for d in (.001,.005,.01) for w in (.8,.9)]


def identity(x):
    return x['record_id'],x['segment_type'],x['entry_index']


def evaluate(plan,inf,sens):
    need(inf['selected']==sens['selected']==plan['selected'],'selected_anchor')
    need(inf['family_size']==plan['family_size'],'family_anchor')
    rows={identity(r['comparison']):r for r in inf['records'] if r['selected']}
    summaries={identity(r['comparison']):r for r in sens['summaries']}
    need(len(rows)==sum(r['selected'] for r in inf['records'])==len(summaries)==len(sens['summaries'])==len(plan['selected'])<=2,'selected_counts')
    need({identity(x) for x in plan['selected']}==set(rows)==set(summaries),'selected_keys')
    need(all(identity(r['comparison']) in rows for r in sens['records']),'unexpected_sensitivity_row')
    decisions=[]
    for selected in sorted(plan['selected'],key=lambda x:x['selection_order']):
        k=identity(selected); r=rows[k]; summary=summaries[k]; spec=r['comparison']
        need(summary['comparison']==spec and summary['inference_status']==r['status'],'summary_identity')
        expected=set(S.SCOPES) | (set(S.MODELS) if k[0]!='M06' else set())
        rr=[x for x in sens['records'] if identity(x['comparison'])==k]
        need(len(rr)==len(expected) and {x['scenario'] for x in rr}==expected and all(x['comparison']==spec for x in rr),'scenario_inventory')
        base=next(x for x in rr if x['scenario']=='baseline'); rest=[x for x in rr if x['scenario']!='baseline']
        need((base['focal_n'],base['focal_d'],base['gap_pp'])==(r['focal']['n'],r['focal']['d'],r['gap_pp']),'baseline_reconciliation')
        need(base['peer_components']==[{k:x[k] for k in ('component_id','n','d')} for x in r['peers']],'peer_baseline')
        need(summary['scenario_count']==len(rest) and summary['all_positive']==all(x['direction']=='positive' for x in rest) and summary['any_undefined']==any(x['direction']=='undefined' for x in rest) and summary['any_small']==any(x['small_focal_or_peer'] for x in rest),'summary_reconciliation')
        reasons=[]; ci=r['ci_pp']; gap=r['gap_pp']
        need(r['in_family'] and r['segment_status']=='present' and spec['rule']==('median' if k[0]=='M28' else 'pooled'),'selection_contract')
        if gap is None or gap<MIN_GAP_PP: reasons.append('below_illustrative_historical_screen')
        if ci is None or ci[0]<=0: reasons.append('no_positive_interval')
        if spec['rule']=='pooled':
            if r['status']!='exploratory_delta' or r['p_holm'] is None or not r['p_holm']<ALPHA or r['holm_reject_exploratory'] is not True: reasons.append('pooled_inference_not_supported')
        elif r['status']!='exploratory_bootstrap': reasons.append('median_diagnostic_not_available')
        if r['flags']: reasons.append('inference_warning')
        if base['direction']!='positive' or base['small_focal_or_peer']: reasons.append('baseline_not_positive_and_adequate')
        if not summary['all_positive'] or summary['any_undefined'] or summary['any_small']: reasons.append('sensitivity_not_consistently_positive_and_adequate')
        decisions.append(dict(selection_order=selected['selection_order'],comparison=spec,segment_key=r['segment_key'],gap_pp=gap,ci_pp=ci,p_holm=r['p_holm'],inference_status=r['status'],flags=r['flags'],sensitivity_summary=summary,screen_pass=not reasons,reasons=reasons))
    picked=next((x for x in decisions if x['screen_pass']),None)
    return decisions,picked


def design(picked):
    if picked is None:
        kind='conditional_example'; trigger='First valid search request, before returning any results.'
        change='Offer optional query-refinement suggestions based on the incoming request; retain existing results and navigation.'
        source='No selected comparison passed the declared screen (or no candidates). This example is not a finding.'
    else:
        kind='exploratory_candidate'; m=picked['comparison']['record_id']; t=picked['comparison']['segment_type']; k=str(picked['segment_key'])
        if m=='M25':
            need(t=='result_size' and k in ('1-5','6-20','21-50','51+'),'result_trigger_key')
            trigger=f'First request whose pre-assignment control retrieval returns a list in historical size bucket {k}; freeze the retrieval and eligibility before treatment.'
            change='Offer optional query-refinement suggestions while retaining the baseline retrieval and navigation; test only this feature.'
        elif m=='M28':
            need(t in ('category_l1','price_bucket'),'membership_trigger_type')
            trigger=f'First request whose pre-assignment control retrieval contains at least one SKU in the fixed {t} segment recorded in the local candidate object. Freeze catalog version and retrieval; never qualify on treatment output.'
            change='Offer optional filters/refinement suggestions for the qualifying segment; retain baseline ranking and other navigation.'
        else:
            need(m=='M06' and t=='search_count' and k in ('1','2-3','4-5','6-10','11+'),'count_trigger_key')
            lower=int(k.split('-')[0].rstrip('+'))
            trigger=f'First session reaching its {lower}th valid search request, before response, without prior assignment. Do not use final session query count or later purchase to qualify.'
            change='Offer optional reformulation suggestions at the qualifying request; keep baseline search available.'
        source='A historically selected candidate passed a conservative exploratory screen. The mechanism is conjectural; the intervention and prospective population require validation.'
    return dict(status=kind,candidate=picked,source=source,eligibility=trigger,treatment=change,
        control='Existing search experience, identical pre-assignment eligibility logging, no new feature.',
        assignment='Stable authenticated or consented pseudonymous user ID, one 1:1 server-side assignment at first qualifying request, sticky across sessions and devices where ID available; no anonymous unstable ID enrolment. Exclude ineligible users before randomization only.',
        unit='One randomized eligible user; no query or session counted as an independent user.',
        exposure='Log assignment before response, feature render, request ID, experiment/version, trigger state, timestamp, arm and failures. Apply assigned experience to subsequent qualifying requests; never reassign. ITT includes non-rendered treatment and users who stop searching.',
        outcome='At least one verified purchase event after assignment within 24 hours, deduplicated by stable purchase/event ID; primary numerator unique users with >=1 purchase, denominator all eligible assigned users with a fully elapsed 24h window. One row per user. No purchase before assignment. A known complete log with no purchase is zero; incomplete telemetry is unknown, not zero.',
        hypothesis='H0: p_T - p_C = 0; H1: p_T - p_C != 0. Two-sided alpha 0.05. Report difference in pp and 95% score/Newcombe or validated large-sample difference CI; pooled two-proportion z-test only if counts adequate, otherwise use predeclared exact/validated alternative.',
        guardrails=[dict(name='24h user add rate',margin='Treatment minus control > -0.5 pp',method='one-sided lower confidence bound'),dict(name='30min no-interaction rate',margin='Treatment minus control < +1.0 pp',method='one-sided upper confidence bound; no interaction means no registered click/add/purchase in 30 minutes after trigger with complete logging'),dict(name='first qualifying search p95 latency',margin='Treatment minus control < +100 ms',method='one-sided upper bound from user-level bootstrap, no independent request resampling; predefine timeout cap and include failures at that cap, record error rate separately')],
        gate='Illustrative only: primary p<0.05, positive 95% CI lower bound, observed gain >=0.25 pp, and all three guardrail bounds within margins (one-sided alpha 0.05/3 each). Missing or failed guardrails means no launch recommendation. Agree economics and thresholds before enrollment; primary power is not joint decision power.',
        missing='Reconcile assignment and outcomes, require complete 24h follow-up; if missing outcome telemetry, report per-arm missingness and best/worst binary bounds; do not claim primary decision until data quality resolved. Never drop non-exposed users from ITT.',
        srm='Chi-square 1 df on unique assigned IDs against 1:1, diagnostic threshold p<0.001, inspect duplicate/cross-arm IDs, allocation by pre-treatment strata, logging and exposure balance. Investigate and suspend interpretation on SRM. A/A telemetry validation before launch.',
        stopping='Fixed total target 2*n unique assigned users for independent 1:1 assignment; n is the planning count per arm. Allow realized imbalance, plan a buffer if needed before launch, and do not extend based on observed p. Stop enrollment at target, wait for all 24h outcomes. No efficacy peeking; operational safety stoppage is separate, no confirmatory result on premature stop. Cover full traffic cycles and predeclare calendar constraints before launch.',
        baseline='Scenario only: stable user ID, prospective trigger, 24h outcome and eligible flow are unavailable in historical snapshot. Instrument and estimate on new control/A-A traffic before final sample size. No duration estimate, no historical gap as expected uplift.',
        assignment_risk='Cross-session/device contamination if stable ID is missing, shared devices, concurrent experiments, novelty, spillovers and incomplete outcomes. Verify identity/assignment and isolate overlapping treatments.',
        sample_size_primary=dict(alpha=ALPHA,power=.9,mde_pp=MDE_PP,illustrative_minimum_useful_pp=MIN_USEFUL_PP,allocation='1:1',baseline_percent=5.0,**{'planning':sample_size(.05,.005,.9)}),
        limitations=['Not an experiment result; no causal effect or expected uplift.','Historical reference is not an experimental control. Historical and prospective estimands differ.','Guardrail and decision-gate power must be evaluated on prospective telemetry separately; binary primary sample size alone is insufficient.','No cluster design effect needed under independent user assignment/one outcome per user; if independence fails, redesign or power using the actual randomization clusters.','All thresholds, margins and example rates are illustrative and must be approved with product/engineering before running.'])


def local_report(out):
    d=out['design']; lines=['# Future A/B experiment (local, NOT RUN)','',f"Status: {d['status']}",d['source'],'','## Candidate screening']
    for x in out['screening']:
        lines+=['',f"- {x['comparison']['record_id']} / {x['comparison']['segment_type']} / {x['segment_key']}: screen={x['screen_pass']}; gap_pp={x['gap_pp']}; CI={x['ci_pp']}; Holm p={x['p_holm']}; reasons={', '.join(x['reasons']) or 'none' }."]
    if d['candidate'] is not None: lines+=['',f"Chosen candidate: {d['candidate']['comparison']['record_id']} / {d['candidate']['segment_key']}."]
    for k in ('eligibility','control','treatment','assignment','unit','exposure','outcome','hypothesis','gate','missing','srm','stopping','baseline','assignment_risk'):
        lines+=['',f'## {k}',d[k]]
    lines+=['','## Guardrails']+[f"- {x['name']}: {x['margin']}; {x['method']}." for x in d['guardrails']]
    lines+=['','## Scenario-only primary power','| baseline % | MDE pp | relative MDE % | power | n/arm | total | approximate achieved power |','|---:|---:|---:|---:|---:|---:|---:|']
    for r in out['sample_size_scenarios']:
        lines.append(f"| {r['baseline_percent']:.1f} | {r['mde_pp']:.1f} | {r['relative_mde_percent']:.2f} | {r['power_target']:.0%} | {r['n_per_arm']} | {r['total_n']} | {r['normal_approx_power']:.5f} |")
    lines+=['','## Limitations']+['- '+x for x in d['limitations']]
    return '\n'.join(lines)+'\n'


def selftest():
    rows=grid(); need(len(rows)==24 and all(x['normal_approx_power']>=x['power_target']-1e-12 and x['n_per_arm']>=x['independent_power_inversion_n'] and x['total_n']==2*x['n_per_arm'] for x in rows),'power_grid')
    # Fixed independent reference using rounded normal quantiles and hand substitution.
    expected=math.ceil(((1.95996398454005*math.sqrt(2*.0525*.9475)+.841621233572914*math.sqrt(.05*.95+.055*.945))/.005)**2)
    need(sample_size(.05,.005,.8)['n_per_arm']==expected,'power_fixed_oracle')
    need(sample_size(.05,.005,.9)['n_per_arm']>expected>sample_size(.05,.01,.8)['n_per_arm'],'power_monotonic')
    for args in ((0,.005,.8),(.99,.02,.8),(.05,0,.8),(.05,.005,.4)):
        try: sample_size(*args)
        except P.Stop: pass
        else: raise P.Stop('invalid_power_not_rejected')
    print('095 synthetic_power_formula_inversion_and_guards: PASS',flush=True)
    def fixture(metric='M25'):
        t='result_size' if metric=='M25' else 'category_l1' if metric=='M28' else 'search_count'; rule='median' if metric=='M28' else 'pooled'
        c=dict(record_id=metric,segment_type=t,entry_index=0,rule=rule,component_ids=[0,1,2]); ss=[dict(selection_order=1,record_id=metric,segment_type=t,entry_index=0)]
        status='exploratory_bootstrap' if metric=='M28' else 'exploratory_delta'; r=dict(comparison=c,selected=True,in_family=True,segment_status='present',segment_key='1-5' if metric=='M25' else 'X' if metric=='M28' else '2-3',focal=dict(n=20,d=1000),peers=[dict(component_id=1,n=40,d=1000),dict(component_id=2,n=40,d=1000)],gap_pp=2.,ci_pp=[.5,3.5],p_holm=None if metric=='M28' else .01,holm_reject_exploratory=None if metric=='M28' else True,status=status,flags=[])
        sc=list(S.SCOPES)+(list(S.MODELS) if metric!='M06' else []); rr=[dict(comparison=c,scenario=x,focal_n=20,focal_d=1000,peer_components=r['peers'],gap_pp=2.,direction='positive',small_focal_or_peer=False) for x in sc]
        sm=dict(comparison=c,inference_status=status,scenario_count=len(rr)-1,all_positive=True,any_undefined=False,any_small=False)
        return dict(selected=ss,family_size=3),dict(selected=ss,family_size=3,records=[r]),dict(selected=ss,records=rr,summaries=[sm])
    for m in ('M25','M28','M06'):
        a,b,c=fixture(m); dec,picked=evaluate(a,b,c); need(picked is not None and design(picked)['status']=='exploratory_candidate','candidate_pass')
        b['records'][0]['ci_pp']=None; need(evaluate(a,b,c)[1] is None,'candidate_missing_ci')
        b['records'][0]['ci_pp']=[.5,3.5]; b['records'][0]['flags']=['warning']; need(evaluate(a,b,c)[1] is None,'candidate_warning')
        b['records'][0]['flags']=[]; c['records'][-1]['direction']='negative'; c['summaries'][0]['all_positive']=False; need(evaluate(a,b,c)[1] is None,'candidate_sensitivity')
        c['records'].pop()
        try: evaluate(a,b,c)
        except P.Stop: pass
        else: raise P.Stop('missing_scenario_not_rejected')
    a=dict(selected=[],family_size=0); b=dict(a,records=[]); c=dict(selected=[],records=[],summaries=[]); need(evaluate(a,b,c)==([],None),'empty_selection')
    d=design(None); out=dict(design=d,screening=[],sample_size_scenarios=rows); need(d['status']=='conditional_example' and 'NOT RUN' in local_report(out) and local_report(out)==local_report(out),'conditional_report')
    print('095 synthetic_selection_sensitivity_and_conditional_design: PASS',flush=True)
    print('stage09_095_synthetic: PASS; server_tested=false',flush=True)


def production():
    start=time.perf_counter(); cpu=time.process_time(); fp=P.Fingerprints(ROOT)
    def rel(p): return p.relative_to(ROOT).as_posix()
    def manifest(folder,anchor=None):
        p=folder/'manifest.json'
        if anchor is not None: fp.verify(p,anchor.get(rel(p)),'manifest_chain')
        else: fp.digest(p)
        x=P.load(p); need(x['checks']=='PASS' and x['methodology_version']=='1.0' and x['protocol_version']=='0.1','manifest_status'); return x
    def out(folder,m,name,anchor=None):
        p=folder/name; fp.verify(p,m['outputs_sha256'].get(name),'output_hash')
        if anchor is not None: fp.verify(p,anchor.get(rel(p)),'input_anchor')
        return p
    sensdir=MET/PRE; infdir=MET/S.PRE; pl=MET/S.B.PLAN
    sm=manifest(sensdir); sa=P.normalized(sm['inputs_sha256']); im=manifest(infdir,sa); ia=P.normalized(im['inputs_sha256']); pm=manifest(pl,sa)
    fp.verify(pl/'manifest.json',ia.get(rel(pl/'manifest.json')),'plan_inference_manifest_anchor')
    for name in ('scripts/run_statistics_094.py','sql/metrics/statistics/SENSITIVITY_094.md','scripts/run_statistics_093.py','docs/statistics_protocol.md'):
        fp.verify(ROOT/name,sa.get(name),'prior_code')
    planpath=out(pl,pm,'comparison_plan.json',sa); fp.verify(planpath,ia.get(rel(planpath)),'plan_inference_anchor'); plan=P.load(planpath)
    ip=out(infdir,im,'inference.json',sa); inf=P.load(ip); sens=P.load(out(sensdir,sm,'sensitivity.json'))
    need(plan['status']=='frozen_before_new_inference' and plan['protocol_version']=='0.1' and plan['alpha']==ALPHA and inf['analysis_status']=='exploratory' and inf['plan_sha256']==sens['plan_sha256']==fp.digest(planpath) and sens['inference_sha256']==fp.digest(ip),'statistical_artifact_anchor')
    meta=out(sensdir,sm,'source_metadata.tsv'); need(P.meta(P.tsv(meta))==P.meta(P.tsv(out(infdir,im,'source_metadata.tsv',sa)))==P.meta(P.tsv(out(pl,pm,'source_metadata.tsv',sa))),'source_metadata_anchor')
    for name in ('scripts/run_statistics_095.py','sql/metrics/statistics/EXPERIMENT_095.md','reports/experiment_design.md'): fp.digest(ROOT/name)
    print('095 pinned_sensitivity_inference_and_plan: PASS',flush=True)
    decisions,picked=evaluate(plan,inf,sens); result=dict(schema_version='1.0',methodology_version='1.0',protocol_version='0.1',experiment_status='not_run',plan_sha256=fp.digest(planpath),inference_sha256=fp.digest(ip),sensitivity_sha256=fp.digest(sensdir/'sensitivity.json'),screening=decisions,screening_rule='first passing frozen selection order, >=0.1 pp historical gap, positive interval, pooled Holm or unflagged median diagnostic, all applicable sensitivity directions positive with no small focal/peers',design=design(picked),sample_size_scenarios=grid())
    need(result['design']['candidate']==picked and result['experiment_status']=='not_run','design_guard')
    text=local_report(result); need(text==local_report(result),'deterministic_report')
    run=MET/('statistics_095_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); P.git_guard(run)
    for n in FILES: need(subprocess.run(['git','check-ignore','-q',rel(run/n)],cwd=ROOT).returncode==0,'git_ignore_guard')
    fp.stable(); run.mkdir(exist_ok=False); P.dump(run/FILES[0],result); (run/FILES[1]).write_text(text,encoding='utf-8'); shutil.copyfile(meta,run/FILES[2]); fp.stable()
    need(P.load(run/FILES[0])==result,'output_roundtrip')
    P.dump(run/FILES[3],dict(checks='PASS',methodology_version='1.0',protocol_version='0.1',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=fp.hashes,outputs_sha256={n:P.sha(run/n) for n in FILES[:-1]},performance=dict(wall_seconds=time.perf_counter()-start,cpu_seconds=time.process_time()-cpu),note='Future experiment design only; sample size scenario only; no real experiment or DB access.'))
    print('095 frozen_candidate_screen_and_experiment_design: PASS',flush=True)
    print('095 scenario_power_and_local_output_guards: PASS',flush=True)
    print('local_run_directory:',rel(run),flush=True)
    print(f'095 profile: wall {time.perf_counter()-start:.2f}s; CPU {time.process_time()-cpu:.2f}s',flush=True)
    print('stage09_095_production: PASS; experiment_tested=false; server_tested=false',flush=True)


def main():
    p=argparse.ArgumentParser(); p.add_argument('--approve-production',action='store_true'); a=p.parse_args(); selftest()
    if a.approve_production: production()

if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print('stage09_095: STOP ('+(str(e) if isinstance(e,P.Stop) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
