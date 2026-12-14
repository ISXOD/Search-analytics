/* Independent M13 control. One row per session on each side before JOIN. */
WITH
b AS (
    SELECT session_id_hash AS sid,
           count() AS nb,
           countIf(product_action_value='add') AS na,
           countIf(product_action_value='purchase') AS np
    FROM analytics.stg_browsing
    WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$')
    GROUP BY session_id_hash
),
q AS (
    SELECT session_id_hash AS sid,
           count() AS nq,
           countIf(clicked_skus_status IN ('present','explicit_empty') AND length(clicked_skus)>0) AS nc,
           countIf(clicked_skus_status='explicit_empty') AS ne,
           countIf(clicked_skus_status IN ('present','explicit_empty') AND product_skus_status IN ('present','explicit_empty') AND timestamp_valid=1 AND isNotNull(event_epoch_ms)) AS elig
    FROM analytics.stg_search
    WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$')
    GROUP BY session_id_hash
)
SELECT count() AS d_b, sum(b.nb) AS d_b_rows,
       sum(b.na) AS d_add_rows, sum(b.np) AS d_purchase_rows,
       countIf(b.na>0) AS d_ba, countIf(b.np>0) AS d_bp,
       countIf(q.nq>0) AS d_h, sum(q.nq) AS d_q_h, sum(q.elig) AS d_e,
       countIf(q.nc>0) AS n2,
       countIf(q.nc>0 AND b.na>0) AS n3,
       countIf(q.nc>0 AND b.na>0 AND b.np>0) AS n4,
       countIf(q.nq>0 AND q.ne=q.nq) AS d_h_known_empty,
       countIf(q.nq>0 AND q.nc=0 AND q.ne!=q.nq) AS d_h_unknown
FROM b LEFT JOIN q ON b.sid=q.sid
SETTINGS max_threads=1, max_memory_usage=3221225472,max_execution_time=300,
 max_bytes_before_external_group_by=536870912,max_bytes_before_external_sort=536870912,
 join_use_nulls=0, join_algorithm='grace_hash',max_bytes_in_join=268435456;
