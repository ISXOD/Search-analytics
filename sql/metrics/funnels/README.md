# Stage 07.1 | Population and M13

Methodology 1.0, `docs/metrics_spec.md` sections 2, 5, 6, 7. No actual Coveo results. Stage 06 unchanged. No permanent database objects. This bundle only enables synthetic tests; production approval and production runner/reconciliation are separate gates.

## Files

- `00_exact_keys.sql`: exact per-fact grouping on `(source_file_version, source_row_number)`; duplicate or invalid keys must block production.
- `01_population_m13.sql`: parameterized CTE chain; source markers are SQL text, not user-facing values. `b_valid`, `q_flags`, `actions`, `sessions`, `classified`, `q_h`, `eligible_queries`, `query_sku`, `funnel_output`. Unused CTEs are logical contracts for later reuse, not stored objects. I(q) represented as a deduplicated array; `k` distinguishes unknown from known empty. `query_sku` covers Q_H and K, including invalid query time; eligibility for attribution additionally requires E. No catalog join.
- `scripts/run_funnel_071_synthetic.py`: stdlib only. Calls ClickHouse on synthetic constants, queries system.columns for field names/types and version/database/user, checks Git ignore, prints Docker resource status. Does not read production facts, create objects, or write production results. Exact integer components, nullable fields, percent tolerance 1e-9, exact I(q), E keys, action records and query–SKU pairs; independently computed Python set oracle and existing fixture expected values; duplicate-key and array-quality negative tests; repeat baseline. A negative test PASS means the fault was detected, not valid input. The original fixture files must already exist in `tests/fixtures/`.
- `tests/fixtures/funnel_071_edges.json`: synthetic extra cases; no real data.

## Run (from repository root, PowerShell 5.1)

```powershell
.\.venv\Scripts\python.exe scripts/run_funnel_071_synthetic.py
```

Expected final status `funnel_071_synthetic: PASS; production: NOT_RUN`. Send the safe stdout / synthetic error if any. Stop on failure. `--reference-only` exercises Python fixture crosschecks only, not SQL or environment.

## Output contract (draft for 07.1)

M13 grain `(record_id, model_id, scope, date_basis, period_start, stage)`; `model_id=cooccurrence`, `scope=snapshot`, `date_basis=full_session_snapshot`, nullable period_start/end; methodology 1.0. Stage 1..4; `sessions_count`, `cumulative_denominator`, `step_denominator` exact UInt64; rates percent Float64 or NULL, `loss_count` and `loss_rate` NULL at stage 1; loss rate NULL at zero previous denominator. Diagnostics `d_*` and known_empty/unknown rates repeated per stage for convenience, never summed across stages. Separate normalized diagnostic rows planned for final output. No timestamps/SKU required for M13. Positive click takes precedence over unknown; known empty requires all lists explicitly empty. Unknown not abandonment. Caption: зарегистрированный клик, связанный с запросом; порядок клика неизвестен.

## Before real data (NOT RUN)

Obtain explicit approval after synthetic PASS and inspect Docker RAM/disk. Check exact technical keys separately in each staging fact (and products preflight if used), including invalid IDs/quality flags. Metadata before/after via existing `sql/metrics/07_source_metadata.sql`; compare with stage 06 `source_metadata.tsv` locally. Compare `d_h`, `d_b`, `d_q`, `d_add_rows`, `d_purchase_rows`, optionally `d_ba`, `d_bp`, `d_b_rows`, `d_u`, `d_s`, against the matching stage 06 snapshot numerator (do not sum D_Q across date bases). Fail closed on missing/conflicting duplicate diagnostics, unexpected source change or `d_bad_array_rows>0`. Separate independent control and exact reconciliation before PASS 07.1. All production outputs under ignored `data/metrics/`, no source hashes/IDs or real aggregates in logs shared outside local machine. 1 thread, 3 GiB, 300 s, external aggregation/sort 512 MiB. No real execution until authorized. Do not run templates directly (markers need rendering).
