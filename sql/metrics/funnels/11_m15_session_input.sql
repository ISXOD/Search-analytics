/* 07.4 production: compact input, one row per valid session; no fact JOIN. */
WITH b_source AS ( /*__B_SOURCE__*/ ), q_source AS ( /*__Q_SOURCE__*/ ),
b_groups AS (
 SELECT session_id_hash AS sid,count() AS nb,toUInt64(0) AS nq,
 countIf(product_action_value='add') AS na,countIf(product_action_value='purchase') AS np,
 toUInt64(0) AS ni,toUInt64(0) AS ne,toUInt64(0) AS nc,toUInt64(0) AS nz
 FROM b_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$') GROUP BY sid
), q_groups AS (
 SELECT session_id_hash AS sid,toUInt64(0) AS nb,count() AS nq,toUInt64(0) AS na,toUInt64(0) AS np,
 countIf(clicked_skus_status IN ('present','explicit_empty') AND product_skus_status IN ('present','explicit_empty') AND notEmpty(arrayIntersect(clicked_skus,product_skus))) AS ni,
 countIf(clicked_skus_status IN ('present','explicit_empty') AND product_skus_status IN ('present','explicit_empty') AND timestamp_valid=1 AND isNotNull(event_epoch_ms)) AS ne,
 countIf(clicked_skus_status IN ('present','explicit_empty') AND notEmpty(clicked_skus)) AS nc,
 countIf(clicked_skus_status='explicit_empty') AS nz
 FROM q_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$') GROUP BY sid
)
SELECT sid,sum(nb) AS b_rows,sum(nq) AS q_rows,sum(na) AS a_rows,sum(np) AS p_rows,
 sum(ni) AS i_rows,sum(ne) AS e_rows,sum(nc) AS c_rows,sum(nz) AS empty_rows
FROM (SELECT * FROM b_groups UNION ALL SELECT * FROM q_groups) AS source_groups
GROUP BY sid ORDER BY sid
SETTINGS max_threads=1,max_bytes_before_external_group_by=536870912,max_bytes_before_external_sort=536870912,max_memory_usage=3221225472,max_execution_time=300;
