# Stage 07.5 | Synthetic gate, alternative SKU attribution

Methodology 1.0; definitions in docs/metrics_spec.md §§5–6. This package does not read production facts. Do not execute templates without rendering. Run from repository root:

```powershell
.\.venv\Scripts\python.exe scripts/run_funnel_075_synthetic.py
```

`--reference-only` tests Python independently of Docker. The full runner checks the actual schema/environment using the previously validated 07.1 helper. It uses typed synthetic sources for every SQL statement. Five models, ten fixture populations; 50 model/population combinations. Each compares exact action rows, per-session flags, aggregate integer totals, funnel rates and KPI components (1e-9 p.p. tolerance). Edge fixture contains manually pinned winners and candidate/extreme counts for all five models. Prior baseline expected values, first-touch M15, original windows and outside-result example are checked. Reversed inputs and repeat attribution are tested on new edge fixture. No permanent objects.

## Model contract

- last_touch: original strict intersection I(q), full session, maximum query time.
- first_touch: same candidates, minimum query time.
- last_touch_30m / last_touch_60m: same strict intersection, 0 < action_ms-query_ms <= W*60000, maximum query time.
- relaxed_last_touch: known clicked array, all valid clicked SKU, even if result list unknown or SKU outside results; full session, maximum query time.

All rows retain action identity and schema of 07.3. Window bounds operate on Int64 epoch ms; group by sid/SKU/query timestamp and count query keys after deduplication of query–SKU. Tie prevents selection. Query-only sessions never have candidate actions; a matched action establishes H without extra fact join. For windowed variants `no_strict_predecessor` refers to no predecessor across the full session, not absence within the window; `candidate_count=0` captures the latter. `has_equal_time_query` and `matching_query_count_any_time` ignore the window and refer to model-specific matching valid-time query–SKU. `only_outside_result_clicks` remains a primary-intersection quality flag across all models. Source array contract and technical key uniqueness are mandatory gates for production.

For relaxed M15 N2 use any valid clicked SKU in known clicked arrays, independent of query time. For relaxed M25 E_model = Q_H ∩ Kc with valid query time; for all other models E_model = E. D_M25_FIXED_E counts distinct purchase-winning queries from E divided by all E; it does not rerun attribution on E. M23/M24/M26 denominators remain unchanged. `15_model_snapshot.sql` uses only one model's validated action links at a time; it joins distinct selected purchase query keys to unique query keys for fixed E, not raw facts. A/P totals and exact selected keys are checked by the independent oracle. The 07.4 main-model tie diagnostics are not redefined here; these outputs are strict alternative funnels. Any additional inclusive-timestamp alternative diagnostics will be separately labelled, not part of KPI. No causal inference.

## Output

Attribution grain: action technical key × model. Snapshot metrics grain: record_id × model_id × scope × date_basis × period_start. Funnel grain: record_id × stage × model_id × scope × date_basis × period_start. Rates NULL for empty denominators; loss fields NULL for N1. Integer totals and session flags are local technical checks. Real files must stay in data/metrics/ only. Production is not part of this package. Next step after local PASS: resource preflight (including relaxed expansion), reuse verified control stream and manifest chain from 07.3/07.4, compare with independent per-session index/binary search, validate all models and compare baseline, write local model comparison. Do not publish real aggregates.
