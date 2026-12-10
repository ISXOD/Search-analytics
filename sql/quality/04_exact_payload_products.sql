SELECT sum(n) AS input_rows, count() AS distinct_payloads, countIf(n>1) AS repeated_groups, sum(n-1) AS extra_rows, max(n) AS max_multiplicity
FROM (SELECT count() AS n FROM analytics.raw_products GROUP BY product_sku_hash, description_vector, category_hash, image_vector, price_bucket)
