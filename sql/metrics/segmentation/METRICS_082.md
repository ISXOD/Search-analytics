# 08.2: category and price snapshot

Run from the repository root in PowerShell:

```powershell
.\.venv\Scripts\python.exe .\scripts\run_segmentation_082.py --approve-production --membership-run data/metrics/segmentation_081c_20261214T010732Z_873a474d
```

Without flags: synthetic only. No new dependencies, SQL, database connection or persistent database objects. Verify the 081c PASS manifest and hashes of its four outputs; trust the verified frozen membership, not a new verification of the database or upstream raw. All existing run directories remain unchanged.

## Metric contract

M27: distinct query-segment pairs with matched_click in K / pairs with result in K. M28: distinct query-segment pairs with purchase in E / pairs with result in E. Model last_touch only for M28. For price_bucket the same record IDs identify **analogues**, disambiguated by segment_type; do not label them category KPIs. No new official metric IDs. `not_applicable` model for M27, no attribution. All three category levels independent; do not sum children. Price 0 valid; explicit unknown statuses remain separate. Include zero-denominator rows for every dictionary entry, including all 11 price buckets. No category names invented. No optional grouped price intervals until distribution review.

`category_price_snapshot.tsv`: UTF-8 TAB header, literal `\N` null, percentages from integer components. Grain `(record_id, model_id, scope, date_basis, period_start, segment_type, segment_status, segment_key)`; scope snapshot, basis full_query_snapshot, period bounds NULL. Segment key numeric for known price, string for known category, NULL for diagnostic statuses. Coverage = denominator / |K| or |E| respectively, percent. Segment populations overlap; coverage is membership coverage, not an exclusive traffic share. Denominator statuses empty (0), do_not_rank (1–29), small_warning (30–99), preliminary (100+). No inference of significance. `category_price_control.json` holds distinct global query counts and aggregate membership counts for controls; do not sum overlapping segments. Reference choice and opportunity_count deferred to 08.6. `source_metadata.tsv` copied from 081c; `manifest.json` hashes inputs, code and outputs, records phase timings.

## Validation and performance

Dense integer counters in a single primary pass; independent Counter aggregation over the same compact file in the second pass. Primary validates unique technical query keys, population flags, array IDs/uniqueness and subset relations. Reconcile K/E/Q, purchased queries (M25 numerator), result memberships and all kind totals with verified 081c distribution profile. Compare every integer component to independent counts and serialized canonical output byte-for-byte; this is a compact independent repeat, not a repeat of 081c or a separate raw attribution validation. Synthetic test also reverses row order, checks all segment membership sets from fixture, original category and price expected values, overlap, NULL, negative guards. No full upstream recalculation. Single process deliberately chosen for this light aggregation; actual runtime not yet measured. Report elapsed progress every ~10 s while processing; final timings per pass. No real aggregate values printed. Output stays under git-ignored `data/metrics/`. No extra dependencies. No changes to earlier code or files. If any guard fails no PASS manifest should be used.
