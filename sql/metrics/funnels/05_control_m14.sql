/* Independent M14 control: timestamp buckets and strictly preceding/following windows. */
WITH
b_source AS ( /*__B_SOURCE__*/ ),
q_source AS ( /*__Q_SOURCE__*/ ),
events AS (
    SELECT session_id_hash, assumeNotNull(event_epoch_ms) AS t,
           toUInt64(0) AS q_hits, toUInt64(ifNull(product_action_value='add',0)) AS a_hits,
           toUInt64(ifNull(product_action_value='purchase',0)) AS p_hits
    FROM b_source
    WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$') AND timestamp_valid=1
      AND isNotNull(event_epoch_ms) AND product_action_value IN ('add','purchase')
    UNION ALL
    SELECT session_id_hash, assumeNotNull(event_epoch_ms) AS t,
           toUInt64(1) AS q_hits,toUInt64(0) AS a_hits,toUInt64(0) AS p_hits
    FROM q_source
    WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$') AND timestamp_valid=1
      AND isNotNull(event_epoch_ms) AND clicked_skus_status IN ('present','explicit_empty')
      AND notEmpty(clicked_skus)
),
buckets AS (
    SELECT session_id_hash,t,sum(q_hits) AS nq,sum(a_hits) AS na,sum(p_hits) AS np
    FROM events GROUP BY session_id_hash,t
),
ordered AS (
    SELECT *,
       sum(nq) OVER (PARTITION BY session_id_hash ORDER BY t ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS before_q,
       sum(np) OVER (PARTITION BY session_id_hash ORDER BY t ROWS BETWEEN 1 FOLLOWING AND UNBOUNDED FOLLOWING) AS after_p
    FROM buckets
),
flags AS (
    SELECT session_id_hash,
       max(na>0 AND before_q>0) AS strict3,
       max(na>0 AND before_q>0 AND after_p>0) AS strict4,
       max(na>0 AND before_q+nq>0) AS weak3,
       max(na>0 AND before_q+nq>0 AND after_p+np>0) AS weak4,
       sum(na) AS valid_add_rows
    FROM ordered GROUP BY session_id_hash
)
SELECT countIf(strict3) AS n3,countIf(strict4) AS n4,
       countIf(weak3) AS d_weak_n3,countIf(weak4) AS d_weak_n4,
       countIf(weak3 AND NOT strict3) AS d_tie_n3_only,
       countIf(weak4 AND NOT strict4) AS d_tie_n4_only,
       max(valid_add_rows) AS d_max_valid_add_rows_per_session
FROM flags
SETTINGS max_threads=1,max_bytes_before_external_group_by=536870912,
         max_bytes_before_external_sort=536870912,max_memory_usage=3221225472,max_execution_time=300;
