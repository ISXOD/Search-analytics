# Stage 09 | Статистика и дизайн A/B-теста

Python 3.13 stdlib, Windows PowerShell 5.1. Дополнительные runtime-зависимости не нужны. Jupyter опционален для интерактивного notebook; отдельный requirements не создаётся и существующий не перезаписывается без согласования.

Методология KPI 1.0 (`docs/metrics_spec.md`); протокол 0.1 (`docs/statistics_protocol.md`). Выходы: `docs/statistics_output_schema.md`. Итоговый статус: `STAGE_09.md`. Исторические статусы в хешированных отчётах сохраняются.

| Блок | Runner в `scripts/` | Контракт |
|---|---|---|
| 091a | `run_statistics_091a_synthetic.py` | `docs/statistics_protocol.md` |
| 091b | `run_statistics_091b.py` | `PREFLIGHT_091B.md` |
| 092a | `run_statistics_092a.py` | `CONTRIBUTIONS_092A.md` |
| 092b | `run_statistics_092b.py` | `BENCHMARK_092B.md` |
| 093 | `run_statistics_093.py` | `INFERENCE_093.md` |
| 094 | `run_statistics_094.py` | `SENSITIVITY_094.md` |
| 095 | `run_statistics_095.py` | `EXPERIMENT_095.md` |
| 096 | `run_statistics_096.py` | `REPORT_096.md` |
| 097 | `finalize_statistics_097.py` | `STAGE_09.md`, этот README |

Из корня репозитория: `python scripts/run_statistics_091a_synthetic.py`; 091b–096 без `--approve-production` выполняют синтетические проверки. Production выполнялся последовательными отдельными командами с `--approve-production`; каждый runner использует явно закреплённые пути предшественников. Для нового снимка заново согласовать paths, DQ, provenance и зависимые расчёты; нельзя автоматически подставлять latest, изменять хешированные runner или перезаписывать старые каталоги. На 097 не требуется повторять production. `python scripts/finalize_statistics_097.py` проверяет финализатор на искусственных входах. `--prepare-commit` дополнительно валидирует закреплённые локальные артефакты, актуализирует контекст и добавляет только безопасный allowlist в staging; не выполняет commit. Ожидает HEAD этапа 08 и пустой staging. Удаления предыдущих промтов остаются unstaged. При несовпадении входов остановиться, не исправлять manifest.

Все результаты находятся под игнорируемым `data/metrics/`. Отчёты `statistics.local.md/html`, `experiment_design.local.md` открывать локально. Не отправлять значения, peer keys, hashes, исходные данные, графики или manifests в чат/Git. `notebooks/hypothesis_testing.ipynb` работает на синтетике; outputs очищены. Визуальный просмотр локального HTML и выполнение Jupyter на машине пользователя отдельно не подтверждены.
