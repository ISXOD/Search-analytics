/* Independent raw projection: read-only, no embeddings. */
SELECT source_file_version, source_row_number, product_sku_hash,
       category_hash, price_bucket
FROM analytics.raw_products
ORDER BY source_file_version, source_row_number
SETTINGS max_threads=1, max_memory_usage=3221225472, max_execution_time=300;
