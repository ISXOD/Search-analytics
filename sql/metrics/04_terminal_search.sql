/* Stage 06.4 | methodology 1.0 | full snapshot, session-level M11.
   Render using scripts/render_terminal_metrics.py; read-only. */
WITH
b_source AS (
    /*__B_SOURCE__*/
),
q_source AS (
    /*__Q_SOURCE__*/
),
source_aggregates AS (
    SELECT session_id_hash AS session_id_hash,
        count() AS b_count, toUInt64(0) AS q_count,
        countIf(timestamp_valid != 1 OR isNull(event_epoch_ms)) AS bad_time_count,
        max(if(timestamp_valid = 1, event_epoch_ms, CAST(NULL AS Nullable(Int64)))) AS b_max,
        CAST(NULL AS Nullable(Int64)) AS q_max
    FROM b_source
    WHERE match(session_id_hash, '^[0-9a-fA-F]{64}$')
    GROUP BY session_id_hash
    UNION ALL
    SELECT session_id_hash AS session_id_hash,
        toUInt64(0) AS b_count, count() AS q_count,
        countIf(timestamp_valid != 1 OR isNull(event_epoch_ms)) AS bad_time_count,
        CAST(NULL AS Nullable(Int64)) AS b_max,
        max(if(timestamp_valid = 1, event_epoch_ms, CAST(NULL AS Nullable(Int64)))) AS q_max
    FROM q_source
    WHERE match(session_id_hash, '^[0-9a-fA-F]{64}$')
    GROUP BY session_id_hash
),
sessions AS (
    SELECT session_id_hash,
        sum(b_count) AS b_rows, sum(q_count) AS q_rows,
        sum(bad_time_count) AS invalid_time_rows,
        max(b_max) AS last_browsing_ms, max(q_max) AS last_search_ms
    FROM source_aggregates
    GROUP BY session_id_hash
),
classified AS (
    SELECT *, multiIf(
        b_rows = 0 OR q_rows = 0, 'outside_H',
        invalid_time_rows > 0 OR isNull(last_browsing_ms) OR isNull(last_search_ms), 'invalid_time',
        ifNull(last_browsing_ms = last_search_ms, 0), 'tie',
        ifNull(last_search_ms > last_browsing_ms, 0), 'terminal',
        'nonterminal') AS time_class
    FROM sessions
),
totals AS (
    SELECT count() AS u, countIf(b_rows > 0) AS b,
        countIf(q_rows > 0) AS s, countIf(b_rows > 0 AND q_rows > 0) AS h,
        sum(b_rows) AS browsing_rows, sum(q_rows) AS queries,
        countIf(time_class = 'terminal') AS terminal,
        countIf(time_class = 'nonterminal') AS nonterminal,
        countIf(time_class = 'tie') AS ties,
        countIf(time_class = 'invalid_time') AS invalid_time,
        countIf(time_class IN ('terminal','nonterminal')) AS eligible
    FROM classified
),
expanded AS (
    SELECT arrayJoin([
        tuple('M11',terminal,toNullable(eligible),'percent'),
        tuple('D_U',u,CAST(NULL AS Nullable(UInt64)),'sessions'),
        tuple('D_B',b,CAST(NULL AS Nullable(UInt64)),'sessions'),
        tuple('D_S',s,CAST(NULL AS Nullable(UInt64)),'sessions'),
        tuple('D_H',h,CAST(NULL AS Nullable(UInt64)),'sessions'),
        tuple('D_B_ROWS',browsing_rows,CAST(NULL AS Nullable(UInt64)),'rows'),
        tuple('D_Q',queries,CAST(NULL AS Nullable(UInt64)),'queries'),
        tuple('D_H_TERMINAL',terminal,CAST(NULL AS Nullable(UInt64)),'sessions'),
        tuple('D_H_NONTERMINAL',nonterminal,CAST(NULL AS Nullable(UInt64)),'sessions'),
        tuple('D_H_TIE',ties,CAST(NULL AS Nullable(UInt64)),'sessions'),
        tuple('D_H_INVALID_TIME',invalid_time,CAST(NULL AS Nullable(UInt64)),'sessions'),
        tuple('D_H_ELIGIBLE',eligible,CAST(NULL AS Nullable(UInt64)),'sessions'),
        tuple('D_H_ELIGIBLE_COVERAGE',eligible,toNullable(h),'percent')
    ]) AS item FROM totals
),
result_rows AS (
    SELECT tupleElement(item,1) AS record_id,
        if(startsWith(tupleElement(item,1),'M'),'metric','diagnostic') AS record_type,
        'snapshot' AS scope, 'full_session_snapshot' AS date_basis,
        CAST(NULL AS Nullable(Date)) AS period_start,
        CAST(NULL AS Nullable(Date)) AS period_end,
        toNullable(tupleElement(item,2)) AS numerator,
        tupleElement(item,3) AS denominator,
        if(tupleElement(item,4) = 'percent',
            100.0 * toFloat64(tupleElement(item,2)) / nullIf(tupleElement(item,3),0),
            toNullable(toFloat64(tupleElement(item,2)))) AS value,
        tupleElement(item,4) AS unit, '1.0' AS methodology_version,
        CAST(NULL AS Nullable(UInt64)) AS m08_search_numerator,
        CAST(NULL AS Nullable(UInt64)) AS m08_search_denominator,
        CAST(NULL AS Nullable(UInt64)) AS m08_nonsearch_numerator,
        CAST(NULL AS Nullable(UInt64)) AS m08_nonsearch_denominator
    FROM expanded
)
/*__FINAL_SELECT__*/
SETTINGS max_threads=1, max_bytes_before_external_group_by=536870912,
    max_bytes_before_external_sort=536870912;
