/* Render one fact at a time; exact grouping, no uniqExact(tuple) memory spike.
   Run only for synthetic or approved production preflight. */
SELECT count() AS unique_keys, sum(n) AS source_rows,
       countIf(n!=1) AS duplicate_key_groups,
       countIf(NOT match(source_file_version,'^[0-9a-fA-F]{64}$') OR source_row_number=0) AS invalid_keys
FROM (
    SELECT source_file_version,source_row_number,count() AS n
    FROM ( /*__SOURCE__*/ ) AS src
    GROUP BY source_file_version,source_row_number
) AS grouped_keys
SETTINGS max_threads=1,optimize_aggregation_in_order=1,
         max_bytes_before_external_group_by=536870912,max_bytes_before_external_sort=536870912,
         max_memory_usage=3221225472,max_execution_time=300;
