# Stage 06 | Схема результатов базовых метрик

Методология `1.0`, определения в `metrics_spec.md`. Файлы TSV локальные, не являются BI-витриной. Кодировка UTF-8 (промежуточные PowerShell TSV могут содержать BOM), разделитель TAB, заголовок, NULL = буквальная строка `\N`. Не превращать NULL в 0. Типы ниже логические, TSV хранит текстовые представления.

## Общая схема snapshot.tsv / dynamics.tsv / boundary.tsv

Гранулярность: одна строка на показатель, scope, date_basis и period_start. Составной ключ `(scope, date_basis, period_start, record_id)`; NULL в периоде является отдельным значением ключа. `period_end` однозначно следует из scope/start. Источник всех полей: SQL-шаблоны `02_session_level`, `03_query_level`, `04_terminal_search`, `05_session_dynamics`, `05_query_dynamics`, `06_boundary_sensitivity`; сборщик объединяет и удаляет только идентичные дубли по ключу.

| Колонка | Тип / nullable | Смысл / допустимые значения | Источник |
|---|---|---|---|
| record_id | String, нет | Mxx метрика, D_... диагностика | идентификатор в SQL tuple |
| record_type | String, нет | metric / diagnostic | по ID |
| scope | String, нет | snapshot, day, week, baseline, exclude_1h, exclude_24h, exclude_log_1h, exclude_log_24h | вид агрегации/сценария |
| date_basis | String, нет | full_session_snapshot, full_query_snapshot, session_cohort_start, query_timestamp, full_snapshot_boundary_sensitivity | временная основа SQL |
| period_start | Date, да | UTC начало включительно; NULL для snapshot, boundary и unknown | дата когорты/запроса |
| period_end | Date, да | UTC конец исключительно; +1/+7 дней; NULL при NULL start | scope/start |
| numerator | UInt64, да | точный счётчик наблюдений/элементов; NULL для M08 | агрегаты b/q |
| denominator | UInt64, да | точная популяция; NULL у count и M08, 0 для пустой популяции доли | агрегаты b/q |
| value | Float64, да | n для count; n/d ×100 для percent; n/d для средних; M08 разница двух CR в п.п.; NULL при нулевом знаменателе | компоненты |
| unit | String, нет | sessions, queries, rows, percent, queries_per_session, entries_per_query, percentage_points | методология / SQL |
| methodology_version | String, нет | 1.0 | константа |
| m08_search_numerator | UInt64, да | BP∩H, только для M08 | сессии browsing/search |
| m08_search_denominator | UInt64, да | H, только для M08 | сессии browsing/search |
| m08_nonsearch_numerator | UInt64, да | BP∩N, только для M08 | browsing-only |
| m08_nonsearch_denominator | UInt64, да | N, только для M08 | browsing-only |

`entries_per_query` используется и для M19, где речь об уникальных SKU, не о числе физических кликов. M08: оба основных поля n/d NULL, четыре компонента ненуллабельны даже при нулевых знаменателях; значение NULL, если хотя бы один знаменатель 0. Счётчики не округлять. Значения процентов 0..100; M08 от -100 до 100 при определённых компонентах; средние не ограничены 100. Источник b/q = staging. Точная формула каждого Mxx в `metrics_spec.md`; диагностики задаются SQL и валидаторами.

| Файл | Состав |
|---|---|
| snapshot.tsv | 16 KPI, диагностики с двух основ; D_Q сохранён в обеих основах намеренно, не суммировать |
| dynamics.tsv | дневные/недельные сессионные и query-level когорты; unknown отдельно для каждого scope, пустые календарные периоды не достраиваются |
| boundary.tsv | пять сценариев по 50 строк, 16 KPI и 34 диагностики; valid-ID популяции; D_INVALID_SESSION_ID_ROWS остаётся в query snapshot/dynamics, не в сценариях |

Временные основы не взаимозаменяемы: session_cohort_start = минимум по полной сессии, при любом невалидном времени unknown; query_timestamp = собственное время запроса. Неделя с понедельника UTC. Реальная календарная шкала сдвинута поставщиком. Складывать только непересекающиеся компоненты одной основы. Недельные проценты пересчитывать по суммам, M08 по четырём компонентам. Не суммировать сценарии.

## boundary_comparison.tsv

Гранулярность: scope × record_id (только KPI). Источник: `check_boundary_metrics.py`, сравнение каждого сценария с baseline. 5 × 16 = 80 строк по схеме, включая baseline. 

| Колонка | Тип / nullable | Значение |
|---|---|---|
| scope | String, нет | сценарий из boundary.tsv |
| record_id | String, нет | ID базовой метрики |
| unit | String, нет | исходная единица |
| baseline_value | Float64, да | baseline из компонентов |
| scenario_value | Float64, да | значение сценария |
| delta | Float64, да | scenario_value − baseline_value; NULL если любой компонент NULL |
| delta_unit | String, нет | percentage_points для percent, иначе исходная единица |
| excluded_sessions | UInt64, нет | U baseline − U scenario |
| excluded_queries | UInt64, нет | Q baseline − Q scenario |
| excluded_session_percent | Float64, да | 100 × excluded_sessions / U baseline; NULL при 0 |
| excluded_query_percent | Float64, да | 100 × excluded_queries / Q baseline; NULL при 0 |

Поля исключённой популяции повторяются для каждого KPI сценария; не суммировать их по KPI.

## Метаданные

`source_metadata.tsv`: `clickhouse_version` (String), `source` (String: browsing/search/products), `source_file_version` (String, HEX64); nullable нет. Один ряд на пару source/version в текущем raw. SQL `07_source_metadata.sql`, зафиксировано на момент сборки, не доказательство неизменности всех исторических запусков.

`manifest.json`: `created_utc` (ISO 8601), `methodology_version` (String), `source_metadata_note`, `execution_limits_note`, `checks` (String), `inputs_sha256`, `code_sha256`, `outputs_sha256` (объекты path/name → HEX64). Генерируется сборщиком из локальных файлов. Manifest не хеширует самого себя. Не публиковать manifest с реальными входами. Хеш кода соответствует состоянию при сборке, не последующему редактированию.
