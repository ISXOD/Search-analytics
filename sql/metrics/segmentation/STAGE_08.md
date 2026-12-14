# Stage 08 | Индекс и воспроизводимость

Методология 1.0, технические прогоны 14.12.2026 PASS по пользовательским логам. Windows PowerShell 5.1, Python .venv stdlib. Выполнять из root, без облачных выгрузок, не перезаписывать хешированные файлы. Ни один новый постоянный объект БД не создаётся. Старый README.md и инструкции оставлены неизменными. Этот файл является актуальным индексом этапа, а не изменением исторических инструкций.

| Блок | Runner в scripts/ | Контракт в этой директории |
|---|---|---|
| 081a | run_segmentation_081_synthetic.py | README.md |
| 081b | run_segmentation_081_preflight.py | PREFLIGHT_081B.md |
| 081c | run_segmentation_081_membership.py | MEMBERSHIP_081C.md |
| 082 | run_segmentation_082.py | METRICS_082.md |
| 083 | run_segmentation_083.py | METRICS_083.md |
| 084 | run_segmentation_084.py | METRICS_084.md |
| 085 | run_segmentation_085.py | METRICS_085.md |
| 086 | run_segmentation_086.py | METRICS_086.md |
| 087 | run_segmentation_087.py | REPORT_087.md |

SQL 00_catalog_input.sql и 01_catalog_raw_control.sql только для каталога. Использованы исходные synthetic metrics fixtures и funnel edges, новые проверки реализованы в runners, существующие fixtures не изменены. 081a автономный; 081b требует один из флагов `--reference-only` (синтетика) или `--approve-production`; 081c–087 без `--approve-production` выполняют синтетику. Production 081b–087 требует соответствующего PASS и pinned paths. Для повторного запуска всего pipeline необходимо передать/обновить ссылки на **новые** подтверждённые runs последовательно; не подменять автоматически latest, не редактировать исторический хешированный код. Использовать отдельную версию/копию runner с явными аргументами при новой серии. Не повторять production просто для документации.

| Блок | Каталог под `data/metrics/` |
|---|---|
| 081b | `segmentation_081b_20261214T010020Z_d49cc516` |
| 081c | `segmentation_081c_20261214T010732Z_873a474d` |
| 082 | `segmentation_082_20261214T014638Z_d5a6bbf2` |
| 083 | `segmentation_083_20261214T015055Z_b7edecd3` |
| 084 | `segmentation_084_20261214T015944Z_4e640350` |
| 085 | `segmentation_085_20261214T020643Z_7b0ec50f` |
| 086 | `segmentation_086_20261214T021407Z_fc946c76` |
| 087 | `segmentation_087_20261214T022047Z_0c86a8db` |

081c получает `--preflight-run data/metrics/segmentation_081b_20261214T010020Z_d49cc516`; 082–084 получают `--membership-run data/metrics/segmentation_081c_20261214T010732Z_873a474d`. Для 085–087 текущие пути уже pinned в коде. 087 финальный локальный отчёт: `segmentation.local.md`, `segmentation.local.html`. Для актуального состояния используйте подтверждённые run, не запуск повторного расчёта. Контракты: `docs/segmentation_output_schema.md`, безопасный отчёт `reports/segmentation.md`.

Проверки 081b: только необходимые артефакты upstream; альтернативные links проверить на demand. 081c полный независимый membership + full repeat; 082/083 компактный independent pass; 084 независимые session flags и cohort rollup, не полный upstream repeat; 085 independent calendar query aggregation и session sufficient statistics; 086 exact Fraction peer refs/weekly screen; 087 rebuild compact shortlist и deterministic rendering. PASS означает вычислительную согласованность. Реальные отчёты не прочитаны в чате; статистика, чувствительность кандидатов и A/B-дизайн на 09.

Оптимизация: сначала сокращать повторные проходы и использовать сертифицированные компактные слои, затем benchmark тяжёлых фаз на одинаковом объёме. ClickHouse 1/2/4 (6 только при ресурсе), Python 1/2/4/6 (8 опционально), Windows spawn, батчи по полным сессиям, локальные счётчики/детерминированное слияние. Измерять wall, суммарный CPU workers, peak RSS (если доступно), throughput, disk I/O, memory/read_rows/read_bytes SQL, хеширование отдельно. Не обещать speedup до benchmark; лёгкие агрегации не распараллеливать автоматически. Не устанавливать библиотеки без согласования. Прогресс ~5–10 с в тяжёлых фазах, фазы профилировать отдельно. Не повышать memory limits вслепую. Синтетика и независимый контроль нового расчёта обязательны, без повторного полного upstream расчёта без причины.
