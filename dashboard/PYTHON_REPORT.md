# Search Analytics | Local Python report

This is the static visualization fallback for stage 11. It does not depend on Metabase, PostgreSQL, JDBC or new database objects. It uses the previously audited `run_dashboard_111b.py` for local loopback verification and a read-only HTTP session (`readonly=1`). No installation or external HTTP request is performed. Existing analyst credentials are entered through hidden input; this is a personal local report, not a separate BI service account or a substitute for RBAC.

From the repository root in PowerShell:

```powershell
.\.venv\Scripts\python.exe .\scripts\run_dashboard_python.py
```

Open the `OPEN_LOCAL` path in an offline browser. HTML is self-contained with CSS and SVG; if Matplotlib is already installed in the virtual environment, a PNG is also generated. Output is written to a new Git-ignored subdirectory of the existing protected `data/metrics/dashboard_112b/`. Never publish the real report or screenshots; no permission to share the derived data has been obtained.

## Data and validation

Only the pinned publication from 10.5b and 10.6 is used; registry marker, hash and local endpoint checked. Sources: `mart_bi_kpi_snapshot_metric`, `mart_bi_kpi_day_metric`, `mart_bi_funnel_snapshot`. Snapshot rates M01/M05/M06/M07/M09/M18 checked from exact integer components; M08 from four components. M09 and M18 linked by known-click population. Day-level M09/M18 must be query_timestamp, unique per day and reconcile including unknown time to snapshot; chart shows known dates only. M15 last_touch checks four stages, monotonic counts, stage denominators and rates. Ambiguous or invalid sections are explicitly unavailable. No reattribution or raw joins. This is not a new complete exact reconciliation of all marts. The previous historical audit remains the basis. `PYTHON_REPORT PARTIAL` means some sections are unavailable; inspect safe status codes rather than publishing an incomplete report as complete. `PYTHON_REPORT PASS` means the selected source controls and HTML creation succeeded, not a full BI-stage PASS. Visual inspection remains manual. Static report, not interactive BI; no date filters, Metabase RBAC, benchmark or backup/restore validation.

## Independent synthetic demonstration

```powershell
.\.venv\Scripts\python.exe .\scripts\run_dashboard_python.py --synthetic
```

No database connection in this mode; independent hand-written numbers, visibly labelled synthetic. Output stays under Git-ignored `data/metrics/` by default. Only independently generated synthetic visuals may be considered for portfolio publication, after inspecting them. Real results, credentials, source IDs, local manifests and exports must remain local.

Presentation: Russian business labels and explanations are displayed in HTML/PNG; technical metric IDs remain in source and logs.

The HTML methodology section is maintained separately in the private conclusions document. Per-block unavailable states and console validation statuses remain visible. Synthetic labeling and local-publication restriction remain in the HTML.

The portfolio revision permits a descendant of the audited stage-10 commit, rather than requiring HEAD to be exactly that commit. The pinned marker and live registry checks remain mandatory. A clean clone can run the synthetic mode without ClickHouse or pre-existing local output directories. The historical 11.1b runner is preserved as the source of the read-only connection helpers; its standalone audit command is tied to the historical stage-10 state.
