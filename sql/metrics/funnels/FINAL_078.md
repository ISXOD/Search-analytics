# 07.8 | Final assembly of verified local metrics

Methodology 1.0; Python standard library. Run from repository root with explicit paths for stages 06, 071–077. The runner performs synthetic self-tests before assembling saved production artifacts. It does not connect to ClickHouse, change data, rerun attribution, or rescan source facts. It trusts the earlier PASS verification only after checking the selected manifest chain and hashes of consumed files, five action-link artifacts and upstream code. Hashes are cached per file for one pass, and size/mtime are checked before/after assembly (not an atomic snapshot or adversarial mutation guarantee). Saved source metadata across runs must agree; this is not a new verification of live source state. The final manifest has PASS only after all checks. A partial directory without PASS is not usable. No secrets or real values are printed.

## Output contracts

All files are local and git-ignored under `data/metrics/funnel_final_*/`. TSV UTF-8, header, TAB, NULL `\N`. No rounding of stored components. Methodology `1.0`. `period_start` and `period_end` are technical UTC dates, end exclusive, NULL for snapshots, boundary and unknown. Weeks begin Monday.

| File | Grain / purpose |
|---|---|
| `funnel_snapshot.tsv` | record_id × model_id × scope × date_basis × period_start × stage; 28 rows, M13/M14 and M15 for five models. Union of original columns: fields not provided by a particular source are NULL. Primary M15 retains diagnostic ties from 074. |
| `attribution_snapshot.tsv` | record_id × model_id × scope × date_basis × period_start; 25 rows, M23–M26 and D_M25_FIXED_E for five models. |
| `funnel_dynamics.tsv`, `attribution_dynamics.tsv` | Same grains, daily and weekly including unknown; only observed periods plus explicit unknown. |
| `attribution_coverage_dynamics.tsv` | Attribution metric grain + status. |
| `session_population_dynamics.tsv` | Population × scope × date_basis × period_start, ten exact components. |
| `model_comparison.tsv` | model_id × record_id × stage (NULL for KPIs); cumulative rate for funnel stages, delta_pp. |
| `model_coverage.tsv` | model_id × diagnostic; components and deltas. |
| `funnel_boundary.tsv`, `attribution_boundary.tsv` | Funnel and metric grains, primary model only for SKU attribution, five scopes, NULL periods. |
| `attribution_coverage_boundary.tsv` | Metric grain + status. |
| `boundary_populations.tsv` | scope, population components, excluded counts. |
| `boundary_comparison.tsv` | scope × record_id × model_id × stage × rate_type; baseline and scenario components and pp deltas. |
| `boundary_components.json`, `model_diagnostics.json`, `m15_diagnostics.json` | Verified exact local components. |
| `action_artifact_index.json` | References (relative paths, SHA256) to five verified action × model JSONL artifacts in earlier run directories. No copying of large link files; keep original directories. |
| `performance.tsv` | Saved 077 per-phase profile, not new execution timings. |
| `source_metadata.tsv`, `manifest.json` | Provenance and hashes, local-only. |
| `funnel_analysis.local.md` | Actual local N1–N4, transition loss rankings (denominator thresholds), KPIs, coverage, model and boundary changes, conditional hypotheses and evidence needs. |

## Reconciliation

Validate exact integer components first, floating percentage tolerance 1e-9 pp. Snapshot/weekly/day reconciliation and per-week components including unknown, ten stage-06 cohort and boundary counts, nested funnels and status partitions, recomputation of boundary outputs from compact components, model comparison and coverage from diagnostics. This is a compact artifact revalidation, not another independent row-level test of real data. Original row-level checks are recorded in prior PASS runs. No new inclusive diagnostics for alternatives. Small denominators are retained; 1–29 not ranked, 30–99 warning, 100+ preliminary comparison. Local report hypotheses are conditional, not causal findings. All actual values stay under `data/metrics/`; do not commit, upload, or share them without authorization. Public documentation and Git are handled on 07.9 after user confirms 078 PASS.
