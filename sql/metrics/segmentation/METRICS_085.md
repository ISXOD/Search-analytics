# 08.5 | Segment dynamics (methodology 1.0)

Run from the root with `.\.venv\Scripts\python.exe .\scripts\run_segmentation_085.py --approve-production`. Without the flag only synthetic tests run. Uses explicit confirmed run names in RUNS (081c, 082, 083, 084), and 06/078 paths from the existing preflight module. No ClickHouse or new dependencies. Do not edit upstream artifacts; if choosing another snapshot, all paths and provenance must match. Output under ignored `data/metrics/segmentation_085_*`, no actual values/keys/dates in console.

## Scope

- Result size: M09/M12/M19/M18/M21/M20/M22/M25, seven bins, daily and weekly, own query time.
- Session count and session type: M01–M08 and M24, M13–M15 (primary last-touch only for M15), daily and weekly, full-session cohort. Uses 084 daily sufficient statistics, no second traversal of sessions or action links.
- Category/price: M27/M28 weekly only, top five present L1 by M27 snapshot denominator (positive only, exact key tie-break ascending) plus all price bucket values/statuses. No selection using outcome rates. Selection is for dynamics only; snapshot includes all categories/levels. No cross-product of different dimensions. Same selection for both metrics. Overlapping membership, not disjoint traffic.
- UTC technical dates; Monday weeks. Unknown time is a separate null period for both scopes. Date labels do not imply real calendar dates. Calendar is sparse; within observed periods, empty segments have zero components and NULL ratios. No interpolation or empty calendar periods added. Week ratios computed from integer sums. M25/M28 use selected query date; M08 retains four components and is NULL within these disjoint segment definitions. Coverage denominators are metric-specific within each period (not full snapshot), except M08 which has no single denominator.

## Outputs

`query_dynamics.tsv`: same metric columns as 082/083, `session_dynamics.tsv` and `session_funnel_dynamics.tsv`: same columns as 084. `scope` day/week, `date_basis` query_timestamp/session_cohort_start; date start inclusive, end exclusive, unknown represented as literal `\N` in TSV (one backslash). Key `(record_id,model_id,scope,date_basis,period_start,segment_type,segment_status,segment_key)` plus stage for funnel. `selection.json`: exact rule and selected local segment IDs/codes. `source_metadata.tsv`, `manifest.json`: provenance and phase wall/CPU. All local, do not upload or commit.

## Checks

Input manifests + SHA256 anchor to same 081c run, source metadata consistency, prior 06/078 dynamics hashes. Query primary daily result-size and direct weekly category/price aggregation; independent primitive counts and daily-to-week category aggregation; exact equality, canonical output repeat. Day/week and snapshot reconciliations, global period components reconciled against 06/078 (zero-only missing upstream periods allowed, no nonzero missing component allowed). Session period aggregation directly from verified 084 daily components, with cross-segment totals and snapshot checks. Synthetic fixture, nine session scenarios from 074, calendar edges (Sunday/Monday, unknown time), negative mismatch check. No row-level revalidation of full session streams or live database fingerprint. No claims of significance or causality. Report actual progress only after local execution. Process timings are distinct computational phases, not total runtime.
