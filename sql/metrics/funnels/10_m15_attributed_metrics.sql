/* 07.4: primary-model snapshot; validated action links are input, not recomputed.
   Weak links are a diagnostic counterfactual only (inclusive query/action time).
   No persistent objects. Render typed sources; do not execute template directly. */
WITH
b_source AS ( /*__B_SOURCE__*/ ),
q_source AS ( /*__Q_SOURCE__*/ ),
a_source AS ( /*__A_SOURCE__*/ ),
w_source AS ( /*__W_SOURCE__*/ ),
b_groups AS (
    SELECT session_id_hash AS sid,count() AS nb,toUInt64(0) AS nq,
        countIf(product_action_value='add') AS na,countIf(product_action_value='purchase') AS np,
        toUInt64(0) AS ni,toUInt64(0) AS ne,toUInt64(0) AS nc,toUInt64(0) AS nz
    FROM b_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$') GROUP BY sid
),
q_groups AS (
    SELECT session_id_hash AS sid,toUInt64(0) AS nb,count() AS nq,
        toUInt64(0) AS na,toUInt64(0) AS np,
        countIf(clicked_skus_status IN ('present','explicit_empty') AND product_skus_status IN ('present','explicit_empty')
            AND notEmpty(arrayIntersect(clicked_skus,product_skus))) AS ni,
        countIf(clicked_skus_status IN ('present','explicit_empty') AND product_skus_status IN ('present','explicit_empty')
            AND timestamp_valid=1 AND isNotNull(event_epoch_ms)) AS ne,
        countIf(clicked_skus_status IN ('present','explicit_empty') AND notEmpty(clicked_skus)) AS nc,
        countIf(clicked_skus_status='explicit_empty') AS nz
    FROM q_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$') GROUP BY sid
),
sessions AS (
    SELECT sid,sum(nb) AS b_rows,sum(nq) AS q_rows,sum(na) AS a_rows,sum(np) AS p_rows,
           sum(ni) AS i_rows,sum(ne) AS e_rows,sum(nc) AS c_rows,sum(nz) AS empty_rows
    FROM (SELECT * FROM b_groups UNION ALL SELECT * FROM q_groups) AS source_groups
    GROUP BY sid
),
a_session AS (
    SELECT session_id_hash AS sid,countIf(action_type='add') AS a_input,
        countIf(action_type='purchase') AS p_input,
        countIf(action_type='add' AND attribution_status='attributed') AS a_win,
        countIf(action_type='purchase' AND attribution_status='attributed') AS p_win,
        uniqExactIf(tuple(selected_query_source_file_version,selected_query_source_row_number),action_type='purchase' AND attribution_status='attributed') AS q_win,
        countIf(attribution_status='ambiguous_query_tie') AS ambiguous_rows,
        countIf(attribution_status='no_eligible_query') AS no_eligible_rows
    FROM a_source GROUP BY sid
),
link_groups AS (
    SELECT session_id_hash AS sid,selected_query_source_file_version AS qv,selected_query_source_row_number AS qr,
        product_sku AS sku, model_kind,
        min(if(action_type='add',action_epoch_ms,CAST(NULL AS Nullable(Int64)))) AS first_add,
        max(if(action_type='purchase',action_epoch_ms,CAST(NULL AS Nullable(Int64)))) AS last_purchase
    FROM (
        SELECT *,toUInt8(0) AS model_kind FROM a_source WHERE attribution_status='attributed'
        UNION ALL
        SELECT *,toUInt8(1) AS model_kind FROM w_source WHERE attribution_status='attributed'
    ) AS wins
    GROUP BY sid,qv,qr,sku,model_kind
),
chain_session AS (
    SELECT sid,
        countIf(model_kind=0 AND ifNull(first_add<last_purchase,0))>0 AS strict_chain,
        countIf(model_kind=0 AND ifNull(first_add<=last_purchase,0))>0 AS fixed_weak_chain,
        countIf(model_kind=1 AND isNotNull(first_add))>0 AS inclusive_add,
        countIf(model_kind=1 AND ifNull(first_add<=last_purchase,0))>0 AS inclusive_chain
    FROM link_groups GROUP BY sid
),
classified AS (
    SELECT s.sid AS session_id_hash,s.b_rows AS b_rows,s.q_rows AS q_rows,s.a_rows AS a_rows,s.p_rows AS p_rows,
        s.e_rows AS e_rows,s.c_rows AS c_rows,s.empty_rows AS empty_rows,
        (s.b_rows>0 AND s.q_rows>0) AS in_h,
        (in_h AND s.i_rows>0) AS n2_flag,
        (n2_flag AND ifNull(a.a_win,0)>0) AS n3_flag,
        (n3_flag AND ifNull(c.strict_chain,0)) AS n4_flag,
        (n2_flag AND ifNull(c.inclusive_add,0) AND NOT n3_flag) AS tie_n3_only,
        (n2_flag AND ifNull(c.inclusive_chain,0) AND NOT n4_flag) AS tie_inclusive_n4_only,
        (n2_flag AND ifNull(c.fixed_weak_chain,0) AND NOT n4_flag) AS tie_fixed_n4_only,
        (tie_inclusive_n4_only OR tie_fixed_n4_only) AS tie_n4_only,
        ifNull(a.a_win,0) AS a_win,ifNull(a.p_win,0) AS p_win,ifNull(a.q_win,0) AS q_win,
        ifNull(a.ambiguous_rows,0) AS ambiguous_rows,ifNull(a.no_eligible_rows,0) AS no_eligible_rows,
        (s.a_rows!=ifNull(a.a_input,0) OR s.p_rows!=ifNull(a.p_input,0)) AS bad_action_counts
    FROM sessions AS s LEFT JOIN a_session AS a ON s.sid=a.sid
    LEFT JOIN chain_session AS c ON s.sid=c.sid
),
totals AS (
    SELECT countIf(b_rows>0) AS d_b,countIf(in_h) AS d_h,sum(q_rows) AS d_q,
        sum(a_rows) AS d_add_rows,sum(p_rows) AS d_purchase_rows,sumIf(e_rows,in_h) AS d_e,
        countIf(in_h AND c_rows=0 AND empty_rows=q_rows) AS d_h_known_empty,
        countIf(in_h AND c_rows=0 AND empty_rows<q_rows) AS d_h_unknown,
        countIf(n2_flag) AS n2,countIf(n3_flag) AS n3,countIf(n4_flag) AS n4,
        countIf(tie_n3_only) AS d_tie_n3_only,countIf(tie_n4_only) AS d_tie_n4_only,
        countIf(tie_inclusive_n4_only) AS d_tie_inclusive_n4_only,countIf(tie_fixed_n4_only) AS d_tie_fixed_n4_only,
        sum(a_win) AS d_attributed_add,sum(p_win) AS d_attributed_purchase,
        countIf(p_win>0 AND b_rows>0) AS d_attributed_purchase_sessions,sum(q_win) AS d_attributed_purchase_queries,
        sum(ambiguous_rows) AS d_ambiguous_rows,sum(no_eligible_rows) AS d_no_eligible_rows,
        countIf(bad_action_counts) AS d_bad_action_sessions
    FROM classified
),
funnel_counts AS (
    SELECT *,arrayJoin([tuple(toUInt8(1),d_h,d_h),tuple(toUInt8(2),n2,d_h),tuple(toUInt8(3),n3,n2),tuple(toUInt8(4),n4,n3)]) AS item
    FROM totals
),
funnel_output AS (
    SELECT 'M15' AS record_id,'last_touch' AS model_id,'snapshot' AS scope,'full_session_snapshot' AS date_basis,
        CAST(NULL AS Nullable(Date)) AS period_start,CAST(NULL AS Nullable(Date)) AS period_end,'1.0' AS methodology_version,
        tupleElement(item,1) AS stage,tupleElement(item,2) AS sessions_count,d_h AS cumulative_denominator,tupleElement(item,3) AS step_denominator,
        100.0*sessions_count/nullIf(d_h,0) AS cumulative_rate,100.0*sessions_count/nullIf(step_denominator,0) AS step_rate,
        if(stage=1,CAST(NULL AS Nullable(UInt64)),toNullable(step_denominator-sessions_count)) AS loss_count,
        if(stage=1,CAST(NULL AS Nullable(Float64)),100.0*(step_denominator-sessions_count)/nullIf(step_denominator,0)) AS loss_rate,
        d_h_known_empty,d_h_unknown,100.0*d_h_known_empty/nullIf(d_h,0) AS known_empty_rate,100.0*d_h_unknown/nullIf(d_h,0) AS unknown_rate,
        d_tie_n3_only,d_tie_n4_only,d_tie_inclusive_n4_only,d_tie_fixed_n4_only
    FROM funnel_counts
),
metric_counts AS (
    SELECT arrayJoin([tuple('M23',d_attributed_purchase,d_purchase_rows,'full_action_snapshot'),
        tuple('M24',d_attributed_purchase_sessions,d_b,'full_session_snapshot'),
        tuple('M25',d_attributed_purchase_queries,d_e,'full_query_snapshot'),
        tuple('M26',d_attributed_add,d_add_rows,'full_action_snapshot')]) AS item FROM totals
),
metric_output AS (
    SELECT tupleElement(item,1) AS record_id,'last_touch' AS model_id,'snapshot' AS scope,tupleElement(item,4) AS date_basis,
        CAST(NULL AS Nullable(Date)) AS period_start,CAST(NULL AS Nullable(Date)) AS period_end,'1.0' AS methodology_version,
        tupleElement(item,2) AS numerator,tupleElement(item,3) AS denominator,100.0*numerator/nullIf(denominator,0) AS value,'percent' AS unit
    FROM metric_counts
)
/*__FINAL_SELECT__*/
SETTINGS max_threads=1,max_bytes_before_external_group_by=536870912,max_bytes_before_external_sort=536870912,
    max_memory_usage=3221225472,max_execution_time=300;
