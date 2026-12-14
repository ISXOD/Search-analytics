# Stage 10 | Final operational record

10.1a through 10.5b reported PASS on the local server. Stage 09 commit b39089b is confirmed; stage 10 Git commit is pending until local 10.6, staged audit and commit log. All directories listed are local run identifiers, not observation dates. Do not select latest automatically or upload local files.

| Phase | Pinned directory under data/metrics | Outcome |
|---|---|---|
| 10.1a | marts_101a_20261214T041219Z_ed1a5eff | read-only inventory |
| 10.1b | marts_101b_20261214T042841Z_d4b8fb5e | physical contract and grants |
| 10.2a | marts_102a_20261214T043759Z_a2192feb | typed schema and DDL dry-run |
| 10.2b | marts_102b_20261214T044335Z_f055d0b95dd1 | synthetic server integration |
| 10.2c | marts_102c_20261214T045351Z_e55543b2 | 22 empty permanent tables |
| 10.3 | marts_103_20261214T050054Z_71672b52 | 10 base/funnel facts reconciled |
| 10.4 | marts_104_20261214T050750Z_e0778f4c | 11 remaining facts; all 21 reconciled |
| 10.5a | marts_105a_20261214T051706Z_5c8397a5 | 59 slices, repeat no INSERT, direct benchmark |
| 10.5b | marts_105b_20261214T052511Z_e7d146a1 | 59 views, registry single PASS, paired benchmark |

10.1b grant fix: forced readonly=1 masked write privileges; explicit UInt casts plus strict JSON normalization corrected the probe. No privileges changed. All actual DDL/INSERT followed explicit user approval. Test tables/views are retained. The final deployed interface supplements the original hashed design documents; do not edit those documents to retroactively alter historical manifests.

## Finalization and Git

From repository root, using the existing stdlib environment:

```powershell
.\.venv\Scripts\python.exe .\scripts\finalize_marts_106.py --finalize
```

The finalizer audits the pinned chain, exact publication intent and marker, paired benchmark summaries, live source counts/versions, 22 schemas, 21 facts and 59 views. No SQL DDL/INSERT or Git staging. It writes `docs/marts_deployed_interface.md`, updates `docs/PROJECT_CONTEXT.md` preserving sections 1–15, and saves `marts.local.md`, `git_allowlist.json`, `manifest.json` under a new git-ignored `marts_106_*` directory. A STOP is not grounds for rerunning publication or dropping objects. Share safe terminal status only. Finalizer is deliberately one-shot for the original context; if interrupted during local file generation, inspect files before retrying.

Stage exactly the 25 safe paths from the generated allowlist after PASS, check `git diff --cached --stat`, `git diff --cached --check` and exact staged path/content set; never git add . or include deleted stage07/08 prompts, `.env`, local results, manifests or build IDs. Commit after review and confirm actual git log/status. No invented commit hash. The existing upstream trailing whitespace in statistics_output_schema.md is not modified.

## Published interface / operation

`docs/marts_deployed_interface.md`: all actual physical fields, keys, view names and fixed filters. `docs/bi_semantic_contract.md`: authoritative semantic constraints. `reports/marts.md`: safe technical report. `data/metrics/marts_105b_20261214T052511Z_e7d146a1/registry_marker.json`: approved local build ID (never transmit). Pin the same build explicitly in all BI queries. Production registry marker controls visibility but is not a transaction; concurrent loaders are not supported. An earlier verified build can be selected explicitly, no max/latest and no deleting old versions. Synthetic rollback PASS only; no previous production build. Future refresh requires a new reviewed plan/ID, complete reconciliation before registry insert, and separate approval for cleanup. A changed raw snapshot requires new DQ and downstream recalculation. Stage 11 starts with read-only BI choice and security review, not external export or recomputation.
