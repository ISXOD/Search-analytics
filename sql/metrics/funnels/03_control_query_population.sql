/* Independent query counts; no browsing join. */
SELECT count() AS d_q, uniqExact(session_id_hash) AS d_s,
 countIf(clicked_skus_status IN ('present','explicit_empty')) AS d_kc,
 countIf(product_skus_status IN ('present','explicit_empty')) AS d_kr,
 countIf(clicked_skus_status IN ('present','explicit_empty') AND product_skus_status IN ('present','explicit_empty')) AS d_k,
 countIf(clicked_skus_status IN ('present','explicit_empty') AND notEmpty(clicked_skus)) AS d_c_positive,
 countIf(notEmpty(matches)) AS d_i_queries, sum(length(matches)) AS d_i_pairs
FROM (
 SELECT session_id_hash,clicked_skus_status,product_skus_status,clicked_skus,
 if(clicked_skus_status IN ('present','explicit_empty') AND product_skus_status IN ('present','explicit_empty'),
 arrayDistinct(arrayFilter(x -> has(product_skus,x),clicked_skus)),CAST([] AS Array(String))) AS matches
 FROM analytics.stg_search
 WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$')
)
SETTINGS max_threads=1,max_memory_usage=3221225472,max_execution_time=300,
 max_bytes_before_external_group_by=536870912,max_bytes_before_external_sort=536870912;
