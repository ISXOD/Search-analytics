# Stage 08 | Схема выходов сегментации

Методология 1.0. Контракты по фактическому коду 08.1–08.7, дополняют metrics_output_schema.md и funnel_output_schema.md. Все файлы результата локальны, не готовые BI-витрины. TSV UTF-8, TAB, header, NULL = буквальная строка `\N` (один обратный слеш). JSON/JSONL UTF-8, JSON null. Не подменять NULL нулём. Типы логические. Числовые ключи price_bucket в TSV сериализуются текстом.

## Ключи и сегменты

Общий KPI grain `(record_id, model_id, scope, date_basis, period_start, segment_type, segment_status, segment_key)`; для funnel дополнительно stage. NULL отдельное значение ключа. `period_end` однозначен по scope/start, исключительно. `scope`: snapshot/day/week; `date_basis`: full_query_snapshot/full_session_snapshot/query_timestamp/session_cohort_start. Не смешивать основы. `model_id`: not_applicable, last_touch; для воронок также cooccurrence (M13), sequential (M14). M27/M28 с segment_type=price_bucket означают ценовые аналоги, не категорийные KPI. Не вводить новые ID. `methodology_version=1.0`.

`segment_type`: category_l1, category_l2, category_path, price_bucket, result_size, search_count, session_type. Категории и цены overlapping, остальные разрезы disjoint внутри каждого типа. Категория = точный код/префикс, price=0..10, size=0/1-5/6-20/21-50/51+, count=0/1/2-3/4-5/6-10/11+, session_type=H/N/search_only. `segment_status=present` для известных значений, неизвестные различаются статусом и NULL key; словарь 081c авторитетен для точных строк статусов. Не использовать placeholder как настоящий код, не переносить числовой segment_id между run. Не суммировать разные типы разрезов или уровни категории. Scope day/week: UTC и понедельник; NULL время отдельно, календарь разреженный.

## Каталог и query membership

081b `catalog.jsonl`: один ряд на технический ключ каталога, валидный уникальный SKU, typed category/price, исходная цена для Decimal-контроля. `catalog_profile.json`: технические/качественные счётчики; `catalog.stderr.txt` и иные локальные диагностические файлы при наличии не публиковать. 081c `segment_dictionary.json`: массив объектов `segment_id`, `segment_type`, `segment_status`, `segment_key`; IDs run-local. `query_membership.jsonl`: одна строка на valid-ID query key `(query_source_file_version,query_source_row_number)`, отсортирована по session ID затем technical key.

| Поля | Тип / смысл |
|---|---|
| query_source_file_version, query_source_row_number, session_id_hash | HEX64, UInt64, HEX64; exact case |
| event_epoch_ms, timestamp_valid | nullable Int64, флаг |
| in_h, in_k, in_e | 0/1, принадлежность к популяции |
| clicked_skus_status, product_skus_status | present/explicit_empty/missing/invalid |
| result_size, result_unique_size, click_entries, unique_clicked_skus | nullable UInt, NULL для неизвестных списков |
| has_outside_click | nullable 0/1, NULL вне K |
| session_query_count | UInt, по полной сессии |
| result, click, matched_click, purchase | массивы отсортированных distinct segment_id |

Exploded membership grain `(query key, membership_kind, segment_id)` эквивалентен `(query key, membership_kind, segment_type, segment_status, segment_key)` после lookup словаря. `result`/`click` до фильтров K/E; matched_click по I(q); purchase по сохранённой основной модели. Purchase subset matched_click subset result. Не считать разные membership kinds независимыми наблюдениями. `distribution_profile.json`: population, query_components, result_size_segments, result_size_exact, session_count_histogram, session_count_segments, result_membership_counts, membership_counts, quality. Дополнительная unique-length диагностика в 083. Unknown length не 0.

## KPI snapshot/dynamics

082 category_price_snapshot.tsv; 083 result_size_snapshot.tsv; 084 session_snapshot.tsv; 085 query_dynamics.tsv и session_dynamics.tsv. Общие колонки в физическом порядке:

| Поля | Тип / смысл |
|---|---|
| record_id, model_id, scope, date_basis, period_start, period_end | String/nullable Date, ключи выше |
| segment_type, segment_status, segment_key | String, String, nullable String/UInt |
| numerator, denominator | nullable UInt64, точные компоненты; NULL для M08 |
| value | nullable Float64; проценты, среднее, или п.п. M08 |
| unit | percent, entries_per_query, queries_per_session, percentage_points |
| population_denominator | nullable UInt64; знаменатель KPI по всей соответствующей популяции и периоду |
| coverage_percent | nullable Float64; 100*d/population_denominator |
| denominator_status | empty (0), do_not_rank (1–29), small_warning (30–99), preliminary (100+) |
| methodology_version | String |
| m08_search_numerator, m08_search_denominator, m08_nonsearch_numerator, m08_nonsearch_denominator | nullable UInt64, только session KPI; M08 рассчитывается из 4 компонентов |

M08 без единого n/d/coverage, статус по меньшему d. В 08.4/05 для данных разрезов M08 всегда NULL. При d=0 rate NULL, при d>0 и n=0 rate 0. Средние могут превышать 100. Coverage snapshot относительно всего снимка, dynamics относительно того же периода; для M27/M28 = d/|K| или d/|E|, overlapping coverage не доля взаимоисключающего трафика. 083 56 строк (8×7), 084 81 KPI (9×9) — структура, не реальные компоненты.

## Воронка

084 session_funnel_snapshot.tsv; 085 session_funnel_dynamics.tsv. Общий ключ плюс stage (1..4); `sessions_count`, `cumulative_denominator` N1, `step_denominator` N(i−1) (N1 для стадии 1), `cumulative_rate`, `step_rate`, `loss_count`, `loss_rate` (loss NULL для стадии 1), `d_h_known_empty`, `d_h_unknown`, `known_empty_rate`, `unknown_rate`, `population_denominator` (H), `coverage_percent` (N1/H), `cumulative_denominator_status`, `step_denominator_status`, `methodology_version`. Компоненты UInt64, rates nullable Float64 %. Повторённые диагностические поля не суммировать по стадиям. 084 108 строк = 3×4×9. Основная M15, не альтернативные модели. Time of click unknown.

084 `session_components.json`: primitive_fields, groups, search_count_histogram, global_components. `session_cohort_components.json`: primitive_fields и rows (segment_type,segment_key,cohort_epoch_day nullable int,components ordered vector). Декодировать в порядке primitive_fields, не жёстко по индексам. Эти внутренние sufficient statistics не содержат индивидуальных сессионных вкладов для bootstrap. 082 `category_price_control.json`, 083 `result_size_control.json`: технические компоненты сверок. 085 `selection.json`: выбранные категории и правило; snapshot включает все, weekly L1 только top-5; price все, L2/path без динамики. Query-size/day-week, session/day-week.

## Opportunity и локальный отчёт

086 `opportunity_snapshot.tsv`: ключ `(record_id,model_id,scope,date_basis,period_start,segment_type,segment_status,segment_key,stage)`; stage=4 только M15. `numerator,denominator,value_percent,population_denominator,coverage_percent,denominator_status`; `reference_rule,reference_peer_count,reference_numerator,reference_denominator,reference_percent`; компоненты reference NULL для медианы. `gap_pp` = reference − observed, `opportunity_count` = d*max(0,gap_pp/100), `rank_within_group` nullable UInt, `weekly_comparable`, `weekly_below_reference`, `weekly_comparable_denominator`, `weekly_comparable_coverage_percent`, `weekly_status`, `shortlist_family`, `methodology_version`. Exact Fraction при расчёте, Float64 при сериализации rates/opp. `weekly_reference.tsv`: тот же ключ с week/period_start, компоненты, reference поля, gap_pp, `eligible_for_weekly_screen` bool, methodology_version; нет rank/opp/shortlist. NULL период не evidence. `shortlist.json`: объект с `candidates` (массив до трёх записей, может быть пустым), `rule` (строка) и `limitations` (массив строк). Поля и типы сверять с конкретным reader 086/087. Ориентиры и selection описаны в METRICS_086.md. Не использовать opp как uplift или доход. 087 `segmentation.local.md`, `segmentation.local.html` (offline): полный локальный аналитический отчёт с графиками и условными гипотезами по shortlist. Для plots выбран top-10 present по M27 denominator каждого уровня + shortlist + diagnostics; все ценовые группы. Полные категории в 082.

## Provenance

Каждый production run имеет `source_metadata.tsv` и `manifest.json`: methodology_version, checks=PASS, created_utc, inputs_sha256, outputs_sha256 и при наличии code_sha256/performance/note. Разные runners хранят хеши кода в code_sha256 либо inputs_sha256; проверять фактическую схему. Paths от root, hashes SHA256, outputs по имени файла, manifest не хеширует себя. PASS без хеш-проверки недостаточен. 081b дополнительно проверяет current source versions/counts и raw/staging catalog; остальные frozen snapshot, не live DB fingerprint. Не переписывать старые run directories и хешированный код, не коммитить manifest или реальные файлы. Подробные контракты в подэтапных инструкциях `sql/metrics/segmentation/`.
