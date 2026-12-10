-- The raw snapshot passed exact Decimal validation. The SQL candidate is checked
-- against that same Decimal parser for every catalog row by run_staging.py.
CREATE VIEW analytics.stg_products AS
WITH toFloat64OrNull(price_bucket) AS price_num,
     if(length(price_bucket)<=256 AND match(price_bucket, '^[+-]?(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+)(?:[eE][+-]?[0-9]+)?$')
        AND isFinite(price_num) AND price_num BETWEEN 0 AND 10 AND trunc(price_num)=price_num,
        accurateCastOrNull(price_num, 'UInt8'), NULL) AS price_candidate
SELECT product_sku_hash, source_file_version, source_row_number,
       category_hash AS category_hash_raw, nullIf(category_hash,'') AS category_path,
       description_vector AS description_vector_raw, image_vector AS image_vector_raw,
       price_bucket AS price_bucket_raw, price_candidate AS price_bucket_value,
       multiIf(price_bucket='', 'missing', isNull(price_candidate), 'invalid', 'present') AS price_bucket_status
FROM analytics.raw_products;
