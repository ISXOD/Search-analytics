# 07.4 production: M15 and M23–M26

Methodology 1.0, strict whole-session Last-touch. No permanent ClickHouse objects or edits to previous SQL. Real files stay in ignored `data/metrics/` only, do not publish or send to chat.

## Run

From the repository root in PowerShell, with the verified prior directories:

```powershell
.\.venv\Scripts\python.exe scripts/run_funnel_074_production.py --base-final "data/metrics/final_20261213_191259" --m13-run "data/metrics/funnel_071_20261213T193756Z_8732e41e" --m14-run "data/metrics/funnel_072_20261213T200929Z_39f2b0e9" --attribution-run "data/metrics/funnel_073_20261213T202349Z_b33877af" --approve-production
```

Only status lines can be shared. Stop on FAIL; do not use partial output or print SQL stderr (may contain data). `--reference-only` runs the new local synthetic tests without ClickHouse or production reads. On the full command, the existing 07.4 ClickHouse synthetic suite and new local and compact SQL tests must pass before production reads. The local SQLite and streaming tests were executed in the authoring environment; the newly introduced ClickHouse session export still needs the actual local synthetic gate.

## Physical implementation

- Verify the 07.1/07.2/07.3 manifest input/output hash chain and source metadata relative to 06, exact technical keys, previously verified 07.3 resource estimates, local disk guard. Source versions are not a full database fingerprint; assumes no concurrent mutation and no reuse of source version for changed content.
- `11_m15_session_input.sql`: read-only compact session export with exact counts; valid session ID, no timestamp filter for N1/N2. E restricted to H during aggregation. SQL limits: 3 GiB / 300 s, one thread, external sort/group 512 MiB.
- Reuse the hash-verified `attribution_last_touch.jsonl` and `attribution_control_stream.jsonl` from 07.3; no strict Last-touch SQL recalculation. For diagnostics only, run the tested inclusive query/action-time variant of SQL 07, replacing its single `AND 1 PRECEDING` boundary with `AND CURRENT ROW`. Its raw SQL output retains model_id `last_touch`; the dedicated filename and local model=1 mark this counterfactual, never treat it as an official model or combine its rows with the strict input. It has no effect on primary KPIs.
- `12_m15_local_sqlite.sql`, `13_m15_local_totals.sql`: standard-library sqlite3, local disk-backed intermediate, bounded Python batches, 64 MiB SQLite page cache target, file-backed temp storage, no raw action × query join. Per-action keys unique within each model; all join inputs aggregate to one row per session. Query winners distinct by both key columns. Cache is not a hard process-memory cap. No extra software. Conservative disk guard estimates space without claiming exact capacity. SQLite intermediate removed after checks; partial runs remain ignored.
- Independent stream checks each session's q/A/P components against the prior control stream, verifies exact strict rows against 07.3 Python algorithm, checks inclusive candidates/ties/winners independently by bisect, checks selected query subset E, uses chronological sweep (purchase before add at equal time for strict, reverse for weak) rather than SQL min/max; verifies exact M15 flags/components per session, rechecks M13/M14 stage counts and population totals from 06, reconciles E and click diagnostics with 07.1, and status totals with 07.3. Repeated local aggregation and independent comparison on fixed input files; no repeated production export or inclusive SQL run. Final input/code hashes and source metadata rechecked.

## Outputs

`data/metrics/funnel_074_<timestamp>/`: `funnel_m15.tsv` (stage × model × scope × date_basis × period), `attribution_metrics.tsv` (record_id × model × scope × date_basis × period), `m15_diagnostics.json`, `source_metadata.tsv`, `manifest.json`, compact session and inclusive diagnostic JSONL and local SQL/logs. Same logical columns as `10_m15_attributed_metrics.sql`. Null is TSV `\N`. Manifest PASS only after validation. `session_input.jsonl` includes session identifiers and is private. No real aggregates in public report. Inclusive/fixed links diagnostics are counterfactuals, not an upper bound or a causal result. M15 N4 requires same selected q and SKU with strict q<a<p. M25 denominator is E including eligible no-click queries; purchase rows are not orders.
