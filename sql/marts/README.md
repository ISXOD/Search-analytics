# Stage 10.1a | Read-only inventory

Drafts in docs/marts_dictionary.md and docs/bi_semantic_contract.md. No DDL in this package. Extract to repo root, preserving paths. Run from repo root in PowerShell:

```powershell
.\.venv\Scripts\python.exe .\scripts\run_marts_101a.py --inventory
```

The runner first checks synthetic inventory guards, then pinned manifests, selected compact input hashes and cross-anchors, code, TSV headers/known keys, statistics inventory, dictionary, current HEAD/status/ignore, actual ClickHouse objects/SHOW CREATE/DESCRIBE/SHOW GRANTS, current raw counts and source versions, resources. Uses existing client with readonly=1. Captures errors without displaying raw data. Local `data/metrics/marts_101a_*/inventory.json` and manifest contain sensitive provenance and stay local. Send only console status lines. Do not share inventory or manifests. No production writes or Git changes. The 10.1a PASS does not certify view expression equality, complete grants semantics, all typed fields, KPI reconciliation, or performance. Large unused JSONL not hashed; verify before use if detail needed. If STOP, do not proceed. Next: 10.1b local semantic review, finalize mapping and approval; no DDL until separate approval.

## 10.1b | Physical review (no writes)

From repository root, after successful pinned 101a run:

```powershell
.\.venv\Scripts\python.exe .\scripts\run_marts_101b.py --review
```

This revalidates the compact input chain and pins the previous inventory, checks typed TSV rows and cross-file logical key uniqueness, checks JSON comparison/peer/scenario keys and count ranges, rechecks source versions/counts, compares current VIEW select definitions to tracked SQL using server `formatQuery` (strict canonical equality; a difference stops the run, not necessarily proof of semantic drift), verifies raw sorting/primary keys and compares `CHECK GRANT` results in the forced `readonly=1` session and the ordinary analyst session, because readonly can mask write privileges. The ordinary session executes only four fixed `CHECK GRANT` statements and one fixed settings SELECT; no session settings are changed. The runner reports only the permission flags and `readonly`/`allow_ddl` values, stops if the ordinary session is restricted or lacks a required database-level privilege. These checks do not prove that future writes succeed or authorize writes. No DDL, no inserts, no new database objects, no grant changes. No real values printed. Physical plan and manifest under a new git-ignored `data/metrics/marts_101b_*`; do not share these files. If STOP, share only safe terminal status, never SQL errors or inventory content. No automatic cleanup or Git operation. `--reference-only` tests fixture roundtrip without server. Local compact source bytes are not measured compressed mart bytes. Full target schema, JSON projection and DDL/INSERT/roundtrip synthetic testing are 10.2; production requires explicit approval after that gate.

Grant probe revision 2: explicitly cast readonly and allow_ddl to numeric SQL types; strictly normalize JSON integer/string and Bool encodings for Boolean flags only. Reject unexpected types and values, do not relax default session/grant requirements. Regression tests run before full review; no settings changed.
