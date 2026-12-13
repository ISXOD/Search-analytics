# Stage 06 | Base metrics

Методология 1.0: `docs/metrics_spec.md`. Реализация на ClickHouse 26.8.59.11, Windows PowerShell 5.1, Python 3.13 (.venv, standard library). Источники `analytics.stg_browsing`, `analytics.stg_search`; метаданные raw. Только локальные результаты. Не отправлять реальные показатели, строки, hashes исходных файлов, .env или credentials в Git/чат/облако.

## Файлы и зависимости

| Блок | SQL | Генерация / проверка |
|---|---|---|
| 06.1 | `00_session_population_preflight.sql`, `01_session_population.sql` | `tests/sql/metrics/01_session_population_synthetic.sql` |
| 06.2 | `02_session_level.sql`, `02_control_browsing.sql`, `02_control_search.sql` | `render_session_metrics.py`, `check_session_metrics.py` |
| 06.3 | `03_query_level.sql`, `03_control_query.sql` | `render_query_metrics.py`, `check_query_metrics.py` |
| 06.4 | `04_terminal_search.sql`, `04_control_terminal.sql` | `render_terminal_metrics.py`, `check_terminal_metrics.py` |
| 06.5 | `05_session_dynamics.sql`, `05_query_dynamics.sql` | `render_dynamics_metrics.py`, `check_dynamics_metrics.py` |
| 06.6 | `06_boundary_sensitivity.sql` | `render_boundary_metrics.py`, `check_boundary_metrics.py` |
| 06.7–8 | `07_source_metadata.sql` | `finalize_base_metrics.py` |

Python-файлы находятся в `scripts/`, fixtures в `tests/fixtures/metrics_synthetic_fixture.json` и `metrics_expected_results.json`. Шаблоны с маркерами подстановки не запускаются напрямую. Рендереры динамики/границ используют предыдущие модули. Валидатор границ и сборщик используют валидатор динамики. Единственный созданный постоянный объект этапа: `analytics.int_session_population` (VIEW), остальные расчёты read-only. Более богатые сессионные агрегаты строятся независимо через UNION ALL + GROUP BY.

## Запуск

Выполнять из корня репозитория. До реального запуска проверить `docker compose ps`, `docker stats --no-stream search-analytics-db`, `docker compose exec -T clickhouse df -h /var/lib/clickhouse`, `git check-ignore data/metrics/results.txt`. Не запускать тяжёлые запросы параллельно; при OOM/timeout остановиться и диагностировать. Не выводить production TSV на экран. Команды PowerShell вводить по одной.

```powershell
function Invoke-MetricsSql { param([string]$Path) Get-Content -Raw -Encoding UTF8 $Path | docker compose exec -T clickhouse sh -c 'exec clickhouse-client --user=analyst --database=analytics --password=\"$CLICKHOUSE_PASSWORD\" --multiquery --format=TabSeparatedWithNames --max_threads=2 --max_memory_usage=3221225472 --max_execution_time=300'; if ($LASTEXITCODE -ne 0) { throw "SQL execution failed: $Path" } }
$run = Get-Date -Format "yyyyMMdd_HHmmss"
```

Синтетика (перед повторным production):

```powershell
Invoke-MetricsSql "tests/sql/metrics/01_session_population_synthetic.sql"
.\.venv\Scripts\python.exe scripts/render_session_metrics.py --mode synthetic --output "data/metrics/session_metrics_synthetic_$run.sql"
Invoke-MetricsSql "data/metrics/session_metrics_synthetic_$run.sql"
.\.venv\Scripts\python.exe scripts/render_query_metrics.py --mode synthetic --output "data/metrics/query_metrics_synthetic_$run.sql"
Invoke-MetricsSql "data/metrics/query_metrics_synthetic_$run.sql"
Invoke-MetricsSql "data/metrics/query_metrics_synthetic_${run}_negative.sql"
.\.venv\Scripts\python.exe scripts/render_terminal_metrics.py --mode synthetic --output "data/metrics/terminal_metrics_synthetic_$run.sql"
Invoke-MetricsSql "data/metrics/terminal_metrics_synthetic_$run.sql"
.\.venv\Scripts\python.exe scripts/render_dynamics_metrics.py --mode synthetic --kind session --output "data/metrics/session_dynamics_synthetic_$run.sql"
Invoke-MetricsSql "data/metrics/session_dynamics_synthetic_$run.sql"
.\.venv\Scripts\python.exe scripts/render_dynamics_metrics.py --mode synthetic --kind query --output "data/metrics/query_dynamics_synthetic_$run.sql"
Invoke-MetricsSql "data/metrics/query_dynamics_synthetic_$run.sql"
.\.venv\Scripts\python.exe scripts/render_boundary_metrics.py --mode synthetic --output "data/metrics/boundary_metrics_synthetic_$run.sql"
Invoke-MetricsSql "data/metrics/boundary_metrics_synthetic_$run.sql"
```

Негативный тест должен завершиться Code 395 `Inconsistent staging array status or comparison flag`; остальные сценарии должны вернуть `all_checks_pass=1`. Проверено 3081 строк эталонов в блоках 06.2–06.6 (не число отдельных сценариев; 06.1 и негативный тест учитываются отдельно).

Preflight 06.1: использовать локально исправленный вариант проверки ключей через точную группировку по `(source_file_version, source_row_number)` отдельно для каждого лога (исходный `uniqExact(tuple(...))` вызвал OOM при 3 ГиБ). Настройки: `max_threads=1`, `optimize_aggregation_in_order=1`, `max_bytes_before_external_group_by=536870912`. Проверить непустоту, уникальность ключей и исключаемые ID. В 01 и synthetic явные алиасы `u.session_id_hash AS session_id_hash`, `u.session_alias AS session_alias` (где применимо) устраняют Code 47. При необходимости повторного создания VIEW согласовать DDL отдельно. Для 06.1 использовались настройки `max_threads=1`, `max_bytes_before_external_group_by=536870912`, `max_bytes_before_external_sort=536870912`, `join_algorithm='grace_hash'`, `max_bytes_in_join=268435456`. При проверке VIEW ожидаются `impossible_state_sessions=0`, `unique_session_id_check=1`, `set_identity_check=1`, обе `reconciliation_pass=1`. Не публиковать остальные колонки.

## Production (после успешной синтетики и разрешения)

В свежем запуске создайте отдельные директории; ранее проверенные не перезаписывать. Зафиксируйте метаданные источника до и после нового запуска и сравните локально. Пример команд для воспроизведения; исторические прогоны уже завершены, повтор не требуется.

```powershell
$run = Get-Date -Format "yyyyMMdd_HHmmss"
$sessionDir = "data/metrics/session_$run"
$queryDir = "data/metrics/query_$run"
$terminalDir = "data/metrics/terminal_$run"
$dynamicsDir = "data/metrics/dynamics_$run"
$boundaryDir = "data/metrics/boundary_$run"
New-Item -ItemType Directory -Path $sessionDir,$queryDir,$terminalDir,$dynamicsDir,$boundaryDir
Invoke-MetricsSql "sql/metrics/07_source_metadata.sql" | Set-Content -Encoding UTF8 "data/metrics/source_before_$run.tsv"
.\.venv\Scripts\python.exe scripts/render_session_metrics.py --mode production --output "$sessionDir/session_metrics.sql"
Invoke-MetricsSql "$sessionDir/session_metrics.sql" | Set-Content -Encoding UTF8 "$sessionDir/session_metrics.tsv"
Invoke-MetricsSql "sql/metrics/02_control_browsing.sql" | Set-Content -Encoding UTF8 "$sessionDir/control_browsing.tsv"
Invoke-MetricsSql "sql/metrics/02_control_search.sql" | Set-Content -Encoding UTF8 "$sessionDir/control_search.tsv"
.\.venv\Scripts\python.exe scripts/check_session_metrics.py --results "$sessionDir/session_metrics.tsv" --browsing "$sessionDir/control_browsing.tsv" --search "$sessionDir/control_search.tsv"
.\.venv\Scripts\python.exe scripts/render_query_metrics.py --mode production --output "$queryDir/query_metrics.sql"
Invoke-MetricsSql "$queryDir/query_metrics.sql" | Set-Content -Encoding UTF8 "$queryDir/query_metrics.tsv"
Invoke-MetricsSql "sql/metrics/03_control_query.sql" | Set-Content -Encoding UTF8 "$queryDir/control_query.tsv"
.\.venv\Scripts\python.exe scripts/check_query_metrics.py --results "$queryDir/query_metrics.tsv" --control "$queryDir/control_query.tsv" --session-results "$sessionDir/session_metrics.tsv"
.\.venv\Scripts\python.exe scripts/render_terminal_metrics.py --mode production --output "$terminalDir/terminal_metrics.sql"
Invoke-MetricsSql "$terminalDir/terminal_metrics.sql" | Set-Content -Encoding UTF8 "$terminalDir/terminal_metrics.tsv"
Invoke-MetricsSql "sql/metrics/04_control_terminal.sql" | Set-Content -Encoding UTF8 "$terminalDir/control_terminal.tsv"
.\.venv\Scripts\python.exe scripts/check_terminal_metrics.py --results "$terminalDir/terminal_metrics.tsv" --control "$terminalDir/control_terminal.tsv" --session-results "$sessionDir/session_metrics.tsv" --query-results "$queryDir/query_metrics.tsv"
.\.venv\Scripts\python.exe scripts/render_dynamics_metrics.py --mode production --kind session --output "$dynamicsDir/session_dynamics.sql"
.\.venv\Scripts\python.exe scripts/render_dynamics_metrics.py --mode production --kind query --output "$dynamicsDir/query_dynamics.sql"
Invoke-MetricsSql "$dynamicsDir/session_dynamics.sql" | Set-Content -Encoding UTF8 "$dynamicsDir/session_dynamics.tsv"
Invoke-MetricsSql "$dynamicsDir/query_dynamics.sql" | Set-Content -Encoding UTF8 "$dynamicsDir/query_dynamics.tsv"
.\.venv\Scripts\python.exe scripts/check_dynamics_metrics.py --session-dynamics "$dynamicsDir/session_dynamics.tsv" --query-dynamics "$dynamicsDir/query_dynamics.tsv" --session-results "$sessionDir/session_metrics.tsv" --query-results "$queryDir/query_metrics.tsv" --terminal-results "$terminalDir/terminal_metrics.tsv"
.\.venv\Scripts\python.exe scripts/render_boundary_metrics.py --mode production --output "$boundaryDir/boundary_metrics.sql"
Invoke-MetricsSql "$boundaryDir/boundary_metrics.sql" | Set-Content -Encoding UTF8 "$boundaryDir/boundary_metrics.tsv"
.\.venv\Scripts\python.exe scripts/check_boundary_metrics.py --results "$boundaryDir/boundary_metrics.tsv" --session-results "$sessionDir/session_metrics.tsv" --query-results "$queryDir/query_metrics.tsv" --terminal-results "$terminalDir/terminal_metrics.tsv" --comparison "$boundaryDir/boundary_comparison.tsv"
Invoke-MetricsSql "sql/metrics/07_source_metadata.sql" | Set-Content -Encoding UTF8 "data/metrics/source_after_$run.tsv"
(Get-FileHash "data/metrics/source_before_$run.tsv").Hash -eq (Get-FileHash "data/metrics/source_after_$run.tsv").Hash
.\.venv\Scripts\python.exe scripts/finalize_base_metrics.py --session-dir "$sessionDir" --query-dir "$queryDir" --terminal-dir "$terminalDir" --dynamics-dir "$dynamicsDir" --boundary-dir "$boundaryDir" --source-metadata "data/metrics/source_after_$run.tsv" --output "data/metrics/final_$run"
```

Между командами проверять успешное завершение, для Python `$LASTEXITCODE -eq 0`; остановиться при FAIL или несовпадении metadata. Сравнение metadata подтверждает совпадение зафиксированных версий файлов, не полный fingerprint состояния БД. Лимиты: 3 ГиБ, 300 секунд на запрос; основные шаблоны 1 поток, внешняя агрегация/сортировка 512 МиБ. Исторические read_rows/read_bytes/peak memory не записаны. Сборщик повторно выполняет проверки сохранённых результатов, а не production SQL. Итоговый формат: `docs/metrics_output_schema.md`.
