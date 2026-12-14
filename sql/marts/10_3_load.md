# Stage 10.3 | Load frozen KPI and funnel aggregates

Pinned creation: `data/metrics/marts_102c_20261214T045351Z_e55543b2`. Pinned 10.2a, 10.2b, 10.1a/b and source paths are inherited from their runners. The user explicitly approved creation and loading of `mart_*` objects. No new DDL, no raw/staging changes, no deletion, no grant or config changes, and no registry insertion in this phase.

```powershell
.\.venv\Scripts\python.exe .\scripts\run_marts_103.py --load
```

The initial production namespace must exactly match the successful 10.2c inventory and all 22 permanent tables must be empty. Check the pinned manifests, exact file/code hashes, physical schema and key metadata, upstream definitions and grants. Recheck raw source counts and versions against 101a (which was anchored to 06–09). This does not constitute a full raw fingerprint; run with one writer and no concurrent upstream mutation. Do not start another loader in parallel. Reuse the retained 102b synthetic tables, read-only, to validate the new weekly SQL for M09/M08, NULL-week separation and the empty funnel slice before inserting any real aggregates. The synthetic M15 query is a parse/empty-slice check, not a positive funnel control.

## Targets and transport

- 06: `mart_kpi`, `mart_kpi_boundary_comparison`.
- 078: `mart_funnel`, `mart_attribution`, `mart_attribution_coverage`, `mart_model_comparison`, `mart_model_coverage`, `mart_funnel_boundary_comparison`, `mart_population`, `mart_boundary_population`.

Load only the TSV files specified for those tables by the pinned physical plan. All ten are prevalidated (types, NULL, logical keys, component formulas, exact file/table counts and payloads) before the first INSERT. Bounded compact input: at most 100,000 rows and 64 MiB serialized per table, 128 MiB source TSV size per table; this is a guard, not a claim of 64 MiB process RSS. One table is processed at a time; the final KPI/funnel control keeps two compact source tables. Transport uses existing Docker client, stdin JSONEachRow in batches of at most 1,000 rows and 1 MiB. No real values or error payloads printed. Credentials expanded inside container via existing client mechanism.

Generate one fresh `build_id` for this and 10.4. Save the build intent in an ignored directory before first INSERT. No retry of an interrupted load via CLI. Internal once() checks an existing exact complete build and returns without writing; a partial or corrupt table fails reconciliation before additional INSERT. Initial production run explicitly refuses all existing rows. It is not a concurrent-write lock, transactional insert across tables, or automated recovery mechanism.

## Reconciliation

Every loaded row is read back for its exact build ID. Compare all logical keys and columns (exact integer/string/NULL; absolute tolerance 1e-9 for finite Float64). Check total table counts including all build IDs. Perform independent server aggregations of day records to Monday weeks for M05 and M08 at session_cohort_start, M09 at query_timestamp, M15 at session_cohort_start and last_touch, grouped by stage. Keep NULL week distinct; no filling gaps. Check exact aggregated components, cumulative rates, M08 four-component gap, nested funnel denominators. Compare to pinned weekly source rows, not a second copy of the imported day rows. These tests are independent checks of rollup semantics, not an independent recomputation of the underlying raw KPIs. Verify all 11 other fact tables and registry are still empty; recheck loaded table counts, file signatures and unchanged Git status. No publish.

Outputs under ignored `data/metrics/marts_103_*/`:

- `build_intent.json`: common build ID and intended targets, written before INSERT;
- `reconciliation.json`: exact transport and targeted SQL checks, local row counts/timings;
- `manifest.json`: PASS only after all gates, hashes and common build ID for 10.4.

Do not share these files, real rows, row counts or query errors. Send only safe console statuses. On STOP do not repeat or delete anything; some tables may already be loaded. The registry remains empty; inspect intent and server state locally, agree a recovery action separately. On PASS, 10.4 must use this exact build ID and verify 10.3 inputs/rows before adding the remaining tables. Publication and BI interface remain separate gates.

`--reference-only` tests offline transport assembly, mocked exact/repeated/partial/corrupt loads, build and target guards, and rollup comparisons including unknown/zero denominators. Actual server SQL and actual production reconciliation are verified only by the local `--load` run.
