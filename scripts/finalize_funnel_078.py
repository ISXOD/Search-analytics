"""07.8 local-only assembly. No fact queries or attribution recomputation."""
import argparse
from collections import Counter, defaultdict
import datetime as dt
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid
import run_funnel_077 as bd

D=bd.dyn; P=bd.prev; S=bd.syn
ROOT, METRICS = bd.ROOT, bd.METRICS
need=P.require; sha=bd.sha
FKEY=('record_id','model_id','scope','date_basis','period_start','stage')
MKEY=FKEY[:-1]
MOD=tuple(D.MODELS)
NULL=r'\N'


def load(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def n(r,k):
    v=r[k]; need(str(v).isascii() and str(v).isdigit(),'integer_'+k); return int(v)
def date(v): return None if v in (None,NULL) else dt.date.fromisoformat(v)
def norm(v): return NULL if v is None else str(v)
def ix(rows,keys):
    out={tuple(norm(r[k]) for k in keys):r for r in rows}; need(len(out)==len(rows),'duplicate_output_key'); return out

def compare(actual,expected,keys):
    aa,ee=ix(actual,keys),ix(expected,keys); need(aa.keys()==ee.keys(),'output_key_set')
    for k,e in ee.items(): D.compare_fields(aa[k],e)

def check_funnels(rs):
    ix(rs,FKEY); groups=defaultdict(list)
    for r in rs: groups[tuple(norm(r[k]) for k in FKEY[:-1])].append(r)
    for gg in groups.values():
        gg.sort(key=lambda r:n(r,'stage')); need([n(r,'stage') for r in gg]==[1,2,3,4],'stage_set')
        ns=[n(r,'sessions_count') for r in gg]; need(ns==sorted(ns,reverse=True),'stage_monotonic')
        for i,r in enumerate(gg):
            v=ns[i]; p=ns[max(0,i-1)]; h=ns[0]
            ke,un=n(r,'d_h_known_empty'),n(r,'d_h_unknown')
            need(ke==n(gg[0],'d_h_known_empty') and un==n(gg[0],'d_h_unknown') and ke+un<=h,'click_classes')
            D.compare_fields(r,dict(cumulative_denominator=h,step_denominator=p,cumulative_rate=S.rate(v,h),step_rate=S.rate(v,p),loss_count=p-v if i else None,loss_rate=S.rate(p-v,p) if i else None,known_empty_rate=S.rate(ke,h),unknown_rate=S.rate(un,h),methodology_version='1.0'))
    return groups

def check_metrics(rs,keys=MKEY):
    ix(rs,keys)
    for r in rs:
        a,b=n(r,'numerator'),n(r,'denominator'); need(a<=b,'metric_subset'); D.compare_fields(r,dict(value=S.rate(a,b),unit='percent',methodology_version='1.0'))

def snapshot(f13,f14,f15,modelsf,modelsm,primarym):
    need(len(f13)==len(f14)==len(f15)==4 and len(modelsf)==20 and len(modelsm)==25 and len(primarym)==4,'snapshot_counts')
    core=[r for r in modelsf if r['model_id']=='last_touch']; compare(core,[{k:r[k] for k in FKEY+D.FFIELDS} for r in f15],FKEY)
    compare([r for r in modelsm if r['model_id']=='last_touch' and r['record_id']!='D_M25_FIXED_E'],primarym,MKEY)
    fs=f13+f14+f15+[r for r in modelsf if r['model_id']!='last_touch']; check_funnels(fs); check_metrics(modelsm)
    for i in range(1,5):
        a,b=(n(x[i-1],'sessions_count') for x in (f13,f14)); need(b<=a,'snapshot_m14_subset')
        for m in MOD: need(n(next(r for r in fs if r['record_id']=='M15' and r['model_id']==m and n(r,'stage')==i),'sessions_count')<=b,'snapshot_m15_subset')
    return fs,modelsm

def as_acc(f,m,c,p):
    check_funnels(f); check_metrics(m); check_metrics(c,MKEY+('status',)); ix(p,MKEY)
    a=D.Acc(); coverage=ix(c,MKEY+('status',)); consumed=set()
    def per(r,basis):
        sc=r['scope']; d=date(r['period_start']); need(sc in ('day','week') and r['date_basis']==basis and (sc!='week' or d is None or d.weekday()==0),'period_basis'); end=None if d is None else d+dt.timedelta(days=1 if sc=='day' else 7); D.compare_fields(r,dict(period_end=end.isoformat() if end else None,methodology_version='1.0')); return sc,d
    for gg in check_funnels(f).values():
        r=gg[0]; sc,d=per(r,'session_cohort_start'); key=(r['record_id'],r['model_id'],d); need(key[:2] in D.FUNNELS,'funnel_model'); cc=Counter({f'n{i+1}':n(x,'sessions_count') for i,x in enumerate(gg)}); cc.update(known_empty=n(r,'d_h_known_empty'),unknown=n(r,'d_h_unknown'))
        if r['record_id']=='M14': cc.update(tie_n3_only=n(r,'d_tie_n3_only'),tie_n4_only=n(r,'d_tie_n4_only'))
        a.parts[sc][key]=cc
    for r in m:
        rid,model=r['record_id'],r['model_id']; need(rid in D.METRIC_BASIS and model in MOD,'metric_model'); sc,d=per(r,D.METRIC_BASIS[rid]); cc=Counter(n=n(r,'numerator'),d=n(r,'denominator'))
        if rid in ('M23','M26'):
            for label,k in [('attributed','n'),('ambiguous_query_tie','amb'),('no_eligible_query','noel')]:
                key=tuple(norm(r[x]) for x in MKEY)+(label,); x=coverage[key]; consumed.add(key); per(x,D.METRIC_BASIS[rid]); need(n(x,'denominator')==cc['d'],'coverage_denominator'); v=n(x,'numerator'); need(k!='n' or v==cc['n'],'coverage_attributed'); cc[k]=v
            need(cc['n']+cc['amb']+cc['noel']==cc['d'],'coverage_partition')
        a.parts[sc][rid,model,d]=cc
    need(consumed==coverage.keys(),'coverage_keys')
    for r in p:
        sc,d=per(r,'session_cohort_start'); need(r['record_id']=='D_POP' and r['model_id']=='population','population_key'); a.parts[sc]['D_POP','population',d]=Counter({k:n(r,k) for k in D.POPFIELDS})
    for sc in ('day','week'):
        need(all((r,m,None) in a.parts[sc] for r,m in D.FUNNELS) and all((r,m,None) in a.parts[sc] for r in D.METRIC_BASIS for m in MOD),'unknown_rows')
        for (rid,model,d),cc in a.parts[sc].items():
            if (rid,model) in D.FUNNELS:
                h=a.get(sc,'D_POP','population',d)['d_h']; need(cc['n1']==h,'period_H'); co=a.get(sc,'M13','cooccurrence',d); se=a.get(sc,'M14','sequential',d)
                if rid=='M15': need(all(cc[f'n{i}']<=se[f'n{i}']<=co[f'n{i}'] for i in range(1,5)),'period_stage_subset')
            if rid=='M24': need(cc['d']==a.get(sc,'D_POP','population',d)['d_b'],'period_B')
    a.validate(); return a


def check_base_periods(a,rs):
    exp={}
    for r in rs:
        k=r['record_id'].lower()
        if r['date_basis']=='session_cohort_start' and k in D.POPFIELDS:
            key=(r['scope'],date(r['period_start']),k); need(key not in exp,'base_period_duplicate'); exp[key]=n(r,'numerator')
    got={(sc,p,k):cc[k] for sc,parts in a.parts.items() for (rid,model,p),cc in parts.items() if rid=='D_POP' for k in D.POPFIELDS}
    need(got==exp,'base_period_reconciliation')


def check_boundary(components,f,m,c,p,comp,fs,ms,base_boundary):
    need(set(components)==set(bd.SCOPES),'boundary_scope_set'); result={k:Counter(components[k]) for k in bd.SCOPES}; ef,em,ec,ep,ex=bd.render(result)
    for a,b,keys in [(f,ef,FKEY),(m,em,MKEY),(c,ec,MKEY+('status',)),(p,ep,('scope',)),(comp,ex,('scope','record_id','model_id','stage','rate_type'))]: compare(a,b,keys)
    bd.compare_snapshot(ef,em,[r for r in fs if r['record_id']!='M15' or r['model_id']=='last_touch'],[r for r in ms if r['model_id']=='last_touch' and r['record_id']!='D_M25_FIXED_E'])
    selected=[r for r in base_boundary if r['record_id'].lower() in D.POPFIELDS]; expected={(r['scope'],r['record_id'].lower()):n(r,'numerator') for r in selected}; need(len(expected)==len(selected),'base_boundary_duplicate')
    need(expected=={(s,k):result[s][k] for s in bd.SCOPES for k in D.POPFIELDS},'boundary_stage06')
    for lo,hi in [('exclude_1h','exclude_24h'),('exclude_log_1h','exclude_log_24h')]: need(all(result[hi][k]<=result[lo][k] for k in result['baseline']),'boundary_nested')


def band(d): return 'NULL / нет наблюдений' if d==0 else '1–29: не ранжировать' if d<30 else '30–99: малая выборка' if d<100 else '100+: предварительное сравнение'
def fmt(v): return 'NULL' if v in (None,NULL) else f'{float(v):.2f}'
def table(lines,header,rows):
    lines.extend(['| '+' | '.join(header)+' |','| '+' | '.join(['---']*len(header))+' |']); lines.extend('| '+' | '.join(map(str,r))+' |' for r in rows); lines.append('')
def report(fs,ms,comparison,coverage,bc,pops):
    out=['# Локальный аналитический отчёт 07','', 'Методология 1.0. Только локально. Наблюдаемые сессии, запросы и записи действий, не пользователи, заказы или причинный эффект. Временная шкала сдвинута поставщиком.','', '## Воронки и потери','', 'Зарегистрированный клик, связанный с запросом; порядок клика неизвестен. Неподтверждённый переход не означает фактический уход.','']
    for (rid,model),gg in __import__('itertools').groupby(sorted(fs,key=lambda r:(r['record_id'],r['model_id'],n(r,'stage'))),key=lambda r:(r['record_id'],r['model_id'])):
        g=list(gg); out.extend([f'### {rid} / {model}','']); table(out,['N','Сессии','Cumulative %','Step %','Потери','Потери %','Порог step'],[(r['stage'],r['sessions_count'],fmt(r['cumulative_rate']),fmt(r['step_rate']),r['loss_count'],fmt(r['loss_rate']),band(n(r,'step_denominator'))) for r in g]); out.append(f"Known empty / H: {fmt(g[0]['known_empty_rate'])}%; unknown / H: {fmt(g[0]['unknown_rate'])}%. Unknown не является отказом."); out.append('')
        eligible=[r for r in g[1:] if n(r,'step_denominator')>=30]; excluded=len(g)-1-len(eligible)
        for field,label in [('loss_count','по числу'),('loss_rate','по доле')]:
            if eligible:
                cast=int if field=='loss_count' else float; best=max(cast(r[field]) for r in eligible); winners=[r for r in eligible if cast(r[field])==best]; out.append(f"Максимальные потери {label} среди ранжируемых переходов: "+', '.join('N'+str(n(r,'stage')-1)+'→N'+str(r['stage'])+' ('+str(r[field])+', '+band(n(r,'step_denominator'))+')' for r in winners)+'.')
            else: out.append(f'Максимум {label}: не ранжируем, нет достаточных знаменателей.')
        out.extend([f'Не ранжируются переходы со знаменателем <30: {excluded}.',''])
    out.extend(['## Метрики и чувствительность моделей','']); table(out,['Модель','KPI','n','d','%','Порог'],[(r['model_id'],r['record_id'],r['numerator'],r['denominator'],fmt(r['value']),band(n(r,'denominator'))) for r in ms]); table(out,['Модель','KPI / N','n/d baseline','n/d model','Δ п.п.','Порог model'],[(r['model_id'],r['record_id']+(' / N'+str(r['stage']) if norm(r['stage'])!=NULL else ''),str(r['baseline_numerator'])+'/'+str(r['baseline_denominator']),str(r['numerator'])+'/'+str(r['denominator']),fmt(r['delta_pp']),band(n(r,'denominator'))) for r in comparison]); table(out,['Модель','Покрытие','n/d','%','Δ п.п.','Порог'],[(r['model_id'],r['diagnostic'],str(r['numerator'])+'/'+str(r['denominator']),fmt(r['value']),fmt(r['delta_pp']),band(n(r,'denominator'))) for r in coverage]); out.extend(['Fixed E: отдельная диагностика M25 с фиксированным знаменателем; Relaxed M25 имеет собственную популяцию. Различия моделей не являются эффектом поиска.','', '## Пограничная чувствительность','']); table(out,['Сценарий','Исключено сессий','Исключено запросов','Сессий %','Запросов %'],[(r['scope'],r['excluded_sessions'],r['excluded_queries'],fmt(r['excluded_sessions_rate']),fmt(r['excluded_queries_rate'])) for r in pops]); table(out,['Сценарий','KPI / N','Тип','n/d baseline','n/d scenario','Δ п.п.','Порог'],[(r['scope'],r['record_id']+(' / N'+str(r['stage']) if norm(r['stage'])!=NULL else ''),r['rate_type'],str(r['baseline_numerator'])+'/'+str(r['baseline_denominator']),str(r['scenario_numerator'])+'/'+str(r['scenario_denominator']),fmt(r['delta_pp']),band(n(r,'scenario_denominator'))) for r in bc]); out.extend(['## Проверяемые гипотезы и дальнейшая работа','', '- Если крупнейшие потери наблюдаются на N1→N2, проверить релевантность выдачи и покрытие click telemetry. Нужны подтверждённые показы, порядок выдачи, отдельные события клика; A/B-тест ранжирования с заранее заданной метрикой.','- Если крупнейшие потери на N2→N3, проверить доступность товара, карточку и корзину. Нужны наличие, ошибки интерфейса и событийные timestamps; рандомизированный тест изменения карточки.','- Если потери на N3→N4, проверить checkout, оплату и полноту purchase telemetry. Нужны идентификаторы заказов, ошибки и отмены; эксперимент checkout.','- Если чувствительность к окнам или Relaxed заметна, проверить полноту логирования и задержки; это диагностика модели, не causal lift. Для причинного вывода нужны валидная рандомизация, стабильная единица эксперимента и контроль качества логов.','- Разрезы категории, цены, числа запросов и размера выдачи рассматриваются на 08; не ранжировать малые знаменатели и не суммировать пересекающиеся категории.','', 'Никакие реальные значения из этого файла не переносить в Git или чат.','']);
    # Ranking comparisons only if both denominators allow ranking. Compare magnitudes, not causality.
    pos=out.index('## Проверяемые гипотезы и дальнейшая работа'); notes=['## Локальная интерпретация чувствительности','']
    for label,rr,dkey in [('Альтернативы',comparison,'denominator'),('Пограничные сценарии',bc,'scenario_denominator')]:
        rows=[r for r in rr if r.get('model_id')!='last_touch' or label!='Альтернативы']
        rows=[r for r in rows if r.get('scope')!='baseline' and r['record_id'] in ('M23','M24','M25','M26','D_M25_FIXED_E') and r['delta_pp'] not in (NULL,None) and n(r,dkey)>=30 and n(r,'baseline_denominator')>=30]
        if rows:
            top=max(abs(float(r['delta_pp'])) for r in rows); wins=[r for r in rows if abs(float(r['delta_pp']))==top]
            notes.append(label+': наибольшая абсолютная разница KPI среди допустимых сравнений: '+', '.join(str(r.get('scope',r['model_id']))+' / '+r['record_id']+' ('+fmt(r['delta_pp'])+' п.п.; '+band(min(n(r,dkey),n(r,'baseline_denominator')))+')' for r in wins)+'.')
        else: notes.append(label+': недостаточно определённых сравнений для ранжирования.')
    notes.extend(['Это чувствительность наблюдаемой метрики к правилам расчёта, а не оценка влияния поиска. M25 Relaxed сравнивать также через Fixed E.','']); out[pos:pos]=notes
    return '\n'.join(out)


def verify_models(fs,ms,comparison,coverage,diagnostics,base):
    expected=[]; cov=[]
    for model in MOD:
        t=diagnostics[model]; ff,mm=D.m75.outputs(t,model)
        compare([r for r in fs if r['record_id']=='M15' and r['model_id']==model],ff,FKEY)
        compare([r for r in ms if r['model_id']==model],mm,MKEY)
        need(t['a']==base['d_add_rows'] and t['p']==base['d_purchase_rows'] and t['b']==base['d_b'] and t['q']==base['d_q'] and t['n1']==base['d_h'],'model_pop')
        need(t['amb']+t['noel']+t['aw']+t['pw']==t['a']+t['p'],'model_status_partition')
        for r in mm+ff:
            if r['record_id']=='M15': x=next(x for x in fs if x['record_id']=='M15' and x['model_id']=='last_touch' and n(x,'stage')==r['stage']); a,d,v=r['sessions_count'],r['cumulative_denominator'],r['cumulative_rate']; ba,bd_,bv=n(x,'sessions_count'),n(x,'cumulative_denominator'),S.rate(n(x,'sessions_count'),n(x,'cumulative_denominator'))
            else: x=next(x for x in ms if x['record_id']==r['record_id'] and x['model_id']=='last_touch'); a,d,v=r['numerator'],r['denominator'],r['value']; ba,bd_,bv=n(x,'numerator'),n(x,'denominator'),S.rate(n(x,'numerator'),n(x,'denominator'))
            expected.append(dict(model_id=model,record_id=r['record_id'],stage=r.get('stage'),numerator=a,denominator=d,value=v,baseline_numerator=ba,baseline_denominator=bd_,baseline_value=bv,delta_pp=None if v is None or bv is None else v-bv))
        def counts(t): return {'attributed':(t['aw']+t['pw'],t['a']+t['p']),'ambiguous_query_tie':(t['amb'],t['a']+t['p']),'no_eligible_query':(t['noel'],t['a']+t['p']),'eligible_queries_over_Q':(t['e'],t['q']),'eligible_queries_over_Q_H':(t['e'],n(fs[0],'d_q_h'))}
        for k,(a,d) in counts(t).items():
            ba,bd_=counts(diagnostics['last_touch'])[k]; v,bv=S.rate(a,d),S.rate(ba,bd_); cov.append(dict(model_id=model,diagnostic=k,numerator=a,denominator=d,value=v,baseline_numerator=ba,baseline_denominator=bd_,baseline_value=bv,delta_pp=None if v is None or bv is None else v-bv))
    compare(comparison,expected,('model_id','record_id','stage')); compare(coverage,cov,('model_id','diagnostic'))


def write_union(path,rs,keys):
    ix(rs,keys); cols=list(dict.fromkeys(k for r in rs for k in r)); P.save_tsv(path,[{k:r.get(k) for k in cols} for r in rs])


def main():
    p=argparse.ArgumentParser(); p.add_argument('--reference-only',action='store_true'); p.add_argument('--approve-production',action='store_true')
    names=('base-final','m13-run','m14-run','attribution-run','m15-run','models-run','dynamics-run','boundary-run')
    for k in names: p.add_argument('--'+k,type=Path)
    args=p.parse_args(); selftest()
    if args.reference_only: return
    need(args.approve_production and all(getattr(args,k.replace('-','_')) for k in names),'arguments')
    dirs=[getattr(args,k.replace('-','_')).resolve() for k in names]; base,r71,r72,r73,r74,r75,r76,r77=dirs
    for d,prefix in zip(dirs,('final_',*[f'funnel_07{i}_' for i in range(1,8)])): need(d.is_dir() and d.parent==METRICS.resolve() and d.name.startswith(prefix),'input_directory')
    need(subprocess.check_output(['git','ls-files','--','data/metrics/'],cwd=ROOT)==b'','tracked_local_data')
    run=METRICS/('funnel_final_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); run.mkdir(parents=True,exist_ok=False)
    for ext in ('tsv','md','json','jsonl'): need(subprocess.run(['git','check-ignore','-q',str(run.relative_to(ROOT)/('probe.'+ext))],cwd=ROOT).returncode==0,'git_ignore_guard')
    print('local_run_directory:',run.relative_to(ROOT),flush=True)
    start=time.perf_counter(); cache={}; signatures={}; rel=lambda x:x.resolve().relative_to(ROOT).as_posix()
    def digest(f):
        f=f.resolve(); need(f.is_file() and f.is_relative_to(ROOT),'missing_or_external_artifact')
        if f not in cache:
            st=f.stat(); signatures[f]=(st.st_size,st.st_mtime_ns); cache[f]=sha(f)
            st=f.stat(); need(signatures[f]==(st.st_size,st.st_mtime_ns),'input_changed_during_hash')
        return cache[f]
    mans={}
    for d in dirs:
        digest(d/'manifest.json'); mans[d]=load(d/'manifest.json')
    specs=[['snapshot.tsv','dynamics.tsv','boundary.tsv','source_metadata.tsv'],['funnel_m13.tsv','source_metadata.tsv'],['funnel_m14.tsv','source_metadata.tsv'],['attribution_last_touch.jsonl','source_metadata.tsv'],['funnel_m15.tsv','attribution_metrics.tsv','m15_diagnostics.json','source_metadata.tsv'],['model_funnels.tsv','model_metrics.tsv','model_comparison.tsv','model_coverage.tsv','model_diagnostics.json','source_metadata.tsv',*[f'attribution_{m}.jsonl' for m in MOD if m!='last_touch']],['funnel_dynamics.tsv','attribution_dynamics.tsv','attribution_coverage_dynamics.tsv','session_population_dynamics.tsv','source_metadata.tsv'],['funnel_boundary.tsv','attribution_boundary.tsv','attribution_coverage_boundary.tsv','boundary_populations.tsv','boundary_comparison.tsv','boundary_components.json','performance.tsv','source_metadata.tsv']]
    for d,files in zip(dirs,specs):
        man=mans[d]; need(man['methodology_version']=='1.0' and (d==base or man['checks']=='PASS'),'manifest_status'); digest(d/'manifest.json')
        for name in files: need(man['outputs_sha256'].get(name)==digest(d/name),'output_hash')
        if d!=base:
            for k,v in man['inputs_sha256'].items(): need(digest(ROOT/k.replace('\\','/'))==v,'ancestor_input_hash')
    # Anchor the selected runs, not merely arbitrary directories with PASS manifests.
    ancestry={k.replace('\\','/'):v for k,v in mans[r77]['inputs_sha256'].items()}
    for d in dirs[:-1]: need(ancestry.get(rel(d/'manifest.json'))==digest(d/'manifest.json'),'selected_manifest_chain')
    code={}
    for k,v in mans[r77]['code_sha256'].items():
        f=ROOT/k.replace('\\','/'); need(digest(f)==v,'upstream_code_hash'); code[rel(f)]=v
    for f in (Path(__file__),ROOT/'sql/metrics/funnels/FINAL_078.md'): code[rel(f)]=digest(f)
    metadata=P.source_meta(P.tsv(base/'source_metadata.tsv')); need(all(P.source_meta(P.tsv(d/'source_metadata.tsv'))==metadata for d in dirs),'source_metadata_chain')
    print(f'prior_manifest_chain_and_artifacts: PASS (wall {time.perf_counter()-start:.2f}s)',flush=True)
    read=lambda d,nm:P.tsv(d/nm)
    pop=P.baseline_counts(base/'snapshot.tsv')
    f13,f14,f15=read(r71,'funnel_m13.tsv'),read(r72,'funnel_m14.tsv'),read(r74,'funnel_m15.tsv')
    fs,ms=snapshot(f13,f14,f15,read(r75,'model_funnels.tsv'),read(r75,'model_metrics.tsv'),read(r74,'attribution_metrics.tsv'))
    mc,cv=read(r75,'model_comparison.tsv'),read(r75,'model_coverage.tsv'); verify_models(fs,ms,mc,cv,load(r75/'model_diagnostics.json'),pop)
    print('snapshot_models_and_coverage: PASS',flush=True)
    df,dm,dc,dp=[read(r76,k) for k in specs[6][:4]]; a=as_acc(df,dm,dc,dp); D.check_snap(a,fs,ms,pop); check_base_periods(a,read(base,'dynamics.tsv'))
    diagnostics=load(r75/'model_diagnostics.json')
    for model in MOD:
        for sc in ('day','week'):
            aa=a.total('M26',model,sc); pp=a.total('M23',model,sc); t=diagnostics[model]
            need(aa['amb']+pp['amb']==t['amb'] and aa['noel']+pp['noel']==t['noel'],'dynamic_status_snapshot')
    print('daily_weekly_snapshot_reconciliation: PASS',flush=True)
    bf,bm,bc,bp,bcomp=[read(r77,k) for k in specs[7][:5]]; check_boundary(load(r77/'boundary_components.json'),bf,bm,bc,bp,bcomp,fs,ms,read(base,'boundary.tsv'))
    print('boundary_components_and_reconciliation: PASS',flush=True)
    write_union(run/'funnel_snapshot.tsv',fs,FKEY); write_union(run/'attribution_snapshot.tsv',ms,MKEY)
    for d,files in [(r75,specs[5][2:5]),(r76,specs[6][:4]),(r77,specs[7][:7]),(r74,['m15_diagnostics.json'])]:
        for name in files: shutil.copyfile(d/name,run/name)
    P.save_tsv(run/'source_metadata.tsv',metadata)
    text=report(fs,ms,mc,cv,bcomp,bp); need(text==report(fs,ms,mc,cv,bcomp,bp),'compact_report_repeat')
    (run/'funnel_analysis.local.md').write_text(text,encoding='utf-8')
    links={m:rel((r73 if m=='last_touch' else r75)/f'attribution_{m}.jsonl') for m in MOD}
    P.save_json(run/'action_artifact_index.json',dict(grain='action key x model',links={m:dict(path=f,sha256=digest(ROOT/f)) for m,f in links.items()}))
    # No second hash pass over the already-verified snapshot; detect ordinary concurrent writes via file metadata.
    # Final output hashes are computed once after files are closed; input hash verification is point-in-time.
    for f,signature in signatures.items():
        st=f.stat(); need(signature==(st.st_size,st.st_mtime_ns),'input_or_code_changed_during_assembly')
    P.save_json(run/'manifest.json',dict(methodology_version='1.0',checks='PASS',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256={rel(f):v for f,v in cache.items() if rel(f) not in code},code_sha256=code,outputs_sha256={f.name:sha(f) for f in run.iterdir() if f.is_file()},note='Assembly of verified local snapshot. No SQL or row-level revalidation; prior full checks retained; input hashes verified once. Action files referenced, not copied.'))
    print('local_report_and_manifest: PASS',flush=True); print('funnel_078_production: PASS',flush=True)


def selftest():
    import tempfile
    for name,b,q in [('base',*S.normalize(S.load('metrics_synthetic_fixture.json'))),('empty',[],[]),('cross_week',*D.boundary_fixture())]:
        links={m:sorted(D.ref.oracle(b,q,m),key=bd.attr.AK) for m in MOD}; times=D.fixture_times(b,q); sessions=bd.m74.source_sessions(b,q); stream=bd.m74.fixture_stream(b,q)
        f13,_=S.oracle(b,q); f14,_=D.m14.reference(b,q); f15,primary,_,_,_,_=bd.m15ref.reference(b,q)
        mf=[]; mm=[]; di={}
        for m,ls in links.items():
            _,t,ff,met=D.ref.snapshot(b,q,ls,m); mf.extend(ff); mm.extend(met); di[m]=t
        fs,ms=snapshot(f13,f14,f15,mf,mm,primary)
        acc=D.process(iter(sessions),iter(times),iter(stream),{m:iter(ls) for m,ls in links.items()}); df,dm,dc,dp=D.output(acc); restored=as_acc(df,dm,dc,dp); D.check_snap(restored,fs,ms,{k:f13[0][k] for k in D.POPFIELDS})
        weak=sorted(bd.m15ref.inclusive_reference(b,q),key=bd.attr.AK); comps,_=bd.aggregate(iter(sessions),iter(times),iter(stream),iter(links['last_touch']),iter(weak),bd.bounds(times)); bf,bm,bc,bp,cmp=bd.render(comps)
        base_boundary=[dict(scope=s,record_id=k.upper(),numerator=c[k]) for s,c in comps.items() for k in D.POPFIELDS]; check_boundary(comps,bf,bm,bc,bp,cmp,fs,ms,base_boundary); report(fs,ms,[],[],cmp,bp)
        # Actual serialized TSV path and comparison using prior-run formulas.
        with tempfile.TemporaryDirectory() as td:
            def roundtrip(rows):
                if not rows: return []
                f=Path(td)/'test.tsv'; write_union(f,rows,tuple(rows[0])); return P.tsv(f)
            f13s,f14s,f15s,mfs,mms,prs=map(roundtrip,(f13,f14,f15,mf,mm,primary)); sf,sm=snapshot(f13s,f14s,f15s,mfs,mms,prs)
            ar=as_acc(*map(roundtrip,(df,dm,dc,dp))); D.check_snap(ar,sf,sm,{k:f13[0][k] for k in D.POPFIELDS})
            check_boundary(comps,*map(roundtrip,(bf,bm,bc,bp,cmp)),sf,sm,base_boundary)
            # Reproduce saved 075 comparison and coverage layouts.
            comp=[]; cover=[]
            for r in mm+mf:
                isf=r['record_id']=='M15'; base_rows=mf if isf else mm
                br=next(x for x in base_rows if x['model_id']=='last_touch' and x['record_id']==r['record_id'] and x.get('stage')==r.get('stage')); nk,dk,vk=('sessions_count','cumulative_denominator','cumulative_rate') if isf else ('numerator','denominator','value'); x,y=r[vk],br[vk]
                comp.append(dict(model_id=r['model_id'],record_id=r['record_id'],stage=r.get('stage'),numerator=r[nk],denominator=r[dk],value=x,baseline_numerator=br[nk],baseline_denominator=br[dk],baseline_value=y,delta_pp=None if x is None or y is None else x-y))
            def cov(t): return {'attributed':(t['aw']+t['pw'],t['a']+t['p']),'ambiguous_query_tie':(t['amb'],t['a']+t['p']),'no_eligible_query':(t['noel'],t['a']+t['p']),'eligible_queries_over_Q':(t['e'],t['q']),'eligible_queries_over_Q_H':(t['e'],f13[0]['d_q_h'])}
            for model,t in di.items():
                for key,(a,d) in cov(t).items():
                    ba,be=cov(di['last_touch'])[key]; x,y=S.rate(a,d),S.rate(ba,be); cover.append(dict(model_id=model,diagnostic=key,numerator=a,denominator=d,value=x,baseline_numerator=ba,baseline_denominator=be,baseline_value=y,delta_pp=None if x is None or y is None else x-y))
            verify_models(sf,sm,roundtrip(comp),roundtrip(cover),di,{k:f13[0][k] for k in D.POPFIELDS}); report(sf,sm,roundtrip(comp),roundtrip(cover),roundtrip(cmp),roundtrip(bp))
        bad=[dict(dm[0],numerator=n(dm[0],'denominator')+1),*dm[1:]]
        try: as_acc(df,bad,dc,dp)
        except P.Failure: pass
        else: raise P.Failure('negative_control_not_rejected')
    print('final_assembly_reference_and_negative: PASS',flush=True)

if __name__=='__main__':
    try: main()
    except P.Failure as e: print('funnel_078: FAIL ('+str(e)+'); do not use partial outputs',file=sys.stderr); sys.exit(1)
    except Exception as e: print('funnel_078: FAIL ('+type(e).__name__+'); do not use partial outputs',file=sys.stderr); sys.exit(1)
