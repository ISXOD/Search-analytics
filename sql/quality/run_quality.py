"""Local read-only DQ runner. Python stdlib. Run from repository root."""
import argparse
import base64
from collections import Counter
import datetime as dt
import getpass
import hashlib
import http.client
import importlib.util
import json
from pathlib import Path
import re
import sys
import uuid
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
EXPECTED = {'search':819516,'products':66386}
STATES = ('present','explicit_empty','missing','invalid')

class QueryError(Exception): pass

class CH:
    def __init__(self, password, port):
        self.auth = 'Basic ' + base64.b64encode(('analyst:'+password).encode()).decode()
        self.port = port
    def select(self, sql):
        qid = 'coveo_dq_'+uuid.uuid4().hex
        settings = dict(database='analytics',query_id=qid,readonly=1,wait_end_of_query=1,
                        max_threads=2,max_memory_usage=3221225472,
                        max_bytes_before_external_group_by=536870912,
                        max_bytes_before_external_sort=536870912,
                        max_execution_time=1800,max_result_rows=10000,
                        result_overflow_mode='throw',max_result_bytes=67108864)
        con = http.client.HTTPConnection('127.0.0.1',self.port,timeout=1900)
        try:
            con.request('POST','/?'+urlencode(settings),body=(sql.strip().rstrip(';')+'\nFORMAT JSONEachRow').encode(),headers={'Authorization':self.auth,'Content-Type':'text/plain; charset=utf-8'})
            r=con.getresponse(); body=r.read(64*1024**2+1)
            if r.status!=200 or r.getheader('X-ClickHouse-Exception-Code'):
                code=r.getheader('X-ClickHouse-Exception-Code')
                if not code:
                    m=re.search(rb'Code: (\d+)',body[:256]); code=m.group(1).decode() if m else 'unknown'
                raise QueryError(f'HTTP {r.status}; code={code}; query_id={qid}')
            if len(body)>64*1024**2: raise QueryError(f'response limit; query_id={qid}')
            try: return [json.loads(line) for line in body.split(b'\n') if line]
            except (ValueError,UnicodeError): raise QueryError(f'invalid JSON response; query_id={qid}') from None
        except (OSError,http.client.HTTPException) as e:
            raise QueryError(f'{type(e).__name__}; query_id={qid}; query may still run') from None
        finally: con.close()


def equal(a,b):
    # JSONEachRow emits large integers as strings by default.
    if isinstance(b,int):
        try:return int(a)==b
        except (TypeError,ValueError):return False
    return a==b


def verdict(test,rows):
    if not rows:return 'REVIEW','Пустой результат; проверить источник и фильтры.'
    checks=test['checks']
    if not checks:return 'REVIEW','Диагностическое распределение или риск; автоматический PASS не предусмотрен.'
    failures=[]
    for key,(op,want) in checks.items():
        for row in rows:
            if key not in row or (op=='eq_col' and want not in row):return 'ERROR','Структура результата не соответствует manifest.'
            ok=equal(row[key],row[want] if op=='eq_col' else want)
            if op=='ne':ok=not ok
            if not ok:failures.append(key)
    if failures:return 'REVIEW','Отклонение от правила: '+', '.join(sorted(set(failures)))+'. Не обязательно ошибка данных.'
    return 'PASS','Заданные автоматические условия выполнены. Семантика и полнота не доказаны.'


def load_probe():
    spec=importlib.util.spec_from_file_location('dq_probe',ROOT/'sql/ingestion/04_validate_pilot.py')
    if spec is None or spec.loader is None:raise RuntimeError('pilot parser unavailable')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod


def full_parser(ch):
    probe=load_probe(); expr=json.loads((HERE/'parser_expressions.json').read_text(encoding='utf-8'))
    fields={'search':['query_vector','product_skus_hash','clicked_skus_hash'],'products':['description_vector','image_vector','price_bucket']}
    counts=Counter(); mismatches=Counter(); price=Counter(); checked=Counter()
    for table,cols in fields.items():
        extra=[]
        if table=='search':
            for c,e in expr.items():extra.extend([e['status']+' AS '+c+'__sql_status',e['digest']+' AS '+c+'__sql_digest'])
        projection=', '.join(['source_row_number']+cols+extra)
        versions=ch.select(f'SELECT source_file_version AS v FROM analytics.raw_{table} LIMIT 1')
        if len(versions)!=1 or not re.fullmatch(r'[0-9a-fA-F]{64}',versions[0]['v']):raise RuntimeError('invalid source version')
        version=versions[0]['v']
        start=1; batch=1000
        while start<=EXPECTED[table]:
            end=min(start+batch-1,EXPECTED[table]);
            try:
                rows=ch.select(f'SELECT {projection} FROM analytics.raw_{table} WHERE source_file_version=\'{version}\' AND source_row_number BETWEEN {start} AND {end} ORDER BY source_row_number LIMIT {end-start+2}')
            except QueryError as e:
                # No retry on ambiguous network failure. Only split explicit response limit errors.
                if 'response limit' in str(e) and batch>1:batch=max(1,batch//2);continue
                raise
            if len(rows)!=end-start+1 or any(int(r['source_row_number'])!=start+i for i,r in enumerate(rows)):raise RuntimeError('noncontiguous parser input')
            for r in rows:
                checked[table]+=1
                for c in cols:
                    if c=='price_bucket':
                        st,v=probe.price_value(r[c]);
                        if st=='present':price[v]+=1
                    else:
                        sku=c in expr;st,v=probe.array_value(r[c],sku)
                        if sku:
                            digest=hashlib.sha256(','.join(v).encode()).hexdigest().upper()
                            if st!=r[c+'__sql_status'] or digest!=r[c+'__sql_digest']:mismatches[c]+=1
                    counts[(table,c,st)]+=1
            start=end+1
        print('parser_'+table+': completed',flush=True)
    result=[]
    for table,cols in fields.items():
        for c in cols:
            row={'table':table,'field':c,'rows_checked':checked[table],**{s:counts[(table,c,s)] for s in STATES}}
            if c in expr:row['sql_python_mismatches']=mismatches[c]
            if c=='price_bucket':row['valid_price_bucket_counts']={str(k):price[k] for k in sorted(price)}
            if sum(row[s] for s in STATES)!=checked[table]:raise RuntimeError('parser status total mismatch')
            result.append(row)
    return result


def parser_verdict(rows):
    if any(r['invalid'] or r.get('sql_python_mismatches',0) for r in rows):return 'REVIEW','Есть invalid или расхождения SQL/Python; до разрешения не утверждать staging массива/цены/вектора.'
    return 'PASS','Полный проход парсера завершён; invalid и расхождения не обнаружены. Missing/explicit_empty остаются отдельными статусами.'


def clean_markdown_json(rows):
    # Escape backticks in untrusted strings to keep Markdown fences closed.
    return json.dumps(rows,ensure_ascii=False,indent=2).replace('`','\\u0060')


def write_reports(out,entries,phase,done):
    stamp=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
    head=['# Data Quality и EDA | Локальный фактический отчёт','',f'Запуск UTC: {stamp}. Режим: {phase}. Прогон: '+('завершён' if done else 'не завершён')+'.','', '**Локальный файл: не отправлять в облако и не коммитить реальные агрегаты.**','', 'PASS = автоматическое правило выполнено; REVIEW = требуется интерпретация (не равно ошибка); ERROR = результат не получен; NOT_RUN = не выполнено. Серьёзность обозначает потенциальное влияние, а не доказанный дефект.','', '| Тест | Статус | Потенциальная серьёзность |','|---|---|---|']
    head.extend(f"| {e['id']} | {e['status']} | {e['severity']} |" for e in entries)
    for e in entries:
        head.extend(['',f"## {e['id']}", '',f"**Правило:** {e['rule']}", '',f"**Факт:** {e['status']}. {e['interpretation']}", '',f"**Решение:** {e['decision']}", '', '```json',clean_markdown_json(e['rows']), '```'])
    head.extend(['','## Решения, требующие ручного утверждения','','- Не удалять дубли payload, повторные SKU и события с равным временем.','- Не считать missing массивом без кликов/результатов; неизвестные события сохранять.','- Не утверждать полный период реальных событий, часовой пояс магазина, порядок выдачи или время кликов.','- Сравнить дневные распределения, границы обоих логов, coverage и множители JOIN; не считать цензуру доказанной.','- Строгий PASS тестов не разрешает финальные KPI автоматически. Staging не создавался.','- Для каждого REVIEW зафиксировать окончательную интерпретацию и решение локально перед этапом 05.',''])
    report='\n'.join(head)
    (out/'data_quality.md').write_text(report,encoding='utf-8')
    (out/'results.json').write_text(json.dumps(entries,ensure_ascii=False,indent=2),encoding='utf-8')
    base=(ROOT/'docs/PROJECT_CONTEXT.md').read_text(encoding='utf-8-sig')
    local=base+'\n\n## Локальное приложение этапа 04 (не коммитить)\n\n'+report
    (out/'PROJECT_CONTEXT.local.md').write_text(local,encoding='utf-8')


def selftest():
    t={'checks':{'n':['eq',3],'s':['ne','invalid'],'a':['eq_col','b']}}
    assert verdict(t,[{'n':'3','s':'present','a':None,'b':None}])[0]=='PASS'
    assert verdict(t,[{'n':'4','s':'present','a':None,'b':None}])[0]=='REVIEW'
    assert verdict(t,[{'n':'3','s':'invalid','a':None,'b':None}])[0]=='REVIEW'
    assert verdict(t,[{'n':'3','s':'present','a':None}])[0]=='ERROR'
    mock=[{'id':f't{i}','phase':'full','rule':'r','severity':'low','decision':'d','checks':{},'status':'NOT_RUN','interpretation':'none','rows':[]} for i in range(8)]
    prior=[dict(e,status='PASS',rows=[{'n':1}]) if i<6 else dict(e,status='ERROR' if i==6 else 'NOT_RUN') for i,e in enumerate(mock)]
    assert resume_entries([dict(e) for e in mock],prior)==6
    bad=[dict(e) for e in prior];bad[7]['status']='PASS'
    try:resume_entries([dict(e) for e in mock],bad)
    except ValueError:pass
    else:raise AssertionError('resume accepted noncontiguous result')
    probe=load_probe();probe.selftest()
    print('dq_selftest_passed; server_tested=false')


def resume_entries(entries, previous):
    if not isinstance(previous,list) or len(previous)!=len(entries):
        raise ValueError('resume: incompatible test count')
    cut=None
    for i,(new,old) in enumerate(zip(entries,previous)):
        if not isinstance(old,dict) or any(old.get(k)!=new.get(k) for k in ('id','phase','rule','severity','decision','checks')):
            raise ValueError('resume: incompatible manifest')
        status=old.get('status')
        if status not in ('PASS','REVIEW','ERROR','NOT_RUN') or not isinstance(old.get('rows'),list) or not isinstance(old.get('interpretation'),str):
            raise ValueError('resume: invalid saved result')
        if cut is None and status in ('PASS','REVIEW'):
            if not old['rows']:
                raise ValueError('resume: empty saved result')
            if new['id'].startswith(('00_','01_','11_','22_')) and status!='PASS':
                raise ValueError('resume: guard did not pass')
            new.update(status=status,interpretation=old['interpretation'],rows=old['rows'])
        else:
            if cut is None:
                cut=i
                if status!='ERROR':
                    raise ValueError('resume: expected interrupted full run with ERROR')
            elif status!='NOT_RUN':
                raise ValueError('resume: unexpected status after interruption')
    if cut is None:
        raise ValueError('resume: nothing to continue')
    if cut<6:
        raise ValueError('resume: early guard failure; run full normally after repair')
    return cut


def resume_guard(ch,entries):
    # No query overlap; source must remain unchanged by operator agreement.
    active=ch.select("SELECT count() AS n FROM system.processes WHERE query_id != currentQueryID() AND (startsWith(query_id,'coveo_dq_') OR startsWith(query_id,'coveo_ingest_'))")
    if len(active)!=1 or int(active[0]['n'])!=0:
        raise ValueError('resume: other DQ or ingestion query active')
    for e in entries:
        if not e['id'].startswith(('00_','01_','11_','22_')):continue
        rows=ch.select((HERE/(e['id']+'.sql')).read_text(encoding='utf-8'))
        if verdict(e,rows)[0]!='PASS' or rows!=e['rows']:
            raise ValueError('resume: guard changed: '+e['id'])
        print('resume_guard_'+e['id']+': PASS',flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--phase',choices=['basic','full'],default='basic');p.add_argument('--port',type=int,default=8123);p.add_argument('--selftest',action='store_true');p.add_argument('--resume-from',type=Path,help='directory of interrupted full run');a=p.parse_args()
    if a.selftest:selftest();return
    if a.resume_from and a.phase!='full':p.error('--resume-from requires --phase full')
    manifest=json.loads((HERE/'manifest.json').read_text(encoding='utf-8'))
    parser={'id':'23_full_python_parser','rule':'Все search/products строки: точный Python parser пилота; vector JSON 50 finite Float32 без overflow/underflow; price Decimal 0–10 integral; SKU status и SHA256 списка сравнить построчно с SQL.','severity':'high','decision':'Не утверждать staging до разрешения invalid/расхождений; не заменять ошибку нулём.','phase':'full'}
    entries=[dict(t,status='NOT_RUN',interpretation='Не выполнено.',rows=[]) for t in manifest+[parser]]
    start=0
    phase_label=a.phase
    if a.resume_from:
        try:
            old_dir=a.resume_from.resolve()
            if old_dir.parent!=(ROOT/'data'/'quality').resolve() or not re.fullmatch(r'\d{8}T\d{6}_\d{6}Z',old_dir.name):
                raise ValueError('resume: select a local data/quality run directory')
            previous=json.loads((old_dir/'results.json').read_text(encoding='utf-8'))
            start=resume_entries(entries,previous)
            phase_label='full; resumed from '+old_dir.name+' at '+entries[start]['id']
        except (ValueError,OSError) as exc:
            print('Resume refused: '+(str(exc) if isinstance(exc,ValueError) and str(exc).startswith('resume:') else type(exc).__name__),file=sys.stderr);sys.exit(1)
    ch=CH(getpass.getpass('ClickHouse password: '),a.port)
    if a.resume_from:
        try:resume_guard(ch,entries)
        except (QueryError,ValueError,KeyError,OSError) as exc:
            print('Resume refused: '+(str(exc) if isinstance(exc,QueryError) or str(exc).startswith('resume:') else type(exc).__name__),file=sys.stderr);sys.exit(1)
        print('Reused '+str(start)+' completed tests; continuing at '+entries[start]['id'],flush=True)
    out=ROOT/'data'/'quality'/dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');out.mkdir(parents=True,exist_ok=False)
    if a.resume_from:
        (out/'resume_info.json').write_text(json.dumps({'previous_run':old_dir.name,'reused_ids':[e['id'] for e in entries[:start]],'resume_at':entries[start]['id'],'guard_rechecked':True,'source_unchanged_assumed':True},indent=2),encoding='utf-8')
    stopped=False
    try:
        for e in entries[start:]:
            if stopped or (a.phase=='basic' and e['phase']=='full'):continue
            try:
                if e['id']==parser['id']:
                    rows=full_parser(ch);status,reason=parser_verdict(rows)
                else:
                    sql=(HERE/(e['id']+'.sql')).read_text(encoding='utf-8');rows=ch.select(sql);status,reason=verdict(e,rows)
                e.update(status=status,interpretation=reason,rows=rows)
            except QueryError as exc:
                e.update(status='ERROR',interpretation=str(exc),rows=[])
                stopped=True # unknown server state: never start next query automatically
            except (RuntimeError,ValueError,KeyError,OSError) as exc:
                e.update(status='ERROR',interpretation=type(exc).__name__+'; inspect locally.',rows=[]);stopped=True
            if e['id'].startswith(('00_','01_','11_','22_')) and e['status']!='PASS':stopped=True
            print(e['id']+': '+e['status'],flush=True)
            write_reports(out,entries,phase_label,False)
    finally:
        write_reports(out,entries,phase_label,not stopped and all(e['status'] not in ('ERROR','NOT_RUN') for e in entries if a.phase=='full' or e['phase']=='basic'))
    print('Local report: '+str(out.relative_to(ROOT)),flush=True)
    if stopped:sys.exit(1)

if __name__=='__main__':main()
