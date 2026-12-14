# 10.4 | Complete the frozen aggregate build

## Run (Windows PowerShell, repo root)

```powershell
.\.venv\Scripts\python.exe .\scripts\run_marts_104.py --load
```

Offline-only: `--reference-only`. Requires Python stdlib and existing local Docker ClickHouse connection; no new dependencies. Approved writes: INSERT into eleven existing marts only. Do not execute DDL, change grants, drop/truncate objects, or publish. Run one loader at a time. Never send local files or real values to chat.

## Inputs and provenance

Pinned 10.3: `data/metrics/marts_103_20261214T050054Z_71672b52`. The manifest and hashed build intent define the exact build ID; no latest selection or new build ID. Recheck all consumed upstream hashes through 10.3/10.2/10.1, the 10.3 reconciliation, source counts/versions (not a full fingerprint), upstream SHOW CREATE and grants, physical schema and namespace. Verify all ten previous tables against their frozen 06–07 rows, including total counts across builds. The remaining eleven and registry must be empty before writing.

| Table | Frozen source |
|---|---|
| mart_segment_kpi | 082/083/084 snapshots + 085 query/session dynamics |
| mart_segment_funnel | 084 snapshot + 085 dynamics |
| mart_opportunity | 086 opportunity snapshot |
| mart_opportunity_week | 086 weekly reference |
| mart_statistics | 093 inference |
| mart_statistics_peers | 093 inference + 092a component index |
| mart_sensitivity | 094 sensitivity |
| mart_sensitivity_peers | 094 sensitivity |
| mart_experiment_screening | 095 experiment design screening |
| mart_experiment_design | 095 design |
| mart_experiment_scenarios | 095 sample size scenarios |

Use the previously checked `physical_plan.json`, `schema.json`, existing `marts_contract.py` typed TSV and JSON projections. No HTML/Markdown parsing. No raw detail, no session contributions or embeddings in marts. Simulation and benchmark are not historical inference facts and are not imported here. Source rows and output values remain local. Empty screening/sensitivity tables may be valid. Design is always a single not_run prospective row.

## Checks

- Before INSERT: replay offline guards; run new segment rollup SQL on retained 102b synthetic structural slices (empty results establish parsing only) and known-value statistical ratio on artificial data; revalidate schema and inputs; verify 103 exact rows. Prevalidate all eleven projections, key uniqueness, counts, types, and batch payloads. Per-table maximum 100,000 rows and 64 MiB serialized; all eleven <=128 MiB serialized (not measured peak RAM). JSON inputs <=128 MiB. Fail closed if guards exceeded.
- Write same build_id, fixed allowlist, JSONEachRow stdin, <=1000 rows and <=1 MiB per batch. One writer, no multi-table transaction. If a target is already nonempty on a fresh production invocation, stop; no silent resume or cleanup. Low-level once() reconciles an identical nonempty result and rejects partial/different results; actual production retry is deliberately not automatic.
- Read each table back, compare exact keys, integers, NULLs, strings, arrays; absolute Float64 tolerance 1e-9. Check total count across build IDs. Repeat read and verify all 21 facts before completing; no registry INSERT.
- Independent arithmetic on imported segment day rows: day -> Monday week for M09/M25 (result_size), M06 and M15 (search_count), fixed basis and model, keep segment status/key, NULL week and M15 stage separate. Compare each weekly key, exact integer sufficient components, and ratio (cumulative for M15) to stored weekly row. Do not aggregate categories/price across segments. These controls are not independent recomputation from raw events.
- Cross-table checks on prevalidated and actual rows: opportunity numerator/denominator/population vs matching segment row, coverage, rate, pooled reference, gap and scenario count formula; statistical focal and peer n/d vs opportunity snapshot; recompute frozen pooled/median references from fixed peer components, not new peer selection; family/selection, sensitivity fixed IDs and baseline components, screening scenarios, not_run design and sample-size arithmetic. No new bootstrap, Holm testing, candidate selection or uplift calculation. Empty shortlist allowed.
- All real values, manifests, durations and counts stay under the git-ignored run directory. Only fixed labels and safe status are printed; `103_live_source_counts_and_versions` is a reused diagnostic label.

## Output / failure handling

`data/metrics/marts_104_<UTC>_<random>/build_intent.json`, `reconciliation.json`, `manifest.json` are local. PASS requires all 21 reconciled, registry empty, unpublished. On STOP do not rerun or drop/truncate anything; provide safe terminal output only. Existing 10.3 rows remain unchanged. Partial 10.4 rows, if any, are retained unpublished; inspect the local build intent and determine recovery in a separate step. Production publication, BI views, benchmark, refresh/rollback tests remain 10.5. No claims of causal or statistical significance from PASS.
