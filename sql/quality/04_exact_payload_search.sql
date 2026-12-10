SELECT sum(n) AS input_rows, count() AS distinct_payloads, countIf(n>1) AS repeated_groups, sum(n-1) AS extra_rows, max(n) AS max_multiplicity
FROM (SELECT count() AS n FROM analytics.raw_search GROUP BY session_id_hash, query_vector, clicked_skus_hash, product_skus_hash, server_timestamp_epoch_ms)
