/* Local-only current snapshot provenance, not a historical fingerprint. */
SELECT version() AS clickhouse_version, 'browsing' AS source, source_file_version
FROM analytics.raw_browsing GROUP BY source_file_version
UNION ALL
SELECT version() AS clickhouse_version, 'search' AS source, source_file_version
FROM analytics.raw_search GROUP BY source_file_version
UNION ALL
SELECT version() AS clickhouse_version, 'products' AS source, source_file_version
FROM analytics.raw_products GROUP BY source_file_version
ORDER BY source, source_file_version
SETTINGS max_threads=1, max_bytes_before_external_group_by=536870912;
