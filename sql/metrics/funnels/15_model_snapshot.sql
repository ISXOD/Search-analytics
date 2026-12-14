/* One model per render, no cross-model summation. Input links validated separately. */
WITH b_source AS ( /*__B_SOURCE__*/ ), q_source AS ( /*__Q_SOURCE__*/ ),
a_source AS ( /*__A_SOURCE__*/ ),
q_flags AS (
 SELECT session_id_hash AS sid, source_file_version AS qv, source_row_number AS qr,
 clicked_skus_status IN ('present','explicit_empty') AS kc,
 product_skus_status IN ('present','explicit_empty') AS kr,
 timestamp_valid=1 AND isNotNull(event_epoch_ms) AS time_ok,
 toUInt8(kc AND kr AND time_ok) AS fixed_e,
 toUInt8(kc AND /*__MODEL_KR__*/ AND time_ok) AS model_e,
 toUInt8(kc AND /*__MODEL_KR_N2__*/ AND notEmpty(/*__N2_ARRAY__*/)) AS matched,
 toUInt8(kc AND notEmpty(clicked_skus)) AS positive,
 toUInt8(clicked_skus_status='explicit_empty') AS explicit_empty
 FROM q_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$')
), b_groups AS (
 SELECT session_id_hash AS sid,count() AS nb,toUInt64(0) AS nq,countIf(product_action_value='add') AS na,countIf(product_action_value='purchase') AS np,
 toUInt64(0) AS ni,toUInt64(0) AS ne,toUInt64(0) AS nf,toUInt64(0) AS nc,toUInt64(0) AS nz
 FROM b_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$') GROUP BY sid
), q_groups AS (
 SELECT sid,toUInt64(0) AS nb,count() AS nq,toUInt64(0) AS na,toUInt64(0) AS np,
 sum(matched) AS ni,sum(model_e) AS ne,sum(fixed_e) AS nf,sum(positive) AS nc,sum(explicit_empty) AS nz
 FROM q_flags GROUP BY sid
), sessions AS (
 SELECT sid,sum(nb) AS b_rows,sum(nq) AS q_rows,sum(na) AS a_rows,sum(np) AS p_rows,sum(ni) AS i_rows,sum(ne) AS e_rows,sum(nf) AS fixed_rows,sum(nc) AS c_rows,sum(nz) AS empty_rows
 FROM (SELECT * FROM b_groups UNION ALL SELECT * FROM q_groups) AS g GROUP BY sid
), a_groups AS (
 SELECT session_id_hash AS sid,countIf(action_type='add') AS ai,countIf(action_type='purchase') AS pi,
 countIf(action_type='add' AND attribution_status='attributed') AS aw,countIf(action_type='purchase' AND attribution_status='attributed') AS pw,
 countIf(attribution_status='ambiguous_query_tie') AS amb,countIf(attribution_status='no_eligible_query') AS noel
 FROM a_source GROUP BY sid
), purchase_keys AS (
 SELECT DISTINCT session_id_hash AS sid,assumeNotNull(selected_query_source_file_version) AS qv,assumeNotNull(selected_query_source_row_number) AS qr
 FROM a_source WHERE action_type='purchase' AND attribution_status='attributed'
), purchase_groups AS (
 SELECT p.sid AS sid,count() AS qw,countIf(q.fixed_e=1) AS fw,countIf(ifNull(q.model_e,0)!=1) AS badq
 FROM purchase_keys AS p LEFT JOIN q_flags AS q ON p.sid=q.sid AND p.qv=q.qv AND p.qr=q.qr GROUP BY p.sid
), chains AS (
 SELECT session_id_hash AS sid,selected_query_source_file_version AS qv,selected_query_source_row_number AS qr,product_sku AS sku,
 min(if(action_type='add',action_epoch_ms,CAST(NULL AS Nullable(Int64)))) AS first_add,
 max(if(action_type='purchase',action_epoch_ms,CAST(NULL AS Nullable(Int64)))) AS last_purchase
 FROM a_source WHERE attribution_status='attributed' GROUP BY sid,qv,qr,sku
), chain_groups AS (
 SELECT sid,countIf(ifNull(first_add<last_purchase,0))>0 AS full_chain FROM chains GROUP BY sid
), classified AS (
 SELECT s.sid AS session_id_hash,toUInt8(s.b_rows>0 AND s.q_rows>0) AS n1,toUInt8(n1 AND s.i_rows>0) AS n2,
 toUInt8(n2 AND ifNull(ag.aw,0)>0) AS n3,toUInt8(n3 AND ifNull(c.full_chain,0)) AS n4,
 toUInt8(s.b_rows>0) AS b, s.q_rows AS q,s.a_rows AS a,s.p_rows AS p,
 if(n1,s.e_rows,toUInt64(0)) AS e,if(n1,s.fixed_rows,toUInt64(0)) AS fixed_e,
 ifNull(ag.aw,0) AS aw,ifNull(ag.pw,0) AS pw,toUInt8(pw>0) AS ps,ifNull(k.qw,0) AS pq,ifNull(k.fw,0) AS fixed_pq,
 ifNull(ag.amb,0) AS amb,ifNull(ag.noel,0) AS noel,
 toUInt8(n1 AND s.c_rows=0 AND s.empty_rows=s.q_rows) AS known_empty,
 toUInt8(n1 AND s.c_rows=0 AND s.empty_rows<s.q_rows) AS unknown,
 toUInt8(s.a_rows!=ifNull(ag.ai,0) OR s.p_rows!=ifNull(ag.pi,0) OR ifNull(k.badq,0)>0) AS bad
 FROM sessions AS s LEFT JOIN a_groups AS ag ON s.sid=ag.sid LEFT JOIN purchase_groups AS k ON s.sid=k.sid LEFT JOIN chain_groups AS c ON s.sid=c.sid
), totals AS (
 SELECT sum(n1) AS n1,sum(n2) AS n2,sum(n3) AS n3,sum(n4) AS n4,sum(b) AS b,sum(q) AS q,sum(a) AS a,sum(p) AS p,sum(e) AS e,sum(fixed_e) AS fixed_e,sum(aw) AS aw,sum(pw) AS pw,sum(ps) AS ps,sum(pq) AS pq,sum(fixed_pq) AS fixed_pq,sum(amb) AS amb,sum(noel) AS noel,sum(known_empty) AS known_empty,sum(unknown) AS unknown,sum(bad) AS bad FROM classified
), funnel_output AS (
 SELECT 'M15' AS record_id,/*__MODEL_ID__*/ AS model_id,'snapshot' AS scope,'full_session_snapshot' AS date_basis,CAST(NULL AS Nullable(Date)) AS period_start,CAST(NULL AS Nullable(Date)) AS period_end,'1.0' AS methodology_version,
 tupleElement(item,1) AS stage,tupleElement(item,2) AS sessions_count,n1 AS cumulative_denominator,tupleElement(item,3) AS step_denominator,
 100.0*sessions_count/nullIf(n1,0) AS cumulative_rate,100.0*sessions_count/nullIf(step_denominator,0) AS step_rate,
 if(stage=1,CAST(NULL AS Nullable(UInt64)),toNullable(step_denominator-sessions_count)) AS loss_count,if(stage=1,CAST(NULL AS Nullable(Float64)),100.0*(step_denominator-sessions_count)/nullIf(step_denominator,0)) AS loss_rate,
 known_empty AS d_h_known_empty,unknown AS d_h_unknown,100.0*known_empty/nullIf(n1,0) AS known_empty_rate,100.0*unknown/nullIf(n1,0) AS unknown_rate
 FROM (SELECT *,arrayJoin([tuple(1,n1,n1),tuple(2,n2,n1),tuple(3,n3,n2),tuple(4,n4,n3)]) AS item FROM totals)
), metric_output AS (
 SELECT tupleElement(item,1) AS record_id,/*__METRIC_MODEL_ID__*/ AS model_id,'snapshot' AS scope,tupleElement(item,4) AS date_basis,CAST(NULL AS Nullable(Date)) AS period_start,CAST(NULL AS Nullable(Date)) AS period_end,'1.0' AS methodology_version,
 tupleElement(item,2) AS numerator,tupleElement(item,3) AS denominator,100.0*numerator/nullIf(denominator,0) AS value,'percent' AS unit
 FROM (SELECT arrayJoin([tuple('M23',pw,p,'full_action_snapshot'),tuple('M24',ps,b,'full_session_snapshot'),tuple('M25',pq,e,'full_query_snapshot'),tuple('M26',aw,a,'full_action_snapshot'),tuple('D_M25_FIXED_E',fixed_pq,fixed_e,'full_query_snapshot')]) AS item FROM totals)
)
/*__FINAL_SELECT__*/
SETTINGS max_threads=1,max_bytes_before_external_group_by=536870912,max_bytes_before_external_sort=536870912,max_memory_usage=3221225472,max_execution_time=300;
