/* Stage 08.1: read-only catalog projection. Check uniqueness and provenance
   before using the rows. Raw price retained for local Decimal verification. */
SELECT source_file_version, source_row_number, product_sku_hash,
       category_path, price_bucket_status, price_bucket_value, price_bucket_raw
FROM analytics.stg_products
ORDER BY source_file_version, source_row_number
SETTINGS max_threads=1, max_memory_usage=3221225472, max_execution_time=300;
