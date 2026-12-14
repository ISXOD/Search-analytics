/* 07.5 model-parameterized attribution, full snapshot. Read-only. Exact keys and array-quality preflight required. */
WITH
b_source AS ( /*__B_SOURCE__*/ ),
q_source AS ( /*__Q_SOURCE__*/ ),
actions AS (
    SELECT session_id_hash AS sid, source_file_version AS av, source_row_number AS ar,
           assumeNotNull(product_action_value) AS action_type, product_sku AS action_sku,
           event_epoch_ms AS action_ms,
           toUInt8(timestamp_valid=1 AND isNotNull(event_epoch_ms)) AS time_ok,
           toUInt8(ifNull(match(product_sku,'^[0-9a-fA-F]{64}$'),0)) AS sku_ok
    FROM b_source
    WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$') AND product_action_value IN ('add','purchase')
),
q_flags AS (
    SELECT session_id_hash AS sid, source_file_version AS qv, source_row_number AS qr,
           event_epoch_ms AS qt,
           (timestamp_valid=1 AND isNotNull(event_epoch_ms)) AS time_ok,
           clicked_skus_status IN ('present','explicit_empty') AS kc,
           product_skus_status IN ('present','explicit_empty') AS kr,
           (kc AND notEmpty(clicked_skus)) AS positive,
           arrayDistinct(clicked_skus) AS clicked_unique,
           if(kc AND kr,arrayIntersect(arrayDistinct(clicked_skus),arrayDistinct(product_skus)),CAST([] AS Array(String))) AS matched
    FROM q_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$')
),
q_sessions AS (
    SELECT sid, count() AS query_rows, countIf(NOT kc OR NOT kr) AS unknown_list_rows,
           countIf(positive) AS positive_rows,
           countIf(positive AND kr AND empty(matched)) AS outside_only_rows
    FROM q_flags GROUP BY sid
),
q_pairs AS (
    SELECT sid,qv,qr,assumeNotNull(qt) AS tm,arrayJoin(/*__PAIR_ARRAY__*/) AS sku
    FROM q_flags WHERE time_ok AND /*__ELIGIBLE_LISTS__*/
),
q_times AS (
    SELECT sid,sku,tm,count() AS qc,min(tuple(qv,qr)) AS representative
    FROM q_pairs WHERE match(sku,'^[0-9a-fA-F]{64}$')
    GROUP BY sid,sku,tm
),
/* One row per query time group, plus one row per action. Invalid actions
   use an empty partition SKU that cannot match a valid query pair. */
stream AS (
    SELECT sid,sku,tm,qc,representative,toUInt8(0) AS is_action,
           '' AS av,toUInt64(0) AS ar,'' AS action_type,
           CAST(NULL AS Nullable(String)) AS action_sku,CAST(NULL AS Nullable(Int64)) AS action_ms,
           toUInt8(0) AS time_ok,toUInt8(0) AS sku_ok
    FROM q_times
    UNION ALL
    SELECT sid,if(time_ok AND sku_ok,assumeNotNull(action_sku),'') AS sku,
           if(time_ok AND sku_ok,assumeNotNull(action_ms),toInt64(0)) AS tm,
           toUInt64(0) AS qc,tuple('',toUInt64(0)) AS representative,toUInt8(1) AS is_action,
           av,ar,action_type,action_sku,action_ms,time_ok,sku_ok
    FROM actions
),
scored AS (
    SELECT *,
       sum(qc) OVER prior_window AS candidate_count,
       sum(qc) OVER (PARTITION BY sid,sku ORDER BY tm RANGE BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS strict_prior_count,
       /*__EXTREME_FUNCTION__*/(tuple(qc,tupleElement(representative,1),tupleElement(representative,2),tm),tm,qc>0)
         OVER prior_window AS extreme,
       sum(qc) OVER (PARTITION BY sid,sku ORDER BY tm RANGE BETWEEN CURRENT ROW AND CURRENT ROW) AS equal_time_count,
       sum(qc) OVER (PARTITION BY sid,sku) AS any_time_count
    FROM stream
    WINDOW prior_window AS (PARTITION BY sid,sku ORDER BY tm RANGE BETWEEN /*__LOWER_BOUND__*/ AND 1 PRECEDING)
),
scored_actions AS (
    SELECT *, if(candidate_count>0,tupleElement(extreme,1),toUInt64(0)) AS extreme_tie_count
    FROM scored WHERE is_action=1
),
attribution_output AS (
    SELECT a.av AS action_source_file_version,a.ar AS action_source_row_number,
           a.action_type AS action_type,a.sid AS session_id_hash,a.action_sku AS product_sku,
           a.action_ms AS action_epoch_ms,
           /*__MODEL_ID__*/ AS model_id,/*__WINDOW_MINUTES__*/ AS window_minutes,
           '1.0' AS methodology_version,
           a.candidate_count AS candidate_count,a.extreme_tie_count AS extreme_tie_count,
           multiIf(a.candidate_count=0,'no_eligible_query',a.extreme_tie_count>1,'ambiguous_query_tie','attributed') AS attribution_status,
           if(a.extreme_tie_count=1,toNullable(tupleElement(a.extreme,2)),NULL) AS selected_query_source_file_version,
           if(a.extreme_tie_count=1,toNullable(tupleElement(a.extreme,3)),NULL) AS selected_query_source_row_number,
           if(a.extreme_tie_count=1,toNullable(tupleElement(a.extreme,4)),NULL) AS selected_query_epoch_ms,
           toUInt8(NOT a.time_ok) AS invalid_action_time,
           toUInt8(NOT a.sku_ok) AS invalid_action_sku,
           toUInt8(ifNull(empty(a.action_sku),1)) AS missing_action_sku,
           toUInt8(ifNull(s.query_rows,0)=0) AS no_registered_search,
           toUInt8(ifNull(s.unknown_list_rows,0)>0) AS has_unknown_lists,
           toUInt8(ifNull(s.positive_rows,0)>0 AND ifNull(s.positive_rows,0)=ifNull(s.outside_only_rows,0)) AS only_outside_result_clicks,
           toUInt8(a.equal_time_count>0) AS has_equal_time_query,
           toUInt8(a.time_ok AND a.sku_ok AND a.any_time_count>0 AND a.strict_prior_count=0) AS no_strict_predecessor,
           a.equal_time_count AS equal_time_query_count,
           a.any_time_count AS matching_query_count_any_time
    FROM scored_actions AS a LEFT JOIN q_sessions AS s ON a.sid=s.sid
)
/*__FINAL_SELECT__*/
SETTINGS max_threads=1,max_bytes_before_external_group_by=536870912,max_bytes_before_external_sort=536870912,
         max_memory_usage=3221225472,max_execution_time=300;
