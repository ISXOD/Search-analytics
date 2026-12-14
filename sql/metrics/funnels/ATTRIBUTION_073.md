# Stage 07.3 | Primary Last-touch, methodology 1.0

Synthetic gate only. No production fact reads or persistent writes in this package. Run from repository root:

```powershell
.\.venv\Scripts\python.exe scripts/run_funnel_073_synthetic.py
```

Optional offline check: append `--reference-only`. Requires unchanged 07.1 helper and 07.1/07.2 fixtures. The existing SQL/templates are not overwritten.

## Algorithm and contract

1. A/P = all valid-ID action records, including invalid action time/SKU. Q uses valid-ID search records; Kc/Kr use known statuses; I(q) uses distinct intersection. Candidate queries have valid time and valid matched SKU. H membership for a candidate is implied by matching a valid-ID action in the same session: the stream can include query-only sessions, but these never emit action rows. E denominator is computed separately in 07.4, not from pair rows.
2. Group unique query–SKU pairs by session, SKU, timestamp. The count is exact (technical-key uniqueness is a precondition). Keep a representative technical key only for a singleton group; a representative for a tie is never returned as a selected key.
3. UNION ALL grouped queries and action records. A window partitioned by session and SKU, ordered by Int64 millisecond timestamp, RANGE through 1 PRECEDING excludes all simultaneous queries. Sum group sizes gives exact candidate_count; argMaxIf by timestamp selects the single latest query time group, not an arbitrary query. Its group size is extreme_tie_count. Zero candidates => no_eligible_query; group size >1 => ambiguous_query_tie; size 1 => attributed. Invalid actions use a non-HEX partition SKU so they cannot match. Same-time diagnostics use current timestamp peers. No event is deduplicated by payload.
4. LEFT JOIN only to one row of search-quality flags per session; not a raw fact-to-fact join.

Output grain: `(action_source_file_version, action_source_row_number, model_id)` within browsing. Action type, session, SKU, timestamp, nullable selected query version/row/time, candidate_count, extreme_tie_count, attribution_status, window_minutes=NULL (full session), methodology_version=1.0. All rows retained in A/P. Statuses disjoint. Flags may overlap. `invalid_action_sku` includes missing; `missing_action_sku` identifies NULL/empty. `has_unknown_lists` means any missing/invalid list in the session; `only_outside_result_clicks` means at least one positive list and every positive list has known results and empty intersection (not a claim about unobserved clicks). `no_registered_search` means no search record in that session. `has_equal_time_query` and `no_strict_predecessor` use valid matching query–SKU pairs and valid actions only. `no_strict_predecessor` requires at least one matching query at any valid time but no prior candidate. `matching_query_count_any_time` and `equal_time_query_count` are not candidate counts.

## Resource strategy

No candidate Cartesian product. Physical stream size = grouped valid query–SKU times + number of A/P. Sorting cost and memory depend on stream size and worst session/SKU partition, not just total actions. The SQL has multiple windows; external sort does not guarantee bounded memory for large window partitions. Before production, estimate grouped and expanded pair cardinality and worst partition, action cardinality and output space; check source versions, exact keys, array quality and resource limits. Use bounded partitioning by session if needed, never truncate candidates or split a session across partitions. A production runner must stream output to local git-ignored storage, avoid collecting real action rows in Python memory, check exact output keys/counts and independent control (e.g. sorted per-session/SKU merge with exact timestamp groups). Verify unchanged sources/code and repeat. No real links, IDs, aggregates, stderr or manifest in chat. Do not use the synthetic helper query() for production.

## Synthetic checks

Base fixture selections and M23–M26 components against established JSON, new fixed expected per-action selections and exact counts, plus brute-force independent reference for every output field. Includes repeated SKU, same timestamp ties, equal-to-action exclusion with earlier winner, future query, invalid times, unknown arrays, outside results, case-sensitive IDs, separate file versions sharing row numbers, repeated action payload, purchase without add, negative/zero epoch, window boundary timestamps (only unrestricted model tested here), 07.1 and 07.2 fixtures, empty, no actions, no search, shuffled and repeated execution. First-touch/window/relaxed selection validation deferred to 07.5; M15 and KPI SQL to 07.4. No production permission prompt needed after user blanket approval, but PASS synthetic and production preflight remain required.
