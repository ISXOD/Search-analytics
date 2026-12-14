# Stage 09 | Итоговый технический статус

14.12.2026. Методология KPI 1.0, статистический протокол 0.1. Этапы 09.1a–09.6: PASS по фактическим локальным логам пользователя. 09.7: финальная сверка и подготовка Git; коммит ожидает фактического подтверждения. Этот документ уточняет статус в `reports/statistics.md`: на момент хеширования 09.6 статус там ещё ожидал локального подтверждения. Хешированные файлы прошлых запусков не редактировать.

## Проверки и производительность

| Блок | Статус по логам | Измеренные фазы, секунды |
|---|---|---|
| 09.1a | Синтетические exact components, covariance, joint bootstrap oracle (1024 draw-comparisons), Holm и negative guards PASS | Не измерено |
| 09.1b | Схемы, manifests/code, snapshot/weekly/shortlist reconciliation, frozen plan PASS | Wall 2.38; CPU 1.80 |
| 09.2a | Full session stream, exact components, independent compact repeat PASS | Stream 88.89/88.14 wall/CPU; repeat 4.69/4.66; total wall 95.07 |
| 09.2b | Compressed bootstrap oracle, pinned inputs, exact projection, deterministic benchmark PASS | Projection 4.72/4.72; total wall 9.45 |
| 09.3 | Inference family, joint cluster projections, exact reconciliation, output guards PASS | Projection wall 8.49; inference 0.01; total 9.04; CPU 8.58 |
| 09.4 | Boundary and alternative membership, fixed peers, global reconciliation PASS | Boundary wall 283.20; alternatives 35.97; total 323.77; CPU 318.81 |
| 09.5 | Frozen screen, future design, scenario power PASS | Wall 0.53; CPU 0.12 |
| 09.6 | Synthetic render/guards, report reconciliation, notebook cells and clean outputs, exact inventory/Holm/design, deterministic report and Git guard PASS | Wall 0.64; CPU 0.08 |

09.2b: 256 benchmark draws, 1/2/4/6 workers wall 0.71/0.78/1.13/1.55 s, reported speedups 1.00/0.92/0.63/0.46. Worker-task CPU 0.41/0.44/0.53/0.56 s; parent CPU 0.00/0.03/0.03/0.08 s. Один холодный замер на конфигурацию, peak RAM не измерен, тип нагрузки и флаг benchmark subsample локальны. Один worker выбран для 09.3; это не универсальный оптимум. Между разными фазами нельзя рассчитывать speedup одного алгоритма. 09.4 не повторять для итогового отчёта.

## Локальные зафиксированные запуски

Каталоги под `data/metrics/`, имена являются техническими идентификаторами запусков, не датами наблюдений.

| Блок | Каталог |
|---|---|
| 091b | `statistics_091b_20261214T025556Z_02f3e5e5` |
| 092a | `statistics_092a_20261214T030049Z_60fa31fb` |
| 092b | `statistics_092b_20261214T030756Z_bb19f574` |
| 093 | `statistics_093_20261214T031404Z_3ed40390` |
| 094 | `statistics_094_20261214T032546Z_aed8c5c1` |
| 095 | `statistics_095_20261214T034133Z_938ac138` |
| 096 | `statistics_096_20261214T034753Z_96ea406d` |

Форматы в `docs/statistics_output_schema.md`. 097 проверяет сохранённые outputs и взаимные anchors этапа 09, исходники пакетов и согласованность compact report; не повторяет upstream, вычисление статистики и SQL. Никаких новых объектов ClickHouse или изменений raw/staging на 09. Runtime stdlib Python 3.13, сторонние пакеты не требуются. Установка Jupyter и отдельный запуск на машине пользователя не подтверждены; выполнение кодовых ячеек синтетического notebook подтверждено 09.6. Визуальный просмотр реального HTML не подтверждён (`visual_review=false`).

## Границы выводов

Формулы KPI не изменены; M10/M16/M17 blocked. Frozen family: M25/result_size, M28/category_l1, M28/price_bucket, M06/search_count. До двух приоритетных сравнений; фактическое число, состав и эффекты не передавались в чат. Pooled joint cluster delta method, совместный session bootstrap для приоритетного median reference при достаточности данных; индивидуальные CI, Holm по полному зафиксированному семейству, формальные p для медианы не предусмотрены. Сессии не пользователи; предположение независимости сессий не доказано. Exploratory, outcome-based selection; интервалы не гарантируют причинность и не учитывают все последствия post-selection. Время inference 0.01 s не свидетельствует о выполнении полного bootstrap или его отсутствии. Фактические статусы и итерации только в локальном `inference.json`.

Sensitivity описательная: четыре boundary сценария и strict First-touch/Last-touch 30/60m для применимых кандидатов, фиксированные focal/peers; Relaxed исключён из-за другой eligibility. Нет новых CI/p или model×boundary cross-product. A/B-тест не проводился: screen может выбрать кандидата или conditional example. Предлагаемая prospective рандомизация по стабильному user ID и ITT purchase в 24h, сценарный baseline/MDE/power, нет подтверждённого eligible flow. Пороги условны, статистическая мощность guardrails отдельно. Не заявлять uplift, эффект, значимость или экспериментальные результаты по техническому PASS.

## Git и переход к 10

Предыдущий HEAD `943ebf0`, подтверждён пользователем до 09.1a. Тогда были unstaged удаления `stage07_prompt.md`, `stage08_prompt.md`; не включать их в коммит этапа 09. Только allowlist безопасных файлов, без `.env`, `data/`, локальных отчётов, manifests, реальных результатов и outputs notebook. После 097 проверить staged diff, затем отдельный локальный commit и фактический `git log -1 --oneline`, `git status --short`. Не придумывать hash. В хешированном `docs/statistics_output_schema.md` строка 11 содержит один завершающий пробел; строгий `git diff --cached --check` его отмечает. 097 допускает только это заранее проверенное исключение, выполняет строгую проверку всех остальных путей и отдельную проверку этого файла с отключением blank-at-eol. Не изменять байты старого контракта ради форматирования. Публичная демонстрация реальных результатов не разрешена; только синтетика и безопасная документация до письменного разрешения Coveo.

10: проектирование и реализация аналитических витрин на базе проверенных локальных артефактов 06–09. Не парсить HTML/Markdown; сохранять точные компоненты, grain, date_basis, scope/model/version, coverage, NULL, overlapping membership; не усреднять ставки. Не складывать разные модели, сценарии и пересекающиеся категории. Статистические comparison outputs и сценарный A/B design отдельно от KPI. Не создавать BI до 11. Новый этап начинает с инвентаризации схем и плана; постоянные объекты ClickHouse только после явного согласования.
