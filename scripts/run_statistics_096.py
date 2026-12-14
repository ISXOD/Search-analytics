"""09.6: render verified frozen statistics, offline, with no real data on stdout."""
import argparse
from collections import Counter
from contextlib import redirect_stdout
import datetime as dt
import html
import io
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

import run_statistics_095 as E

P=E.P; ROOT=E.ROOT; MET=E.MET; need=P.need
PRE='statistics_095_20261214T034133Z_938ac138'
NB='notebooks/hypothesis_testing.ipynb'
NB_SHA='af1c30773bff26102723b541eefa8137b5ed3bcbb8359938398bb97e354c699d'
FILES=('statistics.local.md','statistics.local.html','report_validation.json','source_metadata.tsv','manifest.json')


def fmt(x):
    if x is None: return 'NULL'
    if isinstance(x,bool): return 'yes' if x else 'no'
    if isinstance(x,float): return format(x,'.8g')
    if isinstance(x,(list,dict,tuple)): return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
    return str(x)


def esc(x): return html.escape(fmt(x),quote=True)
def mdcell(x): return html.escape(fmt(x),quote=False).replace('|','&#124;').replace('\n',' ').replace('`','&#96;')


class Report:
    def __init__(self): self.md=[]; self.ht=[]; self.table_count=0; self.chart_count=0
    def heading(self,t,level=2): self.md.extend(['', '#' * level+' '+t,'']); self.ht.append(f'<h{level}>{esc(t)}</h{level}>')
    def text(self,t): self.md.extend([t,'']); self.ht.append('<p>'+esc(t)+'</p>')
    def table(self,heads,rows):
        rows=list(rows); need(all(len(r)==len(heads) for r in rows),'report_table_width'); self.table_count+=1
        self.md.extend(['| '+' | '.join(map(mdcell,heads))+' |','| '+' | '.join('---' for _ in heads)+' |'])
        self.md.extend('| '+' | '.join(map(mdcell,r))+' |' for r in rows); self.md.append('')
        self.ht.append('<div class="scroll"><table><thead><tr>'+''.join('<th>'+esc(x)+'</th>' for x in heads)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(x)+'</td>' for x in r)+'</tr>' for r in rows)+'</tbody></table></div>')
    def chart(self,rows,label):
        # rows: (label, point, lower, upper); missing points are explicitly labeled.
        vals=[v for _,p,l,h in rows for v in (p,l,h) if v is not None]
        if not vals: self.text('No defined estimates for this chart.'); return
        need(all(math.isfinite(v) for v in vals),'chart_nonfinite')
        lo=min([0,*vals]); hi=max([0,*vals]); span=max(hi-lo,.01); lo-=.07*span; hi+=.07*span
        x=lambda v: 240+540*(v-lo)/(hi-lo)
        height=58+len(rows)*32
        parts=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 820 {height}" role="img" aria-label="{esc(label)}">',f'<line x1="{x(0):.3f}" y1="10" x2="{x(0):.3f}" y2="{height-28}" stroke="#657184" stroke-dasharray="4 4"/>']
        for i,(name,p,l,h) in enumerate(rows):
            y=20+i*32; parts.append(f'<text x="5" y="{y+4}" font-size="12">{esc(name)}</text>')
            if p is None: parts.append(f'<text x="245" y="{y+4}" font-size="12">NULL</text>'); continue
            if l is not None and h is not None: parts.append(f'<line x1="{x(l):.3f}" y1="{y}" x2="{x(h):.3f}" y2="{y}" stroke="#235c94" stroke-width="3"/>')
            parts.append(f'<circle cx="{x(p):.3f}" cy="{y}" r="4" fill="#235c94"/>')
        for i in range(5):
            v=lo+(hi-lo)*i/4; parts.append(f'<text x="{x(v):.3f}" y="{height-8}" text-anchor="middle" font-size="11">{v:.3g}</text>')
        self.ht.append(''.join(parts)+'</svg>'); self.chart_count+=1
    def outputs(self):
        page='<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Search statistics | local</title><style>body{font:15px/1.55 system-ui,sans-serif;color:#182635;background:#f4f6f8;margin:0}main{max-width:1500px;margin:auto;padding:32px;background:#fff}h1,h2,h3{color:#163858}h2{border-bottom:1px solid #dce4eb;padding-bottom:6px;margin-top:36px}table{border-collapse:collapse;width:100%;font-size:12px}th,td{text-align:left;padding:7px;border:1px solid #dce4eb;vertical-align:top}th{background:#e8f0f7}tr:nth-child(even){background:#f8fafc}.scroll{overflow:auto;margin:12px 0}svg{max-width:820px;width:100%;height:auto;border:1px solid #dce4eb;margin:8px 0}p{max-width:110ch;overflow-wrap:anywhere}</style></head><body><main>'+''.join(self.ht)+'</main></body></html>\n'
        return '\n'.join(self.md).strip()+'\n',page


def validate(plan,inf,sens,exp,bench,sim,index):
    need(inf['analysis_status']=='exploratory' and exp['experiment_status']=='not_run' and sim['synthetic'] is True,'analysis_status')
    defs=E.S.I.definitions(plan,index['component_order']); records=inf['records']; need(len(records)==len(defs),'inventory_size')
    ids={x['component_id']:x for x in index['component_order']}; need(len(ids)==len(index['component_order']),'component_ids')
    fam=[]
    for (spec,e),r in zip(defs,records):
        need(spec==r['comparison'] and all(e[k]==r[k] for k in ('segment_status','segment_key','selected','in_family','exclusion_reason','gap_pp','reference_percent','coverage_percent','population_denominator','rate_percent','reference_n','reference_d')),'inventory_identity')
        need([r['focal']['n'],r['focal']['d']]==[e['n'],e['d']],'focal_components')
        need([x['component_id'] for x in r['peers']]==spec['component_ids'][1:] and all([x['n'],x['d']]==[ids[x['component_id']]['expected_n'],ids[x['component_id']]['expected_d']] for x in r['peers']),'peer_components')
        need((r['p_raw'] is None)==(r['p_holm'] is None) and (spec['rule']!='median' or r['p_raw'] is None),'p_contract')
        need(r['ci_pp'] is None or len(r['ci_pp'])==2 and all(math.isfinite(x) for x in r['ci_pp']) and r['ci_pp'][0]<=r['ci_pp'][1],'ci_contract')
        if r['in_family']: fam.append(r)
    need(len(fam)==inf['family_size']==plan['family_size'] and E.S.I.O.holm([r['p_raw'] for r in fam])==[r['p_holm'] for r in fam],'holm_reconciliation')
    decisions,picked=E.evaluate(plan,inf,sens); need(decisions==exp['screening'] and E.design(picked)==exp['design'] and E.grid()==exp['sample_size_scenarios'],'experiment_reconciliation')
    need([x['workers'] for x in bench['profiles']]==[1,2,4,6] and bench['recommended_workers']==min(bench['profiles'],key=lambda x:x['wall_seconds'])['workers'],'benchmark_reconciliation')
    return ids


def render(plan,inf,sens,exp,bench,sim,ids,profiles):
    R=Report(); R.heading('Search Analytics | Statistics (LOCAL ONLY)',1)
    R.text('Historical observational analysis, methodology 1.0 / protocol 0.1. Do not publish this report or its charts. Computational PASS does not imply statistical significance, business value or causation. Future A/B experiment: NOT RUN.')
    R.heading('1. Method and coverage')
    R.text('H0: reference rate − focal rate = 0; H1: nonzero. Alpha 0.05, two-sided. M25: eligible query E; M28: overlapping query–segment pairs in E; M06: search sessions H. Fixed leave-one-out pooled peers or unweighted median peer rates. Unit of resampling is the whole contributing session; independence across sessions is assumed, not verified. CI describes model-based repetition, not error in counting a complete frozen snapshot.')
    R.text('Cluster-robust delta method uses joint influence scores including covariance. Median reference: joint session bootstrap, recompute all peer rates; no formal median p-value. Pointwise 95% intervals, not simultaneous. Holm uses the full frozen family with missing p slots set to 1 internally only; outside-family rows remain descriptive. The family is conditional on the already explored snapshot; post-selection and confounding remain.')
    R.text('Illustrative guards: '+fmt(plan['guards'])+'. Practical gap thresholds (pp): '+fmt(plan['practical_thresholds_pp'])+'; no business economics, no causal interpretation. A positive point estimate or large denominator alone is insufficient.')
    R.heading('2. Full comparison inventory and inference')
    records=inf['records']; selected=[r for r in records if r['selected']]; fam=[r for r in records if r['in_family']]
    R.text(f"Frozen family size: {inf['family_size']}; selected for depth: {len(selected)}; available raw p: {sum(r['p_raw'] is not None for r in fam)}; available CI: {sum(r['ci_pp'] is not None for r in fam)}. Status distribution: {fmt(dict(Counter(r['status'] for r in records)))}.")
    def ident(r):
        s=r['comparison']; return f"{s['record_id']} / {s['segment_type']} / {r['segment_key'] if r['segment_key'] is not None else r['segment_status']}"
    R.table(['Comparison','Family','Selected','Focal n','Focal d','Population d','Coverage %','Focal %','Reference %','Ref n','Ref d','Gap pp','Relative %','Status / exclusion'],[(ident(r),r['in_family'],r['selected'],r['focal']['n'],r['focal']['d'],r['population_denominator'],r['coverage_percent'],r['rate_percent'],r['reference_percent'],r['reference_n'],r['reference_d'],r['gap_pp'],r['relative_gap_percent'],r['status']+' / '+fmt(r['exclusion_reason'])) for r in records])
    R.table(['Comparison','Union G','SE pp','CI low/high pp','Raw p','Holm p','Reject exploratory','Reason','Flags','Point gap >= illustrative pp'],[(ident(r),r['union_clusters'],r['se_pp'],r['ci_pp'],r['p_raw'],r['p_holm'],r['holm_reject_exploratory'],r['p_reason'],r['flags'],[v for v in plan['practical_thresholds_pp'] if r['gap_pp'] is not None and r['gap_pp']>=v]) for r in records])
    R.heading('3. Cluster diagnostics and fixed peer sets')
    def diagrow(name,role,d): return (name,role,*[d[k] for k in ('n','d','contributing_clusters','effective_clusters','sum_d_squared','max_d','max_denominator_share','event_clusters','failure_clusters')])
    dr=[]
    for r in records:
        dr.append(diagrow(ident(r),'focal',r['focal']))
        if r['pooled_reference'] is not None: dr.append(diagrow(ident(r),'pooled reference',r['pooled_reference']))
        for p in r['peers']:
            e=ids[p['component_id']]; dr.append(diagrow(ident(r),f"peer {e['segment_status']} / {fmt(e['segment_key'])}",p))
    R.table(['Comparison','Role / peer','n','d','G','Effective G','Sum d²','Max d','Max d share','Event G','Failure G'],dr)
    R.text('Overlapping peer rows are not additive; median reference has no pooled denominator. Effective G is concentration diagnostic, not unique users. Event and failure cluster sets may overlap.')
    R.heading('4. Selected comparisons')
    if not selected: R.text('No selected candidates. No forced replacement hypothesis.')
    for j,r in enumerate(selected,1):
        R.heading(f"Selected {j}: {ident(r)}",3); R.text(f"Gap pp: {fmt(r['gap_pp'])}; status: {r['status']}; pointwise CI: {fmt(r['ci_pp'])}; p reason: {fmt(r['p_reason'])}. A missing interval is not a zero effect.")
        if r['ci_pp'] is not None: R.chart([('Historical gap',r['gap_pp'],*r['ci_pp'])],'Pointwise confidence interval (pp)')
        for k in ('bootstrap_primary','bootstrap_control','bootstrap_pilot'):
            if k in r: R.text(k+': '+fmt(r[k]))
        if 'observed_central_peer_positions' in r: R.text('Observed central peer positions and tie: '+fmt([r['observed_central_peer_positions'],r['observed_central_tie']]))
        if r['comparison']['rule']=='median' and 'bootstrap_primary' not in r: R.text('No completed bootstrap series recorded; see status. Do not infer draws from runtime.')
    R.heading('5. Sensitivity (descriptive)')
    R.text('Boundary status: '+sens['boundary_status']+'; attribution status: '+sens['attribution_status']+'. '+' '.join(sens['limitations']))
    for j,r in enumerate(selected,1):
        rr=[x for x in sens['records'] if x['comparison']==r['comparison']]; s=next(x for x in sens['summaries'] if x['comparison']==r['comparison'])
        R.heading(f'Selected {j}: {ident(r)}',3); R.text('All alternative gaps positive: '+fmt(s['all_positive'])+'; any undefined: '+fmt(s['any_undefined'])+'; any small denominator: '+fmt(s['any_small'])+'. No additional CI or p-value.')
        R.table(['Scenario','n','d','Population d','Coverage %','Rate %','Ref %','Ref n','Ref d','Gap pp','Delta gap pp','Direction','Small','Excluded sessions','Excluded queries'],[(x['scenario'],x['focal_n'],x['focal_d'],x['population_denominator'],x['coverage_percent'],x['rate_percent'],x['reference_percent'],x['reference_n'],x['reference_d'],x['gap_pp'],x['delta_gap_pp'],x['direction'],x['small_focal_or_peer'],x.get('excluded_sessions'),x.get('excluded_queries')) for x in rr])
        R.table(['Scenario','Fixed peer','n','d'],[(x['scenario'],ids[p['component_id']]['segment_key'],p['n'],p['d']) for x in rr for p in x['peer_components']])
        R.chart([(x['scenario'],x['gap_pp'],None,None) for x in rr],'Scenario gaps in pp (no CI)')
    R.heading('6. Future experiment (NOT RUN)')
    d=exp['design']; R.text('Status: '+d['status']+'. '+d['source']); R.text('Screen: '+exp['screening_rule'])
    R.table(['Comparison','Segment','Screen pass','Reasons'],[(x['comparison']['record_id']+' / '+x['comparison']['segment_type'],x['segment_key'],x['screen_pass'],x['reasons']) for x in exp['screening']])
    for k in ('eligibility','control','treatment','assignment','unit','exposure','outcome','hypothesis','gate','missing','srm','stopping','baseline','assignment_risk'): R.heading(k,3); R.text(d[k])
    R.table(['Guardrail','Margin','Method'],[(x['name'],x['margin'],x['method']) for x in d['guardrails']]); R.text('Primary planning (illustrative): '+fmt(d['sample_size_primary']))
    R.table(['Baseline %','MDE pp','Relative MDE %','Power target','n per arm','Total n','Approx power','Independent inversion n'],[(x['baseline_percent'],x['mde_pp'],x['relative_mde_percent'],x['power_target'],x['n_per_arm'],x['total_n'],x['normal_approx_power'],x['independent_power_inversion_n']) for x in exp['sample_size_scenarios']]); R.text(' '.join(d['limitations']))
    R.heading('7. Benchmark and synthetic validation')
    R.text(f"Benchmark kind: {bench['benchmark_kind']}; subsampled: {fmt(bench['benchmark_subsampled'])}; draws: {bench['draws']}; chosen workers: {bench['recommended_workers']}. {bench['note']} Peak RAM not measured.")
    R.table(['Workers','Wall s','Task CPU s','Parent CPU s','Draws/s','Speedup'],[(x['workers'],x['wall_seconds'],x['worker_task_cpu_seconds'],x['parent_cpu_seconds'],x['draws_per_second'],x['speedup_vs_one']) for x in bench['profiles']]); R.table(['Phase','Profile'],list(profiles.items()))
    R.text('The following simulations are artificial, not Coveo. They diagnose the algorithm, not empirical validity on the historical population.'); R.table(['Synthetic true gap pp','Trials','Clusters/trial','Cluster rejection fraction','Cluster coverage fraction','Naive query rejection fraction'],[(x['true_gap_pp'],x['trials'],x['clusters_per_trial'],x['cluster_rejection_fraction'],x['cluster_coverage_fraction'],x['naive_query_rejection_fraction']) for x in sim['results']])
    R.heading('8. Limitations and next actions')
    R.text(' '.join(inf['notes'])); R.text('Alternative explanations: intent, assortment and availability, number of searches measured retrospectively, purchases before search, telemetry and selection. No persistent user ID, click timestamp or verified rank. M10/M16/M17 blocked. Shifted timestamps do not identify actual seasonality. Boundary flags do not prove censoring. No independent holdout or confirmatory experiment. Validate new prospective telemetry and business thresholds before launch. Keep all local artifacts ignored by Git. Notebook uses synthetic data only.')
    return R


def notebook_check():
    path=ROOT/NB; need(P.sha(path)==NB_SHA,'notebook_hash'); nb=P.load(path); need(nb['nbformat']==4 and all(c.get('outputs',[])==[] and c.get('execution_count') is None for c in nb['cells']),'notebook_clean')
    env={'__name__':'__main__'}; before=Path.cwd(); oldpath=sys.path[:]
    try:
        os.chdir(ROOT)
        with redirect_stdout(io.StringIO()):
            for i,c in enumerate(nb['cells']):
                if c['cell_type']=='code': exec(compile(''.join(c['source']),f'synthetic_notebook_cell_{i}','exec'),env)
    finally: os.chdir(before); sys.path[:]=oldpath
    print('096 synthetic_notebook_cells_and_clean_output: PASS',flush=True)


def pipeline_selftest():
    # Independent artificial inventory, with overlap checked upstream; use real
    # inference/rendering APIs to exercise selected and empty selection paths.
    I=E.S.I; Q=I.A.B; O=Q.O; raw=[]; codes=[]
    for m,t in Q.FAMILIES:
        keys=['1-5','6-20','21-50','51+'] if t=='result_size' else ['1','2-3','4-5','6-10'] if t=='search_count' else ['X','Y','Z','W'] if t=='category_l1' else ['0','1','2','3']
        pairs=[(40,200),(100,200),(60,200),(0,29)]
        for k,(n,d) in zip(keys,pairs):
            raw.append(dict(key=(m,'not_applicable' if m=='M06' else 'last_touch',t,'present',k,O.NULL),period=O.NULL,basis='full_session_snapshot' if m=='M06' else 'full_query_snapshot',n=n,d=d,p=500 if m=='M28' else 629))
            if m=='M28': codes.append(dict(segment_id=len(codes),segment_type=t,segment_status='present',segment_key=int(k) if t=='price_bucket' else k))
    opp,_=O.analyze(raw,[]); chosen=[]
    for m,t,k,slot in [('M25','result_size','1-5','result_size_purchase'),('M28','category_l1','X','product_mix_purchase')]:
        chosen.append(dict(next(r for r in opp if (r['record_id'],r['segment_type'],r['segment_key'])==(m,t,k)),shortlist_family=slot))
    for picks in (chosen,[]):
        plan=Q.inventory(opp,picks,Q.dictionary(codes)); plan.update(bootstrap_target_draws=99,bootstrap_pilot_draws=19)
        entries=[]; clusters=[]
        for g in plan['family_groups']:
            for i,e in enumerate(g['entries']):
                j=len(entries); entries.append(dict(component_id=j,record_id=g['record_id'],segment_type=g['segment_type'],entry_index=i,segment_status=e['segment_status'],segment_key=e['segment_key'],expected_n=e['n'],expected_d=e['d'],population_denominator=e['population_denominator']))
                clusters.extend([[j,int(k<e['n']),1]] for k in range(e['d']))
        rows=[[i+1,c] for i,c in enumerate(clusters)]; z,G=I.A.repeat(rows,len(entries)); diag=dict(components=z,session_clusters=G); defs=I.definitions(plan,entries); proj=I.collect(rows,defs,len(entries),diag); rr=I.analyze(defs,proj,diag,plan)
        inf=dict(analysis_status='exploratory',selected=plan['selected'],family_size=plan['family_size'],records=rr,notes=['Artificial fixture.']); sensrows=[]; summaries=[]
        for r in rr:
            if not r['selected']: continue
            spec=r['comparison']; sc=list(E.S.SCOPES)+(list(E.S.MODELS) if spec['record_id']!='M06' else [])
            records=[E.S.compare(spec,[a[:2] for a in z],r['population_denominator'],s,r['gap_pp']) for s in sc]; sensrows+=records; rest=[x for x in records if x['scenario']!='baseline']; summaries.append(dict(comparison=spec,inference_status=r['status'],scenario_count=len(rest),all_positive=all(x['direction']=='positive' for x in rest),any_undefined=any(x['direction']=='undefined' for x in rest),any_small=any(x['small_focal_or_peer'] for x in rest)))
        sens=dict(selected=plan['selected'],records=sensrows,summaries=summaries,boundary_status='computed' if picks else 'no_selected_comparisons',attribution_status='computed_strict_models' if picks else 'not_applicable_no_query_candidate',limitations=['Synthetic.'])
        dec,picked=E.evaluate(plan,inf,sens); exp=dict(experiment_status='not_run',screening=dec,design=E.design(picked),sample_size_scenarios=E.grid(),screening_rule='Synthetic fixture')
        bench=dict(profiles=[dict(workers=w,wall_seconds=float(w),worker_task_cpu_seconds=1.,parent_cpu_seconds=.1,draws_per_second=256/w,speedup_vs_one=1/w) for w in (1,2,4,6)],recommended_workers=1,benchmark_kind='synthetic',benchmark_subsampled=False,draws=256,note='Synthetic only.'); sim=dict(synthetic=True,results=I.simulate()); index=dict(component_order=entries)
        ids=validate(plan,inf,sens,exp,bench,sim,index); R=render(plan,inf,sens,exp,bench,sim,ids,{}); a,b=R.outputs(); need((a,b)==render(plan,inf,sens,exp,bench,sim,ids,{}).outputs() and 'NOT RUN' in a and (not picks or '<svg' in b),'synthetic_report_repeat')
        rr[0]['focal']['n']+=1
        try: validate(plan,inf,sens,exp,bench,sim,index)
        except P.Stop: pass
        else: raise P.Stop('tampered_component_accepted')
    print('096 synthetic_full_report_and_reconciliation: PASS',flush=True)


def selftest():
    # Rendering and escaping independent of data. Empty selection is legal.
    R=Report(); R.heading('synthetic'); R.table(['key','value'],[('<script>|',None)]); R.chart([('missing',None,None,None),('negative',-2,-3,1)],'synthetic'); a,b=R.outputs(); need('&#124;' in a and '&lt;script&gt;' in b and '<script>' not in b and '<svg' in b and 'NULL' in b,'render_escape')
    R=Report(); R.chart([('undefined',None,None,None)],'empty'); need('No defined estimates' in R.outputs()[0],'empty_chart')
    print('096 synthetic_render_escape_and_empty_guards: PASS',flush=True); pipeline_selftest(); notebook_check()


def production():
    start=time.perf_counter(); cpu=time.process_time(); fp=P.Fingerprints(ROOT)
    def rel(p): return p.relative_to(ROOT).as_posix()
    def manifest(folder,anchor=None):
        p=folder/'manifest.json'; fp.digest(p) if anchor is None else fp.verify(p,anchor.get(rel(p)),'manifest_chain'); m=P.load(p); need(m['checks']=='PASS' and m['methodology_version']=='1.0' and m['protocol_version']=='0.1','manifest_status'); return m
    def out(folder,m,name,anchor=None):
        p=folder/name; fp.verify(p,m['outputs_sha256'].get(name),'output_hash')
        if anchor is not None: fp.verify(p,anchor.get(rel(p)),'input_anchor')
        return p
    ed=MET/PRE; sd=MET/E.PRE; idr=MET/E.S.PRE; pd=MET/E.S.B.PLAN; ad=MET/E.S.B.PRE; bd=MET/E.S.I.PRE
    em=manifest(ed); ea=P.normalized(em['inputs_sha256']); sm=manifest(sd,ea); sa=P.normalized(sm['inputs_sha256']); im=manifest(idr,ea); ia=P.normalized(im['inputs_sha256']); pm=manifest(pd,ea); am=manifest(ad,ia); bm=manifest(bd,ia)
    fp.verify(idr/'manifest.json',sa.get(rel(idr/'manifest.json')),'sensitivity_inference_manifest'); fp.verify(pd/'manifest.json',ia.get(rel(pd/'manifest.json')),'inference_plan_manifest')
    for folder,anchors,names in [(ed,ea,('scripts/run_statistics_095.py','reports/experiment_design.md','sql/metrics/statistics/EXPERIMENT_095.md')),(sd,sa,('scripts/run_statistics_094.py','sql/metrics/statistics/SENSITIVITY_094.md')),(idr,ia,('scripts/run_statistics_093.py','scripts/run_statistics_092b.py','scripts/run_statistics_092a.py','scripts/run_statistics_091a_synthetic.py','docs/statistics_protocol.md'))]:
        for name in names: fp.verify(ROOT/name,anchors.get(name),'prior_code')
    pp=out(pd,pm,'comparison_plan.json',ea); ip=out(idr,im,'inference.json',ea); sp=out(sd,sm,'sensitivity.json',ea); ep=out(ed,em,'experiment_design.json'); xp=out(ad,am,'component_index.json',ia)
    plan,inf,sens,exp,index=map(P.load,(pp,ip,sp,ep,xp)); bench=P.load(out(bd,bm,'benchmark.json')); sim=P.load(out(idr,im,'simulation.json'))
    need(inf['plan_sha256']==sens['plan_sha256']==exp['plan_sha256']==index['plan_sha256']==fp.digest(pp) and exp['inference_sha256']==sens['inference_sha256']==fp.digest(ip) and exp['sensitivity_sha256']==fp.digest(sp),'artifact_chain')
    meta=out(ed,em,'source_metadata.tsv'); reference=P.meta(P.tsv(meta)); need(all(P.meta(P.tsv(out(folder,m,'source_metadata.tsv')))==reference for folder,m in ((pd,pm),(ad,am),(bd,bm),(idr,im),(sd,sm))),'metadata_chain')
    need(out(ed,em,'experiment_design.local.md').read_text(encoding='utf-8')==E.local_report(exp),'experiment_report_reconciliation')
    for name in (NB,'scripts/run_statistics_096.py','docs/statistics_output_schema.md','reports/statistics.md','sql/metrics/statistics/REPORT_096.md'): fp.digest(ROOT/name)
    need(fp.digest(ROOT/NB)==NB_SHA,'notebook_anchor'); print('096 pinned_compact_inputs_and_metadata: PASS',flush=True)
    ids=validate(plan,inf,sens,exp,bench,sim,index); print('096 exact_inventory_holm_and_design_reconciliation: PASS',flush=True)
    profiles={k:m.get('performance',{}) for k,m in [('091b',pm),('092a',am),('092b',bm),('093',im),('094',sm),('095',em)]}; R=render(plan,inf,sens,exp,bench,sim,ids,profiles); md,ht=R.outputs(); need((md,ht)==render(plan,inf,sens,exp,bench,sim,ids,profiles).outputs(),'report_repeat'); need('NOT RUN' in md and 'NOT RUN' in ht and '<script' not in ht.lower() and '<table>' in ht,'report_guard')
    run=MET/('statistics_096_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); P.git_guard(run)
    for name in FILES: need(subprocess.run(['git','check-ignore','-q',rel(run/name)],cwd=ROOT).returncode==0,'git_ignore_guard')
    fp.stable(); run.mkdir(exist_ok=False)
    for name,content in zip(FILES[:2],(md,ht)):
        (run/name).write_text(content,encoding='utf-8'); need((run/name).read_text(encoding='utf-8')==content,'render_roundtrip')
    P.dump(run/FILES[2],dict(checks='PASS',analysis_status='exploratory',experiment_status='not_run',deterministic_render=True,notebook_cells_synthetic='PASS',notebook_outputs_empty=True,visual_review='not_run',jupyter_on_user_machine='not_run',report_tables=R.table_count,report_charts=R.chart_count)); shutil.copyfile(meta,run/FILES[3]); fp.stable()
    P.dump(run/FILES[4],dict(checks='PASS',methodology_version='1.0',protocol_version='0.1',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=fp.hashes,outputs_sha256={n:P.sha(run/n) for n in FILES[:-1]},performance=dict(wall_seconds=time.perf_counter()-start,cpu_seconds=time.process_time()-cpu),note='Report from compact frozen results only; no DB, no experiment; visual review pending.'))
    print('096 deterministic_local_report_and_git_guard: PASS',flush=True); print('local_run_directory:',rel(run),flush=True); print(f'096 profile: wall {time.perf_counter()-start:.2f}s; CPU {time.process_time()-cpu:.2f}s',flush=True); print('stage09_096_production: PASS; experiment_tested=false; server_tested=false; visual_review=false',flush=True)


def main():
    p=argparse.ArgumentParser(); p.add_argument('--approve-production',action='store_true'); a=p.parse_args(); selftest()
    if a.approve_production: production()

if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print('stage09_096: STOP ('+(str(e) if isinstance(e,P.Stop) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
