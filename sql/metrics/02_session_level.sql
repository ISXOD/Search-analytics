/* Stage 06.2 | methodology 1.0 | full snapshot only.
   Render with scripts/render_session_metrics.py. This is a SQL template.
   Technical-key preflight must pass on the unchanged snapshot before production.
   No persistent writes. All counts are exact. */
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
           countIf(product_action_value = 'purchase') AS purchase_rows
    FROM b_source
    WHERE match(session_id_hash, '^[0-9a-fA-F]{64}$')
    GROUP BY session_id_hash
),
q_sessions AS (
    SELECT session_id_hash,
           toUInt64(0) AS browsing_rows,
           count() AS search_queries,
           toUInt64(0) AS add_rows,
           toUInt64(0) AS purchase_rows
    FROM q_source
    WHERE match(session_id_hash, '^[0-9a-fA-F]{64}$')
    GROUP BY session_id_hash
),
source_counts AS (
    SELECT session_id_hash, browsing_rows, search_queries, add_rows, purchase_rows FROM b_sessions
    UNION ALL
    SELECT session_id_hash, browsing_rows, search_queries, add_rows, purchase_rows FROM q_sessions
),
sessions AS (
    SELECT session_id_hash,
           sum(browsing_rows) AS b_rows,
           sum(search_queries) AS q_rows,
           sum(add_rows) AS a_rows,
           sum(purchase_rows) AS p_rows
    FROM source_counts
    GROUP BY session_id_hash
),
totals AS (
    SELECT count() AS u,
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
           countIf(b_rows > 0 AND q_rows = 0 AND p_rows > 0) AS bp_n
    FROM sessions
),
expanded AS (
    SELECT bp_h, h, bp_n, n,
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
           'snapshot' AS scope,
           'full_session_snapshot' AS date_basis,
           CAST(NULL AS Nullable(Date)) AS period_start,
           CAST(NULL AS Nullable(Date)) AS period_end,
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
SETTINGS max_threads = 1, max_bytes_before_external_group_by = 536870912,
         max_bytes_before_external_sort = 536870912;
