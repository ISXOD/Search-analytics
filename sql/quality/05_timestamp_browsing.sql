WITH if(match(server_timestamp_epoch_ms, '^-?[0-9]+$') AND length(server_timestamp_epoch_ms) <= 20, accurateCastOrNull(server_timestamp_epoch_ms, 'Int64'), NULL) AS parsed_ms, if(if(match(server_timestamp_epoch_ms, '^-?[0-9]+$') AND length(server_timestamp_epoch_ms) <= 20, accurateCastOrNull(server_timestamp_epoch_ms, 'Int64'), NULL) BETWEEN -2208988800000 AND 10413791999999, if(match(server_timestamp_epoch_ms, '^-?[0-9]+$') AND length(server_timestamp_epoch_ms) <= 20, accurateCastOrNull(server_timestamp_epoch_ms, 'Int64'), NULL), NULL) AS valid_ms
SELECT count() AS n_rows, countIf(server_timestamp_epoch_ms='') AS missing, countIf(server_timestamp_epoch_ms!='' AND isNull(parsed_ms)) AS invalid_integer,
countIf(isNotNull(parsed_ms) AND isNull(valid_ms)) AS outside_guard,
countIf(isNotNull(valid_ms)) AS valid_rows, countIf(isNotNull(valid_ms) AND NOT match(server_timestamp_epoch_ms, '^[0-9]{13}$')) AS non_13_digit,
minOrNull(valid_ms) AS min_ms, maxOrNull(valid_ms) AS max_ms,
toString(fromUnixTimestamp64Milli(minOrNull(valid_ms),'UTC')) AS min_utc,
toString(fromUnixTimestamp64Milli(maxOrNull(valid_ms),'UTC')) AS max_utc,
countIf(isNotNull(valid_ms) AND toUnixTimestamp64Milli(fromUnixTimestamp64Milli(valid_ms,'UTC')) != valid_ms) AS roundtrip_errors
FROM analytics.raw_browsing
