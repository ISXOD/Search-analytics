# 08.3: result-size snapshot

From repository root, PowerShell:

```powershell
.\.venv\Scripts\python.exe .\scripts\run_segmentation_083.py --approve-production --membership-run data/metrics/segmentation_081c_20261214T010732Z_873a474d
```

Without flags, only synthetic tests run. Uses certified 081c compact membership, the distribution profile and source metadata, plus pinned stage 06 and 078 snapshots. Checks input hashes against the PASS manifest. No DB connection or writes, no new dependencies, no attribution or catalog recomputation, no edits to previous stages. Does not verify live DB contents. If raw changes, rerun DQ and dependent stages.

## Grain and metrics

`result_size_snapshot.tsv`: same column contract as 082 (UTF-8, TAB, literal `\N` null). One row per metric and fixed segment, 8 × 7 = 56 rows. `segment_type=result_size`, `segment_status=present` for 0,1-5,6-20,21-50,51+ with those string keys; unknown statuses missing/invalid have NULL segment_key. Full key includes segment_status. Snapshot only, date_basis=full_query_snapshot, NULL period bounds. M25 last_touch, others not_applicable. No new KPI IDs.

- M09: known positive click list / Kc.
- M12/M19: total click entries / distinct clicked SKUs per query, respectively, summed over Kc and divided by |Kc| (entries_per_query, not percent).
- M18/M21: Kc/Q and Kr/Q (coverage).
- M20: explicit_empty results / Kr (not Zero Results Rate).
- M22: comparable queries with outside click / comparable queries with positive click.
- M25: distinct E queries with attributed purchase / E. No time filtering except E eligibility; query timestamp basis for future dynamics.

Coverage is segment denominator / snapshot denominator of same metric, not always share of all Q. Segments disjoint, including unknown. Sum integer components to reconcile; do not average rates. Denominator 0 -> NULL, 1–29 do_not_rank, 30–99 small_warning, 100+ preliminary. Means may exceed 100. No opportunity ranking or inference on this stage.

`result_size_control.json`: fixed segment counts, exact registered length and unique-length histograms, four list statuses, K/E and global components. Unique length distribution diagnostic only; no alternative KPI segmentation until justified. List length not total hits, impressions or actual number of found products. No assertion about a technical cap or zero results. All outputs local, git-ignored; no category or real aggregate output to console. `source_metadata.tsv` copied from 081c. `manifest.json` hashes inputs and outputs, records phase timings.

## Validation and performance

Primary uses bounded counters and bytearray technical key uniqueness; checks known/unknown length contract, K/E flags, timestamp, outside-click and purchase constraints. Independent pass uses threshold crossings and primitive population counts; compares all components, distribution and canonical serialized output. Exact global component reconciliation with 081c and 06/078 (value tolerance 1e-9), plus fixed-bin and exact-length histogram reconciliation. Synthetic checks original fixture exact per-bin keys and raw-derived metric components, 56 output rows, pinned global expected components, all adjacent boundaries, repeated results, invalid time, unknown and outside lists, NULL, reversed order, and negative guards. No repeat of expensive SKU membership; both passes read only compact data. One process; progress every ~10 seconds in each pass. Do not interpret cross-stage wall timings as a same-workload benchmark. A failed run must not be used as PASS. Preserve existing runs.
