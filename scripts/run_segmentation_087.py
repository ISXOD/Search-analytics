"""08.7: local analytical report and offline charts from certified compact outputs."""
import argparse, datetime as dt, html, math, shutil, subprocess, sys, time, uuid
import run_segmentation_086 as O
import run_segmentation_081_preflight as P
import run_segmentation_083 as R
import run_segmentation_084 as S

ROOT=P.ROOT; MET=P.MET; need=P.need; NULL=O.NULL
RUNS={**O.RUNS,'086':'segmentation_086_20261214T021407Z_fc946c76'}
FILES={**O.FILES,'083':O.FILES['083']+['result_size_control.json'],'084':O.FILES['084']+['session_components.json'],'086':['opportunity_snapshot.tsv','weekly_reference.tsv','shortlist.json']}
LABELS={'M09':'Observed Search CTR','M25':'Конверсия запроса в атрибутированную покупку','M27':'CTR по совпавшим SKU','M28':'Конверсия запроса в покупку SKU сегмента','M04':'Добавление в корзину (сессии B)','M05':'Покупка (сессии B)','M06':'Покупка (сессии H)','M07':'Покупка (сессии N)','M24':'Атрибутированная покупка (сессии B)','M13':'Обзорная воронка','M14':'Воронка с временными условиями','M15':'SKU-воронка Last-touch','M18':'Покрытие списками кликов','M21':'Покрытие выдачей','M22':'Клики вне выдачи','M20':'Явно пустая выдача'}

def missing(v): return v is None or v==NULL

def fmt(v,dec=2):
    if missing(v): return 'NULL'
    return f'{float(v):,.{dec}f}'.replace(',',' ').replace('.',',')

def integer(v): return 'NULL' if missing(v) else f'{int(v):,}'.replace(',',' ')

def seg(r): return str(r['segment_key']) if not missing(r['segment_key']) else '['+r['segment_status']+']'

def key(r): return (r['record_id'],r['segment_type'],r['segment_status'],seg(r),str(r.get('stage',NULL) or NULL))

def esc(s): return html.escape(str(s),quote=True)

def md(s): return str(s).replace('|','\\|').replace('\n',' ').replace('<','&lt;').replace('>','&gt;')

def values(r):
    f=r['record_id'] in {'M13','M14','M15'}
    n=int(r['sessions_count' if f else 'numerator']); d=int(r['cumulative_denominator' if f else 'denominator']); p=int(r['population_denominator'])
    v=r['cumulative_rate' if f else 'value']; cv=r['coverage_percent']; st=r['cumulative_denominator_status' if f else 'denominator_status']
    need(0<=n<=d<=p and O.near(v,O.pct(O.rat(n,d))) and O.near(cv,O.pct(O.rat(d,p))) and st==O.status(d),'report_components')
    return n,d,None if missing(v) else float(v),None if missing(cv) else float(cv),st

class Report:
    def __init__(self): self.m=[]; self.h=[]
    def heading(self,s): self.m.append('## '+s); self.h.append('<h2>'+esc(s)+'</h2>')
    def text(self,s): self.m.append(s); self.h.append('<p>'+esc(s)+'</p>')
    def table(self,headers,rows):
        rows=list(rows); self.m.append('| '+' | '.join(map(md,headers))+' |\n| '+' | '.join(['---']*len(headers))+' |\n'+'\n'.join('| '+' | '.join(map(md,r))+' |' for r in rows)); self.h.append('<div class="scroll"><table><thead><tr>'+''.join('<th>'+esc(x)+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(x)+'</td>' for x in r)+'</tr>' for r in rows)+'</tbody></table></div>')
    def chart(self,title,rows,unit,maxval=None):
        # rows: label, value or None, exact annotation, denominator status. All labels escaped.
        rows=list(rows); self.h.append('<h3>'+esc(title)+'</h3>'); self.m.append('График: '+title+' (см. segmentation.local.html).')
        if not rows: self.h.append('<p>Нет наблюдений.</p>'); return
        cap=maxval if maxval is not None else max([float(v) for _,v,_,_ in rows if v is not None]+[1.0]); cap=max(cap,1.0)
        for label,v,note,status in rows:
            need(v is None or (math.isfinite(v) and 0<=v<=cap+1e-8),'chart_bounds')
            width=0 if v is None else min(100,100*v/cap)
            cls='warn' if status in ('do_not_rank','small_warning') else 'bar'
            self.h.append('<div class="chartrow"><span class="lab" title="'+esc(label)+'">'+esc(label)+'</span><div class="track" aria-label="'+esc(unit)+'"><div class="'+cls+'" style="width:'+f'{width:.8f}'+'%"></div></div><span>'+esc(note)+'</span></div>')
        self.h.append('<p class="muted">Шкала: 0–'+esc(fmt(cap,0))+' '+esc(unit)+'. NULL не изображается как нулевой показатель; малые знаменатели отмечены охристым цветом и статусом.</p>')
    def render(self):
        title='Search Analytics | Сегментация и точки роста (локально)'
        css='body{font:15px system-ui,sans-serif;max-width:1180px;margin:32px auto;padding:0 24px;color:#182b3a;background:#fff}h1{font-size:30px}h2{border-top:1px solid #d5dfe6;padding-top:20px;margin-top:32px}h3{margin-top:24px}.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:7px 10px;text-align:left;border-bottom:1px solid #d5dfe6;overflow-wrap:anywhere}th{background:#edf3f7}.chartrow{display:grid;grid-template-columns:minmax(110px,1fr) minmax(90px,2fr) minmax(180px,1.3fr);gap:10px;align-items:center;margin:8px 0;font-size:13px}.lab{overflow-wrap:anywhere}.track{height:16px;background:#edf3f7;border-radius:4px}.bar,.warn{height:16px;border-radius:4px;background:#367b9b}.warn{background:#b6863d}.muted{color:#586c79;font-size:12px}@media(max-width:600px){.chartrow{grid-template-columns:1fr}.track{height:12px}}'
        return '# '+title+'\n\n'+'\n\n'.join(self.m)+'\n', '<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>'+esc(title)+'</title><style>'+css+'</style></head><body><h1>'+esc(title)+'</h1>'+''.join(self.h)+'</body></html>\n'

def panel(rep,title,rows):
    rows=list(rows); data=[]; chart=[]
    for r in rows:
        n,d,v,c,st=values(r); label=seg(r)
        data.append([label,integer(n),integer(d),fmt(v),fmt(c),st]); chart.append((label,v,(fmt(v)+'%' if v is not None else 'NULL')+' | '+integer(n)+'/'+integer(d)+' | '+st,st))
    rep.chart(title,chart,'%',100); rep.table(['Сегмент','n','d','%','Coverage, %','Статус d'],data)

def hypothesis(c):
    family=c['shortlist_family']
    if family=='result_size_purchase': return ('Низкая атрибутированная конверсия может отражать недостаточную релевантность или ассортимент; длина массива также может зависеть от технического усечения и намерения.','Фактические показы, total hits, rank, тексты/классы запросов, доступность товаров, click timestamps, order IDs.','Проверить изменение ранжирования или расширение релевантной выдачи после диагностики; рандомизировать на уровне пользователя/сессии, критерий сегмента фиксировать по исходной выдаче до воздействия.','M25 по заранее заданной популяции; также purchase conversion по сессии, CTR и latency как guardrails при наличии измерения.')
    if family=='product_mix_purchase': return ('Разрыв может быть связан с ассортиментом, наличием, ценовым составом или релевантностью; membership в выдаче не доказывает интерес к категории.','Фактический ассортимент и наличие, семантика категорий, реальные цены, показы, rank, query intent, независимые клики и order IDs.','После диагностики протестировать улучшенное ранжирование/доступность товара в целевой группе; рандомизация сессий или пользователей, eligibility фиксировать по контрольной выдаче до изменения.','M28 соответствующего сегмента с фиксированной популяцией; сессионная конверсия и CTR как дополнительные показатели; контролировать coverage.')
    need(family=='search_intensity_purchase','unknown_family')
    return ('Многократный поиск может отражать трудность формулировки запроса или вовлечённость; число запросов по полной сессии зависит от исхода, в том числе поиска после покупки.','Последовательность поисковых попыток до покупки, отдельные click timestamps, intent, query reformulation, стабильный user ID и order IDs.','Определить prospectively точку принятия решения, например после второго запроса до покупки; при наблюдаемом затруднении тестировать подсказки/переформулировки на рандомизированных сессиях или пользователях. Не отбирать группы по будущему числу запросов.','Конверсия после момента eligibility по ITT; число повторных запросов, CTR и coverage как вторичные показатели. M06 полной сессии остаётся описательным baseline.')

def report(cat,query,sess,funnel,control,sc,opps,weekly,shortlist):
    rep=Report(); rep.text('Локальные данные Coveo. Не публиковать, не коммитить и не передавать в облако без письменного разрешения. Методология 1.0. Наблюдательные показатели, не причинные эффекты. Временная шкала сдвинута поставщиком. NULL означает неопределённое значение. Пороги d: 0 – NULL; 1–29 – не ранжировать; 30–99 – предупреждение; 100+ – предварительное сравнение.')
    rep.heading('1. Распределения и объём сегментов')
    qc=control['query_counts']; bins=R.BINS; need(set(qc)==set(bins),'result_bins')
    for r in query:
        if r['record_id']=='M18': need(int(r['denominator'])==qc[r['segment_key'] if r['segment_status']=='present' else r['segment_status']],'result_volume')
    rep.chart('Запросы по длине зарегистрированной выдачи',[(b,qc[b],integer(qc[b]),'preliminary') for b in bins],'запросов')
    rep.table(['Размер','Запросов','Доля Q, %'],[(b,integer(qc[b]),fmt(O.pct(O.rat(qc[b],sum(qc.values()))))) for b in bins])
    for name,title in [('result_size_exact','Частые длины массива (до 10)'),('result_unique_size_exact','Частые числа уникальных SKU (до 10)')]:
        hist=control[name]; need(sum(hist.values())==sum(qc[b] for b in bins if b not in ('missing','invalid')),'hist_total'); top=sorted(hist.items(),key=lambda x:(-x[1],int(x[0])))[:10]; rep.text(title+': максимум '+str(max(map(int,hist),default=0))+'. Пики могут отражать технические ограничения, но не подтверждают лимит.')
        rep.table(['Длина','Запросов'],[(k,integer(v)) for k,v in top])
    hist=sc['search_count_histogram']; counts={b:0 for b in S.BINS['search_count']}
    for k,n in hist.items():
        k=int(k); need(k>=0 and n>=0,'session_hist_value'); b='0' if k==0 else '1' if k==1 else '2-3' if k<=3 else '4-5' if k<=5 else '6-10' if k<=10 else '11+'; counts[b]+=n
    for r in sess:
        if r['record_id']=='M01' and r['segment_type']=='search_count': need(int(r['denominator'])==counts[r['segment_key']],'session_volume')
    rep.chart('Сессии U по числу запросов',[(b,n,integer(n),'preliminary') for b,n in counts.items()],'сессий'); rep.table(['Число запросов','Сессий','Доля U, %'],[(b,integer(n),fmt(O.pct(O.rat(n,sum(counts.values()))))) for b,n in counts.items()])
    rep.text('Длина зарегистрированного массива не равна общему числу найденных товаров; явно пустая структура не подтверждает Zero Results Rate. Число запросов относится к полной сессии, не к информации на момент её начала.')
    rep.heading('2. Эффективность по размеру выдачи')
    for m in ('M09','M25','M18','M21','M22','M20'): panel(rep,LABELS[m], [r for r in query if r['record_id']==m])
    rep.text('M09 включает клики вне выдачи; M25 основана на Last-touch и популяции E, а не на всех запросах. Coverage в таблицах – доля знаменателя именно этой метрики, не обязательно доля всего Q.')
    rep.heading('3. Интенсивность поиска и сессионная конверсия')
    for t in ('search_count','session_type'):
        rep.text('Разрез: '+t+'. Search-only не считается сессией без покупки.')
        for m in ('M04','M05','M06','M07','M24'): panel(rep,LABELS[m],[r for r in sess if r['record_id']==m and r['segment_type']==t])
    for m in ('M13','M14','M15'): panel(rep,LABELS[m]+' – стадия 4 / H',[r for r in funnel if r['record_id']==m and r['segment_type']=='search_count' and str(r['stage'])=='4'])
    rep.text('Воронки отличаются строгостью определения. Время отдельного клика неизвестно. Не интерпретировать потери между моделями как фактический уход. M08 в данных разрезах NULL; группы H и N внутри одного сегмента не сосуществуют.')
    rep.heading('4. Категории и ценовые группы')
    rep.text('Категории обезличены, названия не восстановлены. Цена 0 – валидная порядковая группа, не бесплатный товар. Membership пересекается; coverage не является взаимоисключающей долей трафика. Не суммировать категории и ценовые группы. Полные таблицы всех уровней остаются в 08.2.')
    chosen={(c['segment_type'],seg(c)) for c in shortlist};
    for t in ('category_l1','category_l2','category_path','price_bucket'):
        rows=[r for r in cat if r['segment_type']==t and r['record_id']=='M27']; present=[r for r in rows if r['segment_status']=='present']; top=sorted(present,key=lambda r:(-int(r['denominator']),seg(r)))[:10]; keys={seg(r) for r in top}|{seg(r) for r in rows if r['segment_status']!='present'}|{k for tt,k in chosen if tt==t}
        if t=='price_bucket': keys={seg(r) for r in rows}
        rep.text(t+': все ценовые группы или до 10 наиболее представленных категорий по знаменателю M27, плюс диагностические статусы и кандидаты shortlist.')
        for m in ('M27','M28'): panel(rep,t+' / '+LABELS[m],[r for r in cat if r['segment_type']==t and r['record_id']==m and seg(r) in keys])
    rep.heading('5. Приоритеты и проверяемые гипотезы')
    rep.text('Opportunity_count = d × max(0, reference_rate − rate), доли 0–1. Это сценарный диагностический разрыв в единицах числителя, не прогноз заказов, выручки или эффекта. Ранги только внутри одной метрики и одного разреза; значения не складывать. Категорийный ориентир – медиана других подходящих сегментов; непересекающийся – pooled leave-one-out. Недельный фильтр эвристический, не статистический тест.')
    rep.text('Диагностические лидеры разрывов: до трёх по каждому отдельному разрезу и KPI, независимо от прохождения недельного фильтра. Это не единый рейтинг и не shortlist.')
    leaders=sorted((r for r in opps if r['rank_within_group'] is not None and r['rank_within_group']<=3),key=lambda r:(r['segment_type'],r['record_id'],r['rank_within_group']))
    rep.table(['Разрез','KPI','Сегмент','Ранг внутри группы','n/d','Coverage, %','Rate, %','Ref, %','Gap, п.п.','Opportunity','Недельный статус'],[(r['segment_type'],r['record_id'],seg(r),r['rank_within_group'],integer(r['numerator'])+'/'+integer(r['denominator']),fmt(r['coverage_percent']),fmt(r['value_percent']),fmt(r['reference_percent']),fmt(r['gap_pp']),fmt(r['opportunity_count']),r['weekly_status']) for r in leaders])
    rep.text('Shortlist по заранее заданным трём семействам 08.6:')
    rep.table(['Разрез','Метрика','Сегмент','n/d','Coverage, %','Rate, %','Ref, %','Gap, п.п.','Opportunity','Недель ниже / сопоставимых','Coverage недель, %'],[(c['segment_type'],c['record_id'],seg(c),integer(c['numerator'])+'/'+integer(c['denominator']),fmt(c['coverage_percent']),fmt(c['value_percent']),fmt(c['reference_percent']),fmt(c['gap_pp']),fmt(c['opportunity_count']),str(c['weekly_below_reference'])+'/'+str(c['weekly_comparable']),fmt(c['weekly_comparable_coverage_percent'])) for c in shortlist])
    if not shortlist: rep.text('Нет кандидатов, удовлетворивших заданному недельному фильтру и порогам. Это не доказательство отсутствия проблем. Гипотезы на основании shortlist не формируются.')
    lookup={key(r):r for r in cat+query+sess+funnel}; need(len(lookup)==len(cat+query+sess+funnel),'duplicate_report_keys')
    for i,c in enumerate(shortlist,1):
        t=c['segment_type']; k=seg(c); m=c['record_id']; rep.heading(f'Кандидат {i}: {t} / {k} / {m}')
        rep.text(f"Наблюдаемая доля {fmt(c['value_percent'])}% ({integer(c['numerator'])}/{integer(c['denominator'])}); ориентир {fmt(c['reference_percent'])}% по правилу {c['reference_rule']}, число peer-сегментов {c['reference_peer_count']}; разрыв {fmt(c['gap_pp'])} п.п.; масштаб {fmt(c['opportunity_count'])} единиц числителя. Coverage {fmt(c['coverage_percent'])}% соответствующей популяции. Это основание для проверки гипотезы, не доказанная проблема продукта.")
        if c['reference_numerator'] is not None: rep.text('Компоненты pooled reference: '+integer(c['reference_numerator'])+'/'+integer(c['reference_denominator'])+'.')
        wr=[r for r in weekly if key(r)==key(c) and not missing(r['period_start'])]; rep.table(['UTC неделя','n/d','Rate, %','Ref, %','Gap, п.п.','Сопоставима'],[(r['period_start'],integer(r['numerator'])+'/'+integer(r['denominator']),fmt(r['value_percent']),fmt(r['reference_percent']),fmt(r['gap_pp']),r['eligible_for_weekly_screen']) for r in wr]);
        related={'result_size':['M09','M18','M21','M22'],'search_count':['M04','M05','M24','M15']}.get(t,['M27','M28']); diag=[]
        for x in related:
            rr=lookup.get((x,t,c['segment_status'],k,'4' if x=='M15' else NULL))
            if rr:
                n,d,v,cv,st=values(rr); diag.append([x,integer(n)+'/'+integer(d),fmt(v),fmt(cv),st])
        rep.table(['Контекст метрики','n/d','%','Coverage, %','Статус'],diag)
        if t in O.CAT: rep.text('Категорийный/ценовой coverage – membership, не полнота логирования. Для L1 недельная peer-группа ограничена top-5 и может отличаться от snapshot.')
        alt,extra,test,success=hypothesis(c); rep.text('Альтернативные объяснения: '+alt); rep.text('Дополнительные данные: '+extra); rep.text('Проверяемая гипотеза и способ проверки: '+test); rep.text('Метрика успеха: '+success)
        rep.chart('Показатель и ориентир (одна популяция определения метрики)', [('Сегмент',c['value_percent'],fmt(c['value_percent'])+'%','preliminary'),('Reference',c['reference_percent'],fmt(c['reference_percent'])+'%','preliminary')], '%',100)
        rep.chart('Диагностический разрыв этого кандидата',[('Opportunity',c['opportunity_count'],fmt(c['opportunity_count'])+' единиц числителя','preliminary')],'единиц числителя')
    rep.heading('6. Ограничения и следующие проверки')
    rep.text('Сохранённые snapshots и недельные сравнения проверены, но реальная устойчивость к альтернативным моделям и boundary-сценариям именно для кандидатов здесь не пересчитана. Это сознательное ограничение: компактные таблицы не содержат полных условных связей для таких сравнений. На 09 проверить выбранные сегменты на тех же популяциях с First-touch/окнами и исключением полных пограничных сессий, если применимо; отдельно статистические интервалы с кластеризацией по сессии и множественные сравнения. Не заявлять значимость, причинность или истинный Zero Results Rate. Для M28/M25 числитель – запросы, не заказы. Для M06 – сессии, не пользователи. M10/M16/M17 blocked.')
    rep.text('Все графики локальны и воспроизводимы из проверенных компонентов. Нет внешних ресурсов. Содержимое отчёта содержит реальные агрегаты и обезличенные категории; открывать локально, не пересылать.')
    return rep.render()


def check_opportunity(snap,weeks,opps,weekly,shortlist):
    expected,chosen=O.analyze(O.parse(snap,'snapshot'),O.parse(weeks,'week'))
    wr=list(O.weekly_rows(O.parse(weeks,'week')))
    need(O.render(expected)==opps and O.render(wr)==weekly,'opportunity_output_reconciliation')
    need(shortlist['candidates']==chosen,'shortlist_reconciliation')
    return expected,chosen

def selftest():
    # Physical upstream fixture rows, not invented production data.
    O.selftest()
    import run_funnel_074_synthetic as F
    def strings(rows): return [{k:NULL if v is None else str(v) for k,v in r.items()} for r in rows]
    q,_=R.synthetic_rows(); a=R.primary(q); query=strings(R.records(a)); control=dict(query_counts=dict(zip(R.BINS,a[1])),result_size_exact=a[2],result_unique_size_exact=a[3]); name,b,qq=next(iter(F.cases())); g,d,h=S.accumulate(*S.synthetic_inputs(b,qq)); sess=strings(S.metrics(g)); funnel=strings(S.funnels(g)); sc={'search_count_histogram':h}
    # Use original independently validated category and price fixture components.
    import run_segmentation_081_synthetic as A
    exp=A.load('metrics_expected_results.json'); cat=[]
    for t,entries in [('category_l1',exp['category_l1']),('price_bucket',exp['price_bucket'])]:
        for k,r in entries.items():
            for m,source in [('M27','M27' if t=='category_l1' else 'matched_ctr'),('M28','M28' if t=='category_l1' else 'attributed_conversion')]:
                n,den=r[source]; pop=13 if m=='M27' else 12; cat.append(dict(record_id=m,segment_type=t,segment_status='present',segment_key=str(k),numerator=str(n),denominator=str(den),population_denominator=str(pop),value=NULL if not den else str(100*n/den),coverage_percent=str(100*den/pop),denominator_status=O.status(den)))
    m,ht=report(cat,query,sess,funnel,control,sc,[],[],[]); need('Нет кандидатов' in m and 'NULL' in ht and '<!doctype html>' in ht and 'http://' not in ht and 'https://' not in ht,'empty_report')
    # Exercise all hypothesis branches and exact reference/shortlist checks on an artificial large fixture.
    def row(k,n,d,p,period=NULL): return dict(record_id='M25',model_id='last_touch',segment_type='result_size',segment_status='present',segment_key=k,stage=NULL,scope='snapshot' if period==NULL else 'week',date_basis='full_query_snapshot' if period==NULL else 'query_timestamp',period_start=period,period_end=NULL if period==NULL else (dt.date.fromisoformat(period)+dt.timedelta(days=7)).isoformat(),methodology_version='1.0',unit='percent',numerator=str(n),denominator=str(d),value=str(100*n/d),population_denominator=str(p),coverage_percent=str(100*d/p),denominator_status=O.status(d))
    ss=[row('1-5',20,400,800),row('6-20',200,400,800)]; ww=[row(k,n,200,400,p) for p in ('2026-01-05','2026-01-12') for k,n in [('1-5',10),('6-20',100)]]; sp,wp=O.parse(ss,'snapshot'),O.parse(ww,'week'); op,ch=O.analyze(sp,wp); wr=list(O.weekly_rows(wp)); check_opportunity(ss,ww,O.render(op),O.render(wr),{'candidates':ch}); need(len(ch)==1 and ch[0]['opportunity_count']==180,'candidate_test')
    for family in ('result_size_purchase','product_mix_purchase','search_intensity_purchase'): need(len(hypothesis(dict(shortlist_family=family)))==4,'hypothesis_branch')
    m,ht=report(cat,query,sess,funnel,control,sc,op,wr,ch); need('Кандидат 1' in m and '180,00' in m and '2026-01-05' in ht,'candidate_report')
    try: check_opportunity(ss,ww,O.render(op),O.render(wr),{'candidates':[]})
    except P.Stop: pass
    else: raise P.Stop('shortlist_negative_guard')
    rep=Report(); rep.chart('<script>',[('<script>',None,'NULL','empty')],'%',100); _,ht=rep.render(); need('<script>' not in ht and '&lt;script&gt;' in ht,'html_escape_guard')
    print('segmentation_087_synthetic: PASS; server_tested=false',flush=True)

def production():
    start=time.perf_counter(); cpu=time.process_time(); fp=P.Fingerprints(ROOT); rel=lambda f:f.resolve().relative_to(ROOT).as_posix(); dirs={k:MET/v for k,v in RUNS.items()}; mans={}
    for k in ('081c','082','083','084','085','086'):
        f=dirs[k]/'manifest.json'; fp.digest(f); m=P.load(f); need(m['checks']=='PASS' and m['methodology_version']=='1.0','prior_status'); mans[k]=m
        for name in ['source_metadata.tsv',*FILES.get(k,[])]: fp.verify(dirs[k]/name,m['outputs_sha256'].get(name),'prior_output_hash')
        need(P.meta(P.tsv(dirs[k]/'source_metadata.tsv'))==P.meta(P.tsv(dirs['081c']/'source_metadata.tsv')),'source_consistency')
    anchor=P.normalized(mans['086']['inputs_sha256'])
    for k in ('081c','082','083','084','085'):
        f=dirs[k]/'manifest.json'; fp.verify(f,anchor.get(rel(f)),'opportunity_manifest_anchor')
        for name in O.FILES.get(k,[]):
            f=dirs[k]/name; fp.verify(f,anchor.get(rel(f)),'opportunity_input_anchor')
    for f in (ROOT/'scripts').glob('run_segmentation_08*.py'): fp.digest(f)
    for f in (ROOT/'tests/fixtures').glob('*.json'): fp.digest(f)
    print('verified_report_inputs: PASS',flush=True)
    cat=P.tsv(dirs['082']/'category_price_snapshot.tsv'); query=P.tsv(dirs['083']/'result_size_snapshot.tsv'); sess=P.tsv(dirs['084']/'session_snapshot.tsv'); funnel=P.tsv(dirs['084']/'session_funnel_snapshot.tsv'); control=P.load(dirs['083']/'result_size_control.json'); sc=P.load(dirs['084']/'session_components.json'); weeks=[r for n in O.FILES['085'] if n.endswith('.tsv') for r in P.tsv(dirs['085']/n)]
    short=P.load(dirs['086']/'shortlist.json'); op,ch=check_opportunity(cat+query+sess+funnel,weeks,(dirs['086']/'opportunity_snapshot.tsv').read_bytes(),(dirs['086']/'weekly_reference.tsv').read_bytes(),short); weekly=P.tsv(dirs['086']/'weekly_reference.tsv')
    print('opportunity_and_shortlist_reconciliation: PASS',flush=True)
    mdtext,ht=report(cat,query,sess,funnel,control,sc,op,weekly,ch)
    need((mdtext,ht)==report(cat,query,sess,funnel,control,sc,op,weekly,ch),'report_repeat')
    print('distribution_and_report_render: PASS',flush=True)
    run=MET/('segmentation_087_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); P.git_guard(run)
    for name in ('segmentation.local.md','segmentation.local.html','source_metadata.tsv','manifest.json'): need(subprocess.run(['git','check-ignore','-q',rel(run/name)],cwd=ROOT).returncode==0,'git_ignore_guard')
    run.mkdir(); (run/'segmentation.local.md').write_bytes(mdtext.encode('utf-8')); (run/'segmentation.local.html').write_bytes(ht.encode('utf-8')); shutil.copyfile(dirs['081c']/'source_metadata.tsv',run/'source_metadata.tsv'); fp.stable(); P.dump(run/'manifest.json',dict(methodology_version='1.0',checks='PASS',created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),inputs_sha256=fp.hashes,outputs_sha256={f.name:P.sha(f) for f in run.iterdir()},performance={'wall_seconds':time.perf_counter()-start,'cpu_seconds':time.process_time()-cpu},note='Compact aggregate report only; no causal claims, no new model/boundary sensitivity; HTML offline.'))
    print('local_run_directory:',rel(run),flush=True); print(f'report_profile: wall {time.perf_counter()-start:.2f}s; Python CPU {time.process_time()-cpu:.2f}s',flush=True); print('segmentation_087_production: PASS',flush=True)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--approve-production',action='store_true'); a=p.parse_args(); selftest()
    if a.approve_production: production()
if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print('segmentation_087: STOP ('+(str(e) if isinstance(e,P.Stop) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
