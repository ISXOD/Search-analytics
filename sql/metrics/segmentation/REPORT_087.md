# 08.7: local analytical report and visualizations

From the repository root in PowerShell:

```powershell
.\.venv\Scripts\python.exe .\scripts\run_segmentation_087.py --approve-production
```

Without flags: synthetic only. Pinned runs 081c through 086, use compact outputs only. No database connection, no reading large query/action/session streams, no new dependencies, no new persistent objects. Existing runs unchanged. Real results stay local. Output paths under a new git-ignored `data/metrics/segmentation_087_<UTC>_<id>/` directory:

- `segmentation.local.md`: report with exact integer components, displayed percentages, coverage, denominator warnings, references, diagnostic gaps, weekly comparisons and up to three conditional hypotheses from the verified shortlist.
- `segmentation.local.html`: same report with offline HTML/CSS bar charts; no network resources. Open locally. Not a BI dashboard or a public portfolio artifact.
- `source_metadata.tsv`, `manifest.json`: provenance, hashes and performance. Do not publish.

## Report contract

Result size and full-session count distributions (fixed bins, common exact registered and unique result lengths); CTR/purchase by result size with coverage M18/M21/M22/M20; M04/M05/M06/M07/M24 by search count and session type; M13–M15 cumulative stage 4 by search count; M27/M28 category L1/L2/path and price analogues separately. For category plots show top ten present categories per level by M27 denominator, diagnostic statuses, and any shortlisted category; full snapshot remains in 082. Show all price groups. Do not infer technical list cap, category names, causal effects, order counts or true zero results. All percentages display n/d, coverage, denominator status. NULL remains undefined; low denominator warnings retained. No sum of overlapping categories, no rank across metrics. Diagnostic top three per metric and segment type independent of weekly filter, then actual shortlist. Shortlist may be empty; do not manufacture hypotheses. For each candidate show peer rule, components if pooled, gap, opportunity_count, weekly comparisons, relevant additional diagnostics, alternatives, data needed, proposed test and success metric. Search-count hypothesis requires prospective eligibility, not future total search count. Graphs for each candidate separate from other KPI units. Stated test ideas conditional, not actual validated hypotheses. Stage 09 must address statistical significance, cluster dependence, multiplicity and targeted sensitivity to alternative attribution and boundary scenarios as warranted; 087 does not recompute these. Weekly category L1 peer universe differs from snapshot. No new methodology version or KPI IDs.

## Checks

Verify 081c–086 PASS manifests and required compact output hashes, anchored 086 input hashes and matching source metadata. Rebuild exact 086 opportunity/weekly output and shortlist on compact tables, compare canonical bytes and JSON candidate records. Cross-check result bins and exact length histograms against known population, session count histogram against M01 denominators, displayed rate/coverage/denominator status against components. Repeat deterministic report rendering. Synthetic tests exercise original result/session fixtures, category/price expected components, zero shortlist, synthetic supported candidate, hypothesis branches, negative shortlist guard and HTML escaping. Real production has not been run in the assistant environment; only user logs can confirm. Source metadata is not a new live database fingerprint. New real reports must not enter Git. 08.8 will produce separate safe documentation.
