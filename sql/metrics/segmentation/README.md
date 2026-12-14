# Stage 08.1a | Synthetic catalog and membership contract

Methodology 1.0. No real data used. No database connection in the synthetic runner.
Extract the package into the repository root; do not replace existing scripts or fixtures.
Run ` .\.venv\Scripts\python.exe .\scripts\run_segmentation_081_synthetic.py` from the repository root.
Requires existing `scripts/run_funnel_071_synthetic.py` and the two original metrics fixtures.

## Logical grain

Catalog: one row per exact valid SKU (case-sensitive HEX64). Technical keys must be unique, as must SKU. The Python dictionary implements left-lookup semantics: an absent SKU gets an explicit catalog_missing status. No ANY JOIN. Category prefix levels are independently derived. Missing category and missing second level are different. Price 0 is valid. No names or monetary prices inferred.

Membership grain: `(query_source_file_version, query_source_row_number, membership_kind, segment_type, segment_status, segment_value)` with nullable segment_value for unknown. The in-memory implementation is per query, not a persistent SQL object. Types: category_l1, category_l2, category_path, price_bucket. Kinds: result, click (all recorded clicks), matched_click (intersection for comparable lists), purchase (already selected primary-model purchase links). No inferred result membership for missing/invalid or empty lists. The query itself must remain in Q for later coverage diagnostics. Do not sum overlapping segment memberships. Recompute distinct parent membership. Purchase membership must be a subset of matched_click and result; duplicate SKU/action entries cannot inflate it. E/H filtering is applied by the caller, not by the catalog or membership function.

The synthetic runner uses the existing fixture normalization and known selected links. Checks explicit L1 key sets, all expected category and price components, extra unknown/duplicate/case-sensitive tests and repeated membership computation. It is not a test of live SQL, full snapshot provenance or actual attribution links.

`00_catalog_input.sql` is a prepared projection only; do not execute until the next 08.1 block verifies local manifests, resources, source metadata and schema. Production runner, full Decimal and raw/staging key reconciliation, bounded-memory stream checks, output manifest and distribution profiles are still pending. No permanent database objects are authorized. Do not commit local data or send real aggregates.
