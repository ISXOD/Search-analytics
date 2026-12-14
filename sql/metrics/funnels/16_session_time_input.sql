/* 07.6: full observed session, including non-action browsing. No date filter. */
WITH b_source AS ( /*__B_SOURCE__*/ ), q_source AS ( /*__Q_SOURCE__*/ ),
parts AS (
 SELECT session_id_hash AS sid,count() AS nb,toUInt64(0) AS nq,
 countIf(timestamp_valid!=1 OR isNull(event_epoch_ms)) AS bad,
 min(if(timestamp_valid=1,event_epoch_ms,CAST(NULL AS Nullable(Int64)))) AS blo,
 max(if(timestamp_valid=1,event_epoch_ms,CAST(NULL AS Nullable(Int64)))) AS bhi,
 CAST(NULL AS Nullable(Int64)) AS qlo,CAST(NULL AS Nullable(Int64)) AS qhi
 FROM b_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$') GROUP BY sid
 UNION ALL
 SELECT session_id_hash AS sid,toUInt64(0),count(),
 countIf(timestamp_valid!=1 OR isNull(event_epoch_ms)),
 CAST(NULL AS Nullable(Int64)),CAST(NULL AS Nullable(Int64)),
 min(if(timestamp_valid=1,event_epoch_ms,CAST(NULL AS Nullable(Int64)))),
 max(if(timestamp_valid=1,event_epoch_ms,CAST(NULL AS Nullable(Int64))))
 FROM q_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$') GROUP BY sid
), grouped AS (
 SELECT sid,sum(nb) AS b_rows,sum(nq) AS q_rows,sum(bad) AS invalid_time_rows,
 min(blo) AS b_first_ms,max(bhi) AS b_last_ms,min(qlo) AS q_first_ms,max(qhi) AS q_last_ms
 FROM parts GROUP BY sid
)
SELECT *,if(invalid_time_rows=0,least(b_first_ms,q_first_ms),CAST(NULL AS Nullable(Int64))) AS cohort_ms
FROM grouped ORDER BY sid
SETTINGS max_threads=1,max_bytes_before_external_group_by=536870912,max_bytes_before_external_sort=536870912,max_memory_usage=3221225472,max_execution_time=300,least_greatest_legacy_null_behavior=0;
