/* Independent input stream: one row per valid-ID query or action; no candidate JOIN. */
WITH b_source AS ( /*__B_SOURCE__*/ ), q_source AS ( /*__Q_SOURCE__*/ ),
control_records AS (
    SELECT session_id_hash,source_file_version,source_row_number,event_epoch_ms,timestamp_valid,
        'action' AS record_kind,product_action_value,product_sku,
        '' AS clicked_skus_status,'' AS product_skus_status,
        CAST([] AS Array(String)) AS clicked_skus,CAST([] AS Array(String)) AS product_skus,
        toUInt8(0) AS lists_comparable
    FROM b_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$') AND product_action_value IN ('add','purchase')
    UNION ALL
    SELECT session_id_hash,source_file_version,source_row_number,event_epoch_ms,timestamp_valid,
        'query',CAST(NULL AS Nullable(String)),CAST(NULL AS Nullable(String)),
        clicked_skus_status,product_skus_status,clicked_skus,product_skus,lists_comparable
    FROM q_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$')
)
SELECT * FROM control_records ORDER BY session_id_hash,record_kind,source_file_version,source_row_number
SETTINGS max_threads=1,max_bytes_before_external_group_by=536870912,max_bytes_before_external_sort=536870912,max_memory_usage=3221225472,max_execution_time=300;
