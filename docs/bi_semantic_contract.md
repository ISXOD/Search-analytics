# Stage 10 | BI semantic contract (10.1b design, not deployed)

Authority: docs/metrics_spec.md and output schemas 06–09. Scope: local BI with frozen validated aggregates; physical mapping in marts_dictionary.md and local 101b physical_plan.json. No global cross-dataset date/category slicer. Use dataset-specific selectors and fixed single build. All percentages display in percent, pp separately; source components exact. Do not expose local IDs/source hashes. Counts of records are not orders, revenue, people or sessions unless the approved population says so.

## KPI registry

| ID | Name / grain / population | Sufficient components and tooltip constraint |
|---|---|---|
| M01 | Search Adoption Rate, session U | S/U; registered search only |
| M02 | Searches per Session All, U | Q/U mean |
| M03 | Searches per Session Search, S | Q/S mean |
| M04 | Add to Cart Rate, browsing B | BA/B; repeat add counted once per session |
| M05 | Purchase Conversion Rate, B | BP/B; purchase record, not order |
| M06 | Search Session Conversion, H | BP∩H/H; all session purchases, even before search |
| M07 | Non-search Session Conversion, N | BP∩N/N; no registered search |
| M08 | Conversion Gap, H and N | 100*(sum(nH)/sum(dH)−sum(nN)/sum(dN)), not causal lift; NULL if either d=0 |
| M09 | Observed Search CTR, Kc queries | C+/Kc; known nonempty click list, including outside results; show M18 |
| M10 | Zero Results Rate | blocked; no KPI record or invented zero |
| M11 | Observed Search-Terminal Session Rate, eligible H | max(q)>max(b) / valid non-tied H; proxy, not actual exit |
| M12 | Click Entries per Query, Kc | sum length(C)/Kc; mean; repeated list entries, not physical clicks |
| M13 | Session Search Funnel, H | stage Ni,N1,Nprev; cooccurrence, not ordered chain |
| M14 | Sequential Session Funnel, H | Ni,N1,Nprev; strict time conditions, not same SKU guarantee |
| M15 | SKU-attributed Search Funnel, H | Ni,N1,Nprev; model-dependent, last_touch primary |
| M16 | Average Click Position | blocked, order unconfirmed |
| M17 | MRR | blocked, ranking relevance unavailable |
| M18 | Click Data Coverage, Q | Kc/Q; show with M09 |
| M19 | Unique Clicked SKUs per Query, Kc | sum distinct SKU within each query/Kc; mean |
| M20 | Explicit Empty Result List Rate, Kr | explicit_empty/Kr; not true zero results, show M21 |
| M21 | Result Data Coverage, Q | Kr/Q |
| M22 | Outside Result Click Rate, K∩C+ | has outside click / comparable nonempty clicked queries; show coverage |
| M23 | Search-attributed Purchase Share, P records | uniquely attributed P/P; not orders |
| M24 | Search-attributed Purchase Session Rate, B | distinct B with attributed P/B; cohort based |
| M25 | Query-attributed Purchase Conversion, E | distinct eligible query with attributed P/E; fixed attribution before filtering |
| M26 | Search-attributed Add to Cart Share, A records | uniquely attributed A/A |
| M27 | Category Search CTR, query–segment K | matched click SKU in category / result membership in K; overlapping categories/price; not impression CTR |
| M28 | Category Query-attributed Purchase Conversion, query–segment E | attributed purchase SKU in category / result membership in E; overlap; attribution first |

All rates = 100*sum(n)/sum(d) only over certified disjoint rows at fixed grain, model and scope; means omit 100. d=0 → NULL, n=0,d>0 → 0. Counts sum only disjoint components. Never SUM(value) or AVG(value). M08 uses four components (NULL normal n/d). Funnel cumulative=100*sum(Ni)/sum(N1); step=100*sum(Ni)/sum(Nprev) for same stage/model, disjoint cohorts. Loss stage 1 NULL; repeat coverage fields across stages not additive. Distinguish metric vs diagnostic. For M27/M28 category/price totals not computed across segments, even if numerator and denominator are available. M08 for 084/085 segments is NULL by source design. Session group H/N/search_only is not merely yes/no: denominator depends on KPI. Unknown status and time are separate; no implicit zero fill.

## Time and models

UTC shifted technical chronology; week starts Monday, period_end exclusive. Snapshot and boundary have NULL dates; unknown time in day/week is not snapshot. Fixed scope day OR week, never both, separate from snapshot. Day→week only same metric, basis, model and segment, with complete week coverage; compare existing week. Full-session cohort is start of whole session, not event filtering; query_timestamp and action_timestamp distinct. Date filter for a period subset may show a period-specific rate, not full snapshot. No MAX(date) implicit period. Known date filter excludes unknown only with explicit label. Attribution default last_touch for M15/M23–M26/M28; alternative models compare, not sum; M13 cooccurrence and M14 sequential fixed; relaxed model eligibility differs. Boundary scenario baseline by default within scenario datasets only.

## Filter matrix

S = supported with fixed certified grain; D = display_only (choose precomputed record, no new aggregation); U = unsupported. Date means selecting periods of the stated basis; not re-attributing or filtering events within full sessions. Each segment control is single segment by default; disjoint multi-select may only be introduced after tested component rollup. No arbitrary category multi-select or cross-cut across independent datasets.

| Dataset | Date | Search H/N | Search count | Result size | Category level/key | Price | Model | Boundary |
|---|---|---|---|---|---|---|---|---|
| KPI snapshot 06 | U | U | U | U | U | U | U | U |
| KPI dynamics 06 | S (cohort or query) | U | U | U | U | U | U | U |
| KPI boundary 06 | U | U | U | U | U | U | U | D |
| Funnel 078 | S (cohort, dynamics only) | U (H fixed) | U | U | U | U | D | U |
| Attribution 078 | S (basis per metric, dynamics only) | U | U | U | U | U | D | U |
| Funnel/attribution boundary & model comparison | U | U | U | U | U | U | D | D (boundary only) |
| Query result_size 083/085 | S (query time) | U | U | S | U | U | U (primary fixed) | U |
| Category/price 082/085 | D (L1 top-5 weekly or price weekly; others snapshot) | U | U | U | D (one level/key) | D (separate dataset) | U (primary fixed) | U |
| Session segments 084/085 | S (cohort) | S (session_type view) | S (separate search_count view) | U | U | U | U (primary fixed) | U |
| Session segment funnel 084/085 | S (cohort) | S (session_type view) | S (separate search_count view) | U | U | U | D (M13/14/15 only) | U |
| Opportunity 086 | D (snapshot or fixed weekly references) | D | D | D | D | D | U | U |
| Statistics 093 | U | U | D | D | D (L1 only) | D | U | U |
| Sensitivity 094 | U | U | D | D | D (L1 only) | D | D (available scenarios) | D |
| Experiment 095 | U | U | U | U | U | U | U | U |

Where multiple D segment columns appear, choose one segment_type dataset, never combine. L1 weekly series is restricted to fixed top-5 by M27 volume, price groups follow source; absent series not zero. L2/path snapshot only. For session_type and search_count, select one partition and verify eligible denominator. Unknown time separate. No join category fact to sessions, no hierarchy rollup via summing children. Distinct union requires approved exact detail/bridge. For segment coverage, population denominator repeats across segments; choose once per period or aggregate across disjoint periods only, not across segments. Query-level category/price coverage is not share of disjoint traffic.

## Frozen analysis and UI

Opportunity is d*max(0,gap_pp/100); fixed leave-one-out pooled or median eligible peers per 086. Display rank/reference/coverage and denominator status; no total opportunities across metrics/overlap, no uplift. Weekly reference is per frozen period; never select peers after filtering. Empty shortlist valid. Stats exploratory: pointwise CI, raw/Holm p-values, cluster assumptions, frozen family including unselected comparisons; nullable statuses visible; do not average or recompute them in BI. Sensitivity descriptive, selected comparisons only, unavailable scenario not zero. Experiment not_run; MDE/baseline/n_per_arm/power scenarios not outcomes. Synthetic simulation separate from observed data. Labels avoid causal interpretation.

## Local read-only BI interface (proposal)

Local BI only, separate page/dataset views filtered to one approved build. Avoid cross facts JOIN; dimension lookup 1:1, peers drill-down 1:N separate query. Rate expressions use nullIf(sum(denominator),0) only after matching grain/scope/model; restrict UI summaries and totals. No permissions or network changes until approved. Local driver, credentials, metadata access and actual performance verified at 10.5/11. No raw access for BI role recommended; test explicit view permissions separately. For nonadditive snapshot or statistics views display exact row, not SQL GROUP BY over arbitrary selectors. Sample SQL and executable view definitions follow in 10.2/10.5.


## BI datasets and default selectors (10.1b)

| Logical dataset/view family (proposed) | Default and permitted interaction |
|---|---|
| bi_kpi_snapshot | One row per metric + date_basis on scope=snapshot, use only authoritative 06 metric rows; D_* diagnostics separate; do not aggregate bases together |
| bi_kpi_daily / bi_kpi_weekly | Separate basis and scope, known periods selected by calendar; unknown time separate, exact component reaggregation only within a certified partition |
| bi_funnel_snapshot / bi_funnel_daily / bi_funnel_weekly | M15 last_touch as primary, M13 and M14 separately named; fixed model/stage/basis for period aggregation; stage 1 denominator not summed across stages |
| bi_attribution_* | One metric + model + appropriate basis; last_touch default; coverage and model comparison independent |
| bi_*_boundary | Baseline default, one scenario at a time; scenario deltas display only; no date filter |
| bi_query_result_size_* | One segment type, known-size bands and missing/invalid separately; choose period and segment without crossing with price/category |
| bi_category_l1 / bi_category_l2 / bi_category_path / bi_price | Separate single-segment selectors, no overlapping total; L1 weekly only frozen top-5; price weekly available; L2/path snapshot only |
| bi_session_search_count_* / bi_session_type_* | Separate certified partitions, no joint cross-filter; per KPI denominators, select same cohort scope; segment funnels separate |
| bi_opportunity / bi_opportunity_week | Fixed peers/ranks/coverage/status; choose a record, not recompute or sum opportunity |
| bi_statistics / bi_statistics_peers | Exploratory comparison rows, optional peer drill-down using full comparison key and build_id, no cross fact aggregation |
| bi_sensitivity / bi_sensitivity_peers | Only frozen comparisons and available scenarios, no model × boundary Cartesian product |
| bi_experiment_design / bi_experiment_screening / bi_experiment_scenarios | Future not_run, conditional design or candidate; grid parameters select one planning scenario, never aggregate sample size across scenarios |

These are logical interface names, not deployed objects. Disable global slicers, automatic totals and naive SUM/AVG of rate fields. Filters on already computed results are display-only unless the matrix explicitly supports reaggregation. No filtering by user/session/SKU, no cross-category or category×price, no new distinct union, no re-attribution inside BI. Keep `source_run`, source filename and provenance outside ordinary chart dimensions. Each view/query must select the same explicit verified build_id; apply local read-only access only after separate permission approval. 10.1b only verifies existing analyst grants for potential DDL/INSERT/SELECT (read-only `CHECK GRANT`); no actual write permission or future BI role has been tested. Full typed JSON projection and target SQL semantics tested at 10.2, then end-to-end reconciliation at 10.3/10.4.
