# Search Analytics | Статистическая устойчивость

Методология KPI 1.0, статистический протокол 0.1. Образовательное исследование Coveo SIGIR eCommerce 2021. Реальные показатели, даты наблюдения, идентификаторы, категории, shortlist, manifests и графики не публикуются. Настоящий отчёт фиксирует методы и технический статус, а не эмпирические выводы.

## Исследовательский дизайн

Проверяем наблюдаемый разрыв reference−focal для M25 по размеру выдачи, M28 по L1/ценовым группам, M06 по числу поисков. До двух приоритетных сравнений, полный frozen family (все eligible сравнения этих четырёх разрезов, не все разрезы предыдущего EDA). H0: gap=0, H1: gap≠0, alpha=0.05. Пулы peers фиксированы, pooled leave-one-out для непересекающихся разрезов по единице KPI, unweighted median для overlapping memberships. Post-selection сохраняется; результаты exploratory. CI описывают модель повторяемости сессий, а не неопределённость точного счётчика снимка.

Cluster-robust delta method использует центрированные joint influence contributions и ковариацию. Сессия — кластер, не подтверждённый уникальный пользователь. Median reference: совместный session bootstrap с пересчётом всех ставок и медианы. Мультиномиальные частоты одинаковых векторов сохраняют распределение bootstrap. Для медианы p-value не планируется. Pooled p-values асимптотические, Holm по всему frozen family (недоступный p=1 внутри алгоритма, NULL в выходе). CI индивидуальные, не simultaneous. Guards по числу contributing/effective/event/failure clusters являются операционными, а не теоремами. Нулевой знаменатель, вырожденная дисперсия или нестабильность не заменяются нулевым эффектом.

## Технические проверки (по локальным логам пользователя)

| Этап | Подтверждённое состояние |
|---|---|
| 09.1a | Синтетический oracle, covariance, 1024 bootstrap-сравнения, Holm и negative guards PASS |
| 09.1b | Pinned manifests/code, schemas, snapshot/shortlist reconciliation, freeze PASS |
| 09.2a | Full session components и independent compact repeat PASS |
| 09.2b | Exact projection, benchmark 1/2/4/6, worker determinism PASS |
| 09.3 | Inference family, synthetic null/alternative, reconciliation PASS; exploratory only |
| 09.4 | Boundary и alternative link streams, global reconciliation PASS; descriptive only |
| 09.5 | Candidate screen, future experiment design, scenario power PASS; experiment_tested=false |
| 09.6 | Отчёт и notebook подготовлены; локальный report runner и визуальный просмотр ожидают подтверждения |

Статусы предыдущих запусков не означают наличия значимого результата, полного bootstrap или прохода candidate screen. Содержимое local results в чат не передавалось. 09.3: доступность CI, формальных тестов и итераций определяется по полям inference, не по runtime. 09.4: четыре boundary сценария и strict alternative attribution; Relaxed не рассчитан из-за иной eligibility и возможной связи вне выдачи. Без model×boundary cross-product и новых p/CI.

## Производительность

09.2a основной stream 88.89 s wall / 88.14 s CPU; compact repeat 4.69/4.66 s; всего 95.07 s. 09.2b cold benchmark 256 draws: 1/2/4/6 workers = 0.71/0.78/1.13/1.55 s wall; 1 worker рекомендован на измеренной нагрузке. Один замер каждой конфигурации; фактический benchmark_kind и subsample flag локальны. Нет доказательства универсального оптимума и нет peak RAM. 09.3 projection 8.49 s, inference 0.01 s, total 9.04 s; 09.4 boundary 283.20 s, alternative 35.97 s, total 323.77 s; 09.5 total 0.53 s. Это разные фазы, не сравнение speedup одного алгоритма. На 09.6 повторно читаются только компактные результаты. Runtime stdlib Python 3.13; Jupyter не обязателен для runner.

## Эксперимент и практическая значимость

Проектируем один будущий A/B-тест либо условный учебный дизайн, если screen не пройден. Prospective eligibility до treatment; стабильный user ID, sticky 1:1, ITT и бинарная покупка в 24h. Положительный эффект не гарантирован. Сценарный MDE и условная минимальная бизнес-ценность различаются. Primary power не равна совместной мощности с guardrails; нужны prospective baseline/flow, A/A и телеметрия, согласование порогов и fixed-horizon stopping. См. `reports/experiment_design.md`.

Синтетический пример: baseline 5%, MDE 0.5 pp (10% relative), alpha=0.05, 1:1, power=90%, normal approximation: 41 813 пользователей на руку, 83 626 всего. Не прогноз трафика и не реальный baseline. Эксперимент не проводился.

## Ограничения и воспроизведение

Не доказаны независимость сессий, причинность, полнота покрытия, порядок клика и ранжирование. Возможны различия intent, ассортимента, наличия товара, интенсивности поиска, логирования, покупок до поиска. Пограничные окна не доказательство цензуры. M10/M16/M17 blocked. Не реконструировать реальную сезонность. Полные локальные данные и отчёт остаются в git-ignored `data/metrics/`. См. `docs/statistics_output_schema.md`, `sql/metrics/statistics/REPORT_096.md`, `notebooks/hypothesis_testing.ipynb` (синтетика, outputs очищены). Notebook кодовые ячейки можно проверить stdlib runner; интерактивный Jupyter у пользователя не подтверждён. Визуальная проверка фактического HTML пользователем требуется отдельно. Следующий шаг 09.7: подтвердить 09.6, обновить контекст и Git выборочно, затем этап 10.
