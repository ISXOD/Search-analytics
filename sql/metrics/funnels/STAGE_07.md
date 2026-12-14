# Stage 07 | Итоговый README

07.1–07.8 PASS по фактическим логам пользователя; 07.9 документация, коммит ожидает подтверждения. Методология 1.0. Старые README и подэтапные инструкции сохранены как история разработки; их статусы NOT_RUN относятся к моменту подготовки соответствующего пакета, а не итоговому состоянию.

| Блок | SQL / runner | Подробности |
|---|---|---|
| 071 | 00_exact_keys.sql, 01_population_m13.sql, 02_control_m13.sql, 03_control_query_population.sql; run_funnel_071_synthetic.py / production.py | README.md, PRODUCTION_071.md |
| 072 | 04_sequential_m14.sql, 05_control_m14.sql, 06_m14_resource_preflight.sql; run_funnel_072_synthetic.py / production.py | M14_072.md, PRODUCTION_072.md |
| 073 | 07_attribution_last_touch.sql, 08_attribution_resource_preflight.sql, 09_attribution_control_stream.sql; run_funnel_073_synthetic.py / production.py | ATTRIBUTION_073.md, PRODUCTION_073.md |
| 074 | 10_m15_attributed_metrics.sql, 11_m15_session_input.sql, 12_m15_local_sqlite.sql, 13_m15_local_totals.sql; run_funnel_074_synthetic.py / production.py | M15_074.md, PRODUCTION_074.md |
| 075 | 14_attribution_models.sql, 15_model_snapshot.sql; run_funnel_075_synthetic.py / production.py | MODELS_075.md, PRODUCTION_075.md |
| 076 | 16_session_time_input.sql; run_funnel_076.py | DYNAMICS_076.md |
| 077 | run_funnel_077.py | BOUNDARY_077.md |
| 078 | finalize_funnel_078.py | FINAL_078.md |

Python runners in `scripts/`, SQL and detailed instructions in this directory, synthetic fixtures in `tests/fixtures/`. Templates with source markers are not standalone SQL. Existing 06 code remains unchanged. No permanent DB objects created on 07. Use explicit prior-run directories and follow the commands in the individual production guides or `--help`; combined runners accept `--approve-production` and enforce synthetic gates. Run sequentially, fail closed. Do not rerun previous heavy steps on an unchanged, verified snapshot without reason. If versions/data changed, rerun DQ and affected upstream calculations. Keep all actual output, hashes, error details and manifest local under ignored `data/metrics/`; only safe statuses in chat. Do not commit credentials or data.

Final output schema: `docs/funnel_output_schema.md`; safe report: `reports/funnel_analysis.md`; local report: `data/metrics/funnel_final_*/funnel_analysis.local.md`. Action index references earlier directories; keep those directories. For 07.7 and 07.8 no new full-fact scan. 07.8 revalidates existing compact artifacts, not every row anew. See individual guides for exact limits, diagnostics and known limitations.
