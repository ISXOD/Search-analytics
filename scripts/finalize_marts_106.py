"""10.6: audit published marts, render safe schema docs and private benchmark; no DB writes/Git staging."""
import argparse
import datetime as dt
import hashlib
import math
from pathlib import Path
import statistics
import subprocess
import sys
import time
import uuid
import run_marts_105b as S
V=S.V; A=S.A; C=S.C; I=S.I; P=S.P; ROOT=S.ROOT; need=S.need
PIN='marts_105b_20261214T052511Z_e7d146a1'
CTX='docs/PROJECT_CONTEXT.md'
CTX_SHA='40033397db3d0c77e14e12a5bc68819c79a467de75cd9a25282939c5ec571130'
INTERFACE='docs/marts_deployed_interface.md'
REPORT='reports/marts.md'
STAGE='sql/marts/STAGE_10.md'
SCRIPT='scripts/finalize_marts_106.py'
RUNS={
 '10.1a':'marts_101a_20261214T041219Z_ed1a5eff','10.1b':'marts_101b_20261214T042841Z_d4b8fb5e',
 '10.2a':'marts_102a_20261214T043759Z_a2192feb','10.2b':'marts_102b_20261214T044335Z_f055d0b95dd1',
 '10.2c':'marts_102c_20261214T045351Z_e55543b2','10.3':'marts_103_20261214T050054Z_71672b52',
 '10.4':'marts_104_20261214T050750Z_e0778f4c','10.5a':'marts_105a_20261214T051706Z_5c8397a5','10.5b':PIN}
ALLOW=tuple(sorted([CTX,INTERFACE,REPORT,STAGE,SCRIPT,'docs/marts_dictionary.md','docs/bi_semantic_contract.md','sql/marts/README.md','scripts/marts_contract.py']+['scripts/run_marts_'+x+'.py' for x in ('101a','101b','102a','102b','102c','103','104','105a','105b')]+['sql/marts/'+x+'.md' for x in ('10_2a_prepare','10_2b_integration','10_2c_create','10_3_load','10_4_load','10_5a_review','10_5b_publish')]))
HEADER='Актуальная редакция: 14.12.2026. Коммиты 06–09 (`6cc498d`, `bcd4878`, `943ebf0`, `b39089b`) подтверждены. Этап 10: 10.1a–10.5b PASS, локальные витрины опубликованы; 10.6: финальная сверка и подготовка Git, коммит ожидает подтверждения. История разделов 1–15 сохранена; актуальный статус в разделе 16. Реальные результаты остаются локально в игнорируемом `data/metrics/`.'
APPEND='''## 16. Этап 10: аналитические витрины ClickHouse

10.1a–10.5b PASS по локальным логам; 10.6 повторно проверяет закреплённые manifests, опубликованный маркер, таблицы и VIEW без DDL/INSERT. HEAD этапа 09 `b39089b` подтверждён, hash нового коммита ещё неизвестен. Исходные хешированные `docs/marts_dictionary.md`, `docs/bi_semantic_contract.md`, `sql/marts/README.md` и runners не изменены; их проектные статусы уточняются в `docs/marts_deployed_interface.md`, `sql/marts/STAGE_10.md` и `reports/marts.md`. Полная фактическая схема, типы, логические ключи и список VIEW находятся в `docs/marts_deployed_interface.md`; точный DDL и plan в закреплённых локальных каталогах.

В базе analytics созданы 21 аналитическая MergeTree-таблица (14 TSV и 7 JSON), `mart_build_registry` и 59 обычных VIEW `mart_bi_*`. Один build_id, обязательный явный фильтр одинакового build во всех BI-запросах; VIEW допускают только build с ровно одним маркером PASS. Не latest/max, не суммировать разные builds. Aggregate-first; никакой детальной session/query/bridge витрины, raw JOIN, MV или партиционирования. ORDER BY build_id + ключ с отдельным null-флагом и typed fallback; уникальность проверяется независимо. UInt64/UInt128 для точных счётчиков, Float64 с tolerance 1e-9, nullable NULL не равен 0. Повтор загрузки проверен с заблокированным INSERT, один исполнитель; частичный build не публикуется. Синтетическая проверка выбора двух builds и отклонения invalid markers PASS, production rollback к предыдущей сборке не проверен: она первая. Нет многообъектной транзакции. Тестовые объекты 102b/105b сохранены, не BI источники. DDL/INSERT были явно согласованы, raw/staging/grants/конфигурация не менялись.

06–09 переиспользованы без нового расчёта raw KPI, атрибуции или статистики. Точные ключи/компоненты и NULL, Float64, day→week M05/M08/M09/M15 и сегментные M09/M25/M06/M15, opportunity/peers/sensitivity/design, 59 срезов и публикация PASS. Source versions/counts и SHOW CREATE совпали; это не полный raw fingerprint. M10/M16/M17 blocked, M11 proxy, M20 explicit empty, statistics exploratory, experiment not_run. Нельзя считать PASS доказательством эффекта, значимости или causal uplift. Семантика BI по исходному контракту; day/week/snapshot/boundary и модели не смешивать, M08 из четырёх компонентов, rates из сумм n/d только по disjoint grain, не SUM/AVG rates. Category/price overlap и независимые агрегаты не поддерживают произвольные distinct totals/cross-filters. Unknown ≠ empty ≠ zero. Opportunity/frozen peers, p/CI/Holm и сценарии неаддитивны. VIEW разделяют scope и segment_type, но сами не запрещают неправильную агрегацию; BI должен соблюдать контракт.

Benchmark 105a: 5 workloads × 5 direct trials; 105b: 5 × 2 × 5 парных direct/VIEW, max_threads=1, первое наблюдение не cold, кеш неконтролируемый, wall включает Docker/client/transfer; query_log counters только при наличии. Реальные времена, размер, ресурсы, значения, hashes и build_id остаются локально. Нет raw baseline или измерения BI latency; thread sweep не выполнялся для лёгких агрегатов. Отдельная роль BI, подключение, драйвер, dashboard и production rollback не проверены. Не отправлять данные в облако, не публиковать реальные производные результаты без письменного разрешения Coveo; отдельная синтетика для публичной демонстрации.

Закреплённые каталоги под `data/metrics/`:\n\n'''+ '\n'.join(f'- {k}: `{v}`' for k,v in RUNS.items())+'''

10.6 создаёт локальный `marts_106_*` с финальным manifest и `marts.local.md` (численные benchmark, размер, ресурсы и timings). Никакие локальные JSON/TSV/HTML/отчёты и build_id не передавать в чат или Git. Перед коммитом проверить selective allowlist, staged diff --stat/--check, исключить посторонние удаления промтов. Далее 11: выбрать локальный BI после проверки технических и лицензионных ограничений, отдельно согласовать минимальный read-only доступ, закрепить один опубликованный build, подтвердить семантику реальных карточек, проверить фильтры, визуально проверить dashboard и подготовить синтетическую демоверсию для портфолио. Следующий этап 12: финальная упаковка. Не заявлять, что dashboard уже реализован.
'''

def sha_text(s): return hashlib.sha256(s.encode('utf-8')).hexdigest()
def context_update(text):
    need(sha_text(text)==CTX_SHA,'context_source_changed')
    lines=text.splitlines(keepends=True)
    need(lines[0].startswith('# Search Analytics |') and lines[2].startswith('Актуальная редакция:') and '\n## 15.' in text and '\n## 16.' not in text,'context_structure')
    lines[2]=HEADER+'\n'; return ''.join(lines).rstrip()+'\n\n'+APPEND

def publication_audit(fp,build,views,verified):
    d=P.MET/PIN; fp.digest(d/'manifest.json'); m=P.load(d/'manifest.json')
    need(m['stage']=='10.5b' and m['checks']=='PASS' and m['build_id']==build and m['pinned_review']==S.PIN and m['fact_count']==21 and m['view_count']==59 and m['production_fact_insert'] is False and m['production_registry_insert'] is True and m['published'] is True and m['server_tested'] is True and m['synthetic_rollback_selection'] is True and m['rollback_production_tested'] is False,'publication_manifest')
    names={'publication_intent.json','create_bi_views.sql','prepublication.json','registry_marker.json','verification.json','benchmark.json'}
    need(set(m['outputs_sha256'])==names,'publication_output_inventory')
    for n,h in m['outputs_sha256'].items(): fp.verify(d/n,h,'publication_output_hash')
    for n,h in P.normalized(m['inputs_sha256']).items(): fp.verify(n,h,'publication_input_hash')
    intent=P.load(d/'publication_intent.json'); t=intent['test_objects']; need(t==S.test_names(t['fact'].split('_')[3]) and intent==dict(build_id=build,views=sorted(views),test_objects=t,pinned_review=S.PIN,registry=S.REG,no_automatic_retry=True),'publication_intent')
    need((d/'create_bi_views.sql').read_text(encoding='utf-8-sig')=='\n\n'.join(S.create_view_sql(n,views)+';' for n in sorted(views))+'\n','deployed_ddl_anchor')
    gate=P.load(d/'prepublication.json'); need(gate==dict(build_id=build,table_counts=verified['table_counts'],slice_counts=verified['slice_counts'],view_count=59,all_facts_reconciled=True,all_views_definition_and_schema_checked=True,all_views_empty=True,registry_empty=True,synthetic_rollback_selection='PASS',review_manifest_sha256=fp.digest(P.MET/S.PIN/'manifest.json')),'publication_gate')
    marker=P.load(d/'registry_marker.json'); need(marker['build_id']==build and marker['status']=='PASS' and marker['schema_sha256']==fp.digest(P.MET/I.PIN/'schema.json') and marker['input_plan_sha256']==fp.digest(P.MET/C.PIN/'physical_plan.json') and marker['reconciliation_sha256']==fp.digest(d/'prepublication.json'),'registry_anchor')
    r=P.load(d/'verification.json'); need(r==dict(build_id=build,registry_marker=marker,table_counts=verified['table_counts'],slice_counts=verified['slice_counts'],view_names=sorted(views),fact_reconciliation='PASS',view_reconciliation='PASS',registry_single_pass=True,synthetic_rollback_selection='PASS',rollback_production_tested=False,published=True,external_bi_connected=False),'publication_verification')
    bench=P.load(d/'benchmark.json'); bench_validate(bench,views,build)
    return t,marker,r,bench

def bench_validate(bench,views,build):
    need(bench['max_threads']==1 and bench['baseline']=='paired direct marts; no raw baseline' and set(bench['workloads'])==set(V.workload(views)),'benchmark_contract'); ids=set(); logged=0
    for n,v in V.workload(views).items():
        x=bench['workloads'][n]; need(set(x)=={'direct','view'},'benchmark_pair')
        for k,w in x.items():
            need(w['sql']==(V.sql(v,build) if k=='direct' else S.view_select(n,v,views,build)) and len(w['trials'])==5,'benchmark_sql_trials')
            times=[]
            for i,r in enumerate(w['trials']):
                q=r['query_id']; z=r['wall_seconds']; need(q.startswith('mart105a_') and q not in ids and type(z) in (float,int) and math.isfinite(z) and z>=0 and r['mode']==('first_observed' if i==0 else 'repeat'),'benchmark_trial')
                ids.add(q); times.append(z)
                if r['server'] is not None:
                    need(set(r['server'])=={'query_duration_ms','read_rows','read_bytes','memory_usage'} and all(type(a)==int and a>=0 for a in r['server'].values()),'benchmark_server_counters'); logged+=1
            need((w['repeat_median_seconds'],w['repeat_min_seconds'],w['repeat_max_seconds'])==(statistics.median(times[1:]),min(times[1:]),max(times[1:])),'benchmark_summary')
    need(len(ids)==50 and ((bench['query_log_status']=='complete' and logged==50) or (bench['query_log_status']=='unavailable' and logged==0) or (bench['query_log_status']=='partial_or_not_flushed' and logged<50)),'benchmark_log_status')

def interface(defs,views):
    lines=['# Stage 10 | Deployed marts and BI interface','', 'Final supplement to `marts_dictionary.md` and `bi_semantic_contract.md` (immutable 10.1b design). Schema and view definitions checked against local ClickHouse in 10.5b and 10.6. No data rows or build IDs included. `analytics`, ClickHouse 26.8.59.11. All 22 physical tables use MergeTree with no explicit partition key; logical keys below are not uniqueness constraints. Nullable key sort uses null flag plus typed fallback. BI must pin a single approved build_id; view names are actual, not 10.1b placeholders. No BI role/driver or dashboard tested.', '', '## Physical tables and fields','']
    for n,d in sorted(defs.items()):
        lines += [f'### `{n}`','', 'Logical key: '+', '.join('`'+k+'`' for k in d['key'])+'.','','| Column | Type |','|---|---|']+[f'| `{k}` | `{t}` |' for k,t in d['columns'].items()]+['']
    lines += ['## Published views','', 'All views expose the columns and logical key of their source table except `source_run` and `source_file`. Each adds the same registry predicate: `build_id IN (SELECT build_id FROM analytics.mart_build_registry GROUP BY build_id HAVING count()=1 AND countIf(status=\'PASS\')=1)`. Consumers must separately filter exactly one build. `certified_period_components` is not permission for arbitrary totals: fixed metric/model/date_basis/stage/segment and compatible disjoint periods only, per original contract. `display_only`: no reaggregation unless separately certified.','', '| View | Source | Fixed predicate (besides registry) | Mode |','|---|---|---|---|']
    for n,v in sorted(views.items()): lines.append(f'| `{n}` | `{v["table"]}` | '+(' AND '.join(V.condition_sql(v['conditions'])) or 'none')+f' | {v["interaction"]} |')
    lines += ['', '## Sample read-only SQL (bind build_id locally)','', '```sql','SELECT record_id, unit, value, numerator, denominator, date_basis','FROM analytics.mart_bi_kpi_snapshot_metric','WHERE build_id = {approved_build:String}','  AND record_id = \'M05\'','  AND date_basis = \'session_cohort_start\';','```','','Choose exact date_basis from the local data contract, never combine bases. For M09 daily chart use `mart_bi_kpi_day_metric`, `record_id=\'M09\'`, `date_basis=\'query_timestamp\'`, known period only; plot `value` and show M18 coverage separately. No AVG(value). For primary funnel use `mart_bi_funnel_snapshot`, M15, last_touch; display stage counts/cumulative/step and fixed denominators. Statistics and experiment are display-only; use full comparison key for peers, no many-to-many fan-out. Full filter matrix and metric semantics remain in `bi_semantic_contract.md`.','', '## Connection and access','', 'Local host bind 127.0.0.1:8123 (HTTP) and 9000 (native) by default in docker-compose.yml; check local configured ports without printing secrets. A BI container has its own localhost; verify approved local network topology and compatible driver on stage 11. No external connection, upload, hosted BI, or grant changes in stage 10. Separate minimal read-only BI role and necessary metadata access require explicit approval and tests; never use analyst writer credentials for dashboard deployment. Do not expose technical IDs or real results outside the local environment.','']
    return '\n'.join(lines)

def private_report(bench,prior,manifests,build):
    lines=['# Local marts audit (DO NOT SHARE)', '',f'Build: `{build}`','', 'Benchmark: paired direct vs VIEW, 5 trials each; repeat median/min/max excludes first observed (not cold). Wall includes docker exec/client/query/transfer, excludes local JSON parsing. No raw baseline, not dashboard latency.', '', '| Workload | Direct median / min / max (s) | VIEW median / min / max (s) |','|---|---|---|']
    for n,w in sorted(bench['workloads'].items()):
        def fmt(x): return ' / '.join(f'{x[k]:.6f}' for k in ('repeat_median_seconds','repeat_min_seconds','repeat_max_seconds'))
        lines.append(f'| {n} | {fmt(w["direct"])} | {fmt(w["view"])} |')
    lines += ['', f'Query log: {bench["query_log_status"]}; per-trial server duration/read rows/read bytes/memory counter only if present in original benchmark.json.', '', '## Physical size before publication (105a; registry then empty)', '', '| Table | Rows | Active parts | Bytes on disk |','|---|---:|---:|---:|']
    for n,r in sorted(prior['parts'].items()): lines.append(f'| {n} | {r["n"]} | {r["parts"]} | {r["bytes_on_disk"]} |')
    lines += ['', f'Total active bytes at 105a: {sum(x["bytes_on_disk"] for x in prior["parts"].values())}', '', '## Timing and resources (historical local measurements)', '',f'105a input hash chain: {prior["input_hash_chain_wall_seconds"]:.6f} s', '', '| Load table | Wall seconds |','|---|---:|']
    for n,t in sorted(prior['prior_load_wall_seconds'].items()): lines.append(f'| {n} | {t:.6f} |')
    lines += ['', '| Stage | Wall seconds (if recorded) |','|---|---:|']
    for n,m in manifests.items(): lines.append(f'| {n} | {m.get("wall_seconds","not recorded")} |')
    lines += ['', 'Full resource snapshot in pinned 105a benchmark.json; no new resource claims. Full per-trial counters in 105a/105b benchmark.json. No raw content or KPI values copied into this report.', '']
    return '\n'.join(lines)

def selftest():
    from unittest.mock import patch
    d={'columns':{'build_id':'String','source_run':'String','source_file':'String','scope':'String','record_type':'String','segment_type':'String','v':'Nullable(Float64)'},'key':['build_id','scope','record_type','segment_type']}
    defs={n:d for n in V.FACTS}; views=V.make_views(defs); build='marts_20261214t000000z_012345abcdef'
    text=interface(defs,views); need(len(views)==59 and all('`'+n+'`' in text for n in views) and build not in text,'safe_interface')
    I.reject(lambda:context_update('wrong'),'context_guard')
    with patch.object(V,'bench_query',return_value=([],.1)),patch.object(V,'query_log',return_value=({},'unavailable')),patch('builtins.print'):
        report=S.benchmark(views,{n:[] for n in V.FACTS},build)
    bench_validate(report,views,build); report['workloads'][next(iter(report['workloads']))]['direct']['repeat_median_seconds']=999
    I.reject(lambda:bench_validate(report,views,build),'benchmark_negative')
    need(len(ALLOW)==25 and len(set(ALLOW))==25,'allowlist_count')
    print('106_offline_document_and_benchmark_guards: PASS; server_tested=false',flush=True)

def check_git_pre():
    need(A.git('rev-parse','HEAD').strip()==A.HEAD,'head')
    need(not A.git('diff','--cached','--name-only') and not A.git('ls-files','--','data/'),'staged_or_tracked_data')
    for f in ALLOW:
        if f not in (INTERFACE,CTX): need((ROOT/f).is_file(),'safe_file_missing')
    need(not (ROOT/INTERFACE).exists(),'interface_exists_no_overwrite')
    return A.git('status','--porcelain=v1','--untracked-files=normal')

def finalize():
    started=time.monotonic(); status=check_git_pre(); text=context_update((ROOT/CTX).read_text(encoding='utf-8-sig'))
    defs,fp,s,old,created,plan,build,prior,last,views,verified,prior_bench=S.pinned(); t,marker,verification,bench=publication_audit(fp,build,views,verified)
    manifests={k:P.load(P.MET/n/'manifest.json') for k,n in RUNS.items()}
    for n in RUNS.values(): fp.digest(P.MET/n/'manifest.json')
    need(CTX not in fp.hashes,'context_is_hashed_upstream_no_edit'); print('106_pinned_publication_and_benchmark: PASS',flush=True)
    S.Z.upstream_guard(old); S.L.live_sources(old); S.namespace(defs,s,views,t); S.fact_schema(defs,created); I.reconcile([marker],S.registry_rows(defs[S.REG]),defs[S.REG])
    data=S.load_exact(defs,plan,build); V.check_partition(views,data,defs); need(S.Q.semantics(data)==last['semantic_links'],'semantic_recheck')
    for i,(n,v) in enumerate(sorted(views.items()),1):
        I.reconcile(V.project(v,data[v['table']]),A.query(S.view_select(n,v,views),'106_view_read'),v); S.verify_view(n,v)
        if i%10==0 or i==len(views): print(f'106_views_checked: {i}/{len(views)}',flush=True)
    I.reconcile([marker],S.registry_rows(defs[S.REG]),defs[S.REG]); print('106_live_published_facts_views_registry: PASS',flush=True)
    for f in ALLOW:
        if f not in (INTERFACE,CTX): fp.digest(ROOT/f)
    fp.stable(); need(A.git('rev-parse','HEAD').strip()==A.HEAD and A.git('status','--porcelain=v1','--untracked-files=normal')==status,'git_changed')
    run=P.MET/('marts_106_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); rel=run.relative_to(ROOT).as_posix()
    for n in ('marts.local.md','manifest.json','git_allowlist.json'): need(subprocess.run(['git','check-ignore','-q','--',rel+'/'+n],cwd=ROOT).returncode==0,'ignore')
    run.mkdir(exist_ok=False); print('local_run_directory: '+rel,flush=True)
    (run/'marts.local.md').write_text(private_report(bench,prior_bench,manifests,build),encoding='utf-8')
    (ROOT/INTERFACE).write_text(interface(defs,views),encoding='utf-8'); (ROOT/CTX).write_text(text,encoding='utf-8')
    hashes={f:P.sha(ROOT/f) for f in ALLOW}; P.dump(run/'git_allowlist.json',dict(paths=list(ALLOW),sha256=hashes,head=A.HEAD))
    P.dump(run/'manifest.json',dict(stage='10.6',checks='PASS',pinned_publication=PIN,build_id=build,inputs_sha256=fp.hashes,outputs_sha256={n:P.sha(run/n) for n in ('marts.local.md','git_allowlist.json')},safe_files_sha256=hashes,published=True,server_tested=True,ddl_executed=False,insert_executed=False,commit_pending=True,wall_seconds=time.monotonic()-started))
    print('106_safe_docs_context_and_local_report: PASS; staged=false',flush=True)
    print('stage10_106_finalize: PASS; published=true; ddl_executed=false; insert_executed=false; commit_pending=true',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(); g=p.add_mutually_exclusive_group(required=True); g.add_argument('--reference-only',action='store_true'); g.add_argument('--finalize',action='store_true'); a=p.parse_args()
    try:
        selftest()
        if a.finalize: finalize()
    except (Exception,KeyboardInterrupt) as e:
        print('stage10_106: STOP ('+(str(e) if isinstance(e,A.Guard) else type(e).__name__)+'); no database writes or Git staging; inspect local state before retry',file=sys.stderr,flush=True); sys.exit(1)
