/* Stage 06.5: full-session cohorts; NULL period dates are unknown. */
WITH
b_source AS (
    /*__B_SOURCE__*/
),
q_source AS (
    /*__Q_SOURCE__*/
),
b_sessions AS (
    SELECT session_id_hash,
           count() AS browsing_rows,
           toUInt64(0) AS search_queries,
           countIf(product_action_value = 'add') AS add_rows,
           countIf(product_action_value = 'purchase') AS purchase_rows,
           countIf(timestamp_valid != 1 OR isNull(event_epoch_ms)) AS bad_time_count,
           min(if(timestamp_valid = 1,event_epoch_ms,CAST(NULL AS Nullable(Int64)))) AS first_ms,
           max(if(timestamp_valid = 1,event_epoch_ms,CAST(NULL AS Nullable(Int64)))) AS b_max,
           CAST(NULL AS Nullable(Int64)) AS q_max
    FROM b_source
    WHERE match(session_id_hash, '^[0-9a-fA-F]{64}$')
    GROUP BY session_id_hash
),
q_sessions AS (
    SELECT session_id_hash,
           toUInt64(0) AS browsing_rows,
           count() AS search_queries,
           toUInt64(0) AS add_rows,
           toUInt64(0) AS purchase_rows,
           countIf(timestamp_valid != 1 OR isNull(event_epoch_ms)) AS bad_time_count,
           min(if(timestamp_valid = 1,event_epoch_ms,CAST(NULL AS Nullable(Int64)))) AS first_ms,
           CAST(NULL AS Nullable(Int64)) AS b_max,
           max(if(timestamp_valid = 1,event_epoch_ms,CAST(NULL AS Nullable(Int64)))) AS q_max
    FROM q_source
    WHERE match(session_id_hash, '^[0-9a-fA-F]{64}$')
    GROUP BY session_id_hash
),
source_counts AS (
    SELECT session_id_hash, browsing_rows, search_queries, add_rows, purchase_rows, bad_time_count, first_ms, b_max, q_max FROM b_sessions
    UNION ALL
    SELECT session_id_hash, browsing_rows, search_queries, add_rows, purchase_rows, bad_time_count, first_ms, b_max, q_max FROM q_sessions
),
sessions AS (
    SELECT session_id_hash,
           sum(browsing_rows) AS b_rows,
           sum(search_queries) AS q_rows,
           sum(add_rows) AS a_rows,
           sum(purchase_rows) AS p_rows,
           sum(bad_time_count) AS invalid_time_rows,
           min(first_ms) AS session_first_ms,
           max(b_max) AS last_browsing_ms,
           max(q_max) AS last_search_ms
    FROM source_counts
    GROUP BY session_id_hash
),
dated AS (
    SELECT *,
        fromUnixTimestamp64Milli(if(invalid_time_rows=0,session_first_ms,CAST(NULL AS Nullable(Int64))),'UTC') AS cohort_ts,
        multiIf(b_rows=0 OR q_rows=0,'outside_H',
            invalid_time_rows>0 OR isNull(last_browsing_ms) OR isNull(last_search_ms),'invalid_time',
            ifNull(last_browsing_ms=last_search_ms,0),'tie',
            ifNull(last_search_ms>last_browsing_ms,0),'terminal','nonterminal') AS time_class
    FROM sessions
),
periodized AS (
    SELECT *,
        tupleElement(period_key,1) AS p_scope,
        tupleElement(period_key,2) AS p_start
    FROM (
        SELECT *, arrayJoin([
            tuple('day', toDate32(cohort_ts)),
            tuple('week', toDate32(toMonday(cohort_ts)))
        ]) AS period_key
        FROM dated
    ) AS periods
),
totals AS (
    SELECT p_scope, p_start, count() AS u,
           countIf(b_rows > 0) AS b,
           countIf(q_rows > 0) AS s,
           countIf(b_rows > 0 AND q_rows > 0) AS h,
           countIf(b_rows > 0 AND q_rows = 0) AS n,
           countIf(b_rows = 0 AND q_rows > 0) AS search_only,
           sum(b_rows) AS browsing_total,
           sum(q_rows) AS q,
           sum(a_rows) AS add_total,
           sum(p_rows) AS purchase_total,
           countIf(b_rows > 0 AND a_rows > 0) AS ba,
           countIf(b_rows > 0 AND p_rows > 0) AS bp,
           countIf(b_rows > 0 AND q_rows > 0 AND p_rows > 0) AS bp_h,
           countIf(b_rows > 0 AND q_rows = 0 AND p_rows > 0) AS bp_n,
           countIf(time_class='terminal') AS terminal,
           countIf(time_class='nonterminal') AS nonterminal,
           countIf(time_class='tie') AS ties,
           countIf(time_class='invalid_time') AS invalid_time,
           countIf(time_class IN ('terminal','nonterminal')) AS eligible
    FROM periodized
    GROUP BY p_scope, p_start
),
expanded AS (
    SELECT p_scope, p_start, bp_h, h, bp_n, n,
      arrayJoin([
        tuple('M01', toNullable(s), toNullable(u), 100.0*s/nullIf(u,0), 'percent'),
        tuple('M02', toNullable(q), toNullable(u), toFloat64(q)/nullIf(u,0), 'queries_per_session'),
        tuple('M03', toNullable(q), toNullable(s), toFloat64(q)/nullIf(s,0), 'queries_per_session'),
        tuple('M04', toNullable(ba), toNullable(b), 100.0*ba/nullIf(b,0), 'percent'),
        tuple('M05', toNullable(bp), toNullable(b), 100.0*bp/nullIf(b,0), 'percent'),
        tuple('M06', toNullable(bp_h), toNullable(h), 100.0*bp_h/nullIf(h,0), 'percent'),
        tuple('M07', toNullable(bp_n), toNullable(n), 100.0*bp_n/nullIf(n,0), 'percent'),
        tuple('M08', CAST(NULL AS Nullable(UInt64)), CAST(NULL AS Nullable(UInt64)),
              100.0*(toFloat64(bp_h)/nullIf(h,0)-toFloat64(bp_n)/nullIf(n,0)), 'percentage_points'),
        tuple('M11', toNullable(terminal),toNullable(eligible),100.0*terminal/nullIf(eligible,0),'percent'),
        tuple('D_H_TERMINAL',toNullable(terminal),CAST(NULL AS Nullable(UInt64)),toNullable(toFloat64(terminal)),'sessions'),
        tuple('D_H_NONTERMINAL',toNullable(nonterminal),CAST(NULL AS Nullable(UInt64)),toNullable(toFloat64(nonterminal)),'sessions'),
        tuple('D_H_TIE',toNullable(ties),CAST(NULL AS Nullable(UInt64)),toNullable(toFloat64(ties)),'sessions'),
        tuple('D_H_INVALID_TIME',toNullable(invalid_time),CAST(NULL AS Nullable(UInt64)),toNullable(toFloat64(invalid_time)),'sessions'),
        tuple('D_H_ELIGIBLE',toNullable(eligible),CAST(NULL AS Nullable(UInt64)),toNullable(toFloat64(eligible)),'sessions'),
        tuple('D_H_ELIGIBLE_COVERAGE',toNullable(eligible),toNullable(h),100.0*eligible/nullIf(h,0),'percent'),
        tuple('D_U', toNullable(u), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(u)), 'sessions'),
        tuple('D_B', toNullable(b), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(b)), 'sessions'),
        tuple('D_S', toNullable(s), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(s)), 'sessions'),
        tuple('D_H', toNullable(h), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(h)), 'sessions'),
        tuple('D_N', toNullable(n), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(n)), 'sessions'),
        tuple('D_SEARCH_ONLY', toNullable(search_only), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(search_only)), 'sessions'),
        tuple('D_Q', toNullable(q), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(q)), 'queries'),
        tuple('D_B_ROWS', toNullable(browsing_total), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(browsing_total)), 'rows'),
        tuple('D_BA', toNullable(ba), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(ba)), 'sessions'),
        tuple('D_BP', toNullable(bp), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(bp)), 'sessions'),
        tuple('D_ADD_ROWS', toNullable(add_total), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(add_total)), 'rows'),
        tuple('D_PURCHASE_ROWS', toNullable(purchase_total), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(purchase_total)), 'rows'),
        tuple('D_ADOPTION_B', toNullable(h), toNullable(b), 100.0*h/nullIf(b,0), 'percent')
      ]) AS item
    FROM totals
),
result_rows AS (
    SELECT tupleElement(item,1) AS record_id,
           if(startsWith(tupleElement(item,1),'M'),'metric','diagnostic') AS record_type,
           p_scope AS scope,
        'session_cohort_start' AS date_basis,
        p_start AS period_start,
        addDays(p_start,if(p_scope='day',1,7)) AS period_end,
           tupleElement(item,2) AS numerator,
           tupleElement(item,3) AS denominator,
           tupleElement(item,4) AS value,
           tupleElement(item,5) AS unit,
           '1.0' AS methodology_version,
           if(tupleElement(item,1)='M08',toNullable(bp_h),NULL) AS m08_search_numerator,
           if(tupleElement(item,1)='M08',toNullable(h),NULL) AS m08_search_denominator,
           if(tupleElement(item,1)='M08',toNullable(bp_n),NULL) AS m08_nonsearch_numerator,
           if(tupleElement(item,1)='M08',toNullable(n),NULL) AS m08_nonsearch_denominator
    FROM expanded
)
/*__FINAL_SELECT__*/
SETTINGS enable_extended_results_for_datetime_functions=1, max_threads = 1, max_bytes_before_external_group_by = 536870912,
         max_bytes_before_external_sort = 536870912;
