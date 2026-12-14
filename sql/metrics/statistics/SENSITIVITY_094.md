# 09.4 | Targeted descriptive sensitivity

Run from the root:

```powershell
.\.venv\Scripts\python.exe .\scripts\run_statistics_094.py --approve-production
```

Without the flag: synthetic tests only. Python 3.13 stdlib. No ClickHouse access, no permanent tables, no changes to historical files or protocol 0.1. Pins the verified 093 run `statistics_093_20261214T031404Z_3ed40390`, its 092a/091b ancestors, plan and selected comparison identities. Verify manifests, required hashes, metadata, deferred bytes for files actually used, and stable file signatures. Inherits frozen-snapshot provenance, not a live database fingerprint. No real data or business numbers printed. If selection is empty, do not read large inputs or fabricate candidates: output empty records and `no_selected_comparisons`.

## Boundary

Use the pinned 074 session stream, 076 session-time stream, 092a H-session ordinal contributions and 077 endpoints. The ordinal join is valid only on the identical verified session stream and H predicate (b_rows>0 and q_rows>0); check each ordinal and its M06 component against session counts and purchase flag. Independent endpoint recomputation, boundary mask and interval test from 077, full-session exclusion, never exclude just a query. Baseline plus 1h/24h global and per-log windows, inclusive. All component counts are recomputed by summing eligible compact session contributions. Verify exact baseline against 092a/091b, global populations and M25 against 077, M06 against 06 (including independently derived H/purchase counts), and nested-scenario monotonicity. Time boundary flags do not prove censoring. No new CI, p-value or tests on these scenarios. No new model × boundary cross product.

## Attribution

Only if at least one selected query-level comparison exists: verify actual bytes of three previously deferred strict alternative link streams (First-touch, Last-touch 30m/60m), catalog and original membership. Reuse earlier row-level SKU matching certification (07.5), not rerun raw matching. Merge ordered streams by session, check query keys, E, timestamps, strict predecessor and window, model/status, and mapped SKU segment membership in result and matched-click. Reconstruct purchase membership from each model's winning action links, not from baseline purchase membership. Distinct query and query–segment counting; repeated purchase actions do not multiply a query. Denominators unchanged for strict models. Independently reread baseline membership, verify all M25/M28 components against 092a, and global M23–M26 exact n/d against 078 for each strict model. No full control-stream replay, no fresh SKU-level winner validation beyond previously certified inputs. M06 has no attribution sensitivity. Relaxed not used: its eligibility and possible outside-result/missing-result links differ; fixed-E relaxed is a separate diagnostic and not required for this targeted comparison. Record omission explicitly.

## Comparison and output

Keep selected focal and peer component IDs unchanged (including peer eligibility as defined at baseline). Rates recalculated per scenario; pooled peers pooled by exact n/d; median recomputed on the same peers, undefined if any fixed median peer has zero denominator. No peer dropping or winner reselection. For pooled reference individual zero-denominator peers contribute zero to sum; if all peers empty, reference NULL. Preserve actual counts even for small samples, flag focal/peer d<100 as descriptive warning, not new inclusion rule. Gap = reference minus focal (pp). Positive direction is not evidence of causality, significance or business value. No new inferential procedure. All-positive summary only describes direction across executed scenarios; undefined/small cases separately flagged.

`data/metrics/statistics_094_<timestamp>_<suffix>/`:
- `sensitivity.json`: plan/inference SHA256, selected, boundary_status, attribution_status, records (comparison and scenario, focal n/d, peer component IDs/n/d, reference n/d for pooled only, rates, gap and relative gap, delta_gap_pp vs baseline, population denominator, coverage, excluded sessions/queries for boundary, direction and small/undefined flags); summaries (direction consistency, undefined/small flags, scenario count excluding baseline, inference status); boundary_populations and alternative_global (nullable when skipped), limitations.
- `source_metadata.tsv`, `manifest.json`: provenance, PASS and phase timings. Only write under ignored data/. No real results to chat/Git.

## Checks and limitations

Synthetic overlapping segment purchase membership, invalid link time, fixed median peer becomes empty, boundary exclusion and whole-session compact ordinal, full three-model synthetic JSONL merge (action-only session, repeated purchase, winner reassignment, window endpoint) and exact global KPI reconciliation, negative missing global KPI. Python normal/optimized selftest. Production is not tested in development environment. The full compact and alternative streams are single-process, bounded per session; no parallel I/O benchmark, no measured peak RAM, no repeated full extraction. Independent global/marginal reconciliations and already certified row-level links are reused; this does not prove segment-specific causal or inferential validity. PASS is computational, including valid skip if no selected candidate.
