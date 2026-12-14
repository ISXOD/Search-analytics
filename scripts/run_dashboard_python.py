"""Local read-only Search Analytics report. No Metabase, installs or DB changes."""
from __future__ import annotations
import datetime as dt
import getpass
import hashlib
import html
import json
import math
import re
import sys
import uuid
import warnings
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
MET=ROOT/'data/metrics'
PUB=MET/'marts_105b_20261214T052511Z_e7d146a1'
FINAL=MET/'marts_106_20261214T053747Z_60f4d68b'
SPEC={
 'M01':('Доля сессий с поиском','Сессии, в которых использовали поиск, среди всех наблюдаемых сессий.','%'),
 'M05':('Общая конверсия в покупку','Доля сессий с покупкой среди сессий из журнала взаимодействий с магазином.','%'),
 'M06':('Конверсия в покупку с поиском','Доля сессий с покупкой среди сессий с событиями взаимодействия, в которых зарегистрирован поиск.','%'),
 'M07':('Конверсия в покупку без поиска','Доля сессий с покупкой среди сессий с событиями взаимодействия без зарегистрированного поиска.','%'),
 'M08':('Разница конверсий в покупку','Конверсия с поиском минус конверсия без поиска. Не доказывает влияние поиска на покупки.','п.п.'),
 'M09':('Наблюдаемый CTR поиска','Доля запросов с зарегистрированным кликом среди запросов с известным списком кликов.','%'),
 'M18':('Полнота данных о кликах','Доля всех поисковых запросов, для которых известен список кликов (включая явно пустые списки).','%'),
}
ORDER=('M01','M09','M18','M05','M06','M07','M08')
STAGES=['Поиск','Клик по товару','Добавление в корзину','Покупка']
class Stop(Exception): pass

def need(ok,code):
    if not ok: raise Stop(code)

def integer(x):
    if type(x) is int and x>=0: return x
    if isinstance(x,str) and re.fullmatch(r'[0-9]+',x): return int(x)
    raise Stop('INVALID_INTEGER')

def rate(n,d):
    d=integer(d); n=integer(n); need(n<=d,'INVALID_RATE_COMPONENTS')
    return None if d==0 else 100*n/d

def eq(a,b):
    return a is None and b is None or a is not None and b is not None and math.isfinite(float(a)) and math.isfinite(float(b)) and math.isclose(float(a),float(b),rel_tol=0,abs_tol=1e-9)

def validated(r):
    if r['record_id']=='M08':
        a=rate(r['m08_search_numerator'],r['m08_search_denominator']); b=rate(r['m08_nonsearch_numerator'],r['m08_nonsearch_denominator'])
        v=None if a is None or b is None else a-b
    else: v=rate(r['numerator'],r['denominator'])
    need(eq(v,r['value']),'RATE_MISMATCH')
    return v

def source(db,build):
    need(re.fullmatch(r'[a-z0-9_]{1,80}',build) is not None,'BUILD_FORMAT')
    p=f"build_id='{build}'"
    cols='record_id,date_basis,period_start,period_end,numerator,denominator,value,m08_search_numerator,m08_search_denominator,m08_nonsearch_numerator,m08_nonsearch_denominator'
    ids=','.join("'"+m+"'" for m in SPEC)
    k=db.query(f'SELECT {cols} FROM analytics.mart_bi_kpi_snapshot_metric WHERE {p} AND record_id IN ({ids})')
    print('SNAPSHOT_READ PASS',flush=True)
    d=db.query(f"SELECT record_id,date_basis,period_start,period_end,numerator,denominator,value FROM analytics.mart_bi_kpi_day_metric WHERE {p} AND record_id IN ('M09','M18')")
    print('DAY_READ PASS',flush=True)
    f=db.query(f"SELECT date_basis,period_start,period_end,stage,sessions_count,cumulative_denominator,step_denominator,cumulative_rate,step_rate FROM analytics.mart_bi_funnel_snapshot WHERE {p} AND record_id='M15' AND model_id='last_touch'")
    print('FUNNEL_READ PASS',flush=True)
    return k,d,f

def prepare(k,d,f):
    snapshot={}; day={}; issues=[]
    for m in ORDER:
        try:
            rows=[r for r in k if r['record_id']==m]
            # Never combine bases; an ambiguous metric is withheld, not selected by value.
            need(len(rows)==1,'MISSING_OR_AMBIGUOUS'); r=rows[0]
            need(r['period_start'] is None and r['period_end'] is None,'NOT_SNAPSHOT')
            snapshot[m]={**r,'value':validated(r)}
        except (Stop,TypeError,KeyError,ValueError,OverflowError) as e:
            issues.append(m+': '+(str(e) if isinstance(e,Stop) else 'INVALID_COMPONENTS'))
    # CTR must be accompanied by coverage and use the same known-click population.
    if 'M09' not in snapshot or 'M18' not in snapshot or integer(snapshot['M09']['denominator'])!=integer(snapshot['M18']['numerator']):
        for m in ('M09','M18'): snapshot.pop(m,None)
        issues.append('CTR_COVERAGE_PAIR_UNAVAILABLE')
    if 'M08' in snapshot:
        try:
            r=snapshot['M08']; a=snapshot['M06']; b=snapshot['M07']
            need(all(integer(r['m08_'+p+'_'+c])==integer(s[c]) for p,s in [('search',a),('nonsearch',b)] for c in ('numerator','denominator')),'GAP_COMPONENT_MISMATCH')
        except (Stop,KeyError): snapshot.pop('M08'); issues.append('M08_COMPONENT_LINK_UNAVAILABLE')
    try:
        for m in ('M09','M18'):
            r=[x for x in d if x['record_id']==m]; s=snapshot[m]
            need(bool(r) and len({x['date_basis'] for x in r})==1 and r[0]['date_basis']=='query_timestamp','DAY_BASIS')
            need(len({x['period_start'] for x in r})==len(r),'DAY_DUPLICATE')
            for x in r:
                x['value']=validated(x)
                if x['period_start'] is not None:
                    start=dt.date.fromisoformat(x['period_start']); end=dt.date.fromisoformat(x['period_end']); need(end-start==dt.timedelta(days=1),'DAY_PERIOD')
            for c in ('numerator','denominator'): need(sum(integer(x[c]) for x in r)==integer(s[c]),'DAY_ROLLUP')
            day[m]={x['period_start']:x for x in r}
        need(set(day['M09'])==set(day['M18']),'DAY_PAIR_KEYS')
        need(all(integer(day['M09'][p]['denominator'])==integer(day['M18'][p]['numerator']) for p in day['M09']),'DAY_PAIR_COMPONENTS')
        need(any(p is not None for p in day['M09']),'DAY_NO_KNOWN_DATES')
    except (Stop,KeyError,TypeError,ValueError,OverflowError) as e:
        day={}; issues.append('DAY: '+(str(e) if isinstance(e,Stop) else 'UNAVAILABLE'))
    funnel=[]
    try:
        r=sorted(f,key=lambda x:integer(x['stage'])); need([integer(x['stage']) for x in r]==[1,2,3,4],'FUNNEL_STAGES')
        need(len({x['date_basis'] for x in r})==1 and all(x['period_start'] is None and x['period_end'] is None for x in r),'FUNNEL_GRAIN')
        ns=[integer(x['sessions_count']) for x in r]; need(ns==sorted(ns,reverse=True),'FUNNEL_MONOTONIC')
        if 'M06' in snapshot: need(ns[0]==integer(snapshot['M06']['denominator']),'FUNNEL_H_LINK')
        for i,x in enumerate(r):
            need(integer(x['cumulative_denominator'])==ns[0] and eq(rate(ns[i],ns[0]),x['cumulative_rate']),'FUNNEL_CUMULATIVE')
            if i: need(integer(x['step_denominator'])==ns[i-1] and eq(rate(ns[i],ns[i-1]),x['step_rate']),'FUNNEL_STEP')
        funnel=r
    except (Stop,KeyError,TypeError,ValueError,OverflowError) as e: issues.append('FUNNEL: '+(str(e) if isinstance(e,Stop) else 'UNAVAILABLE'))
    need(bool(snapshot),'NO_VALID_SNAPSHOT_METRICS')
    return snapshot,day,funnel,issues

def fmt(v,unit='%'):
    return 'н/д' if v is None else f'{float(v):.2f}'.replace('.',',')+(' '+unit if unit else '')
def count(v): return 'н/д' if v is None else f'{integer(v):,}'.replace(',',' ')
def esc(s): return html.escape(str(s),quote=True)
def components(m,r):
    if m=='M08': return 'С поиском: '+count(r['m08_search_numerator'])+' / '+count(r['m08_search_denominator'])+'; без поиска: '+count(r['m08_nonsearch_numerator'])+' / '+count(r['m08_nonsearch_denominator'])
    return count(r['numerator'])+' / '+count(r['denominator'])

def svg_day(day):
    if not day:return '<p>Динамика недоступна: контроль гранулярности или компонентов не пройден.</p>'
    dates=sorted(p for p in day['M09'] if p is not None); a=dt.date.fromisoformat(dates[0]); b=dt.date.fromisoformat(dates[-1]); span=max(1,(b-a).days)
    w=960; x0=65; x1=930; y0=22; y1=220
    parts=[f'<svg viewBox="0 0 {w} 270" role="img" aria-label="Дневная динамика CTR и покрытия">']
    for t in (0,25,50,75,100):
        y=y1-(y1-y0)*t/100; parts.append(f'<line x1="{x0}" x2="{x1}" y1="{y}" y2="{y}" stroke="#dde4ec"/><text x="52" y="{y+4}" text-anchor="end" font-size="12" fill="#526277">{t}%</text>')
    for m,color in [('M09','#176b91'),('M18','#b16b17')]:
        prev=None; path=[]
        for p in dates:
            date=dt.date.fromisoformat(p); v=day[m][p]['value']; x=x0+(x1-x0)*(date-a).days/span
            if v is None: prev=None; continue
            y=y1-(y1-y0)*float(v)/100
            path.append(('L' if prev is not None and (date-prev).days==1 else 'M')+f'{x:.2f} {y:.2f}')
            parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="2" fill="{color}"><title>{esc(p)}: {fmt(v)}</title></circle>'); prev=date
        parts.append(f'<path d="{" ".join(path)}" fill="none" stroke="{color}" stroke-width="2"/>')
    parts.append(f'<text x="{x0}" y="245" font-size="12">{esc(dates[0])}</text><text x="{x1}" y="245" text-anchor="end" font-size="12">{esc(dates[-1])}</text></svg>')
    return ''.join(parts)+'<p class="note">Синий: наблюдаемый CTR поиска · Охра: полнота данных о кликах. UTC, только известные даты запроса. Пропуски не заменяются нулями.</p>'

def render_html(snapshot,day,funnel,issues,synthetic=False):
    cards=[]
    for m in ORDER:
        title,desc,unit=SPEC[m]; r=snapshot.get(m)
        cards.append(f'<article><small>Весь период</small><h3>{esc(title)}</h3><strong>{fmt(r["value"],unit) if r else "н/д"}</strong><p>{esc(desc)}</p><small>{("" if m!="M08" else "Сессии с покупкой / все сессии группы: ")+esc(components(m,r)) if r else "Проверка не пройдена"}</small></article>')
    bars=[]
    for i,r in enumerate(funnel):
        v=r['cumulative_rate']; width=0 if v is None else float(v); bars.append(f'<div class="barrow"><span>{STAGES[i]}</span><div class="track"><div class="bar" style="width:{width:.6f}%"></div></div><b>{count(r["sessions_count"])}</b><span>{fmt(v)}</span><span>{fmt(r["step_rate"]) if i else "—"}</span></div>')
    fhtml='<div class="barrow head"><span>Этап</span><span>От первого этапа</span><span>Сессии</span><span>От начала, %</span><span>От прошлого этапа, %</span></div>'+''.join(bars) if bars else '<p>Воронка недоступна: контроль не пройден.</p>'
    label='<small>НЕЗАВИСИМАЯ СИНТЕТИКА · демонстрация</small>' if synthetic else ''
    return f'''<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>Search Analytics | Dashboard</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#f1f5f9;color:#14263a;font:16px/1.45 system-ui,Arial,sans-serif}}main{{max-width:1180px;margin:auto;padding:32px}}header{{padding:30px;background:#142b45;color:white;border-radius:16px}}header h1{{font-size:38px;margin:6px 0}}small,.note{{color:#64748b;font-size:13px}}header small{{color:#b7d5e8}}h2{{margin:28px 0 12px;font-size:23px}}h3{{margin:8px 0;font-size:15px}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}}article,section.panel{{background:white;padding:20px;border:1px solid #dce5ef;border-radius:12px}}article strong{{font-size:32px;color:#176b91}}article p{{font-size:13px;min-height:58px;margin:8px 0}}svg{{width:100%;height:auto}}.barrow{{display:grid;grid-template-columns:1.2fr 2fr 1fr .8fr .8fr;gap:12px;align-items:center;padding:11px 0;border-bottom:1px solid #e5eaf0;font-size:14px}}.head{{color:#64748b;font-size:12px}}.track{{background:#e8eef5;height:22px;border-radius:4px}}.bar{{height:100%;background:#176b91;border-radius:4px}}footer{{margin-top:24px;color:#526277;font-size:13px}}@media(max-width:600px){{main{{padding:12px}}.barrow{{font-size:11px;gap:5px}}}}
</style></head><body><main><header>{label}<p>Эффективность товарного поиска · конверсии · SKU-атрибуция</p></header><h2>01 / Ключевые показатели</h2><div class="grid">{''.join(cards)}</div><h2>02 / Динамика поиска</h2><section class="panel">{svg_day(day)}</section><h2>03 / Воронка поиска с привязкой к товару</h2><section class="panel">{fhtml}<p class="note">Весь период, сессии из журнала взаимодействий с зарегистрированным поиском. Модель последнего подходящего запроса (last-touch). Клик связан с запросом, но время отдельного клика неизвестно. Покупки не означают заказы; атрибуция не доказывает причинный эффект.</p></section><footer>Search Analytics · Python / ClickHouse · {'synthetic demo' if synthetic else 'private local report'} · не публиковать реальные агрегаты без разрешения.</footer></main></body></html>'''

def render_png(path,snapshot,day,funnel,synthetic=False):
    try: import matplotlib
    except ImportError: return False
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig=plt.figure(figsize=(16,10),layout='constrained'); fig.suptitle('Search Analytics | '+('СИНТЕТИКА' if synthetic else 'ЛОКАЛЬНЫЙ ОТЧЁТ'),fontsize=23,fontweight='bold')
    gs=fig.add_gridspec(3,4,height_ratios=[1,1,2.4]); axes=[]
    try:
        for i,m in enumerate(ORDER):
            ax=fig.add_subplot(gs[i//4,i%4]); axes.append(ax); ax.set_axis_off(); r=snapshot.get(m); title,desc,unit=SPEC[m]
            import textwrap
            ax.text(.02,.90,textwrap.fill(title,27),transform=ax.transAxes,fontsize=11,va='top')
            ax.text(.02,.45,fmt(r['value'],unit) if r else 'н/д',transform=ax.transAxes,fontsize=24,fontweight='bold')
            ax.text(.02,.16,textwrap.fill(components(m,r),33) if r else 'Недоступно',transform=ax.transAxes,fontsize=9,va='top')
        ax=fig.add_subplot(gs[1,3]); ax.axis('off'); ax.text(.02,.90,'Весь период\nНаблюдательный анализ\nНе A/B-тест\n\nCTR: только известные\nсписки кликов; см. покрытие.',fontsize=10,va='top',transform=ax.transAxes)
        ax=fig.add_subplot(gs[2,:2]); ax.set_title('Дневная динамика · известные даты запроса')
        if day:
            ds=sorted(p for p in day['M09'] if p is not None); a=dt.date.fromisoformat(ds[0]); b=dt.date.fromisoformat(ds[-1]); need((b-a).days<=10000,'PLOT_DATE_SPAN')
            full=[a+dt.timedelta(days=i) for i in range((b-a).days+1)]
            for m in ('M09','M18'):
                vals=[day[m].get(x.isoformat(),{}).get('value') for x in full]; ax.plot(full,[math.nan if v is None else float(v) for v in vals],label=SPEC[m][0],marker='.',markersize=3)
            ax.set_ylim(0,100); ax.set_ylabel('%'); ax.legend(); ax.tick_params(axis='x',labelrotation=25); ax.grid(alpha=.2)
        else: ax.text(.5,.5,'н/д',ha='center',transform=ax.transAxes)
        ax=fig.add_subplot(gs[2,2:]); ax.set_title('Воронка поиска по товару · last-touch')
        if funnel:
            vals=[float(r['cumulative_rate'] or 0) for r in funnel]; bars=ax.barh(STAGES,vals); ax.invert_yaxis(); ax.set_xlim(0,115); ax.set_xlabel('% от первого этапа')
            for bar,r in zip(bars,funnel): ax.text(bar.get_width()+1,bar.get_y()+bar.get_height()/2,count(r['sessions_count'])+' | '+fmt(r['cumulative_rate']),va='center',fontsize=9)
        else: ax.text(.5,.5,'н/д',ha='center',transform=ax.transAxes)
        fig.savefig(path,dpi=130)
    finally: plt.close(fig)
    return True

def synthetic_rows():
    def kr(m,n,d): return dict(record_id=m,date_basis='query_timestamp' if m in ('M09','M18') else 'session_cohort_start',period_start=None,period_end=None,numerator=n,denominator=d,value=rate(n,d))
    k=[kr('M01',60,100),kr('M05',15,90),kr('M06',12,50),kr('M07',3,40),kr('M09',25,80),kr('M18',80,100)]
    k.append(dict(record_id='M08',date_basis='session_cohort_start',period_start=None,period_end=None,numerator=None,denominator=None,value=rate(12,50)-rate(3,40),m08_search_numerator=12,m08_search_denominator=50,m08_nonsearch_numerator=3,m08_nonsearch_denominator=40))
    d=[]
    for i,(c,kc,q) in enumerate([(10,30,40),(15,50,60)],1):
        for m,n,den in [('M09',c,kc),('M18',kc,q)]: d.append(dict(kr(m,n,den),period_start=f'2020-01-0{i}',period_end=f'2020-01-0{i+1}'))
    f=[]; ns=[50,30,20,8]
    for i,n in enumerate(ns): f.append(dict(date_basis='session_cohort_start',period_start=None,period_end=None,stage=i+1,sessions_count=n,cumulative_denominator=ns[0],step_denominator=ns[i-1] if i else None,cumulative_rate=rate(n,ns[0]),step_rate=rate(n,ns[i-1]) if i else None))
    return k,d,f

def main():
    synthetic=sys.argv[1:]==['--synthetic']; need(synthetic or not sys.argv[1:],'ARGUMENTS')
    if synthetic: rows=synthetic_rows()
    else:
        import run_dashboard_111b as D
        import subprocess
        rc=subprocess.run(['git','merge-base','--is-ancestor','58147f2','HEAD'],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode
        need(rc==0,'PUBLISHED_BASE_NOT_ANCESTOR')
        need(not D.command(['git','ls-files','--','data/'],'GIT_DATA'),'DATA_TRACKED')
        mp=PUB/'registry_marker.json'; pm=json.loads((PUB/'manifest.json').read_text(encoding='utf-8-sig')); fm=json.loads((FINAL/'manifest.json').read_text(encoding='utf-8-sig')); mark=json.loads(mp.read_text(encoding='utf-8-sig')); build=mark['build_id']
        need(pm['checks']==fm['checks']==mark['status']=='PASS' and pm['build_id']==fm['build_id']==build and fm['pinned_publication']==PUB.name and hashlib.sha256(mp.read_bytes()).hexdigest()==pm['outputs_sha256']['registry_marker.json'],'PIN_MARKER')
        print('PINNED_MARKER PASS',flush=True)
        port=D.port(); need(sys.stdin.isatty(),'INTERACTIVE_REQUIRED')
        with warnings.catch_warnings():
            warnings.simplefilter('error',getpass.GetPassWarning); pw=getpass.getpass('Local ClickHouse analyst password (hidden): ')
        need(bool(pw),'EMPTY_PASSWORD'); db=D.DB(port,pw); del pw
        who=db.one("SELECT currentUser() AS u, getSetting('readonly') AS ro")
        need(who['u']=='analyst' and int(who['ro'])==1,'READONLY_IDENTITY'); D.registry(db,mark)
        print('LIVE_REGISTRY_READONLY PASS',flush=True)
        rows=source(db,build); D.registry(db,mark); del db
    snap,day,funnel,issues=prepare(*rows)
    for m in ORDER: print('KPI_'+m+(' PASS' if m in snap else ' UNAVAILABLE'),flush=True)
    print('DAILY'+(' PASS' if day else ' UNAVAILABLE'),flush=True); print('FUNNEL'+(' PASS' if funnel else ' UNAVAILABLE'),flush=True)
    for issue in issues: print('LIMITATION '+issue,flush=True)
    # Reuse the previously ACL-protected parent if present; never read its secret files.
    parent=MET/'dashboard_112b' if not synthetic else MET
    need(parent.resolve()==parent,'LOCAL_PARENT_REDIRECTED')
    need(synthetic or parent.is_dir(),'LOCAL_PARENT_MISSING')
    out=parent/('python_report_'+('synthetic_' if synthetic else 'private_')+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]);
    import subprocess
    for p in (out/'dashboard.html',out/'dashboard.png'):
        rc=subprocess.run(['git','check-ignore','-q','--',str(p.relative_to(ROOT))],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode
        need(rc==0,'OUTPUT_NOT_GIT_IGNORED')
    out.mkdir(parents=synthetic,exist_ok=False)
    (out/'dashboard.html').write_text(render_html(snap,day,funnel,issues,synthetic),encoding='utf-8')
    try: png=render_png(out/'dashboard.png',snap,day,funnel,synthetic)
    except Exception as e: print('MATPLOTLIB_OPTIONAL_STOP '+type(e).__name__,flush=True); png=False
    print('HTML_REPORT_CREATED PASS',flush=True); print('MATPLOTLIB_PNG '+('PASS' if png else 'NOT_CREATED_HTML_AVAILABLE'),flush=True)
    print('OPEN_LOCAL '+str((out/'dashboard.html').relative_to(ROOT)),flush=True)
    if png: print('PNG_LOCAL '+str((out/'dashboard.png').relative_to(ROOT)),flush=True)
    print(('SYNTHETIC' if synthetic else 'PYTHON_REPORT')+(' PASS' if not issues and len(snap)==len(SPEC) and day and funnel else ' PARTIAL'),flush=True)

if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print('PYTHON_REPORT STOP '+(str(e) if isinstance(e,Stop) else type(e).__name__),flush=True); sys.exit(1)
