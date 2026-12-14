/* Stage 07.2 | methodology 1.0 | full snapshot, read only.
   No event-to-event join; preserve every valid-ID source record.
   Only add timestamps are collected. No truncation of arrays. */
WITH
b_source AS ( /*__B_SOURCE__*/ ),
q_source AS ( /*__Q_SOURCE__*/ ),
b_groups AS (
    SELECT session_id_hash, count() AS b_count, toUInt64(0) AS q_count,
           countIf(product_action_value='add') AS a_count,
           countIf(product_action_value='purchase') AS p_count,
           toUInt64(0) AS c_count, toUInt64(0) AS empty_count,
           CAST(NULL AS Nullable(Int64)) AS first_click_q_ms,
           groupArrayIf(ifNull(event_epoch_ms,0),
               product_action_value='add' AND timestamp_valid=1 AND isNotNull(event_epoch_ms)) AS add_times,
           max(if(product_action_value='purchase' AND timestamp_valid=1,
               event_epoch_ms,CAST(NULL AS Nullable(Int64)))) AS last_purchase_ms
    FROM b_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$')
    GROUP BY session_id_hash
),
q_flags AS (
    SELECT *, (clicked_skus_status IN ('present','explicit_empty') AND notEmpty(clicked_skus)) AS c_positive
    FROM q_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$')
),
q_groups AS (
    SELECT session_id_hash, toUInt64(0) AS b_count, count() AS q_count,
           toUInt64(0) AS a_count, toUInt64(0) AS p_count,
           countIf(c_positive) AS c_count,
           countIf(clicked_skus_status='explicit_empty') AS empty_count,
           min(if(c_positive AND timestamp_valid=1,event_epoch_ms,CAST(NULL AS Nullable(Int64)))) AS first_click_q_ms,
           CAST([] AS Array(Int64)) AS add_times,
           CAST(NULL AS Nullable(Int64)) AS last_purchase_ms
    FROM q_flags GROUP BY session_id_hash
),
source_groups AS (
    SELECT * FROM b_groups UNION ALL SELECT * FROM q_groups
),
sessions AS (
    SELECT session_id_hash, sum(b_count) AS b_rows, sum(q_count) AS q_rows,
           sum(a_count) AS a_rows, sum(p_count) AS p_rows,
           sum(c_count) AS c_rows, sum(empty_count) AS empty_rows,
           min(first_click_q_ms) AS first_q_ms,
           arrayFlatten(groupArray(add_times)) AS valid_add_times,
           max(last_purchase_ms) AS last_p_ms
    FROM source_groups GROUP BY session_id_hash
),
chain_times AS (
    SELECT *,
           arrayReduce('minOrNull',arrayFilter(t -> ifNull(t>first_q_ms,0),valid_add_times)) AS strict_add_ms,
           arrayReduce('minOrNull',arrayFilter(t -> ifNull(t>=first_q_ms,0),valid_add_times)) AS weak_add_ms
    FROM sessions
),
classified AS (
    SELECT *, (b_rows>0 AND q_rows>0) AS in_h,
           (in_h AND c_rows>0) AS n2_flag,
           (n2_flag AND isNotNull(strict_add_ms)) AS n3_flag,
           (n3_flag AND ifNull(last_p_ms>strict_add_ms,0)) AS n4_flag,
           (n2_flag AND isNotNull(weak_add_ms)) AS weak_n3,
           (weak_n3 AND ifNull(last_p_ms>=weak_add_ms,0)) AS weak_n4,
           (weak_n3 AND NOT n3_flag) AS tie_n3_only,
           (weak_n4 AND NOT n4_flag) AS tie_n4_only,
           multiIf(q_rows=0,'outside_search',c_rows>0,'positive',empty_rows=q_rows,'known_empty','unknown') AS click_class
    FROM chain_times
),
totals AS (
    SELECT count() AS d_u,countIf(b_rows>0) AS d_b,countIf(q_rows>0) AS d_s,
           countIf(in_h) AS d_h,sum(b_rows) AS d_b_rows,sum(q_rows) AS d_q,
           sum(a_rows) AS d_add_rows,sum(p_rows) AS d_purchase_rows,
           countIf(a_rows>0) AS d_ba,countIf(p_rows>0) AS d_bp,
           countIf(in_h AND click_class='known_empty') AS d_h_known_empty,
           countIf(in_h AND click_class='unknown') AS d_h_unknown,
           countIf(n2_flag) AS n2,countIf(n3_flag) AS n3,countIf(n4_flag) AS n4,
           countIf(weak_n3) AS d_weak_n3,countIf(weak_n4) AS d_weak_n4,
           countIf(tie_n3_only) AS d_tie_n3_only,countIf(tie_n4_only) AS d_tie_n4_only,
           max(length(valid_add_times)) AS d_max_valid_add_rows_per_session
    FROM classified
),
funnel_counts AS (
    SELECT *,arrayJoin([tuple(toUInt8(1),d_h,d_h),tuple(toUInt8(2),n2,d_h),
           tuple(toUInt8(3),n3,n2),tuple(toUInt8(4),n4,n3)]) AS stage_item
    FROM totals
),
funnel_components AS (
    SELECT *,tupleElement(stage_item,1) AS stage,tupleElement(stage_item,2) AS sessions_count,
           tupleElement(stage_item,3) AS previous_count FROM funnel_counts
),
funnel_output AS (
    SELECT 'M14' AS record_id,'sequential' AS model_id,'snapshot' AS scope,
           'full_session_snapshot' AS date_basis,CAST(NULL AS Nullable(Date)) AS period_start,
           CAST(NULL AS Nullable(Date)) AS period_end,'1.0' AS methodology_version,
           stage,sessions_count,d_h AS cumulative_denominator,previous_count AS step_denominator,
           100.0*sessions_count/nullIf(d_h,0) AS cumulative_rate,
           100.0*sessions_count/nullIf(previous_count,0) AS step_rate,
           if(stage=1,CAST(NULL AS Nullable(UInt64)),toNullable(previous_count-sessions_count)) AS loss_count,
           if(stage=1,CAST(NULL AS Nullable(Float64)),100.0*(previous_count-sessions_count)/nullIf(previous_count,0)) AS loss_rate,
           d_u,d_b,d_s,d_h,d_b_rows,d_q,d_add_rows,d_purchase_rows,d_ba,d_bp,
           d_h_known_empty,d_h_unknown,100.0*d_h_known_empty/nullIf(d_h,0) AS known_empty_rate,
           100.0*d_h_unknown/nullIf(d_h,0) AS unknown_rate,
           d_weak_n3,d_weak_n4,d_tie_n3_only,d_tie_n4_only,d_max_valid_add_rows_per_session
    FROM funnel_components
)
/*__FINAL_SELECT__*/
SETTINGS max_threads=1,max_bytes_before_external_group_by=536870912,
         max_bytes_before_external_sort=536870912,max_memory_usage=3221225472,max_execution_time=300;
