# 08.1c: frozen-input query membership

From repository root, PowerShell:

```powershell
.\.venv\Scripts\python.exe .\scripts\run_segmentation_081_membership.py --approve-production --preflight-run data/metrics/segmentation_081b_20261214T010020Z_d49cc516
```

Without flags, only synthetic tests run. Production consumes the 081b PASS manifest, catalog JSONL, 073 control and last-touch streams, 074 session input, 06/078 snapshots and metadata. No ClickHouse query or persistent DB writes. It checks hashes for consumed inputs, 081b code and metadata consistency. It assumes the 081b frozen snapshot; this is not a new verification of live DB contents. Do not mix with new raw versions; rerun DQ and dependent stages if changed.

## Grain and storage

`query_membership.jsonl`: one row per valid-ID technical query key (version, row number), sorted by session ID then technical key. Session ID and full session query count, query timestamp/validity, H/K/E flags, array statuses, length and unique length of known result/click lists, outside-click flag. Unknown lists have null lengths. Four arrays of distinct sorted integer segment IDs: `result`, `click`, `matched_click`, `purchase`. Result/click membership before K/E filters; purchase uses previously selected strict last-touch links; it never reselects an attribution. `segment_dictionary.json` maps run-local ID to `(segment_type, segment_status, segment_key)`; numeric price zero remains numeric. Category levels computed independently from SKU; missing catalogue, null category, missing level, missing/invalid price separate. Do not join numeric IDs across runs without dictionary. Exploding any array gives one unique (query key, kind, segment ID); different segments may overlap. M27 uses K and matched_click/result; M28 uses E and purchase/result. Do not sum categories to obtain M09. No final KPI segment ranking on this stage.

`distribution_profile.json`: exact result length frequency among Kr, fixed result-size bins including unknown statuses, full-session search count histogram and bins, distinct result membership counts per dictionary ID (not mutually exclusive), global membership counts, population and query components, quality/link counters. The distribution is not an impression count. `source_metadata.tsv` and `manifest.json`: provenance, output hashes, timings. All local and git-ignored; never upload or commit.

## Validation and resources

Stream sessions in ascending exact ID order; bounded one-session query/action buffers, catalog dimension in memory, byte arrays for global technical-key uniqueness within known row ranges. No raw fact JOIN. Verify every saved action against the input row and chosen query's eligibility, time and SKU. Do not recompute the winning attribution. Compare exact segment ID sets per query to an independent per-SKU flag expansion and an independently derived catalog projection. Check base fixture and pinned 07.4 edges, duplicate key and missing action negatives, fixed interval boundaries, M27/M28 category/price expected components and base histogram. Production reconciles all ten stage-06 population counts, M09/M12/M18–M22, K, and M23/M25/M26 from stage 07. Full repeat on fixed inputs with digest and profile comparison by default (no second output copy). `--skip-repeat` explicitly opts out and leaves PARTIAL_REPEAT_NOT_RUN, not PASS; a full repeat remains necessary. Hash readback is not an independent computation. Disk guard 4 GiB free before start and 2 GiB during writes; session guards 100000 rows/500000 array entries as stage 07.3; abort rather than truncate. Actual wall time/CPU and output size depend on local data; no benchmark yet. A failed run has no final PASS manifest; leave prior input runs intact. Reruns create new directories.
