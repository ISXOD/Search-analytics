CREATE VIEW analytics.stg_browsing AS
WITH if(match(server_timestamp_epoch_ms, '^-?[0-9]+$') AND length(server_timestamp_epoch_ms) <= 20, accurateCastOrNull(server_timestamp_epoch_ms, 'Int64'), NULL) AS parsed_ms, if(if(match(server_timestamp_epoch_ms, '^-?[0-9]+$') AND length(server_timestamp_epoch_ms) <= 20, accurateCastOrNull(server_timestamp_epoch_ms, 'Int64'), NULL) BETWEEN -2208988800000 AND 10413791999999, if(match(server_timestamp_epoch_ms, '^-?[0-9]+$') AND length(server_timestamp_epoch_ms) <= 20, accurateCastOrNull(server_timestamp_epoch_ms, 'Int64'), NULL), NULL) AS valid_ms
SELECT
    session_id_hash, source_file_version, source_row_number,
    server_timestamp_epoch_ms AS server_timestamp_epoch_ms_raw,
    valid_ms AS event_epoch_ms,
    fromUnixTimestamp64Milli(valid_ms, 'UTC') AS event_timestamp,
    isNotNull(valid_ms) AS timestamp_valid,
    event_type, product_action AS product_action_raw, nullIf(product_action,'') AS product_action_value,
    product_sku_hash AS product_sku_hash_raw, nullIf(product_sku_hash,'') AS product_sku,
    hashed_url AS hashed_url_raw, nullIf(hashed_url,'') AS page_hash,
    event_type IN ('pageview','event') AS event_type_known,
    product_action IN ('','detail','add','purchase','remove') AS product_action_known
FROM analytics.raw_browsing;
