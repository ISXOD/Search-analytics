# Stage 07.1 production gate

Requires the original stage07_1.zip files, a verified stage-06 final directory,
explicit approval and a successful synthetic rerun. No persistent database writes.
From the repository root (PowerShell 5.1):

```powershell
.\.venv\Scripts\python.exe scripts/run_funnel_071_production.py --base-final "data/metrics/final_<actual_timestamp>" --approve-production
```

The path must be the actual verified stage-06 final directory, not an arbitrary
latest directory. The runner compares source metadata with stage 06, checks all
three staging technical keys, runs M13, independent preaggregated LEFT JOIN
control and a separate query-population control, reconciles exact counts with
stage 06 and repeats M13. Source metadata and code/input SHA-256 are checked again.
All production artifacts, SQL responses and SQL error details are stored only
under a new git-ignored `data/metrics/funnel_071_*` directory. Only statuses and
local paths are printed. No real values, source versions or manifest in chat/Git.
On failure, no PASS manifest is issued; stop and diagnose locally. The source
metadata is a version check, not a complete fingerprint of the database.
The resource limits are unchanged; no automatic retry or increase on OOM.
The separate query-population control uses exact distinct session IDs and an
independent filter/distinct implementation of I(q). The session control joins
only two preaggregated one-row-per-session relations with a spillable grace hash
join, not raw facts. The primary SQL remains unchanged. M13 is not a time funnel.
