-- Stage 03: raw storage, source columns in verified CSV header order.
-- Run once on a clean analytics database; existing table names cause an error.
-- No data modification, DROP, TRUNCATE, or implicit schema replacement.

CREATE TABLE analytics.raw_browsing
(
    session_id_hash String,
    event_type String,
    product_action String,
    product_sku_hash String,
    server_timestamp_epoch_ms String,
    hashed_url String,
    source_file_version String,
    source_row_number UInt64
)
ENGINE = MergeTree()
ORDER BY (source_file_version, source_row_number);

CREATE TABLE analytics.raw_search
(
    session_id_hash String,
    query_vector String,
    clicked_skus_hash String,
    product_skus_hash String,
    server_timestamp_epoch_ms String,
    source_file_version String,
    source_row_number UInt64
)
ENGINE = MergeTree()
ORDER BY (source_file_version, source_row_number);

CREATE TABLE analytics.raw_products
(
    product_sku_hash String,
    description_vector String,
    category_hash String,
    image_vector String,
    price_bucket String,
    source_file_version String,
    source_row_number UInt64
)
ENGINE = MergeTree()
ORDER BY (source_file_version, source_row_number);
