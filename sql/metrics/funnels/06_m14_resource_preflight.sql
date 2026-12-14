/* Payload-only estimate of the add arrays; not a peak-memory prediction. */
SELECT sum(n) AS valid_add_rows, max(n) AS max_valid_add_rows_per_session
FROM (
    SELECT session_id_hash,count() AS n
    FROM ( /*__B_SOURCE__*/ ) AS b
    WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$')
      AND product_action_value='add' AND timestamp_valid=1 AND isNotNull(event_epoch_ms)
    GROUP BY session_id_hash
) AS grouped_adds
SETTINGS max_threads=1,max_bytes_before_external_group_by=536870912,
         max_bytes_before_external_sort=536870912,max_memory_usage=3221225472,max_execution_time=300;
