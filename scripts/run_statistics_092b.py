"""09.2b: exact-law compressed session bootstrap and bounded worker benchmark."""
import argparse
from collections import Counter
from fractions import Fraction
import datetime as dt
import itertools
import json
import math
import multiprocessing as mp
from pathlib import Path
import random
import shutil
import subprocess
import sys
import time
import uuid

import run_statistics_092a as A
P=A.P; ROOT=A.ROOT; MET=A.MET; need=A.need
PRE='statistics_092a_20261214T030049Z_60fa31fb'
PLAN=A.PRE
DRAWS=256; BATCH=8; SEED=91001; SAMPLE_LIMIT=20000
FILES=('benchmark.json','bootstrap_patterns.json','source_metadata.tsv','manifest.json')


def choose(plan, entries):
    groups={(g['record_id'],g['segment_type']):g for g in plan['family_groups']}
    ids={(e['record_id'],e['segment_type'],e['entry_index']):e['component_id'] for e in entries}
    selected=plan['selected']; need(len(selected)<=2,'selected_limit')
    if not selected: return None
    # Prefer the selected median problem, since it is the actual heavy bootstrap path.
    s=next((x for x in selected if x['record_id']=='M28'),selected[0]); k=(s['record_id'],s['segment_type']); g=groups[k]; focal=s['entry_index']
    peers=[j for j in g['peer_pool_entry_indices'] if j!=focal]
    need(g['entries'][focal]['selected'] and g['entries'][focal]['in_family'] and len(peers)>=(2 if k[0]=='M28' else 1),'selected_peer_contract')
    return dict(record_id=k[0],segment_type=k[1],entry_index=focal,rule='median' if k[0]=='M28' else 'pooled',component_ids=[ids[(*k,j)] for j in [focal,*peers]])


def project(triples, mapping):
    out={}
    for j,n,d in triples:
        k=mapping.get(j)
        if k is not None:
            a,b=out.get(k,(0,0)); out[k]=(a+n,b+d)
    return tuple((j,n,d) for j,(n,d) in sorted(out.items()))


def compress(rows, spec, width, diagnostics, verbose=False):
    # Reuse the independent validator from 092a to recheck all marginal components
    # during the same stream; only this comparison is projected into the Counter.
    mapping={j:(i if spec['rule']=='median' else min(i,1)) for i,j in enumerate(spec['component_ids'])} if spec else {}
    counts=Counter(); terms=0
    def stream():
        nonlocal terms
        for row in rows:
            if spec:
                pat=project(row[1],mapping)
                if pat:
                    if pat not in counts: terms+=len(pat)
                    counts[pat]+=1
                    need(len(counts)<=300000 and terms<=3000000,'projection_memory_guard')
            yield row
    stats,G=A.repeat(stream(),width,verbose)
    need(stats==diagnostics['components'] and G==diagnostics['session_clusters'],'compact_reconciliation')
    return tuple(sorted(counts.items()))


def totals(patterns,width,weights=None):
    n=[0]*width; d=[0]*width
    for i,(pat,freq) in enumerate(patterns):
        w=freq if weights is None else weights[i]
        if w:
            for j,a,b in pat: n[j]+=w*a; d[j]+=w*b
    return tuple(zip(n,d))


def validate(patterns,width):
    need(width>=2 and bool(patterns),'pattern_population'); last=None
    for pat,f in patterns:
        need(type(f) is int and f>0 and bool(pat) and (last is None or pat>last),'pattern_frequency_order'); last=pat; prev=-1
        for j,n,d in pat:
            need(all(type(v) is int for v in (j,n,d)) and prev<j<width and 0<=n<=d and d>0,'pattern_triplet'); prev=j


def statistic(nd,rule):
    if any(d==0 for n,d in nd): return None
    focal=Fraction(*nd[0]); peers=[(Fraction(n,d),j) for j,(n,d) in enumerate(nd[1:],1)]
    if rule=='pooled':
        need(len(peers)==1,'pooled_width'); ref=peers[0][0]; central=(); tie=False
    else:
        peers.sort(); k=len(peers); lo=(k-1)//2; hi=k//2
        ref=(peers[lo][0]+peers[hi][0])/2; central=tuple(sorted({peers[lo][1],peers[hi][1]}))
        tie=any(peers[i][0]==peers[i+1][0] and (lo<=i+1 and i<=hi) for i in range(k-1))
    gap=ref-focal
    return (gap.numerator,gap.denominator,central,tie)


def sample_weights(freqs,rng):
    """Sequential conditional binomials implement Multinomial(G,f/G).
    No normal/Poisson approximations or independent draws across segments."""
    remaining=sum(freqs); population=remaining; out=[]
    for f in freqs[:-1]:
        x=rng.binomialvariate(remaining,f/population) if remaining else 0
        out.append(x); remaining-=x; population-=f
    out.append(remaining); return out


def draw(patterns,width,rule,seed,index):
    rng=random.Random((seed<<64)+index)
    weights=sample_weights([f for _,f in patterns],rng)
    return statistic(totals(patterns,width,weights),rule)


def bounded(patterns, limit=SAMPLE_LIMIT):
    G=sum(f for _,f in patterns)
    if len(patterns)<=limit: return patterns,False
    # Sample actual cluster ordinals in the canonical expanded pattern population.
    # This is solely a speed benchmark, never an inferential sample.
    picks=iter(sorted(random.Random(92002).sample(range(G),min(limit,G))))
    at=next(picks,None); out=[]; end=0
    for pat,f in patterns:
        end+=f; k=0
        while at is not None and at<end: k+=1; at=next(picks,None)
        if k: out.append((pat,k))
    need(at is None and sum(f for _,f in out)==min(G,limit),'benchmark_sample'); return tuple(out),True


_STATE=None

def initialize(patterns,width,rule):
    global _STATE
    _STATE=(patterns,width,rule)


def batch(job):
    seed,begin,end=job; t=time.process_time()
    patterns,width,rule=_STATE
    results=[draw(patterns,width,rule,seed,i) for i in range(begin,end)]
    return begin,results,time.process_time()-t


def benchmark(patterns,width,rule,workers,draws=DRAWS,verbose=False):
    validate(patterns,width); jobs=[(SEED,i,min(i+BATCH,draws)) for i in range(0,draws,BATCH)]
    start=time.perf_counter(); parent=time.process_time(); last=start; result={}; worker_cpu=0.
    ctx=mp.get_context('spawn'); pool=ctx.Pool(workers,initializer=initialize,initargs=(patterns,width,rule))
    try:
        pending=pool.imap_unordered(batch,jobs,chunksize=1)
        while len(result)<len(jobs):
            try: begin,values,cpu=pending.next(timeout=5)
            except mp.TimeoutError:
                now=time.perf_counter()
                if verbose and now-last>=5: print(f'092b benchmark {workers} workers: RUN (elapsed {now-start:.1f}s)',flush=True); last=now
                need(now-start<=240,'benchmark_wall_guard'); continue
            need(begin not in result and 0<=begin<draws and len(values)==min(BATCH,draws-begin),'benchmark_batch_contract')
            result[begin]=values; worker_cpu+=cpu
            now=time.perf_counter()
            if verbose and now-last>=5: print(f'092b benchmark {workers} workers: RUN (elapsed {now-start:.1f}s)',flush=True); last=now
            need(now-start<=240,'benchmark_wall_guard')
        pool.close(); pool.join()
    except BaseException:
        pool.terminate(); pool.join(); raise
    values=[v for j in sorted(result) for v in result[j]]; need(len(values)==draws,'benchmark_draw_count')
    wall=time.perf_counter()-start
    return values,dict(workers=workers,draws=draws,wall_seconds=wall,worker_task_cpu_seconds=worker_cpu,parent_cpu_seconds=time.process_time()-parent,draws_per_second=draws/wall)


def synthetic_patterns():
    r=random.Random(92003); counts=Counter()
    for _ in range(16000):
        pat=[]
        for j in range(6):
            if r.random()<.45:
                d=r.randint(1,5); n=r.binomialvariate(d,.18); pat.append((j,n,d))
        if pat: counts[tuple(pat)]+=1
    return tuple(sorted(counts.items()))


def selftest():
    # Enumerate all ordered draws of four actual sessions; compare the exact
    # distribution to multinomial weights over the two identical + two distinct patterns.
    rows=[((0,1,2),(1,0,1)),((0,1,2),(1,0,1)),((1,1,1),(2,0,1)),((0,0,1),(2,1,1))]
    patterns=tuple(sorted(Counter(rows).items())); validate(patterns,3)
    expanded=Counter(); compressed=Counter()
    for sample in itertools.product(range(4),repeat=4):
        nd=[]
        for j in range(3):
            nd.append(tuple(sum(t[k] for i in sample for t in rows[i] if t[0]==j) for k in (1,2)))
        # independent median oracle on two peers (arithmetic mean)
        if any(d==0 for n,d in nd): v=None
        else: v=(Fraction(*nd[1])+Fraction(*nd[2]))/2-Fraction(*nd[0])
        expanded[v]+=1
    for weights in itertools.product(range(5),repeat=len(patterns)):
        if sum(weights)!=4: continue
        ways=math.factorial(4)
        ways=ways//math.prod(math.factorial(w) for w in weights)*math.prod(f**w for (_,f),w in zip(patterns,weights))
        v=statistic(totals(patterns,3,weights),'median'); compressed[None if v is None else Fraction(*v[:2])]+=ways
    need(expanded==compressed and sum(expanded.values())==256,'exhaustive_multinomial_oracle')
    # Empirical sanity check of the actual binomial sampler (not a proof of PRNG).
    rng=random.Random(92111); counts=Counter(tuple(sample_weights([2,1,1],rng)) for _ in range(10000))
    for w,c in counts.items(): need(sum(w)==4 and min(w)>=0,'sampler_count')
    need(abs(sum(w[0]*c for w,c in counts.items())/10000-2)<.06 and abs(counts[(4,0,0)]/10000-.0625)<.02,'sampler_sanity')
    need(statistic(((1,2),(1,2),(1,2)),'median')==(0,1,(1,2),True),'median_tie')
    need(statistic(((1,2),(0,0)),'pooled') is None,'undefined_draw')
    need(project([(0,1,2),(1,2,3),(2,0,1)],{0:0,1:1,2:1})==((0,1,2),(1,2,4)),'pooled_projection')
    compact=[[i+1,[list(t) for t in pat]] for i,pat in enumerate(rows)]
    ds,G=A.repeat(compact,3)
    spec={'rule':'median','component_ids':[0,1,2]}
    need(compress(compact,spec,3,{'components':ds,'session_clusters':G})==patterns,'compressed_stream')
    subset,used=bounded(patterns,2)
    need(used and sum(f for _,f in subset)==2 and bounded(patterns,2)==(subset,used),'bounded_determinism')
    need(bounded(patterns,3)==(patterns,False),'full_benchmark')
    try: compress(compact,spec,3,{'components':ds,'session_clusters':G+1})
    except P.Stop: pass
    else: raise P.Stop('synthetic_bad_compact_guard')
    expected=[draw(patterns,3,'median',SEED,i) for i in range(32)]
    for w in (1,2): need(benchmark(patterns,3,'median',w,32)[0]==expected,'spawn_determinism')
    print('092b exact_multinomial_oracle_and_sampler: PASS',flush=True)
    print('092b pooled_overlap_ties_undefined_and_spawn_repeat: PASS',flush=True)
    print('stage09_092b_synthetic: PASS; server_tested=false',flush=True)


def resource_preflight():
    # Fresh resources, no database access or dependency install. Cap workload by
    # full patterns or whole-cluster benchmark subsample, with hard time guard.
    resources={'logical_cpu':__import__('os').cpu_count(),'available_ram_bytes':None}
    if sys.platform=='win32':
        import ctypes
        class MEMORY(ctypes.Structure):
            _fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong)]+[(k,ctypes.c_ulonglong) for k in ('total','avail','totalpage','availpage','totalvirtual','availvirtual','availx')]
        mem=MEMORY(); mem.length=ctypes.sizeof(mem); need(ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))!=0,'memory_status'); resources['available_ram_bytes']=int(mem.avail)
    elif Path('/proc/meminfo').is_file():
        line=next(x for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')); resources['available_ram_bytes']=int(line.split()[1])*1024
    need(resources['logical_cpu'] is not None and resources['logical_cpu']>=6,'cpu_resource_guard')
    if resources['available_ram_bytes'] is not None: need(resources['available_ram_bytes']>=2*2**30,'available_ram_guard')
    return resources

def production():
    start=time.perf_counter(); pre=MET/PRE; plan_dir=MET/PLAN; fp=P.Fingerprints(ROOT); fp.digest(pre/'manifest.json'); m=P.load(pre/'manifest.json'); inputs=P.normalized(m['inputs_sha256'])
    need(m['checks']=='PASS' and m['protocol_version']=='0.1' and m['methodology_version']=='1.0','092a_manifest')
    def anchor(path): fp.verify(path,inputs.get(path.relative_to(ROOT).as_posix()),'092a_input_anchor'); return path
    def out(name):
        path=pre/name; fp.verify(path,m['outputs_sha256'].get(name),'092a_output_hash'); return path
    pm=P.load(anchor(plan_dir/'manifest.json')); need(pm['checks']=='PASS' and pm['protocol_version']=='0.1','091b_manifest')
    plan_path=anchor(plan_dir/'comparison_plan.json'); need(fp.digest(plan_path)==pm['outputs_sha256']['comparison_plan.json'],'plan_anchor'); plan=P.load(plan_path)
    need(plan['status']=='frozen_before_new_inference' and plan['methodology_version']=='1.0' and plan['protocol_version']=='0.1' and plan['bootstrap_seed']==SEED,'plan_contract')
    for name in ('scripts/run_statistics_092a.py','scripts/run_statistics_091b.py','scripts/run_statistics_091a_synthetic.py','scripts/run_segmentation_081_preflight.py','scripts/run_segmentation_081_membership.py','scripts/run_segmentation_081_synthetic.py','docs/statistics_protocol.md','sql/metrics/statistics/CONTRIBUTIONS_092A.md'): anchor(ROOT/name)
    need(fp.digest(ROOT/'docs/statistics_protocol.md')==plan['protocol_sha256'],'protocol_anchor')
    fp.digest(Path(__file__)); fp.digest(ROOT/'sql/metrics/statistics/BENCHMARK_092B.md')
    idx=P.load(out('component_index.json')); diag=P.load(out('component_diagnostics.json')); meta=out('source_metadata.tsv'); need(P.meta(P.tsv(meta))==P.meta(P.tsv(anchor(plan_dir/'source_metadata.tsv'))),'metadata_anchor')
    need(idx['schema_version']=='1.0' and idx['protocol_version']=='0.1' and idx['plan_sha256']==fp.digest(plan_path),'component_index_anchor')
    entries=idx['component_order']; need([e['component_id'] for e in entries]==list(range(len(entries))) and len(entries)==len(diag['components']),'component_width')
    for e,z in zip(entries,diag['components']): need(z[:2]==[e['expected_n'],e['expected_d']],'component_totals')
    resources=resource_preflight(); print('092b resource_preflight: PASS',flush=True)
    spec=choose(plan,entries); path=out('session_contributions.jsonl'); print('092b pinned_compact_inputs_and_plan: PASS',flush=True)
    t=time.perf_counter(); c=time.process_time(); patterns=compress(A.M.rows(path),spec,len(entries),diag,True); project_wall=time.perf_counter()-t; project_cpu=time.process_time()-c
    if spec:
        width=len(spec['component_ids']) if spec['rule']=='median' else 2; rule=spec['rule']; validate(patterns,width)
        expected=[tuple(diag['components'][j][:2]) for j in spec['component_ids']]
        if rule=='pooled': expected=[expected[0],tuple(map(sum,zip(*expected[1:])))]
        need(totals(patterns,width)==tuple(expected),'projected_exact_components')
        bench,subsampled=bounded(patterns)
    else:
        width=6; rule='median'; bench=synthetic_patterns(); subsampled=False
    print('092b full_cluster_projection_and_exact_totals: PASS',flush=True)
    profiles=[]; baseline=None
    for workers in (1,2,4,6):
        values,perf=benchmark(bench,width,rule,workers,verbose=True)
        if baseline is None: baseline=values
        else: need(values==baseline,'worker_count_determinism')
        perf['speedup_vs_one']=profiles[0]['wall_seconds']/perf['wall_seconds'] if profiles else 1.; profiles.append(perf)
        print(f"092b benchmark {workers} workers: PASS; wall {perf['wall_seconds']:.2f}s; worker task CPU {perf['worker_task_cpu_seconds']:.2f}s; parent CPU {perf['parent_cpu_seconds']:.2f}s; speedup {perf['speedup_vs_one']:.2f}x",flush=True)
    best=min(profiles,key=lambda p:p['wall_seconds'])['workers']; fp.stable()
    need(shutil.disk_usage(MET).free>=2*2**30,'disk_guard'); run=MET/('statistics_092b_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); P.git_guard(run)
    for name in FILES: need(subprocess.run(['git','check-ignore','-q',(run/name).relative_to(ROOT).as_posix()],cwd=ROOT).returncode==0,'git_ignore_guard')
    run.mkdir(exist_ok=False)
    pattern_obj=dict(schema_version='1.0',comparison=spec,width=width if spec else None,patterns=patterns,full_population=True,plan_sha256=fp.digest(plan_path),note='No benchmark subsample in this artifact; empty if no selected comparison.')
    with (run/FILES[1]).open('w',encoding='utf-8') as f: json.dump(pattern_obj,f,separators=(',',':'),ensure_ascii=False); f.write('\n')
    P.dump(run/FILES[0],dict(profiles=profiles,recommended_workers=best,benchmark_kind='selected_comparison' if spec else 'synthetic_no_selected_comparison',benchmark_subsampled=subsampled,benchmark_clusters=sum(f for _,f in bench),benchmark_patterns=len(bench),draws=DRAWS,seed=SEED,batch_size=BATCH,resources=resources,project_wall_seconds=project_wall,project_cpu_seconds=project_cpu,peak_ram_measured=False,note='Single cold-spawn timing per configuration; task CPU excludes startup/import; benchmark draws not inference.'))
    shutil.copyfile(meta,run/FILES[2]); fp.stable(); P.dump(run/FILES[3],dict(checks='PASS',methodology_version='1.0',protocol_version='0.1',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=fp.hashes,outputs_sha256={f:P.sha(run/f) for f in FILES[:-1]},performance=dict(total_wall_seconds=time.perf_counter()-start),note='No CI/p-value. Full projected patterns only for one selected comparison; benchmark sample separate.'))
    print('092b worker_determinism_and_local_outputs: PASS',flush=True)
    print(f'092b recommended_workers: {best}; projection wall {project_wall:.2f}s / CPU {project_cpu:.2f}s; total wall {time.perf_counter()-start:.2f}s',flush=True)
    print('local_run_directory:',run.relative_to(ROOT).as_posix(),flush=True)
    print('stage09_092b_production: PASS; inference_tested=false; server_tested=false',flush=True)


def main():
    p=argparse.ArgumentParser(); p.add_argument('--approve-production',action='store_true'); a=p.parse_args(); selftest()
    if a.approve_production: production()

if __name__=='__main__':
    mp.freeze_support()
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print('stage09_092b: STOP ('+(str(e) if isinstance(e,P.Stop) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
