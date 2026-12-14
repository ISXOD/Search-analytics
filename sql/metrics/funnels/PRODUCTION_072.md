# Stage 07.2 | M14 production validation

Methodology 1.0, `metrics_spec.md` section 6. Requires the verified stage-06 final directory, verified 07.1 run and explicit user approval. No persistent database objects. Outputs are local only, in `data/metrics/funnel_072_<timestamp>_<suffix>/`. Do not share TSV/JSONL, source fingerprints, stderr, or manifest. Only status lines may be shared.

## Independent control
`05_control_m14.sql` reduces valid-time C+, add and purchase records to timestamp buckets per session. A strictly prior query and strictly later purchase around an add bucket establish one coherent chain. Including the current bucket gives weak chains; subtract strict chains to count tie-only sessions. The control uses windows instead of the primary SQL's add arrays. A bucket contains unique (session, timestamp); same-time query and action are excluded from strict windows. Only relevant valid events enter this control; N1/N2 remain in the primary full-snapshot SQL and are reconciled to M13. No SKU or catalog condition.

`06_m14_resource_preflight.sql` counts valid add records and the largest per-session group before the main calculation. The conservative guard stops above 100,000 adds per session or 16,000,000 valid adds overall (raw Int64 payload about 0.8 MB / 128 MB respectively, not peak memory). These are engineering thresholds, not data filters or guarantees. If exceeded, redesign the physical strategy; do not truncate groups or increase query limits blindly. Window control also subject to 3 GiB / 300 s, one thread, external sort/group by 512 MiB. Window partition memory is not guaranteed to spill. Stop on failure; inspect local stderr, share only safe error code/status.

## Reproduction
From repo root, after explicit approval:

```powershell
.\.venv\Scripts\python.exe scripts/run_funnel_072_production.py --base-final "data/metrics/final_20261213_191259" --m13-run "data/metrics/funnel_071_20261213T193756Z_8732e41e" --approve-production
```

Runner repeats existing M14 synthetic tests and independently compares new SQL control and resource SQL to seven synthetic scenarios before real fact reads. It verifies relevant prior manifest hashes, source metadata, exact technical keys, population counters, stage containment, loss/rate components, tie diagnostics, repeat result, and unchanged input/code/source metadata. Writes `funnel_m14.tsv`, `source_metadata.tsv`, `manifest.json` and intermediate logs locally. Metadata is file-version provenance, not full database content fingerprint; do not mutate sources during execution. Query log statistics are not captured by this runner. A directory without successful final status is not a validated result. `--reference-only` tests Python validation without ClickHouse or real reads.
