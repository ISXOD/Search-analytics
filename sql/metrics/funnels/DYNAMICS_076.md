# Stage 07.6 | Daily and weekly dynamics

Methodology 1.0, `docs/metrics_spec.md` §7.2. Read-only ClickHouse; no new permanent objects. All models and all seven target metrics, plus fixed-E M25 diagnostic. Reuse 07.3 and 07.5 verified full-snapshot links; never assign queries again after period selection. M13/M14 each have a single model. M15 and M23–M26 have five models. Do not sum models or date bases.

## Physical implementation

`16_session_time_input.sql` uses UNION ALL of per-log aggregates, then one row per valid session ID. Includes all browsing, not only A/P. `cohort_ms` is the minimum valid millisecond timestamp across both logs only if every observed row has valid time; otherwise NULL. Retains per-log first/last and invalid-time counts for stage 07.7. No date filtering. SQL limits: 1 thread, 3 GiB, 300 s, external aggregation/sort at 512 MiB. Source version equality is a version check, not a byte-level raw-table fingerprint. No changes to previous SQL.

`run_funnel_076.py` merge-walks the compact session input, control stream, cohort input and five sorted attribution files, buffering one session at a time; uses the previously verified 075 flags algorithm. It does not duplicate all links in RAM or recalculate attribution. Prior session group guards apply. Disk guard (4 GiB plus twice the previous compact session file size) is an engineering estimate, not a guarantee. Failure stops rather than truncating observations. M13 and M14 recompute session flags from the verified compact/control inputs. Strict chains retain valid events even when the session cohort is unknown. M14 tie-only diagnostics are periodized. M15 inclusive tie diagnostics from 074 remain snapshot-only; no new inclusive model for alternatives.

UTC date uses integer milliseconds and Python datetime, including negative epoch. Weeks start Monday. M13/M14/M15 and M24 use full-session cohort; M23/M26 use action time; M25 uses each eligible query's own time, with distinct winning query keys from the full snapshot. Relaxed has separate E and fixed-E diagnostic. Missing/invalid action time remains in unknown denominator. M25 has no unknown-time eligible queries. An explicit NULL period row for every model/metric/funnel and scope is retained even if its denominator is zero. Other periods are sparse: no empty calendar dates are fabricated, and only dates with observations in the relevant population are emitted. Weekly components are independently accumulated from observations, then compared to regrouped day components (including NULL). Rates always computed from integers. NULL is `\N` in TSV. Do not average daily percentages. Apply §7.3 denominator thresholds in reports without deleting rows.

## Verification

Eleven synthetic datasets, all five models. Independent exhaustive reference selects full sessions by cohort or exact action/query keys by own time; compares daily and weekly components against production algorithm. Dedicated pinned Sunday-to-Monday, repeated purchase, non-action browsing start and invalid action/session time case; negative controls reject incorrect cohort and missing action. New SQL compared row-for-row with independent Python cohort oracle. Python reference-only locally tested; ClickHouse SQL synthetic gate mandatory before production. Production checks prior manifests, hashes, ten session counts by day/week versus stage 06, query time endpoints, snapshot components for all models, weekly vs daily components, nested stages, status partition, exact output keys, identical repeat cohort export and repeat local aggregation, source and input/code hashes before/after. Reconciliation against prior snapshots is an aggregate control; no new independent full-row browsing export (not needed for this strategy). No real console output beyond status and directory.

## Outputs

`data/metrics/funnel_076_<timestamp>/` (ignored):

- `session_time_input.jsonl`: one row per valid session, includes per-log extrema (local identifiers only).
- `funnel_dynamics.tsv`: key `(record_id,model_id,scope,date_basis,period_start,stage)`, count, cumulative/step denominator and percentage, absolute/relative loss; known empty and unknown click counts/rates; M14 tie-only counts. N1 loss fields NULL. Diagnostics repeated across stages, not additive across stages.
- `attribution_dynamics.tsv`: key `(record_id,model_id,scope,date_basis,period_start)`, numerator, denominator, percentage, unit; includes `D_M25_FIXED_E` diagnostic.
- `attribution_coverage_dynamics.tsv`: same metric key + `status`, M23/M26 status counts and rates; status partition sums to action denominator. Eligible query coverage comparisons remain in 075 snapshot; dynamics M25 carries model E and fixed E.
- `session_population_dynamics.tsv`: same period key with D_POP/population, ten stage-06 session-cohort counters, one row per observed cohort; not summed with metric rows.
- `source_metadata.tsv`, `manifest.json`, local SQL and error logs. Partial outputs are invalid on FAIL.

Run `python scripts/run_funnel_076.py` for synthetic only, `--reference-only` for Python-only checks, or `--approve-production --base-final ... --m13-run ... --m14-run ... --attribution-run ... --m15-run ... --models-run ...` for combined synthetic and production. Keep all actual data, error details, hashes and manifest local; share only console statuses. No causal inference; individual click time unknown.
