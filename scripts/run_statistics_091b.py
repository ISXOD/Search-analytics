"""09.1b: certify pinned inputs and freeze the exploratory comparison inventory.
No database access, statistical tests, or real values on stdout. Python stdlib.
"""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from collections import defaultdict
from fractions import Fraction
from statistics import median

import run_segmentation_081_preflight as P
import run_segmentation_086 as O
import run_segmentation_087 as R
import run_statistics_091a_synthetic as A

ROOT=P.ROOT
MET=P.MET
need=P.need
RUNS={**P.RUNS,'081b':'segmentation_081b_20261214T010020Z_d49cc516',**R.RUNS,
      '087':'segmentation_087_20261214T022047Z_0c86a8db'}
FAMILIES=(('M25','result_size'),('M28','category_l1'),('M28','price_bucket'),('M06','search_count'))
SLOTS={'result_size_purchase':0,'product_mix_purchase':1,'search_intensity_purchase':2}
MODELS=('last_touch','first_touch','last_touch_30m','last_touch_60m','relaxed_last_touch')
Q_FIELDS=set('query_source_file_version query_source_row_number session_id_hash event_epoch_ms timestamp_valid in_h in_k in_e clicked_skus_status product_skus_status result_size result_unique_size click_entries unique_clicked_skus has_outside_click session_query_count result click matched_click purchase'.split())
S_FIELDS=set('sid b_rows q_rows a_rows p_rows i_rows e_rows c_rows empty_rows'.split())


def first_record(p,fields):
    with p.open(encoding='utf-8-sig') as f:
        row=json.loads(f.readline())
    need(isinstance(row,dict) and set(row)==fields,'jsonl_header_schema')


def dictionary(rows):
    out={}; ids=set()
    for r in rows:
        need(set(r)=={'segment_id','segment_type','segment_status','segment_key'},'dictionary_schema')
        i=r['segment_id']; k=(r['segment_type'],r['segment_status'],None if r['segment_key'] is None else str(r['segment_key']))
        need(type(i) is int and i>=0 and i not in ids and k not in out,'dictionary_unique')
        out[k]=i; ids.add(i)
    need(ids==set(range(len(rows))),'dictionary_contiguous_ids')
    return out


def inventory(rows, candidates, codes):
    """Independent exact reference arithmetic, all focal rows, compact shared peer pools."""
    groups=defaultdict(list); seen=set()
    for r in rows:
        f=(r['record_id'],r['segment_type'])
        if f not in FAMILIES: continue
        key=(r['segment_status'],r['segment_key'])
        need((f,key) not in seen,'inventory_duplicate'); seen.add((f,key)); groups[f].append(r)
    need(set(groups)==set(FAMILIES),'inventory_family_presence')
    chosen=[]; last=-1
    for r in candidates:
        slot=SLOTS.get(r['shortlist_family'],-1)
        f=(r['record_id'],r['segment_type'])
        need(slot>last and ((slot==0 and f==FAMILIES[0]) or (slot==1 and f in FAMILIES[1:3]) or (slot==2 and f==FAMILIES[3])),'shortlist_slot_order')
        last=slot; chosen.append((f,r['segment_status'],r['segment_key']))
    result=[]; selected=[]; total=0
    for f in FAMILIES:
        rr=sorted(groups[f],key=lambda r:(r['segment_status'],str(r['segment_key'])))
        overlap=f[0]=='M28'; pool=[]; entries=[]
        for r in rr:
            n,d,p=(r[k] for k in ('numerator','denominator','population_denominator'))
            need(all(type(v) is int for v in (n,d,p)) and 0<=n<=d<=p,'inventory_components')
            key=r['segment_key']; st=r['segment_status']; present=st=='present'
            need(present==(key is not None),'inventory_key_status')
            is_eligible=present and d>=100 and (overlap or key!='0')
            code=codes.get((f[1],st,key)) if overlap else None
            if overlap: need(code is not None,'inventory_dictionary_lookup')
            e=dict(segment_status=st,segment_key=key,segment_id=code,n=n,d=d,population_denominator=p,
                   peer_eligible=is_eligible,reference_rule=r['reference_rule'])
            entries.append(e)
            if is_eligible: pool.append(len(entries)-1)
        need(len({e['population_denominator'] for e in entries})==1,'inventory_population')
        for i,(r,e) in enumerate(zip(rr,entries)):
            peers=[j for j in pool if j!=i]
            ref=None; rn=rd=None
            if overlap and len(peers)>=2:
                ref=median([Fraction(entries[j]['n'],entries[j]['d']) for j in peers])
            elif not overlap and peers:
                rn=sum(entries[j]['n'] for j in peers); rd=sum(entries[j]['d'] for j in peers); ref=Fraction(rn,rd)
            gap=None if ref is None or not e['d'] else ref-Fraction(e['n'],e['d'])
            expected_rule='leave_one_out_median_eligible_segment_rates' if overlap else 'leave_one_out_pooled_eligible_nonzero_segments'
            need(r['reference_rule']==expected_rule and r['reference_peer_count']==len(peers) and r['reference_numerator']==rn and r['reference_denominator']==rd,'inventory_reference_components')
            need(r['reference_percent']==O.pct(ref) and r['gap_pp']==O.pct(gap),'inventory_reference_rate')
            eligible=e['peer_eligible'] and ref is not None
            e.update(reference_peer_count=len(peers),reference_n=rn,reference_d=rd,reference_percent=O.pct(ref),gap_pp=O.pct(gap),
                     rate_percent=O.pct(O.rat(e['n'],e['d'])),coverage_percent=r['coverage_percent'],
                     in_family=eligible, exclusion_reason=None if eligible else ('nonpresent' if e['segment_status']!='present' else 'structural_zero' if not overlap and e['segment_key']=='0' else 'small_denominator' if e['d']<100 else 'insufficient_peers'),
                     selected=False)
            total+=int(eligible)
            ident=(f,e['segment_status'],e['segment_key'])
            if ident in chosen[:2]:
                need(eligible and gap is not None and gap>0,'selected_not_eligible'); e['selected']=True
                selected.append(dict(selection_order=chosen.index(ident)+1,record_id=f[0],segment_type=f[1],entry_index=i))
        result.append(dict(record_id=f[0],segment_type=f[1],model_id='not_applicable' if f[0]=='M06' else 'last_touch',
                           peer_pool_entry_indices=pool,entries=entries,peer_rule='pool excluding focal; never reselect'))
    need(len(selected)==min(2,len(chosen)),'selection_missing')
    return dict(protocol_version='0.1',methodology_version='1.0',analysis_status='exploratory',alpha=.05,ci_level=.95,
                sidedness='two_sided',cluster_unit='full_observed_session',family_size=total,
                family_groups=result,selected=sorted(selected,key=lambda x:x['selection_order']),
                bootstrap_seed=91001,bootstrap_control_seed=91002,bootstrap_pilot_draws=1999,bootstrap_target_draws=9999,
                practical_thresholds_pp=[.1,.5,1.0],guards=dict(min_clusters=50,min_effective_clusters=30,min_event_clusters=20,min_failure_clusters=20),
                notes=['family conditional on already observed snapshot; includes both M28 levels and all eligible pooled comparisons',
                       'Median reference has no formal p-value; unavailable slots enter Holm as 1 internally only',
                       'No statistical calculation yet; empty shortlist is valid; third slot remains descriptive'])


class Gate:
    def __init__(self,root,dirs):
        self.fp=P.Fingerprints(root); self.root=root.resolve(); self.dirs=dirs; self.m={}
    def rel(self,p): return p.resolve().relative_to(self.root).as_posix()
    def manifest(self,k,checks='PASS'):
        f=self.dirs[k]/'manifest.json'; self.fp.digest(f); m=P.load(f)
        need(m['checks']==checks and m['methodology_version']=='1.0','manifest_status_'+k); self.m[k]=m
    def output(self,k,name):
        f=self.dirs[k]/name; self.fp.verify(f,self.m[k]['outputs_sha256'].get(name),'output_hash_'+k); return f
    def anchor(self,k,f):
        a=P.normalized(self.m[k]['inputs_sha256']); self.fp.verify(f,a.get(self.rel(f)),'anchor_'+k)
    def code(self,k):
        m=self.m[k]; found={}
        for field in ('inputs_sha256','code_sha256'):
            for path,h in P.normalized(m.get(field,{})).items():
                if path.startswith(('scripts/','sql/','tests/fixtures/','docs/')):
                    need(path not in found or found[path]==h,'conflicting_code_hash'); found[path]=h
        need(bool(found),'missing_code_hash_'+k)
        for path,h in found.items(): self.fp.verify(path,h,'code_hash_'+k)


def selftest():
    A.selftest()
    # Full four-family inventory; includes negative/zero gaps, overlap and excluded rows.
    raw=[]; codes=[]
    for m,t in FAMILIES:
        ks=['1-5','6-20','21-50','51+','0'] if t=='result_size' else ['1','2-3','4-5','6-10','0'] if t=='search_count' else ['A','B','C','D'] if t=='category_l1' else ['0','1','2','3']
        pairs=[(20,200),(100,200),(60,200),(0,29)]+([(0,50)] if len(ks)==5 else [])
        p=sum(d for n,d in pairs) if m!='M28' else 500
        for k,(n,d) in zip(ks,pairs):
            raw.append(dict(key=(m,'not_applicable' if m=='M06' else 'last_touch',t,'present',k,O.NULL),period=O.NULL,basis='full_session_snapshot' if m=='M06' else 'full_query_snapshot',n=n,d=d,p=p))
            if m=='M28': codes.append(dict(segment_id=len(codes),segment_type=t,segment_status='present',segment_key=int(k) if t=='price_bucket' else k))
    out,_=O.analyze(raw,[]); ids=dictionary(codes)
    z=inventory(out,[],ids); need(z['family_size']==12 and not z['selected'],'synthetic_family_size')
    g=z['family_groups'][0]; e=next(x for x in g['entries'] if x['segment_key']=='1-5')
    need(e['reference_n']==160 and e['reference_d']==400 and e['gap_pp']==30.0,'synthetic_pooled')
    g=z['family_groups'][1]; e=next(x for x in g['entries'] if x['segment_key']=='A')
    need(e['reference_n'] is None and e['reference_d'] is None and e['reference_percent']==40.0,'synthetic_median')
    picked=[]
    for m,t,k,slot in [('M25','result_size','1-5','result_size_purchase'),('M28','category_l1','A','product_mix_purchase'),('M06','search_count','1','search_intensity_purchase')]:
        picked.append(dict(next(r for r in out if (r['record_id'],r['segment_type'],r['segment_key'])==(m,t,k)),shortlist_family=slot))
    z=inventory(out,picked,ids); need(len(z['selected'])==2 and z==inventory(list(reversed(out)),picked,ids),'synthetic_selection_repeat')
    def reject(fn):
        try: fn()
        except P.Stop: return
        raise P.Stop('synthetic_negative_guard')
    reject(lambda:inventory(out+[out[0]],[],ids)); reject(lambda:inventory(out,list(reversed(picked)),ids))
    reject(lambda:dictionary(codes+[codes[0]])); bad=[dict(x) for x in out]; bad[0]['reference_peer_count']+=1
    reject(lambda:inventory(bad,[],ids))
    # Exercise actual manifest, output/anchor and code hashing with temporary synthetic files.
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); a=root/'a'; b=root/'b'; a.mkdir(); b.mkdir(); (root/'scripts').mkdir()
        f=a/'probe.json'; P.dump(f,{'synthetic':True}); code=root/'scripts/probe.py'; code.write_text('# synthetic',encoding='utf-8')
        P.dump(a/'manifest.json',dict(checks='PASS',methodology_version='1.0',inputs_sha256={},outputs_sha256={f.name:P.sha(f)},code_sha256={'scripts/probe.py':P.sha(code)}))
        P.dump(b/'manifest.json',dict(checks='PASS',methodology_version='1.0',inputs_sha256={'a/manifest.json':P.sha(a/'manifest.json'),'a/probe.json':P.sha(f)},outputs_sha256={}))
        gate=Gate(root,{'a':a,'b':b}); gate.manifest('a'); gate.manifest('b'); gate.output('a',f.name); gate.anchor('b',a/'manifest.json'); gate.anchor('b',f); gate.code('a'); gate.fp.stable()
        f.write_text('tampered',encoding='utf-8'); reject(gate.fp.stable)
        gate=Gate(root,{'a':a,'b':b}); gate.manifest('a'); reject(lambda:gate.output('a',f.name))
    print('091b inventory_peer_pool_selection_and_negative_guards: PASS',flush=True)
    print('091b synthetic_manifest_anchors_and_tamper: PASS',flush=True)
    print('stage09_091b_synthetic: PASS; server_tested=false',flush=True)


def production():
    start=time.perf_counter(); cpu=time.process_time()
    dirs={k:MET/v for k,v in RUNS.items()}; g=Gate(ROOT,dirs)
    need(shutil.disk_usage(MET).free>=2*2**30,'disk_guard')
    # No latest discovery. Verify only the pinned manifests, their selected anchors, code, and consumed files.
    for k in dirs: g.manifest(k,P.BASE_CHECKS if k=='06' else 'PASS')
    for k in P.RUNS:
        if k!='078': g.anchor('078',dirs[k]/'manifest.json')
    for child,parents in {'081b':('06','074','078'),'081c':('081b','06','074','078'),
                          '082':('081c',),'083':('081c',),'084':('081c','078'),
                          '085':('081c','082','083','084'),'086':('081c','082','083','084','085'),
                          '087':('081c','082','083','084','085','086')}.items():
        for parent in parents: g.anchor(child,dirs[parent]/'manifest.json')
    ref=P.meta(P.tsv(g.output('06','source_metadata.tsv')))
    for k in dirs:
        p=g.output(k,'source_metadata.tsv'); need(P.meta(P.tsv(p))==ref,'source_metadata_chain_'+k)
    for k in ('06','078','081b','081c','082','083','084','085','086','087'): g.code(k)
    print('091b pinned_manifests_source_metadata_and_code: PASS',flush=True)
    print('091b verify_membership_and_session_stream_hashes: RUN',flush=True)
    q=g.output('081c','query_membership.jsonl'); s=g.output('074','session_input.jsonl')
    for k in ('082','083','084','085'): g.anchor(k,q)
    for k in ('078','081b','081c','084'): g.anchor(k,s)
    first_record(q,Q_FIELDS); first_record(s,S_FIELDS)
    print('091b membership_session_hashes_and_schema: PASS',flush=True)
    code_dict=g.output('081c','segment_dictionary.json'); g.anchor('082',code_dict); g.anchor('085',code_dict)
    codes=dictionary(P.load(code_dict)); g.output('081c','distribution_profile.json')
    base=g.output('06','snapshot.tsv'); final=g.output('078','attribution_snapshot.tsv')
    for k in ('081b','081c','083','084'): g.anchor(k,base); g.anchor(k,final)
    # Compact input reconciliation with the exact existing 086/087 routines.
    snap=[]; weeks=[]
    for k in ('082','083','084','085'):
        for name in O.FILES[k]:
            p=g.output(k,name); g.anchor('086',p); g.anchor('087',p)
            if k!='085': g.anchor('085',p)
            if name.endswith('.tsv'): (weeks if k=='085' else snap).extend(P.tsv(p))
    opp=g.output('086','opportunity_snapshot.tsv'); weekly=g.output('086','weekly_reference.tsv'); short=g.output('086','shortlist.json')
    for p in (opp,weekly,short): g.anchor('087',p)
    expected,chosen=R.check_opportunity(snap,weeks,opp.read_bytes(),weekly.read_bytes(),P.load(short))
    # Explicit checks across segmentation denominators and original approved KPIs.
    parsed=O.parse(snap,'snapshot'); b=[r for r in P.tsv(base) if r['record_id']=='M06' and r['scope']=='snapshot' and r['date_basis']=='full_session_snapshot']; f=[r for r in P.tsv(final) if r['record_id']=='M25' and r['model_id']=='last_touch' and r['scope']=='snapshot']
    for rows,m,t in ((b,'M06','search_count'),(f,'M25','result_size')):
        need(len(rows)==1,'baseline_key'); rs=[x for x in parsed if x['key'][0]==m and x['key'][2]==t]
        need(bool(rs) and [sum(r[k] for r in rs) for k in ('n','d')]==[int(rows[0][k]) for k in ('numerator','denominator')],'baseline_components_'+m)
    print('091b snapshot_weekly_shortlist_and_baseline_reconciliation: PASS',flush=True)
    frozen=inventory(expected,chosen,codes); need(frozen==inventory(list(reversed(expected)),chosen,codes),'inventory_repeat')
    # Verify the compact action index and cross-manifest expected hashes now. Actual large
    # alternative links, control, catalog, time and boundary files are deferred until sensitivity.
    index=g.output('078','action_artifact_index.json'); links=P.load(index)['links']; need(set(links)==set(MODELS),'action_index_models')
    anchor=P.normalized(g.m['078']['inputs_sha256']); deferred={}
    for m in MODELS:
        k='073' if m=='last_touch' else '075'; name='attribution_'+m+'.jsonl'; path=dirs[k]/name; rel=g.rel(path)
        item=links[m]; need(item['path'].replace('\\','/')==rel and item['sha256']==anchor.get(rel)==g.m[k]['outputs_sha256'].get(name) and path.is_file(),'action_index_anchor')
        deferred[rel]=item['sha256']
    for k,name in [('073','attribution_control_stream.jsonl'),('076','session_time_input.jsonl'),('077','boundary_components.json'),('081b','catalog.jsonl')]:
        path=dirs[k]/name; rel=g.rel(path); h=g.m[k]['outputs_sha256'].get(name)
        a=P.normalized(g.m['081c' if k=='081b' else '078']['inputs_sha256'])
        need(path.is_file() and isinstance(h,str) and h==a.get(rel),'deferred_input_anchor'); deferred[rel]=h
    print('091b action_index_and_deferred_sensitivity_anchors: PASS',flush=True)
    protocol=ROOT/'docs/statistics_protocol.md'; g.fp.digest(protocol); g.fp.digest(Path(__file__)); g.fp.digest(ROOT/'scripts/run_statistics_091a_synthetic.py')
    need(protocol.read_text(encoding='utf-8-sig').startswith('# Stage 09 | Статистический протокол 0.1'),'protocol_version')
    frozen['protocol_sha256']=g.fp.digest(protocol); frozen['pinned_runs']=RUNS; frozen['deferred_sensitivity_inputs_sha256']=deferred
    frozen['status']='frozen_before_new_inference'; frozen['limitations']='frozen artifacts only; not live DB fingerprint or independent preregistration'
    run=MET/('statistics_091b_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); P.git_guard(run)
    for n in ('comparison_plan.json','source_metadata.tsv','manifest.json'):
        need(subprocess.run(['git','check-ignore','-q',g.rel(run/n)],cwd=ROOT).returncode==0,'git_ignore_guard')
    g.fp.stable(); run.mkdir(exist_ok=False)
    P.dump(run/'comparison_plan.json',frozen); shutil.copyfile(dirs['06']/'source_metadata.tsv',run/'source_metadata.tsv')
    g.fp.stable(); P.dump(run/'manifest.json',dict(methodology_version='1.0',protocol_version='0.1',checks='PASS',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=g.fp.hashes,outputs_sha256={p.name:P.sha(p) for p in run.iterdir()},performance=dict(wall_seconds=time.perf_counter()-start,cpu_seconds=time.process_time()-cpu),resources=dict(logical_cpu=os.cpu_count(),disk_free_bytes=shutil.disk_usage(MET).free),note='Frozen comparison plan; no inference, no DB access. Deferred hashes verified against manifests only, not bytes; reverify before use.'))
    print('091b comparison_plan_freeze_and_git_ignore: PASS',flush=True)
    print('local_run_directory:',g.rel(run),flush=True)
    print(f'091b profile: wall {time.perf_counter()-start:.2f}s; Python CPU {time.process_time()-cpu:.2f}s',flush=True)
    print('stage09_091b_production: PASS; inference_tested=false; server_tested=false',flush=True)


def main():
    p=argparse.ArgumentParser(); p.add_argument('--approve-production',action='store_true'); a=p.parse_args(); selftest()
    if a.approve_production: production()

if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        # Never print raw rows/identifiers or exception payloads. P.Stop labels are static.
        print('stage09_091b: STOP ('+(str(e) if isinstance(e,P.Stop) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
