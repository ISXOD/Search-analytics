# Stage 09.1b | Frozen comparison plan

Depends on PASS 09.1a and `docs/statistics_protocol.md` 0.1. Methodology KPI 1.0 remains unchanged. This gate performs no SQL, new inference or attribution and does not change upstream files. All outputs with real components, identifiers, peer sets and hashes remain in git-ignored `data/metrics/`.

## Run (from repository root, Windows PowerShell)

```powershell
.\.venv\Scripts\python.exe .\scripts\run_statistics_091b.py --approve-production
```

Without the flag only synthetic tests run. With the flag the same tests must pass before accessing production inputs. If a STOP is printed, do not bypass it or replace pinned paths with latest. Report only status lines (not actual plan/manifest contents). The script does not use or print credentials, KPI values, category codes, candidate counts or observation dates. Do not stage the unrelated deleted prompt files.

## Gate

1. Fixed run directories 06, 071–078, 081b/c, 082–087, statuses, source metadata and selected manifest anchors. Recheck recorded code hashes for 06, 078, 081b/c and 082–087, including specifications/fixtures where present. 06 uses its original specific success string rather than PASS.
2. Verify membership and session-input byte hashes against the selected output and consumer manifests; check first JSONL object schema. Hash the dictionary and verify contiguous run-local IDs; validate the full dictionary. Full per-row and session reconciliation belongs to 09.2, not this schema probe. Hash cache avoids repeating the same file within a run; file metadata guards ordinary concurrent writes. This is not a full live-DB fingerprint.
3. Recompute compact opportunity/weekly/shortlist via the existing verified 086/087 functions, compare serialized artifacts; independently check exact rational peer reference arithmetic. Cross-check M25 and M06 disjoint segment component sums against 078 and 06. Do not sum overlapping category members.
4. Freeze all four families in protocol 0.1 (M25/result_size, M28/category_l1, M28/price_bucket, M06/search_count), including both signs and zero gaps, plus excluded focal inventory. Freeze up to two shortlist candidates in slot order, no new outcome-based selection. An empty shortlist is valid. Fix peer pools at the snapshot; all eligible pooled comparisons remain in the family. For category/price use the exact dictionary mapping. No p-values or CI are calculated here.
5. Verify the 078 action artifact index against upstream manifest expected hashes. Actual bytes of large alternative/main action links, control, catalog, session times and boundary components are intentionally deferred until 09.4 (or earlier if required); they must be hashed before reading. Never claim these byte checks have passed at 09.1b.

## Outputs

One new directory `data/metrics/statistics_091b_<UTC timestamp>_<suffix>/` with:

- `comparison_plan.json`: protocol_version, methodology_version, alpha, ci_level, seeds/draw budget, guards, practical thresholds, pinned_runs, protocol_sha256, deferred_sensitivity_inputs_sha256, family_size, family_groups, selected, status and limitations. Each family group has metric/type/model, `entries` with segment status/key, nullable membership ID, exact n/d/population denominator, rate/coverage, reference rule and exact pooled reference components (NULL for median), reference/gap percentages, eligibility and exclusion reason, selected flag. `peer_pool_entry_indices` references the group's zero-based entries; exclude focal index if present. All entries use deterministic sort by status and textual key. `selected` references group + zero-based `entry_index`, in fixed slot order. `family_size` counts only `in_family=true` entries. The plan is private, not Git-safe. Median peers retain their separate components, not a pooled denominator.
- `source_metadata.tsv`: frozen input metadata, not proof of current database state.
- `manifest.json`: checks=PASS, methodology_version=1.0, protocol_version=0.1, input/output SHA256, timing and basic resource metadata. No PASS manifest is issued on a failed gate. Reverify relevant artifacts and plan hash before 09.2; do not overwrite or select latest automatically.

Synthetic tests check exact pooled/median references, all family membership and exclusions, slot selection and deterministic ordering, negative guards, temporary-file manifest/anchor/code verification and tamper rejection. These tests are not a full production fixture or evidence of live source stability. `stage09_091b_production: PASS` means only the frozen-input and plan gate succeeded.
