/* Stage 07.1 | methodology 1.0 | full snapshot, read only.
   Render sources and final SELECT with scripts/run_funnel_071_synthetic.py.
   Production requires separate approval and exact-key/source preflight. */
WITH
b_source AS ( /*__B_SOURCE__*/ ),
q_source AS ( /*__Q_SOURCE__*/ ),
b_valid AS (
    SELECT session_id_hash, source_file_version, source_row_number,
           product_action_value, product_sku, event_epoch_ms, timestamp_valid
    FROM b_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$')
),
actions AS (
    SELECT *, ifNull(match(product_sku,'^[0-9a-fA-F]{64}$'),0) AS sku_valid,
           (timestamp_valid=1 AND isNotNull(event_epoch_ms)) AS time_valid
    FROM b_valid WHERE product_action_value IN ('add','purchase')
),
q_flags AS (
    SELECT session_id_hash, source_file_version, source_row_number,
           event_epoch_ms, timestamp_valid, clicked_skus_status, product_skus_status,
           clicked_skus, product_skus, lists_comparable,
           clicked_skus_status IN ('present','explicit_empty') AS kc,
           product_skus_status IN ('present','explicit_empty') AS kr,
           (kc AND kr) AS k,
           (kc AND notEmpty(clicked_skus)) AS c_positive,
           (timestamp_valid=1 AND isNotNull(event_epoch_ms)) AS time_valid,
           if(k,arrayIntersect(arrayDistinct(clicked_skus),arrayDistinct(product_skus)),CAST([] AS Array(String))) AS matched_skus,
           (clicked_skus_status NOT IN ('present','explicit_empty','missing','invalid')
            OR product_skus_status NOT IN ('present','explicit_empty','missing','invalid')
            OR (clicked_skus_status='present') != notEmpty(clicked_skus)
            OR (product_skus_status='present') != notEmpty(product_skus)
            OR lists_comparable != k
            OR arrayExists(x -> NOT match(x,'^[0-9a-fA-F]{64}$'),clicked_skus)
            OR arrayExists(x -> NOT match(x,'^[0-9a-fA-F]{64}$'),product_skus)) AS bad_array
    FROM q_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$')
),
b_groups AS (
    SELECT session_id_hash, count() AS b_count, toUInt64(0) AS q_count,
           countIf(product_action_value='add') AS a_count,
           countIf(product_action_value='purchase') AS p_count,
           toUInt64(0) AS kc_count, toUInt64(0) AS kr_count, toUInt64(0) AS k_count,
           toUInt64(0) AS c_count, toUInt64(0) AS empty_count,
           toUInt64(0) AS e_candidate_count, toUInt64(0) AS i_query_count,
           toUInt64(0) AS i_pair_count, toUInt64(0) AS bad_array_count
    FROM b_valid GROUP BY session_id_hash
),
q_groups AS (
    SELECT session_id_hash, toUInt64(0) AS b_count, count() AS q_count,
           toUInt64(0) AS a_count, toUInt64(0) AS p_count,
           countIf(kc) AS kc_count, countIf(kr) AS kr_count, countIf(k) AS k_count,
           countIf(c_positive) AS c_count,
           countIf(clicked_skus_status='explicit_empty') AS empty_count,
           countIf(k AND time_valid) AS e_candidate_count,
           countIf(k AND notEmpty(matched_skus)) AS i_query_count,
           sum(length(matched_skus)) AS i_pair_count,
           countIf(bad_array) AS bad_array_count
    FROM q_flags GROUP BY session_id_hash
),
source_groups AS (
    SELECT * FROM b_groups UNION ALL SELECT * FROM q_groups
),
sessions AS (
    SELECT session_id_hash, sum(b_count) AS b_rows, sum(q_count) AS q_rows,
           sum(a_count) AS a_rows, sum(p_count) AS p_rows,
           sum(kc_count) AS kc_rows, sum(kr_count) AS kr_rows, sum(k_count) AS k_rows,
           sum(c_count) AS c_rows, sum(empty_count) AS empty_rows,
           sum(e_candidate_count) AS e_candidate_rows, sum(i_query_count) AS i_query_rows,
           sum(i_pair_count) AS i_pairs, sum(bad_array_count) AS bad_array_rows
    FROM source_groups GROUP BY session_id_hash
),
classified AS (
    SELECT *, (b_rows>0 AND q_rows>0) AS in_h,
           multiIf(q_rows=0,'outside_search',c_rows>0,'positive',empty_rows=q_rows,'known_empty','unknown') AS click_class,
           if(b_rows>0 AND q_rows>0,e_candidate_rows,toUInt64(0)) AS e_rows,
           (b_rows>0 AND q_rows>0 AND c_rows>0) AS m13_n2,
           (m13_n2 AND a_rows>0) AS m13_n3,
           (m13_n3 AND p_rows>0) AS m13_n4
    FROM sessions
),
q_h AS (
    SELECT * FROM q_flags
    WHERE session_id_hash IN (SELECT session_id_hash FROM classified WHERE in_h)
),
eligible_queries AS (
    SELECT * FROM q_h WHERE k AND time_valid
),
query_sku AS (
    SELECT session_id_hash,source_file_version,source_row_number,event_epoch_ms,time_valid,
           arrayJoin(matched_skus) AS sku
    FROM q_h WHERE k
),
totals AS (
    SELECT count() AS d_u, countIf(b_rows>0) AS d_b, countIf(q_rows>0) AS d_s,
           countIf(in_h) AS d_h, sum(b_rows) AS d_b_rows, sum(q_rows) AS d_q,
           sumIf(q_rows,in_h) AS d_q_h,
           sum(a_rows) AS d_add_rows, sum(p_rows) AS d_purchase_rows,
           countIf(a_rows>0) AS d_ba, countIf(p_rows>0) AS d_bp,
           sum(kc_rows) AS d_kc, sum(kr_rows) AS d_kr, sum(k_rows) AS d_k,
           sum(c_rows) AS d_c_positive, sum(e_rows) AS d_e,
           sum(i_query_rows) AS d_i_queries, sum(i_pairs) AS d_i_pairs,
           sumIf(i_pairs,in_h) AS d_i_pairs_h,
           countIf(in_h AND i_query_rows>0) AS d_h_matched_click,
           countIf(in_h AND click_class='known_empty') AS d_h_known_empty,
           countIf(in_h AND click_class='unknown') AS d_h_unknown,
           sum(bad_array_rows) AS d_bad_array_rows,
           countIf(m13_n2) AS n2, countIf(m13_n3) AS n3, countIf(m13_n4) AS n4
    FROM classified
),
funnel_counts AS (
    SELECT *, arrayJoin([tuple(toUInt8(1),d_h,d_h),tuple(toUInt8(2),n2,d_h),
                         tuple(toUInt8(3),n3,n2),tuple(toUInt8(4),n4,n3)]) AS stage_item
    FROM totals
),
funnel_components AS (
    SELECT *, tupleElement(stage_item,1) AS stage,
           tupleElement(stage_item,2) AS sessions_count,
           tupleElement(stage_item,3) AS previous_count
    FROM funnel_counts
),
funnel_output AS (
    SELECT 'M13' AS record_id, 'cooccurrence' AS model_id, 'snapshot' AS scope,
           'full_session_snapshot' AS date_basis, CAST(NULL AS Nullable(Date)) AS period_start,
           CAST(NULL AS Nullable(Date)) AS period_end, '1.0' AS methodology_version,
           stage,sessions_count,d_h AS cumulative_denominator,previous_count AS step_denominator,
           100.0*sessions_count/nullIf(d_h,0) AS cumulative_rate,
           100.0*sessions_count/nullIf(previous_count,0) AS step_rate,
           if(stage=1,CAST(NULL AS Nullable(UInt64)),toNullable(previous_count-sessions_count)) AS loss_count,
           if(stage=1,CAST(NULL AS Nullable(Float64)),100.0*(previous_count-sessions_count)/nullIf(previous_count,0)) AS loss_rate,
           d_u,d_b,d_s,d_h,d_b_rows,d_q,d_q_h,d_add_rows,d_purchase_rows,d_ba,d_bp,
           d_kc,d_kr,d_k,d_c_positive,d_e,d_i_queries,d_i_pairs,d_i_pairs_h,d_h_matched_click,
           d_h_known_empty,d_h_unknown,d_bad_array_rows,
           100.0*d_h_known_empty/nullIf(d_h,0) AS known_empty_rate,
           100.0*d_h_unknown/nullIf(d_h,0) AS unknown_rate
    FROM funnel_components
)
/*__FINAL_SELECT__*/
SETTINGS max_threads=1,max_bytes_before_external_group_by=536870912,
         max_bytes_before_external_sort=536870912, max_memory_usage=3221225472,max_execution_time=300;
