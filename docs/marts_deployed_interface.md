# Stage 10 | Deployed marts and BI interface

Final supplement to `marts_dictionary.md` and `bi_semantic_contract.md` (immutable 10.1b design). Schema and view definitions checked against local ClickHouse in 10.5b and 10.6. No data rows or build IDs included. `analytics`, ClickHouse 26.8.59.11. All 22 physical tables use MergeTree with no explicit partition key; logical keys below are not uniqueness constraints. Nullable key sort uses null flag plus typed fallback. BI must pin a single approved build_id; view names are actual, not 10.1b placeholders. No BI role/driver or dashboard tested.

## Physical tables and fields

### `mart_attribution`

Logical key: `build_id`, `record_id`, `scope`, `date_basis`, `period_start`, `model_id`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `model_id` | `String` |
| `scope` | `String` |
| `period_start` | `Nullable(Date32)` |
| `period_end` | `Nullable(Date32)` |
| `methodology_version` | `Nullable(String)` |
| `record_id` | `String` |
| `date_basis` | `String` |
| `numerator` | `Nullable(UInt64)` |
| `denominator` | `Nullable(UInt64)` |
| `value` | `Nullable(Float64)` |
| `unit` | `Nullable(String)` |

### `mart_attribution_coverage`

Logical key: `build_id`, `record_id`, `scope`, `date_basis`, `period_start`, `model_id`, `status`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `record_id` | `String` |
| `model_id` | `String` |
| `scope` | `String` |
| `period_start` | `Nullable(Date32)` |
| `period_end` | `Nullable(Date32)` |
| `methodology_version` | `Nullable(String)` |
| `date_basis` | `String` |
| `status` | `String` |
| `numerator` | `Nullable(UInt64)` |
| `denominator` | `Nullable(UInt64)` |
| `value` | `Nullable(Float64)` |
| `unit` | `Nullable(String)` |

### `mart_boundary_population`

Logical key: `build_id`, `scope`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `scope` | `String` |
| `date_basis` | `Nullable(String)` |
| `period_start` | `Nullable(Date32)` |
| `period_end` | `Nullable(Date32)` |
| `methodology_version` | `Nullable(String)` |
| `model_id` | `Nullable(String)` |
| `d_u` | `Nullable(UInt64)` |
| `d_b` | `Nullable(UInt64)` |
| `d_s` | `Nullable(UInt64)` |
| `d_h` | `Nullable(UInt64)` |
| `d_b_rows` | `Nullable(UInt64)` |
| `d_q` | `Nullable(UInt64)` |
| `d_add_rows` | `Nullable(UInt64)` |
| `d_purchase_rows` | `Nullable(UInt64)` |
| `d_ba` | `Nullable(UInt64)` |
| `d_bp` | `Nullable(UInt64)` |
| `d_e` | `Nullable(UInt64)` |
| `excluded_sessions` | `Nullable(UInt64)` |
| `excluded_queries` | `Nullable(UInt64)` |
| `excluded_sessions_rate` | `Nullable(Float64)` |
| `excluded_queries_rate` | `Nullable(Float64)` |

### `mart_build_registry`

Logical key: `build_id`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `schema_sha256` | `String` |
| `input_plan_sha256` | `String` |
| `reconciliation_sha256` | `String` |
| `registered_utc` | `String` |
| `status` | `String` |

### `mart_experiment_design`

Logical key: `build_id`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `experiment_status` | `String` |
| `status` | `String` |
| `candidate_record_id` | `Nullable(String)` |
| `candidate_segment_type` | `Nullable(String)` |
| `candidate_entry_index` | `Nullable(UInt64)` |
| `source` | `String` |
| `eligibility` | `String` |
| `treatment` | `String` |
| `control` | `String` |
| `assignment` | `String` |
| `unit` | `String` |
| `exposure` | `String` |
| `outcome` | `String` |
| `hypothesis` | `String` |
| `gate` | `String` |
| `missing` | `String` |
| `srm` | `String` |
| `stopping` | `String` |
| `baseline` | `String` |
| `assignment_risk` | `String` |
| `guardrails_json` | `String` |
| `limitations` | `Array(String)` |
| `primary_alpha` | `Float64` |
| `primary_power` | `Float64` |
| `primary_mde_pp` | `Float64` |
| `primary_illustrative_minimum_useful_pp` | `Float64` |
| `primary_allocation` | `String` |
| `planning_baseline_percent` | `Float64` |
| `planning_treatment_percent` | `Float64` |
| `planning_mde_pp` | `Float64` |
| `planning_relative_mde_percent` | `Float64` |
| `planning_alpha` | `Float64` |
| `planning_power_target` | `Float64` |
| `planning_normal_approx_power` | `Float64` |
| `planning_expected_control_events` | `Float64` |
| `planning_expected_treatment_events` | `Float64` |
| `planning_n_per_arm` | `UInt64` |
| `planning_total_n` | `UInt64` |
| `planning_independent_power_inversion_n` | `UInt64` |

### `mart_experiment_scenarios`

Logical key: `build_id`, `scenario_index`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `scenario_index` | `UInt64` |
| `baseline_percent` | `Float64` |
| `treatment_percent` | `Float64` |
| `mde_pp` | `Float64` |
| `relative_mde_percent` | `Float64` |
| `alpha` | `Float64` |
| `power_target` | `Float64` |
| `normal_approx_power` | `Float64` |
| `expected_control_events` | `Float64` |
| `expected_treatment_events` | `Float64` |
| `n_per_arm` | `UInt64` |
| `total_n` | `UInt64` |
| `independent_power_inversion_n` | `UInt64` |
| `experiment_status` | `String` |

### `mart_experiment_screening`

Logical key: `build_id`, `record_id`, `segment_type`, `entry_index`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `record_id` | `String` |
| `segment_type` | `String` |
| `entry_index` | `UInt64` |
| `selection_order` | `UInt64` |
| `segment_key` | `Nullable(String)` |
| `gap_pp` | `Nullable(Float64)` |
| `ci_low_pp` | `Nullable(Float64)` |
| `ci_high_pp` | `Nullable(Float64)` |
| `p_holm` | `Nullable(Float64)` |
| `inference_status` | `String` |
| `flags` | `Array(String)` |
| `screen_pass` | `UInt8` |
| `reasons` | `Array(String)` |
| `all_positive` | `UInt8` |
| `any_undefined` | `UInt8` |
| `any_small` | `UInt8` |
| `scenario_count` | `UInt64` |

### `mart_funnel`

Logical key: `build_id`, `record_id`, `scope`, `date_basis`, `period_start`, `model_id`, `stage`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `record_id` | `String` |
| `model_id` | `String` |
| `scope` | `String` |
| `date_basis` | `String` |
| `period_start` | `Nullable(Date32)` |
| `period_end` | `Nullable(Date32)` |
| `methodology_version` | `Nullable(String)` |
| `stage` | `Nullable(UInt8)` |
| `sessions_count` | `Nullable(UInt64)` |
| `cumulative_denominator` | `Nullable(UInt64)` |
| `step_denominator` | `Nullable(UInt64)` |
| `cumulative_rate` | `Nullable(Float64)` |
| `step_rate` | `Nullable(Float64)` |
| `loss_count` | `Nullable(UInt64)` |
| `loss_rate` | `Nullable(Float64)` |
| `d_u` | `Nullable(UInt64)` |
| `d_b` | `Nullable(UInt64)` |
| `d_s` | `Nullable(UInt64)` |
| `d_h` | `Nullable(UInt64)` |
| `d_b_rows` | `Nullable(UInt64)` |
| `d_q` | `Nullable(UInt64)` |
| `d_q_h` | `Nullable(UInt64)` |
| `d_add_rows` | `Nullable(UInt64)` |
| `d_purchase_rows` | `Nullable(UInt64)` |
| `d_ba` | `Nullable(UInt64)` |
| `d_bp` | `Nullable(UInt64)` |
| `d_kc` | `Nullable(UInt64)` |
| `d_kr` | `Nullable(UInt64)` |
| `d_k` | `Nullable(UInt64)` |
| `d_c_positive` | `Nullable(UInt64)` |
| `d_e` | `Nullable(UInt64)` |
| `d_i_queries` | `Nullable(UInt64)` |
| `d_i_pairs` | `Nullable(UInt64)` |
| `d_i_pairs_h` | `Nullable(UInt64)` |
| `d_h_matched_click` | `Nullable(UInt64)` |
| `d_h_known_empty` | `Nullable(UInt64)` |
| `d_h_unknown` | `Nullable(UInt64)` |
| `d_bad_array_rows` | `Nullable(UInt64)` |
| `known_empty_rate` | `Nullable(Float64)` |
| `unknown_rate` | `Nullable(Float64)` |
| `d_weak_n3` | `Nullable(UInt64)` |
| `d_weak_n4` | `Nullable(UInt64)` |
| `d_tie_n3_only` | `Nullable(UInt64)` |
| `d_tie_n4_only` | `Nullable(UInt64)` |
| `d_max_valid_add_rows_per_session` | `Nullable(UInt64)` |
| `d_tie_inclusive_n4_only` | `Nullable(UInt64)` |
| `d_tie_fixed_n4_only` | `Nullable(UInt64)` |

### `mart_funnel_boundary_comparison`

Logical key: `build_id`, `scope`, `record_id`, `model_id`, `stage`, `rate_type`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `scope` | `String` |
| `record_id` | `String` |
| `model_id` | `String` |
| `stage` | `Nullable(UInt8)` |
| `rate_type` | `String` |
| `baseline_numerator` | `Nullable(UInt64)` |
| `baseline_denominator` | `Nullable(UInt64)` |
| `scenario_numerator` | `Nullable(UInt64)` |
| `scenario_denominator` | `Nullable(UInt64)` |
| `baseline_value` | `Nullable(Float64)` |
| `scenario_value` | `Nullable(Float64)` |
| `delta_pp` | `Nullable(Float64)` |

### `mart_kpi`

Logical key: `build_id`, `record_id`, `scope`, `date_basis`, `period_start`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `record_id` | `String` |
| `record_type` | `Nullable(String)` |
| `scope` | `String` |
| `date_basis` | `String` |
| `period_start` | `Nullable(Date32)` |
| `period_end` | `Nullable(Date32)` |
| `numerator` | `Nullable(UInt64)` |
| `denominator` | `Nullable(UInt64)` |
| `value` | `Nullable(Float64)` |
| `unit` | `Nullable(String)` |
| `methodology_version` | `Nullable(String)` |
| `m08_search_numerator` | `Nullable(UInt64)` |
| `m08_search_denominator` | `Nullable(UInt64)` |
| `m08_nonsearch_numerator` | `Nullable(UInt64)` |
| `m08_nonsearch_denominator` | `Nullable(UInt64)` |

### `mart_kpi_boundary_comparison`

Logical key: `build_id`, `scope`, `record_id`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `scope` | `String` |
| `record_id` | `String` |
| `unit` | `Nullable(String)` |
| `baseline_value` | `Nullable(Float64)` |
| `scenario_value` | `Nullable(Float64)` |
| `delta` | `Nullable(Float64)` |
| `delta_unit` | `Nullable(String)` |
| `excluded_sessions` | `Nullable(UInt64)` |
| `excluded_queries` | `Nullable(UInt64)` |
| `excluded_session_percent` | `Nullable(Float64)` |
| `excluded_query_percent` | `Nullable(Float64)` |

### `mart_model_comparison`

Logical key: `build_id`, `model_id`, `record_id`, `stage`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `model_id` | `String` |
| `record_id` | `String` |
| `stage` | `Nullable(UInt8)` |
| `numerator` | `Nullable(UInt64)` |
| `denominator` | `Nullable(UInt64)` |
| `value` | `Nullable(Float64)` |
| `baseline_numerator` | `Nullable(UInt64)` |
| `baseline_denominator` | `Nullable(UInt64)` |
| `baseline_value` | `Nullable(Float64)` |
| `delta_pp` | `Nullable(Float64)` |

### `mart_model_coverage`

Logical key: `build_id`, `model_id`, `diagnostic`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `model_id` | `String` |
| `diagnostic` | `String` |
| `numerator` | `Nullable(UInt64)` |
| `denominator` | `Nullable(UInt64)` |
| `value` | `Nullable(Float64)` |
| `baseline_numerator` | `Nullable(UInt64)` |
| `baseline_denominator` | `Nullable(UInt64)` |
| `baseline_value` | `Nullable(Float64)` |
| `delta_pp` | `Nullable(Float64)` |

### `mart_opportunity`

Logical key: `build_id`, `record_id`, `scope`, `date_basis`, `period_start`, `model_id`, `segment_type`, `segment_status`, `segment_key`, `stage`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `record_id` | `String` |
| `model_id` | `String` |
| `scope` | `String` |
| `date_basis` | `String` |
| `period_start` | `Nullable(Date32)` |
| `segment_type` | `String` |
| `segment_status` | `String` |
| `segment_key` | `Nullable(String)` |
| `stage` | `Nullable(UInt8)` |
| `numerator` | `Nullable(UInt64)` |
| `denominator` | `Nullable(UInt64)` |
| `value_percent` | `Nullable(Float64)` |
| `population_denominator` | `Nullable(UInt64)` |
| `coverage_percent` | `Nullable(Float64)` |
| `denominator_status` | `Nullable(String)` |
| `reference_rule` | `Nullable(String)` |
| `reference_peer_count` | `Nullable(UInt64)` |
| `reference_numerator` | `Nullable(UInt64)` |
| `reference_denominator` | `Nullable(UInt64)` |
| `reference_percent` | `Nullable(Float64)` |
| `gap_pp` | `Nullable(Float64)` |
| `opportunity_count` | `Nullable(Float64)` |
| `rank_within_group` | `Nullable(UInt64)` |
| `weekly_comparable` | `Nullable(UInt64)` |
| `weekly_below_reference` | `Nullable(UInt64)` |
| `weekly_comparable_denominator` | `Nullable(UInt64)` |
| `weekly_comparable_coverage_percent` | `Nullable(Float64)` |
| `weekly_status` | `Nullable(String)` |
| `shortlist_family` | `Nullable(String)` |
| `methodology_version` | `Nullable(String)` |

### `mart_opportunity_week`

Logical key: `build_id`, `record_id`, `scope`, `date_basis`, `period_start`, `model_id`, `segment_type`, `segment_status`, `segment_key`, `stage`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `record_id` | `String` |
| `model_id` | `String` |
| `scope` | `String` |
| `date_basis` | `String` |
| `period_start` | `Nullable(Date32)` |
| `segment_type` | `String` |
| `segment_status` | `String` |
| `segment_key` | `Nullable(String)` |
| `stage` | `Nullable(UInt8)` |
| `numerator` | `Nullable(UInt64)` |
| `denominator` | `Nullable(UInt64)` |
| `value_percent` | `Nullable(Float64)` |
| `population_denominator` | `Nullable(UInt64)` |
| `coverage_percent` | `Nullable(Float64)` |
| `denominator_status` | `Nullable(String)` |
| `reference_rule` | `Nullable(String)` |
| `reference_peer_count` | `Nullable(UInt64)` |
| `reference_numerator` | `Nullable(UInt64)` |
| `reference_denominator` | `Nullable(UInt64)` |
| `reference_percent` | `Nullable(Float64)` |
| `gap_pp` | `Nullable(Float64)` |
| `eligible_for_weekly_screen` | `Nullable(UInt8)` |
| `methodology_version` | `Nullable(String)` |

### `mart_population`

Logical key: `build_id`, `record_id`, `scope`, `date_basis`, `period_start`, `model_id`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `record_id` | `String` |
| `model_id` | `String` |
| `scope` | `String` |
| `period_start` | `Nullable(Date32)` |
| `period_end` | `Nullable(Date32)` |
| `methodology_version` | `Nullable(String)` |
| `date_basis` | `String` |
| `d_u` | `Nullable(UInt64)` |
| `d_b` | `Nullable(UInt64)` |
| `d_s` | `Nullable(UInt64)` |
| `d_h` | `Nullable(UInt64)` |
| `d_b_rows` | `Nullable(UInt64)` |
| `d_q` | `Nullable(UInt64)` |
| `d_add_rows` | `Nullable(UInt64)` |
| `d_purchase_rows` | `Nullable(UInt64)` |
| `d_ba` | `Nullable(UInt64)` |
| `d_bp` | `Nullable(UInt64)` |

### `mart_segment_funnel`

Logical key: `build_id`, `record_id`, `scope`, `date_basis`, `period_start`, `model_id`, `segment_type`, `segment_status`, `segment_key`, `stage`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `record_id` | `String` |
| `model_id` | `String` |
| `scope` | `String` |
| `date_basis` | `String` |
| `period_start` | `Nullable(Date32)` |
| `period_end` | `Nullable(Date32)` |
| `segment_type` | `String` |
| `segment_status` | `String` |
| `segment_key` | `Nullable(String)` |
| `stage` | `Nullable(UInt8)` |
| `sessions_count` | `Nullable(UInt64)` |
| `cumulative_denominator` | `Nullable(UInt64)` |
| `step_denominator` | `Nullable(UInt64)` |
| `cumulative_rate` | `Nullable(Float64)` |
| `step_rate` | `Nullable(Float64)` |
| `loss_count` | `Nullable(UInt64)` |
| `loss_rate` | `Nullable(Float64)` |
| `d_h_known_empty` | `Nullable(UInt64)` |
| `d_h_unknown` | `Nullable(UInt64)` |
| `known_empty_rate` | `Nullable(Float64)` |
| `unknown_rate` | `Nullable(Float64)` |
| `population_denominator` | `Nullable(UInt64)` |
| `coverage_percent` | `Nullable(Float64)` |
| `cumulative_denominator_status` | `Nullable(String)` |
| `step_denominator_status` | `Nullable(String)` |
| `methodology_version` | `Nullable(String)` |

### `mart_segment_kpi`

Logical key: `build_id`, `record_id`, `scope`, `date_basis`, `period_start`, `model_id`, `segment_type`, `segment_status`, `segment_key`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `record_id` | `String` |
| `model_id` | `String` |
| `scope` | `String` |
| `date_basis` | `String` |
| `period_start` | `Nullable(Date32)` |
| `period_end` | `Nullable(Date32)` |
| `segment_type` | `String` |
| `segment_status` | `String` |
| `segment_key` | `Nullable(String)` |
| `numerator` | `Nullable(UInt64)` |
| `denominator` | `Nullable(UInt64)` |
| `value` | `Nullable(Float64)` |
| `unit` | `Nullable(String)` |
| `population_denominator` | `Nullable(UInt64)` |
| `coverage_percent` | `Nullable(Float64)` |
| `denominator_status` | `Nullable(String)` |
| `methodology_version` | `Nullable(String)` |
| `m08_search_numerator` | `Nullable(UInt64)` |
| `m08_search_denominator` | `Nullable(UInt64)` |
| `m08_nonsearch_numerator` | `Nullable(UInt64)` |
| `m08_nonsearch_denominator` | `Nullable(UInt64)` |

### `mart_sensitivity`

Logical key: `build_id`, `record_id`, `segment_type`, `entry_index`, `scenario`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `record_id` | `String` |
| `segment_type` | `String` |
| `entry_index` | `UInt64` |
| `scenario` | `String` |
| `rule` | `String` |
| `direction` | `String` |
| `status` | `String` |
| `focal_n` | `UInt64` |
| `focal_d` | `UInt64` |
| `population_denominator` | `UInt64` |
| `reference_n` | `Nullable(UInt64)` |
| `reference_d` | `Nullable(UInt64)` |
| `rate_percent` | `Nullable(Float64)` |
| `reference_percent` | `Nullable(Float64)` |
| `gap_pp` | `Nullable(Float64)` |
| `relative_gap_percent` | `Nullable(Float64)` |
| `coverage_percent` | `Nullable(Float64)` |
| `delta_gap_pp` | `Nullable(Float64)` |
| `small_focal_or_peer` | `UInt8` |
| `excluded_sessions` | `Nullable(UInt64)` |
| `excluded_queries` | `Nullable(UInt64)` |

### `mart_sensitivity_peers`

Logical key: `build_id`, `record_id`, `segment_type`, `entry_index`, `scenario`, `component_id`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `record_id` | `String` |
| `segment_type` | `String` |
| `entry_index` | `UInt64` |
| `scenario` | `String` |
| `component_id` | `UInt64` |
| `n` | `UInt64` |
| `d` | `UInt64` |

### `mart_statistics`

Logical key: `build_id`, `record_id`, `segment_type`, `entry_index`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `record_id` | `String` |
| `segment_type` | `String` |
| `entry_index` | `UInt64` |
| `rule` | `String` |
| `segment_status` | `String` |
| `status` | `String` |
| `analysis_status` | `String` |
| `p_reason` | `Nullable(String)` |
| `segment_key` | `Nullable(String)` |
| `exclusion_reason` | `Nullable(String)` |
| `selected` | `UInt8` |
| `in_family` | `UInt8` |
| `focal_n` | `UInt64` |
| `focal_d` | `UInt64` |
| `focal_contributing_clusters` | `UInt64` |
| `focal_max_d` | `UInt64` |
| `focal_event_clusters` | `UInt64` |
| `focal_failure_clusters` | `UInt64` |
| `focal_sum_d_squared` | `UInt128` |
| `focal_effective_clusters` | `Nullable(Float64)` |
| `focal_max_denominator_share` | `Nullable(Float64)` |
| `pooled_n` | `Nullable(UInt64)` |
| `pooled_d` | `Nullable(UInt64)` |
| `pooled_contributing_clusters` | `Nullable(UInt64)` |
| `pooled_max_d` | `Nullable(UInt64)` |
| `pooled_event_clusters` | `Nullable(UInt64)` |
| `pooled_failure_clusters` | `Nullable(UInt64)` |
| `pooled_sum_d_squared` | `Nullable(UInt128)` |
| `pooled_effective_clusters` | `Nullable(Float64)` |
| `pooled_max_denominator_share` | `Nullable(Float64)` |
| `union_clusters` | `Nullable(UInt64)` |
| `population_denominator` | `UInt64` |
| `rate_percent` | `Nullable(Float64)` |
| `reference_percent` | `Nullable(Float64)` |
| `gap_pp` | `Nullable(Float64)` |
| `relative_gap_percent` | `Nullable(Float64)` |
| `coverage_percent` | `Nullable(Float64)` |
| `reference_n` | `Nullable(UInt64)` |
| `reference_d` | `Nullable(UInt64)` |
| `ci_low_pp` | `Nullable(Float64)` |
| `ci_high_pp` | `Nullable(Float64)` |
| `se_pp` | `Nullable(Float64)` |
| `p_raw` | `Nullable(Float64)` |
| `p_holm` | `Nullable(Float64)` |
| `holm_reject_exploratory` | `Nullable(UInt8)` |
| `flags` | `Array(String)` |
| `family_size` | `UInt64` |

### `mart_statistics_peers`

Logical key: `build_id`, `record_id`, `segment_type`, `entry_index`, `component_id`.

| Column | Type |
|---|---|
| `build_id` | `String` |
| `source_run` | `String` |
| `source_file` | `String` |
| `record_id` | `String` |
| `segment_type` | `String` |
| `entry_index` | `UInt64` |
| `component_id` | `UInt64` |
| `n` | `UInt64` |
| `d` | `UInt64` |
| `contributing_clusters` | `UInt64` |
| `max_d` | `UInt64` |
| `event_clusters` | `UInt64` |
| `failure_clusters` | `UInt64` |
| `sum_d_squared` | `UInt128` |
| `effective_clusters` | `Nullable(Float64)` |
| `max_denominator_share` | `Nullable(Float64)` |
| `peer_segment_type` | `String` |
| `peer_segment_status` | `String` |
| `peer_segment_key` | `Nullable(String)` |

## Published views

All views expose the columns and logical key of their source table except `source_run` and `source_file`. Each adds the same registry predicate: `build_id IN (SELECT build_id FROM analytics.mart_build_registry GROUP BY build_id HAVING count()=1 AND countIf(status='PASS')=1)`. Consumers must separately filter exactly one build. `certified_period_components` is not permission for arbitrary totals: fixed metric/model/date_basis/stage/segment and compatible disjoint periods only, per original contract. `display_only`: no reaggregation unless separately certified.

| View | Source | Fixed predicate (besides registry) | Mode |
|---|---|---|---|
| `mart_bi_attribution_boundary` | `mart_attribution` | `scope` IN ('baseline', 'exclude_1h', 'exclude_24h', 'exclude_log_1h', 'exclude_log_24h') | display_only |
| `mart_bi_attribution_coverage_boundary` | `mart_attribution_coverage` | `scope` IN ('baseline', 'exclude_1h', 'exclude_24h', 'exclude_log_1h', 'exclude_log_24h') | display_only |
| `mart_bi_attribution_coverage_day` | `mart_attribution_coverage` | `scope` = 'day' | display_only |
| `mart_bi_attribution_coverage_snapshot` | `mart_attribution_coverage` | `scope` = 'snapshot' | display_only |
| `mart_bi_attribution_coverage_week` | `mart_attribution_coverage` | `scope` = 'week' | display_only |
| `mart_bi_attribution_day` | `mart_attribution` | `scope` = 'day' | certified_period_components |
| `mart_bi_attribution_snapshot` | `mart_attribution` | `scope` = 'snapshot' | display_only |
| `mart_bi_attribution_week` | `mart_attribution` | `scope` = 'week' | certified_period_components |
| `mart_bi_boundary_population` | `mart_boundary_population` | none | display_only |
| `mart_bi_experiment_design` | `mart_experiment_design` | none | display_only |
| `mart_bi_experiment_scenarios` | `mart_experiment_scenarios` | none | display_only |
| `mart_bi_experiment_screening` | `mart_experiment_screening` | none | display_only |
| `mart_bi_funnel_boundary` | `mart_funnel` | `scope` IN ('baseline', 'exclude_1h', 'exclude_24h', 'exclude_log_1h', 'exclude_log_24h') | display_only |
| `mart_bi_funnel_boundary_comparison` | `mart_funnel_boundary_comparison` | none | display_only |
| `mart_bi_funnel_day` | `mart_funnel` | `scope` = 'day' | certified_period_components |
| `mart_bi_funnel_snapshot` | `mart_funnel` | `scope` = 'snapshot' | display_only |
| `mart_bi_funnel_week` | `mart_funnel` | `scope` = 'week' | certified_period_components |
| `mart_bi_kpi_boundary_comparison` | `mart_kpi_boundary_comparison` | none | display_only |
| `mart_bi_kpi_boundary_diagnostic` | `mart_kpi` | `scope` IN ('baseline', 'exclude_1h', 'exclude_24h', 'exclude_log_1h', 'exclude_log_24h') AND `record_type` != 'metric' | display_only |
| `mart_bi_kpi_boundary_metric` | `mart_kpi` | `scope` IN ('baseline', 'exclude_1h', 'exclude_24h', 'exclude_log_1h', 'exclude_log_24h') AND `record_type` = 'metric' | display_only |
| `mart_bi_kpi_day_diagnostic` | `mart_kpi` | `scope` = 'day' AND `record_type` != 'metric' | display_only |
| `mart_bi_kpi_day_metric` | `mart_kpi` | `scope` = 'day' AND `record_type` = 'metric' | certified_period_components |
| `mart_bi_kpi_snapshot_diagnostic` | `mart_kpi` | `scope` = 'snapshot' AND `record_type` != 'metric' | display_only |
| `mart_bi_kpi_snapshot_metric` | `mart_kpi` | `scope` = 'snapshot' AND `record_type` = 'metric' | display_only |
| `mart_bi_kpi_week_diagnostic` | `mart_kpi` | `scope` = 'week' AND `record_type` != 'metric' | display_only |
| `mart_bi_kpi_week_metric` | `mart_kpi` | `scope` = 'week' AND `record_type` = 'metric' | certified_period_components |
| `mart_bi_model_comparison` | `mart_model_comparison` | none | display_only |
| `mart_bi_model_coverage` | `mart_model_coverage` | none | display_only |
| `mart_bi_opportunity` | `mart_opportunity` | none | display_only |
| `mart_bi_opportunity_week` | `mart_opportunity_week` | none | display_only |
| `mart_bi_population_boundary` | `mart_population` | `scope` IN ('baseline', 'exclude_1h', 'exclude_24h', 'exclude_log_1h', 'exclude_log_24h') | display_only |
| `mart_bi_population_day` | `mart_population` | `scope` = 'day' | display_only |
| `mart_bi_population_snapshot` | `mart_population` | `scope` = 'snapshot' | display_only |
| `mart_bi_population_week` | `mart_population` | `scope` = 'week' | display_only |
| `mart_bi_segment_funnel_search_count_day` | `mart_segment_funnel` | `scope` = 'day' AND `segment_type` = 'search_count' | certified_period_components |
| `mart_bi_segment_funnel_search_count_snapshot` | `mart_segment_funnel` | `scope` = 'snapshot' AND `segment_type` = 'search_count' | display_only |
| `mart_bi_segment_funnel_search_count_week` | `mart_segment_funnel` | `scope` = 'week' AND `segment_type` = 'search_count' | certified_period_components |
| `mart_bi_segment_funnel_session_type_day` | `mart_segment_funnel` | `scope` = 'day' AND `segment_type` = 'session_type' | certified_period_components |
| `mart_bi_segment_funnel_session_type_snapshot` | `mart_segment_funnel` | `scope` = 'snapshot' AND `segment_type` = 'session_type' | display_only |
| `mart_bi_segment_funnel_session_type_week` | `mart_segment_funnel` | `scope` = 'week' AND `segment_type` = 'session_type' | certified_period_components |
| `mart_bi_segment_kpi_category_l1_snapshot` | `mart_segment_kpi` | `scope` = 'snapshot' AND `segment_type` = 'category_l1' | display_only |
| `mart_bi_segment_kpi_category_l1_week` | `mart_segment_kpi` | `scope` = 'week' AND `segment_type` = 'category_l1' | display_only |
| `mart_bi_segment_kpi_category_l2_snapshot` | `mart_segment_kpi` | `scope` = 'snapshot' AND `segment_type` = 'category_l2' | display_only |
| `mart_bi_segment_kpi_category_path_snapshot` | `mart_segment_kpi` | `scope` = 'snapshot' AND `segment_type` = 'category_path' | display_only |
| `mart_bi_segment_kpi_price_bucket_snapshot` | `mart_segment_kpi` | `scope` = 'snapshot' AND `segment_type` = 'price_bucket' | display_only |
| `mart_bi_segment_kpi_price_bucket_week` | `mart_segment_kpi` | `scope` = 'week' AND `segment_type` = 'price_bucket' | display_only |
| `mart_bi_segment_kpi_result_size_day` | `mart_segment_kpi` | `scope` = 'day' AND `segment_type` = 'result_size' | certified_period_components |
| `mart_bi_segment_kpi_result_size_snapshot` | `mart_segment_kpi` | `scope` = 'snapshot' AND `segment_type` = 'result_size' | display_only |
| `mart_bi_segment_kpi_result_size_week` | `mart_segment_kpi` | `scope` = 'week' AND `segment_type` = 'result_size' | certified_period_components |
| `mart_bi_segment_kpi_search_count_day` | `mart_segment_kpi` | `scope` = 'day' AND `segment_type` = 'search_count' | certified_period_components |
| `mart_bi_segment_kpi_search_count_snapshot` | `mart_segment_kpi` | `scope` = 'snapshot' AND `segment_type` = 'search_count' | display_only |
| `mart_bi_segment_kpi_search_count_week` | `mart_segment_kpi` | `scope` = 'week' AND `segment_type` = 'search_count' | certified_period_components |
| `mart_bi_segment_kpi_session_type_day` | `mart_segment_kpi` | `scope` = 'day' AND `segment_type` = 'session_type' | certified_period_components |
| `mart_bi_segment_kpi_session_type_snapshot` | `mart_segment_kpi` | `scope` = 'snapshot' AND `segment_type` = 'session_type' | display_only |
| `mart_bi_segment_kpi_session_type_week` | `mart_segment_kpi` | `scope` = 'week' AND `segment_type` = 'session_type' | certified_period_components |
| `mart_bi_sensitivity` | `mart_sensitivity` | none | display_only |
| `mart_bi_sensitivity_peers` | `mart_sensitivity_peers` | none | display_only |
| `mart_bi_statistics` | `mart_statistics` | none | display_only |
| `mart_bi_statistics_peers` | `mart_statistics_peers` | none | display_only |

## Sample read-only SQL (bind build_id locally)

```sql
SELECT record_id, unit, value, numerator, denominator, date_basis
FROM analytics.mart_bi_kpi_snapshot_metric
WHERE build_id = {approved_build:String}
  AND record_id = 'M05'
  AND date_basis = 'session_cohort_start';
```

Choose exact date_basis from the local data contract, never combine bases. For M09 daily chart use `mart_bi_kpi_day_metric`, `record_id='M09'`, `date_basis='query_timestamp'`, known period only; plot `value` and show M18 coverage separately. No AVG(value). For primary funnel use `mart_bi_funnel_snapshot`, M15, last_touch; display stage counts/cumulative/step and fixed denominators. Statistics and experiment are display-only; use full comparison key for peers, no many-to-many fan-out. Full filter matrix and metric semantics remain in `bi_semantic_contract.md`.

## Connection and access

Local host bind 127.0.0.1:8123 (HTTP) and 9000 (native) by default in docker-compose.yml; check local configured ports without printing secrets. A BI container has its own localhost; verify approved local network topology and compatible driver on stage 11. No external connection, upload, hosted BI, or grant changes in stage 10. Separate minimal read-only BI role and necessary metadata access require explicit approval and tests; never use analyst writer credentials for dashboard deployment. Do not expose technical IDs or real results outside the local environment.
