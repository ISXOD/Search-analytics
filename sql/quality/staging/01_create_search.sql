CREATE VIEW analytics.stg_search AS
WITH if(match(server_timestamp_epoch_ms, '^-?[0-9]+$') AND length(server_timestamp_epoch_ms) <= 20, accurateCastOrNull(server_timestamp_epoch_ms, 'Int64'), NULL) AS parsed_ms, if(if(match(server_timestamp_epoch_ms, '^-?[0-9]+$') AND length(server_timestamp_epoch_ms) <= 20, accurateCastOrNull(server_timestamp_epoch_ms, 'Int64'), NULL) BETWEEN -2208988800000 AND 10413791999999, if(match(server_timestamp_epoch_ms, '^-?[0-9]+$') AND length(server_timestamp_epoch_ms) <= 20, accurateCastOrNull(server_timestamp_epoch_ms, 'Int64'), NULL), NULL) AS valid_ms,
    multiIf(product_skus_hash='', 'missing', match(product_skus_hash,'^\\s*\\[\\s*\\]\\s*$'), 'explicit_empty', match(product_skus_hash,'^\\s*\\[\\s*(?:(?:\'[0-9a-fA-F]{64}\'|"[0-9a-fA-F]{64}")(?:\\s*,\\s*(?:\'[0-9a-fA-F]{64}\'|"[0-9a-fA-F]{64}"))*\\s*,?\\s*)?\\]\\s*$'), 'present', 'invalid') AS result_status,
    multiIf(clicked_skus_hash='', 'missing', match(clicked_skus_hash,'^\\s*\\[\\s*\\]\\s*$'), 'explicit_empty', match(clicked_skus_hash,'^\\s*\\[\\s*(?:(?:\'[0-9a-fA-F]{64}\'|"[0-9a-fA-F]{64}")(?:\\s*,\\s*(?:\'[0-9a-fA-F]{64}\'|"[0-9a-fA-F]{64}"))*\\s*,?\\s*)?\\]\\s*$'), 'present', 'invalid') AS click_status,
    if(result_status='present', extractAll(product_skus_hash, '[0-9a-fA-F]{64}'), CAST([], 'Array(String)')) AS result_items,
    if(click_status='present', extractAll(clicked_skus_hash, '[0-9a-fA-F]{64}'), CAST([], 'Array(String)')) AS click_items
SELECT
    session_id_hash, source_file_version, source_row_number,
    server_timestamp_epoch_ms AS server_timestamp_epoch_ms_raw,
    valid_ms AS event_epoch_ms,
    fromUnixTimestamp64Milli(valid_ms, 'UTC') AS event_timestamp,
    isNotNull(valid_ms) AS timestamp_valid,
    query_vector AS query_vector_raw,
    product_skus_hash AS product_skus_hash_raw, clicked_skus_hash AS clicked_skus_hash_raw,
    result_status AS product_skus_status, click_status AS clicked_skus_status,
    result_items AS product_skus, click_items AS clicked_skus,
    length(result_items)>length(arrayDistinct(result_items)) AS repeated_result_skus,
    length(click_items)>length(arrayDistinct(click_items)) AS repeated_clicked_skus,
    (result_status IN ('present','explicit_empty') AND click_status IN ('present','explicit_empty')) AS lists_comparable,
    if(result_status IN ('present','explicit_empty') AND click_status IN ('present','explicit_empty'),
       arrayFilter(x -> NOT has(result_items,x),click_items), CAST([], 'Array(String)')) AS outside_result_skus,
    if(result_status IN ('present','explicit_empty') AND click_status IN ('present','explicit_empty'),
       toNullable(arrayExists(x -> NOT has(result_items,x),click_items)), NULL) AS has_click_outside_results
FROM analytics.raw_search;
