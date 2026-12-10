"""Create and verify the three logical staging views. No raw writes, no external services."""
import argparse
import datetime as dt
import getpass
import importlib.util
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
QUALITY = HERE.parent
TABLES = {'browsing': 36079307, 'search': 819516, 'products': 66386}
REVIEW = {'04_exact_payload_browsing','06_timestamp_ties_browsing','06_timestamp_ties_search','07_daily_browsing','07_daily_search','08_event_domains','12_array_status','13_clicks_outside','14_array_lengths','15_session_coverage','16_session_eda','17_boundary_sessions','20_search_histogram','21_source_order_browsing','21_source_order_search'}

class Stop(Exception): pass

def require(ok, label):
    if not ok: raise Stop(label)

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod

def canonical(rows):
    # ClickHouse JSON serialization may encode large integers as strings; both queries use the same format.
    return sorted(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in rows)

def evidence(run, manifest):
    records = json.loads((run/'results.json').read_text(encoding='utf-8-sig'))
    e = {r['id']:r for r in records}
    require(len(records)==38 and len(e)==38 and set(e)=={r['id'] for r in manifest}|{'23_full_python_parser'}, 'unexpected DQ test set')
    require({k for k,r in e.items() if r['status']=='REVIEW'}==REVIEW and all(r['status'] in ('PASS','REVIEW') for r in records), 'unexpected DQ statuses')
    return e

def sql(name): return (HERE/name).read_text(encoding='utf-8').strip().rstrip(';')

def objects(ch):
    return {r['name']:r['engine'] for r in ch.select("SELECT name, engine FROM system.tables WHERE database='analytics' AND name IN ('stg_browsing','stg_search','stg_products')")}

def compare(ch, test, e, statement):
    require(canonical(ch.select(statement))==canonical(e[test]['rows']), 'staging differs from DQ: '+test)
    print(test+'_staging: PASS',flush=True)

def key_guard(ch,dq,manifest,table,stage=False):
    test='01_keys_'+table
    q=(QUALITY/(test+'.sql')).read_text(encoding='utf-8')
    if stage: q=q.replace('analytics.raw_'+table,'analytics.stg_'+table)
    require(dq.verdict(manifest[test],ch.select(q))[0]=='PASS','key guard failed: '+table)
    if stage:
        a=ch.select(f'SELECT min(source_file_version) AS v FROM analytics.raw_{table}')
        b=ch.select(f'SELECT min(source_file_version) AS v FROM analytics.stg_{table}')
        require(a==b,'source version differs: '+table)
    print(('stg_' if stage else 'raw_')+table+'_keys: PASS',flush=True)

def verify_prices(ch, probe):
    n=TABLES['products']; counts={s:0 for s in ('present','missing','explicit_empty','invalid')}
    for lo in range(1,n+1,5000):
        hi=min(lo+4999,n)
        rows=ch.select(f'SELECT source_row_number, price_bucket_raw, price_bucket_value, price_bucket_status FROM analytics.stg_products WHERE source_row_number BETWEEN {lo} AND {hi} ORDER BY source_row_number')
        require(len(rows)==hi-lo+1,'price coverage mismatch')
        for i,r in enumerate(rows,lo):
            status,v=probe.price_value(r['price_bucket_raw']); counts[status]+=1
            require(int(r['source_row_number'])==i and status==r['price_bucket_status'] and v==(None if r['price_bucket_value'] is None else int(r['price_bucket_value'])) and status!='invalid','price Decimal mismatch')
    print('stg_products_decimal: PASS',flush=True)
    return counts

def check_local_report(run, e, price_counts):
    # Preserve the original report with every expected rule, actual result, severity and proposed decision.
    # This addition records policy, not a claim that the assistant saw the numerical results.
    report=(run/'data_quality.md').read_text(encoding='utf-8-sig')
    extra=['','## Итоговая политика этапа 04 после создания staging','','Все 38 DQ-проверок выполнены (23 PASS / 15 REVIEW). Дополнительные staging-проверки PASS. Raw не изменялся скриптом.','', '| REVIEW | Решение | Ограничение для этапа 05 |','|---|---|---|']
    policies={
      '04_exact_payload_browsing':('Оставить','Совпадение payload не доказывает ошибку.'),
      '06_timestamp_ties_browsing':('Оставить','Равные времена не доказывают последовательность.'),
      '06_timestamp_ties_search':('Оставить','Равные времена не доказывают последовательность.'),
      '07_daily_browsing':('Изучить локально, не удалять','Проверить пропуски дней и края периода.'),
      '07_daily_search':('Изучить локально, не удалять','Сравнить временной охват логов.'),
      '08_event_domains':('Оставить, маркировать','Неизвестный event_type не перекодировать.'),
      '12_array_status':('Оставить, различать статусы','Не считать missing нулём; повторы сохранены.'),
      '13_clicks_outside':('Оставить, маркировать','Не назначать позицию клику вне выдачи.'),
      '14_array_lengths':('Изучить, не обрезать','Сравнивать длины отдельно по статусам.'),
      '15_session_coverage':('Оставить, учитывать coverage','Не соединять raw-факты напрямую по session ID.'),
      '16_session_eda':('Оставить, проверить хвосты','Длительность наблюдаемая, не активное время.'),
      '17_boundary_sessions':('Оставить, анализ чувствительности','1ч/24ч не автоматический фильтр.'),
      '20_search_histogram':('Оставить','Наблюдаемое число запросов; не доказывает полноту.'),
      '21_source_order_browsing':('Исправить аналитический порядок','Сортировать по времени; технический tie-break не причинный порядок.'),
      '21_source_order_search':('Исправить аналитический порядок','Аналогично browsing.')}
    extra.extend(f'| {k} | {v[0]} | {v[1]} |' for k,v in policies.items())
    extra+=['','### Диагностическая сводка (локальные факты)','','Не является продуктовыми KPI. Числа извлечены из уже выполненных запросов.']
    for t in ('browsing','search'):
        r=e['05_timestamp_'+t]['rows'][0]; daily=e['07_daily_'+t]['rows']; days=sorted(dt.date.fromisoformat(x['utc_day']) for x in daily)
        gaps=(days[-1]-days[0]).days+1-len(days) if days else None
        extra.append(f'- {t}: {r["min_utc"]} .. {r["max_utc"]} UTC (сдвинутая шкала); дней с событиями {len(days)}, пропущенных календарных дней внутри диапазона {gaps}.')
    r=e['15_session_coverage']['rows'][0]
    def div(a,b): return f'{int(a)/int(b):.4f}' if int(b) else 'undefined'
    extra+= [f'- Сессии: union={r["union_sessions"]}, both={r["both_sessions"]}, browsing_only={r["browsing_only"]}, search_only={r["search_only"]}. Полнота вне логов неизвестна.',f'- Множитель browsing LEFT JOIN: {div(r["browsing_left_join_rows"],r["browsing_valid_id_rows"])}; search LEFT JOIN: {div(r["search_left_join_rows"],r["search_valid_id_rows"])}.',f'- Клики вне сравнимой выдачи: доля вхождений {div(e["13_clicks_outside"]["rows"][0]["outside_occurrences"],e["13_clicks_outside"]["rows"][0]["all_comparable_click_occurrences"])}; не считать все такие клики ошибками.','- Длительности, длины массивов, границы 1ч/24ч и гистограмма поиска: фактические распределения в разделах 14, 16, 17, 20 выше; не устанавливать пороги исключения без отдельного обоснования.','- Точное значение price_bucket проверено Decimal на каждой записи каталога.','', '### Открытые вопросы для этапа 05','','Семантика missing и explicit_empty, популяция сессий, неизвестный event_type, порядок выдачи, время кликов, влияние границ, атрибуция. Не вычислять финальные KPI до спецификации.','']
    (run/'data_quality.final.local.md').write_text(report+'\n'.join(extra),encoding='utf-8')
    (run/'staging_verification.json').write_text(json.dumps({'status':'PASS','views':['stg_'+t for t in TABLES],'price_status_counts':price_counts,'raw_snapshot_assumed_unchanged':True},ensure_ascii=False,indent=2),encoding='utf-8')
    context=(ROOT/'docs/PROJECT_CONTEXT.md').read_text(encoding='utf-8-sig')
    (run/'PROJECT_CONTEXT.final.local.md').write_text(context+'\n\n## Локальный итоговый отчёт этапа 04 (не коммитить)\n\n'+report+'\n'.join(extra),encoding='utf-8')

def main():
    p=argparse.ArgumentParser(description=__doc__); mode=p.add_mutually_exclusive_group(required=True); mode.add_argument('--apply',action='store_true'); mode.add_argument('--verify-only',action='store_true'); mode.add_argument('--selftest',action='store_true'); p.add_argument('--dq-run',type=Path); p.add_argument('--port',type=int,default=8123); a=p.parse_args()
    if a.selftest:
        assert canonical([{'a':2},{'a':1}])==canonical([{'a':1},{'a':2}])
        for t in TABLES:
            q=sql('01_create_'+t+'.sql'); assert f'CREATE VIEW analytics.stg_{t} AS' in q and f'FROM analytics.raw_{t}' in q and 'DROP' not in q and 'INSERT' not in q
        print('staging_selftest: PASS; server_tested=false'); return
    if not a.dq_run: p.error('--dq-run required')
    run=a.dq_run.resolve(); require(run.is_relative_to((ROOT/'data/quality').resolve()),'DQ run must be under data/quality')
    m=json.loads((QUALITY/'manifest.json').read_text(encoding='utf-8')); e=evidence(run,m); manifest={t['id']:t for t in m}
    dq=load('dq_runner',QUALITY/'run_quality.py'); ing=load('raw_loader',ROOT/'sql/ingestion/03_ingest_raw.py'); probe=dq.load_probe()
    pwd=getpass.getpass('ClickHouse password: '); ch=dq.CH(pwd,a.port); writer=ing.CH(pwd,a.port); del pwd
    require(dq.verdict(manifest['00_environment'],ch.select((QUALITY/'00_environment.sql').read_text(encoding='utf-8')))[0]=='PASS','environment guard failed')
    print('environment: PASS',flush=True)
    for t in TABLES: key_guard(ch,dq,manifest,t)
    expected={'stg_'+t:'View' for t in TABLES}; current=objects(ch)
    if a.apply:
        require(not current,'staging objects already exist; do not overwrite; inspect or verify-only')
        for t in TABLES:
            writer.execute(sql('01_create_'+t+'.sql')); print('stg_'+t+': CREATED',flush=True)
    require(objects(ch)==expected,'expected exactly three View objects')
    for t in TABLES: key_guard(ch,dq,manifest,t,True)
    for t in ('browsing','search'):
        r=ch.select(f"SELECT countIf(NOT timestamp_valid OR isNull(event_timestamp) OR isNull(event_epoch_ms) OR toUnixTimestamp64Milli(event_timestamp)!=event_epoch_ms OR toInt64OrNull(server_timestamp_epoch_ms_raw)!=event_epoch_ms) AS bad FROM analytics.stg_{t}")
        require(len(r)==1 and int(r[0]['bad'])==0,'timestamp verification failed: '+t); print('stg_'+t+'_time: PASS',flush=True)
    r=ch.select("SELECT countIf(ifNull(product_action_value,'')!=product_action_raw OR ifNull(product_sku,'')!=product_sku_hash_raw OR ifNull(page_hash,'')!=hashed_url_raw OR (isNull(product_action_value)!=(product_action_raw='')) OR (isNull(product_sku)!=(product_sku_hash_raw='')) OR (isNull(page_hash)!=(hashed_url_raw=''))) AS bad FROM analytics.stg_browsing")
    require(len(r)==1 and int(r[0]['bad'])==0,'nullable browsing fields differ'); print('stg_browsing_optional: PASS',flush=True)
    compare(ch,'08_event_domains',e,sql('02_verify_browsing.sql'))
    compare(ch,'12_array_status',e,sql('03_verify_arrays.sql'))
    compare(ch,'13_clicks_outside',e,sql('04_verify_outside.sql'))
    compare(ch,'10_catalog_key',e,sql('05_verify_catalog.sql'))
    price_counts=verify_prices(ch,probe)
    price_dq=next(r for r in e['23_full_python_parser']['rows'] if r['table']=='products' and r['field']=='price_bucket')
    require(all(price_counts[k]==int(price_dq[k]) for k in price_counts),'price status counts differ from DQ')
    check_local_report(run,e,price_counts)
    print('staging_verification: PASS',flush=True); print('Local report: '+str(run/'data_quality.final.local.md'),flush=True)

if __name__=='__main__':
    try: main()
    except Stop as exc: print('STOP: '+str(exc),flush=True); sys.exit(1)
    except (Exception,KeyboardInterrupt) as exc:
        # Only known sanitized QueryError/Stop contain safe server codes; never dump raw values.
        if type(exc).__name__ in ('QueryError','Stop'): print('STOP: '+str(exc),flush=True)
        else: print('STOP: '+type(exc).__name__,flush=True)
        sys.exit(1)
