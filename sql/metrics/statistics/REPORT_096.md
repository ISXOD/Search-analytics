# 09.6 | Local statistical report and synthetic notebook

From repository root (Windows PowerShell 5.1, Python 3.13):

```powershell
.\.venv\Scripts\python.exe .\scripts\run_statistics_096.py
.\.venv\Scripts\python.exe .\scripts\run_statistics_096.py --approve-production
```

First command is synthetic only; second repeats synthetic guards before local rendering. Uses the explicitly pinned 095, 094, 093, 092b, 092a and 091b manifests and compact outputs; checks SHA-256 once per file, upstream anchors and matching source metadata. No DB, no raw scans, no new inference or change in frozen selection. Reconciles comparison inventory, exact focal/peer components, Holm and experiment screening/power, validates previous experiment report and deterministic HTML/MD rendering. Verifies notebook hash (do not modify before this run), empty saved outputs and executes synthetic code cells in-process; does not install or launch Jupyter on the user's computer. A separate optional Jupyter session may open notebook from repo root or notebooks/ if dependencies already available. Do not save real data or local outputs to notebook. No new runtime dependencies; existing requirements files not changed.

Expected output includes `096 synthetic_render_escape_and_empty_guards: PASS`, `096 synthetic_full_report_and_reconciliation: PASS`, `096 synthetic_notebook_cells_and_clean_output: PASS`, `096 pinned_compact_inputs_and_metadata: PASS`, `096 exact_inventory_holm_and_design_reconciliation: PASS`, `096 deterministic_local_report_and_git_guard: PASS`, and `stage09_096_production: PASS; experiment_tested=false; server_tested=false; visual_review=false`. Do not send reports, validation JSON or manifests to chat; send safe stdout only.

Outputs in new `data/metrics/statistics_096_<timestamp>_<suffix>/`: statistics.local.md, statistics.local.html, report_validation.json, source_metadata.tsv, manifest.json. Offline HTML with table scroll and inline SVG; open the exact printed run path locally in browser. Inspect summary, selected/empty case, NULLs, peer components, CI plots when available, scenario charts, candidate screen and future experiment. Do not send screenshots. Visual review is separate from render PASS and remains not_run in immutable manifest; confirm manually without real values. If failure, do not overwrite previous runs or stage generated local artifacts. Safe docs and notebook only may be committed after final validation. See docs/statistics_output_schema.md.
