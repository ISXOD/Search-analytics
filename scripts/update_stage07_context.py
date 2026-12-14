"""Append the confirmed stage-07 history without rewriting historical sections."""
from pathlib import Path
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CONTEXT = ROOT / 'docs/PROJECT_CONTEXT.md'
FINAL = ROOT / 'data/metrics/funnel_final_20261214T003050Z_46979687'
HEADER = ('Актуальная редакция: 14.12.2026. Этап 06 завершён, подтверждённый коммит '
          '`6cc498d Implement and validate base search analytics metrics`. '
          'Этап 07.1–07.8: синтетические и локальные production-проверки PASS; '
          '07.9: документация подготовлена, Git-коммит 07 ожидает подтверждения. '
          'Исторические разделы 1–12 сохранены; актуальный статус этапа 07 в разделе 13. '
          'Реальные агрегаты остаются локально в игнорируемом `data/metrics/`.')
SECTION = '''## 13. Этап 07: воронки и SKU-атрибуция (13–14.12.2026)

**Статус:** 07.1–07.8 PASS по фактическим логам локального выполнения пользователя; 07.9 – документация подготовлена, коммит ожидает подтверждения. Стартовый и последний подтверждённый HEAD: `6cc498d Implement and validate base search analytics metrics`; этим подтверждён также коммит 06. Рабочая директория на этапе 07 содержит новые файлы и удаление `stage07_prompt.md`, которое отдельно проверить перед коммитом. Методология 1.0, ClickHouse 26.8.59.11, Windows PowerShell 5.1, Python .venv, `D:\\Nikita\\search-analytics`. Все 16 KPI этапа 06 сохраняются, добавлены 7 KPI M13–M15/M23–M26. M10/M16/M17 blocked, M27/M28 следующий этап. Сверка представленных CREATE VIEW и локальная проверка required schema прошли. Новые постоянные объекты БД не создавались.

### 13.1. Реализация и подтверждённые проверки

| Блок | Реализация и результат |
|---|---|
| 07.1 | M13, популяции, I(q), E; 8 синтетических наборов, 32 строки стадий; точные ключи, независимый SQL, reconciliation с 06 и production repeat PASS |
| 07.2 | M14; 7 наборов, 28 строк стадий; строгие цепочки, tie-only, независимый оконный контроль, resource guard и repeat PASS |
| 07.3 | Last-touch; 7 наборов, 137 синтетических строк действий без повторных прогонов; полный независимый построчный контроль, точные кандидаты/экстремумы, repeat PASS |
| 07.4 | M15 и M23–M26; 9 наборов, 36 стадий + 36 KPI; локальный SQLite, точные сессионные флаги, независимый контроль и repeat фиксированных входов PASS |
| 07.5 | First-touch, Last-touch 30/60m, Relaxed; 50 комбинаций синтетики, четыре альтернативы на полном снимке, baseline reconciliation и repeat PASS |
| 07.6 | Динамика всех моделей, 11 синтетических наборов; daily/weekly/snapshot и сверка популяций с 06, repeat PASS |
| 07.7 | Boundary основной модели, 60 синтетических комбинаций; все пять сценариев, независимый контроль и сверка с 06, compact repeat PASS |
| 07.8 | Финальная сборка, self-test/negative, manifest chain, snapshot/models/coverage, dynamics, boundary, local report PASS |

Не суммировать эти числа как количество независимых тест-кейсов: они описывают разные единицы проверки. PASS – вычислительная согласованность, не доказательство продуктовых гипотез.

### 13.2. Методология и физический алгоритм

M13: совместное наличие признаков в H; M14: одна строгая цепочка q<a<p без SKU; M15: один session ID, SKU и выбранный query key для add/purchase, строгий порядок. N1 и N2 не зависят от валидности времени; N2 M15 использует непустое I(q) у q∈K, не только E. Исключается конкретное невалидное по времени событие, а не сессия целиком. Known empty – все списки явно пусты; unknown – нет positive и есть missing/invalid. Positive имеет приоритет. Не считать unknown отказом. Наблюдаемый клик привязан к запросу, время клика неизвестно.

M23/M24/M25/M26: attributed P / P; B с attributed P / B; distinct E с attributed P / E; attributed A / A. В E входят запросы с известными обоими списками и валидным временем в H, в том числе без клика. Статусы attributed/ambiguous_query_tie/no_eligible_query; A/P независимо, одна связь максимум на техническое действие в модели, совпадающий payload сохраняется. SKU валидируется HEX64 с сохранением регистра, каталог не обязателен. Last-touch: максимальное строго предшествующее время q, при нескольких ключах на экстремуме NULL; одинаковое время с действием не отменяет более раннего кандидата. First-touch – минимум; 30/60 min включительно; Relaxed – валидные clicked SKU, собственная популяция Q_H∩Kc с валидным временем. Fixed E – диагностический показатель при исходном E, не повторная атрибуция. Модели не суммировать.

Физически: M13 – UNION ALL предварительных агрегатов; M14 – ранний допустимый add и поздний purchase, независимый оконный контроль; атрибуция – уникальные query–SKU, временные группы и окна с точным tie_count, независимый Python binary search по сессии/SKU; M15 – локальная SQLite и независимый проход событий. Без прямого many-to-many JOIN двух фактов. Dynamics использует проверенные полные связи, UTC day/week (понедельник), unknown: session cohort при любом невалидном времени сессии, M23/M26 action time, M25 query time. M13–M15 и M24 session cohort. Boundary 1ч/24ч глобально и per-log включительно, исключение целых сессий; session-local связи сохраняются, что эквивалентно пересчёту после исключения. Основная модель для boundary, без полного декартова произведения альтернатив.

Диагностики равных timestamps M14 и основной M15 не KPI; M15 fixed links (допущение a=p) и inclusive Last-touch (допущение q=a/p, tie без выбора) – технические сценарии, не верхняя граница истинной конверсии. Альтернативные inclusive-диагностики не реализованы; M15 dynamics содержит строгие цепочки, основные tie-диагностики в snapshot/boundary. Не делать причинные выводы; purchase-запись не заказ. Пороги знаменателей §7.3: 0 NULL, 1–29 не ранжировать, 30–99 предупреждение, 100+ предварительно; строки сохранять.

### 13.3. Файлы и локальная воспроизводимость

SQL `sql/metrics/funnels/00_exact_keys.sql`…`16_session_time_input.sql`, подэтапные инструкции и итоговый индекс `STAGE_07.md`; runner `scripts/run_funnel_071_*`…`run_funnel_075_*`, `run_funnel_076.py`, `run_funnel_077.py`, `finalize_funnel_078.py`; fixtures `tests/fixtures/funnel_071_edges.json`…`funnel_075_edges.json`, исходные fixtures 05/06 неизменны. Новый безопасный отчёт `reports/funnel_analysis.md` и контракт `docs/funnel_output_schema.md`. Не переписывать хешированные файлы при передаче этапа.

Подтверждённые локальные каталоги (только пути, не содержимое):

| Блок | Каталог под `data/metrics/` |
|---|---|
| 06 | `final_20261213_191259` |
| 07.1 | `funnel_071_20261213T193756Z_8732e41e` |
| 07.2 | `funnel_072_20261213T200929Z_39f2b0e9` |
| 07.3 | `funnel_073_20261213T202349Z_b33877af` |
| 07.4 | `funnel_074_20261213T204403Z_14239167` |
| 07.5 | `funnel_075_20261213T211746Z_76b41460` |
| 07.6 | `funnel_076_20261213T230905Z_2d493a26` |
| 07.7 | `funnel_077_20261214T001145Z_4fc19d4f` |
| 07.8 | `funnel_final_20261214T003050Z_46979687` |

Финал: funnel_snapshot.tsv (28 стадий), attribution_snapshot.tsv (25 KPI/диагностических строк), динамика, coverage, model/boundary comparisons, compact components, performance.tsv, source_metadata.tsv, manifest.json, `funnel_analysis.local.md`. `action_artifact_index.json` содержит ссылки на 5 проверенных JSONL, не копирует их; старые run directories сохранять. Для этапа 08 пригодны 073 `attribution_control_stream.jsonl` (q/A/P), 074 `session_input.jsonl`, 076 `session_time_input.jsonl`. Реальные агрегаты, IDs, manifests, отчёт local и данные не передавать в чат/Git/облако. Письменное разрешение Coveo на публикацию реальных результатов отсутствует.

07.1–07.6: тяжёлые SQL с 1 потоком, 3 ГиБ/300 s, external sort/group 512 МиБ; последовательный запуск. 07.7 переиспользует проверенный снимок, не сканирует факты повторно; 5 сценариев через bitmask, профилируемые фазы 259,94 s; основная агрегация 221,29 s wall и 218,94 s Python CPU. Bottleneck – локальная CPU-обработка на этом шаге; сравнимых полных замеров прежних шагов, peak RSS и query-log статистики нет. 07.7 compact repeat не полный повтор прохода. 07.8 только проверяет сохранённые результаты, без обращения к БД и новой построчной проверки; хеширует используемые файлы однократно, контролирует size/mtime. Версии источников не полный fingerprint БД. При изменении raw повторить DQ/staging и зависимые расчёты; при неизменном подтверждённом снимке не повторять тяжёлые шаги без необходимости.

### 13.4. Передача на этап 08

Категорийный matched CTR M27 и query-attributed purchase conversion M28; аналоги по price bucket, разрезы размера выдачи и числа запросов согласно §7.1, membership по query–segment с точным distinct, раздельные unknown/отсутствие каталога, не суммировать пересечения. Переиспользовать проверенную атрибуцию полного снимка; не переназначать связи после фильтра. Синтетические эталоны category_l1/price_bucket/size/histogram из существующего JSON, новые edge cases, независимые проверки. План и список материалов в `stage08_prompt.md`. Профилировать wall/CPU, при тяжёлых SQL проверить 1/2/4 потока на сопоставимом запросе при прежнем лимите памяти, не увеличивать лимиты вслепую. Дополнительное подтверждение production не требуется после PASS синтетики (пользователь разрешил продолжать локальные расчёты на 07; для 08 следовать указаниям пользователя). Реальные агрегаты остаются локально. Статистика 09, витрины 10, BI 11. Коммит 07 зафиксировать после фактического git log/status, не придумывать hash.
'''


def update(text):
    marker = '## 13. Этап 07: воронки и SKU-атрибуция'
    if marker in text:
        if SECTION.strip() not in text.replace("\r\n", "\n") or HEADER not in text:
            raise ValueError('existing_stage07_section_differs')
        return text
    if '## 12. Этап 06:' not in text or '\n## 1. ' not in text:
        raise ValueError('unexpected_context_structure')
    lines = text.splitlines(keepends=True)
    matches = [i for i, line in enumerate(lines[:12]) if line.startswith('Актуальная редакция:')]
    if len(matches) != 1 or any(line.startswith('## 13.') for line in lines):
        raise ValueError('unexpected_context_header_or_section')
    idx = matches[0]
    ending = '\r\n' if lines[idx].endswith('\r\n') else '\n'
    lines[idx] = HEADER + ending
    return ''.join(lines).rstrip('\r\n') + ending * 2 + SECTION.replace('\n', ending)


def main():
    if subprocess.check_output(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT, text=True).strip() != '6cc498d':
        raise ValueError('unexpected_head')
    if subprocess.check_output(['git', 'ls-files', '--', 'data/metrics/'], cwd=ROOT).strip():
        raise ValueError('tracked_local_data')
    manifest = json.loads((FINAL / 'manifest.json').read_text(encoding='utf-8-sig'))
    if manifest.get('checks') != 'PASS' or manifest.get('methodology_version') != '1.0':
        raise ValueError('final_manifest_not_pass')
    raw = CONTEXT.read_bytes()
    bom = raw.startswith(b'\xef\xbb\xbf')
    text = raw.decode('utf-8-sig')
    new = update(text)
    if new != text:
        temp = CONTEXT.with_name('PROJECT_CONTEXT.md.stage07.tmp')
        if temp.exists():
            raise ValueError('unexpected_temp_file')
        temp.write_bytes((b'\xef\xbb\xbf' if bom else b'') + new.encode('utf-8'))
        temp.replace(CONTEXT)
    print('stage07_context_update: PASS (history retained; commit pending)')

if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('stage07_context_update: FAIL (' + type(exc).__name__ + ')', file=sys.stderr)
        sys.exit(1)
