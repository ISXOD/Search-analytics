SELECT
    name,
    engine,
    sorting_key,
    partition_key,
    total_rows
FROM system.tables
WHERE database = 'analytics'
  AND name IN ('raw_browsing', 'raw_search', 'raw_products')
ORDER BY name;

SELECT
    table,
    position,
    name,
    type
FROM system.columns
WHERE database = 'analytics'
  AND table IN ('raw_browsing', 'raw_search', 'raw_products')
ORDER BY table, position;

SELECT 'raw_browsing' AS table_name, count() AS rows FROM analytics.raw_browsing
UNION ALL
SELECT 'raw_search', count() FROM analytics.raw_search
UNION ALL
SELECT 'raw_products', count() FROM analytics.raw_products;
