SELECT event_type, product_action_raw AS product_action, count() AS n_rows,
       countIf(product_sku_hash_raw='') AS missing_sku,
       countIf(NOT match(product_sku_hash_raw,'^[0-9a-fA-F]{64}$') AND product_sku_hash_raw!='') AS invalid_sku,
       event_type_known AS known_event, product_action_known AS known_action
FROM analytics.stg_browsing
GROUP BY event_type, product_action_raw, event_type_known, product_action_known;
