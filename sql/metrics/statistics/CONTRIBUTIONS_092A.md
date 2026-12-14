# Stage 09.2a | Full-session statistical contributions

Protocol 0.1, KPI methodology 1.0. Depends on the confirmed frozen 091b run `statistics_091b_20261214T025556Z_02f3e5e5`. No SQL, no new attribution, no inference, no package installation. Do not edit the pinned plan or upstream outputs. All outputs private under git-ignored `data/metrics/`.

## Run (PowerShell from project root)

```powershell
.\.venv\Scripts\python.exe .\scripts\run_statistics_092a.py --approve-production
```

Without the flag: synthetic tests only. With it, selftest first; STOP on mismatch. Send only console status, elapsed times, technical run directory; do not send output files, real counts, dictionary codes or hashes. No manifest with PASS is created after a failed gate. Partial run directory may remain; never use it without PASS.

## Inputs and exact reconciliation

Verify selected 091b input hashes, its plan and metadata output hashes, protocol, relevant previously hashed code, and 074/081c manifest anchors and file hashes. Verify the frozen run mapping, every dictionary ID for L1 and price, family order and peer pools. No live DB fingerprint, no check of deferred sensitivity bytes in this substage. Read `session_input.jsonl` and `query_membership.jsonl` once after hashing, merge by sorted session ID. Check full-session counts, global query keys, population/status flags, known vs missing lengths, membership subset, duplicate IDs and all-session population totals. `e_rows` from 074 counts comparable, valid-time queries *before* H restriction; `in_e` includes H. Use all validated queries, not just selected candidates, and all frozen family entries including excluded diagnostics. M25 numerator = query with nonempty purchase membership, M28 numerator = purchase membership for that exact result segment, M06 numerator = any purchase record in H. No direct raw JOIN. No causal inference.

Reconcile each exact n/d with frozen 091b components (checked against 082/083/084/086), M06 and M25 disjoint sums with global components, and population/M25 with 081c distribution profile (previously reconciled with 06/078). Do not sum categories or price segments for an overall KPI. Repeat compact output aggregation with independent separate counters; check SHA256 writer/readback equality. No second full upstream computation. Guard disk space and per-session query/membership volume; report progress every ~10 s during heavy phases.

## Outputs

- `component_index.json`: schema_version=1.0, protocol_version=0.1, plan hash; ordered list `component_order` maps zero-based component_id to record_id, segment_type, segment_status, segment_key, original `entry_index`, expected_n/d, population_denominator. This is local data, not a public dictionary. `entry_index` is local within the frozen family group; component_id spans all four groups.
- `session_contributions.jsonl`: one row `[H_session_ordinal, [[component_id,n,d],...]]` for each observed H session, ordinal starts at 1 in ascending session ID order; no original IDs. Sorted unique triples with d>0, 0<=n<=d, absent component means (0,0). Includes all H sessions, even if none of their queries is in E; M06 contributes exactly once. Sessions outside H have no contribution to any frozen comparison; not written. Never treat a sparse absent component as a negative outcome. For a focal + fixed peers, use only rows with at least one contributing denominator among them. This is the union G of clusters for that comparison, not all H. Preserve same row for joint covariance / joint bootstrap. Multiple distinct segment memberships of one query remain within one cluster. Do not resample entries independently.
- `component_diagnostics.json`: `fields` = n,d,contributing_clusters,sum_d_squared,max_d,event_clusters,failure_clusters; ordered `components` aligned to component_id, global H row count, population counters. Effective cluster count = d^2/sum_d_squared when denominator positive; max share = max_d/d. Event and failure clusters can overlap. These are marginal diagnostics, not the diagnostic counts of pooled reference: aggregate peers inside each session first and then derive diagnostics. Never sum their cluster counts or sum_d_squared for a pooled reference.
- `source_metadata.tsv`: frozen source metadata. `manifest.json`: exact input/output hashes, PASS after reconciliation and compact repeat, per-phase wall and Python CPU time. Not a current DB fingerprint, not inference.

## Tests and next block

Synthetic hand-enumerated sessions cover multiple queries per session, overlapping categories and prices, positive purchase, non-purchase, known empty, unknown lists, search-only, browsing-only, H without E, empty segments; compare exact n/d and cluster diagnostics and serialized round-trip. Reject duplicate query keys, duplicate memberships, repeated compact ordinal and stream mismatches. Synthetic PASS checks arithmetic and guards, not actual input data. Production requires local execution.

09.2b will benchmark the *statistical* computation on the same deterministic bounded subset of whole contributing sessions / draws at 1,2,4,6 workers, with identical seeds and deterministic reduction. Extraction stays streaming and single-process because it is a sorted merge with bounded memory. Consider compressing identical complete contribution vectors into frequencies: for a given fixed comparison, multinomial draws over the distinct vectors with probabilities proportional to their original multiplicities are exactly equivalent to sampling G sessions with replacement (not a reduction in production population). Test against brute force; benchmark before selecting implementation. Do not set production sample size or B from runtime alone. No actual benchmark, CI or p-values in 09.2a.
