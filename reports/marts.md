# Search Analytics | Data marts (safe technical report)

## Objective and outcome

Stage 10 builds a local ClickHouse analytic layer from the validated stage 06–09 compact outputs. The production 10.5b execution reported PASS: 21 fact/diagnostic MergeTree tables, one build registry, 59 ordinary BI views, exactly one registered PASS build. This is a technical validation, not a finding about search performance. No dashboard, BI connection or new KPI is claimed. The 10.6 finalizer re-audits the published state before Git preparation; see the local manifest for its result.

## Design

Aggregate-first; fourteen typed TSV projections and seven typed JSON projections. No session/query detail or bridge, no new raw join or historical recalculation. Logical key contains build_id and grain-specific dimensions; nullable sorting keys use a null flag plus typed fallback. No automatic uniqueness constraint: exact key checks before and after INSERT. No explicit partitioning or materialized view. Source/run provenance in physical tables is excluded from BI-facing views. Bounded JSONEachRow batches, exact integer and NULL roundtrip; finite Float64 tolerance 1e-9. A registered build has exactly one PASS marker; explicit build pinning across all BI datasets is mandatory. Read-only BI role and network/driver tests are deferred to stage 11. No changes to raw/staging/grants/configuration.

## Verification

- 10.1a/b: pinned manifests, hashes, source versions/counts, physical schema, definitions and grants. Count/version check is not a full raw fingerprint.
- 10.2a/b/c: typed projections, synthetic server roundtrip, invalid/partial/duplicate controls, creation of 22 empty production tables.
- 10.3/4: 21 facts reconciled with stage 06–09 keys/components; SQL day-to-week M05/M08/M09/M15 and segmented M09/M25/M06/M15; opportunity, fixed peers, sensitivity and experiment consistency.
- 10.5a/b: repeated no-write loading decision, 59 semantic slices, publication gate, actual view definitions and full-row reconciliation after publication. Synthetic selection of two builds and rejection of invalid markers passed; production rollback not tested (first build). No automatic cleanup or multi-object transaction. Retain synthetic test objects outside BI.

## Performance

Five fixed workloads, direct 5 trials each (10.5a), then paired direct vs deployed VIEW 5 trials per variant (10.5b), max_threads=1. First observed trial is not cold; cache state uncontrolled. Repeat median and range exclude first trial. Wall covers Docker/client/query/transfer, excludes local parsing. Query-log counters are conditional on availability. Active parts size, resources, loading and hash times saved locally; no raw baseline or end-user BI latency claim, no thread sweep. Actual numeric measurements are not in this report; see git-ignored `marts.local.md` and original benchmark JSONs.

## BI guardrails

M10/M16/M17 blocked; M11 observed proxy; M20 explicit empty list, not Zero Results Rate. Rates from sufficient components only over compatible disjoint grain, no AVG/SUM of rates. M08 uses four components. Fix scope/model/date_basis/stage; separate day/week/snapshot/boundary; unknown period, absent row and zero denominator distinct. Category/price overlap: no totals or arbitrary cross-filter; frozen peers/opportunity/CI/p/Holm and sample size not additive. Opportunity is diagnostic, not causal uplift; statistics exploratory; future experiment not_run. No raw KPI, statistical effect, shortlist or category key disclosed. Exact schema and view names: `docs/marts_deployed_interface.md`; metric/filter rules remain in immutable `docs/bi_semantic_contract.md` and `docs/metrics_spec.md`.

## Next

Select a local BI implementation with verified driver and licensing; separate minimal access role and approved local topology. Build distinct dashboards/datasets with explicit build pinning, verify each card/filter against local SQL and review visually. No real data or derived results in cloud/portfolio without written permission from Coveo. Use separate synthetic data and an unmistakable demo label for public demonstration.
