# Stage 07 | Схема выходов воронок и атрибуции

Методология 1.0. Дополнение к `docs/metrics_output_schema.md`, не замена форматов этапа 06. Детальные контракты: `sql/metrics/funnels/FINAL_078.md`, `DYNAMICS_076.md`, `BOUNDARY_077.md` и SQL/runner этапа 07. Все файлы результата локальны, не являются готовой BI-витриной. TSV UTF-8, TAB, заголовок, NULL = буквальная строка `\N`. JSONL: одна JSON-запись на строку, JSON null. Не округлять компоненты, не заменять NULL нулём.

## Ключи и общие поля

- Ключ метрики: `(record_id, model_id, scope, date_basis, period_start)`; ключ воронки дополнительно `stage`. NULL периода – самостоятельное значение ключа. `period_end` не включительно. `methodology_version=1.0`.
- `scope`: snapshot, day, week, baseline, exclude_1h, exclude_24h, exclude_log_1h, exclude_log_24h. `date_basis`: full_session_snapshot, full_action_snapshot, full_query_snapshot, session_cohort_start, action_timestamp, query_timestamp, full_snapshot_boundary_sensitivity. Не смешивать основы.
- `model_id`: cooccurrence (M13), sequential (M14), last_touch, first_touch, last_touch_30m, last_touch_60m, relaxed_last_touch (M15/M23–M26). D_M25_FIXED_E – диагностический показатель, не самостоятельный KPI.

## Воронка

| Поля | Логический тип / смысл |
|---|---|
| stage | UInt, 1..4 |
| sessions_count | UInt64, Ni |
| cumulative_denominator, step_denominator | UInt64, N1 и N(i−1); для N1 оба N1 |
| cumulative_rate, step_rate | Nullable(Float64), проценты из компонентов |
| loss_count, loss_rate | Nullable(UInt64), Nullable(Float64); для N1 NULL, остальные N(i−1)−Ni и rate(loss,N(i−1)) |
| d_h_known_empty, d_h_unknown | UInt64, классификация кликов на H |
| known_empty_rate, unknown_rate | Nullable(Float64), доли от H |
| d_* | Дополнительные точные счётчики популяций/качества, зависят от источника и модели; не суммировать повторённые по стадиям |
| d_tie_n3_only, d_tie_n4_only | Nullable(UInt64), диагностики потенциальных цепочек без соответствующей строгой цепочки |
| d_tie_inclusive_n4_only, d_tie_fixed_n4_only | Nullable(UInt64), диагностические варианты основной M15, не KPI |

Итоговый snapshot объединяет колонки исходных файлов, неприменимые поля NULL. Для альтернатив и M15 dynamics не все tie-поля доступны. M14 tie-only periodized. Не считать отсутствие диагностики нулём.

## KPI и coverage

`numerator`, `denominator`: UInt64; `value`: Nullable(Float64) в процентах, NULL если d=0; `unit=percent`. M23/M26 по записям, M24 по сессиям, M25 по уникальным query keys. Для action coverage три взаимоисключающих статуса, их компоненты суммируются до знаменателя соответствующего A/P. `model_coverage.tsv`: model_id × diagnostic, компоненты и baseline/delta_pp. `model_comparison.tsv`: model_id × record_id × stage (NULL для KPI), для воронки cumulative rate. Boundary comparison: scope × record_id × model_id × stage × rate_type, компоненты baseline/scenario и изменения в п.п.

## Атрибуция (JSONL)

Ключ `(action_source_file_version, action_source_row_number, model_id)`; факт browsing, одна строка на A/P × model. `action_type` add/purchase; `session_id_hash`, nullable `product_sku`, nullable `action_epoch_ms`; `model_id`, nullable `window_minutes`, `methodology_version`; `candidate_count`, `extreme_tie_count` (неотрицательные целые); `attribution_status` attributed/ambiguous_query_tie/no_eligible_query. Nullable `selected_query_source_file_version`, `selected_query_source_row_number`, `selected_query_epoch_ms` только при однозначном победителе. Флаги качества: invalid_action_time, invalid_action_sku, missing_action_sku, no_registered_search, has_unknown_lists, only_outside_result_clicks, has_equal_time_query, no_strict_predecessor; также equal_time_query_count, matching_query_count_any_time. Флаги могут пересекаться. Временное окно относится к времени q. Не соединять модели и не использовать inclusive diagnostic как официальный Last-touch.

## Файлы финальной сборки

| Файл | Содержание / гранулярность |
|---|---|
| funnel_snapshot.tsv | 28 стадий: M13/M14 и M15 для пяти моделей |
| attribution_snapshot.tsv | 25 строк: M23–M26 и D_M25_FIXED_E для пяти моделей |
| funnel_dynamics.tsv, attribution_dynamics.tsv | Ключ соответствующего snapshot + day/week и период; unknown явно, календарь разреженный |
| attribution_coverage_dynamics.tsv | Ключ KPI + status |
| session_population_dynamics.tsv | D_POP × период, десять базовых компонентов |
| model_comparison.tsv, model_coverage.tsv | Сравнения моделей и coverage |
| funnel_boundary.tsv, attribution_boundary.tsv | 5 сценариев; M13/M14/основная M15, M23–M26 основной модели |
| attribution_coverage_boundary.tsv | Ключ KPI + status |
| boundary_populations.tsv, boundary_comparison.tsv | Компоненты популяций/исключений и сравнений |
| boundary_components.json, model_diagnostics.json, m15_diagnostics.json | Компактные проверенные компоненты |
| action_artifact_index.json | Относительные пути и SHA256 пяти JSONL предыдущих запусков, без копирования |
| performance.tsv | Профиль 07.7: wall time и Python CPU |
| source_metadata.tsv, manifest.json | Локальная provenance и хеши |
| funnel_analysis.local.md | Реальные локальные результаты и условные гипотезы |

`attribution_control_stream.jsonl` из 07.3: одна запись valid-ID q или A/P; record_kind, технический ключ, session ID, timestamp_valid, event_epoch_ms, action/SKU, статусы и массивы выдачи/кликов, lists_comparable. `session_input.jsonl` из 07.4: компактный сессионный слой; `session_time_input.jsonl` из 07.6: границы обоих логов, cohort_ms, счётчики. Для сегментации переиспользовать эти артефакты только после проверки manifest и неизменности версии. Не удалять каталоги, на которые ссылается индекс. Сверка хешей на момент сборки не гарантирует неизменность текущей БД. Проверять реальные заголовки локально перед новыми обработчиками.
