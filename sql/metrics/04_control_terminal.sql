/* Independent M11 control: union event rows before grouping, then find the
   last event source twice with opposite deterministic tie preferences.
   Different winners imply a cross-log timestamp tie. Bad time is excluded
   by the validator before considering winners. Read-only. */
WITH events AS (
    SELECT session_id_hash, event_epoch_ms, timestamp_valid, toUInt8(0) AS log_kind
    FROM analytics.stg_browsing
    WHERE match(session_id_hash, '^[0-9a-fA-F]{64}$')
    UNION ALL
    SELECT session_id_hash, event_epoch_ms, timestamp_valid, toUInt8(1) AS log_kind
    FROM analytics.stg_search
    WHERE match(session_id_hash, '^[0-9a-fA-F]{64}$')
), per_session AS (
    SELECT session_id_hash,
        countIf(log_kind=0) AS b_count,
        countIf(log_kind=1) AS q_count,
        countIf(timestamp_valid != 1 OR isNull(event_epoch_ms)) AS bad_count,
        argMax(log_kind, tuple(ifNull(event_epoch_ms,toInt64(0)), log_kind)) AS search_priority,
        argMax(log_kind, tuple(ifNull(event_epoch_ms,toInt64(0)), 1-log_kind)) AS browsing_priority
    FROM events GROUP BY session_id_hash
)
SELECT toUInt8(b_count>0) AS in_b, toUInt8(q_count>0) AS in_q,
    toUInt8(bad_count>0) AS bad_time,
    search_priority, browsing_priority,
    count() AS session_count,
    sum(b_count) AS browsing_rows, sum(q_count) AS query_rows
FROM per_session
GROUP BY in_b,in_q,bad_time,search_priority,browsing_priority
ORDER BY in_b,in_q,bad_time,search_priority,browsing_priority
SETTINGS max_threads=1, max_bytes_before_external_group_by=536870912,
    max_bytes_before_external_sort=536870912;
