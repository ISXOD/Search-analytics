/* Conservative session bounds for 07.3. No candidate product materialized. */
WITH b_source AS ( /*__B_SOURCE__*/ ), q_source AS ( /*__Q_SOURCE__*/ ),
q_flags AS (
    SELECT *, clicked_skus_status IN ('present','explicit_empty') AS kc,
        product_skus_status IN ('present','explicit_empty') AS kr,
        if(kc AND kr,length(arrayIntersect(arrayDistinct(clicked_skus),arrayDistinct(product_skus))),toUInt64(0)) AS pairs,
        (clicked_skus_status NOT IN ('present','explicit_empty','missing','invalid')
         OR product_skus_status NOT IN ('present','explicit_empty','missing','invalid')
         OR (clicked_skus_status='present') != notEmpty(clicked_skus)
         OR (product_skus_status='present') != notEmpty(product_skus)
         OR lists_comparable != (kc AND kr)
         OR arrayExists(x -> NOT match(x,'^[0-9a-fA-F]{64}$'),clicked_skus)
         OR arrayExists(x -> NOT match(x,'^[0-9a-fA-F]{64}$'),product_skus)) AS bad_array
    FROM q_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$')
), source_groups AS (
    SELECT session_id_hash, countIf(product_action_value='add') AS a_count,
        countIf(product_action_value='purchase') AS p_count,toUInt64(0) AS q_count,
        toUInt64(0) AS pair_count,toUInt64(0) AS valid_pairs,toUInt64(0) AS entries,toUInt64(0) AS bad_rows
    FROM b_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$') AND product_action_value IN ('add','purchase')
    GROUP BY session_id_hash
    UNION ALL
    SELECT session_id_hash,toUInt64(0),toUInt64(0),count(),sum(pairs),
        sumIf(pairs,timestamp_valid=1 AND isNotNull(event_epoch_ms)),
        sum(length(clicked_skus)+length(product_skus)),countIf(bad_array)
    FROM q_flags GROUP BY session_id_hash
), sessions AS (
    SELECT session_id_hash,sum(a_count) AS aa,sum(p_count) AS pp,sum(q_count) AS qq,
        sum(pair_count) AS ip,sum(valid_pairs) AS vp,sum(entries) AS ne,sum(bad_rows) AS br
    FROM source_groups GROUP BY session_id_hash
)
SELECT sum(aa) AS add_rows,sum(pp) AS purchase_rows,sum(qq) AS query_rows,
       sum(ip) AS all_query_sku_pairs,sum(vp) AS valid_query_sku_pairs,
       sum(ne) AS array_entries,sum(br) AS bad_array_rows,
       max(aa+pp+qq) AS max_control_session_rows,max(ne) AS max_session_array_entries,
       max(aa+pp+vp) AS max_window_partition_upper,
       sum(aa+pp+vp) AS window_stream_rows_upper,
       sum(toUInt128(aa+pp)*toUInt128(vp)) AS candidate_pairs_upper
FROM sessions
SETTINGS max_threads=1,max_bytes_before_external_group_by=536870912,max_bytes_before_external_sort=536870912,max_memory_usage=3221225472,max_execution_time=300;
