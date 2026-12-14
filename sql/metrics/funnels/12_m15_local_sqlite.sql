-- Local SQLite, not ClickHouse. Only disk-backed verified action inputs and compact sessions.
-- model=0 strict last touch; model=1 inclusive diagnostic only.
CREATE TABLE classified AS
WITH a_session AS (
 SELECT sid,COUNT(CASE WHEN action='add' THEN 1 END) AS a_input,
 COUNT(CASE WHEN action='purchase' THEN 1 END) AS p_input,
 COUNT(CASE WHEN action='add' AND status='attributed' THEN 1 END) AS a_win,
 COUNT(CASE WHEN action='purchase' AND status='attributed' THEN 1 END) AS p_win,
 COUNT(CASE WHEN status='ambiguous_query_tie' THEN 1 END) AS ambiguous_rows,
 COUNT(CASE WHEN status='no_eligible_query' THEN 1 END) AS no_eligible_rows
 FROM links WHERE model=0 GROUP BY sid
), q_wins AS (
 SELECT sid,COUNT(*) AS q_win FROM (
 SELECT DISTINCT sid,qv,qr FROM links WHERE model=0 AND action='purchase' AND status='attributed'
 ) GROUP BY sid
), link_groups AS (
 SELECT sid,qv,qr,sku,model,
 MIN(CASE WHEN action='add' THEN tm END) AS first_add,
 MAX(CASE WHEN action='purchase' THEN tm END) AS last_purchase
 FROM links WHERE status='attributed' GROUP BY sid,qv,qr,sku,model
), chains AS (
 SELECT sid,MAX(CASE WHEN model=0 AND first_add<last_purchase THEN 1 ELSE 0 END) AS strict_chain,
 MAX(CASE WHEN model=0 AND first_add<=last_purchase THEN 1 ELSE 0 END) AS fixed_chain,
 MAX(CASE WHEN model=1 AND first_add IS NOT NULL THEN 1 ELSE 0 END) AS inclusive_add,
 MAX(CASE WHEN model=1 AND first_add<=last_purchase THEN 1 ELSE 0 END) AS inclusive_chain
 FROM link_groups GROUP BY sid
), base AS (
 SELECT s.*, (b_rows>0 AND q_rows>0) AS in_h,
 (b_rows>0 AND q_rows>0 AND i_rows>0) AS n2_flag,
 COALESCE(a.a_win,0) AS a_win,COALESCE(a.p_win,0) AS p_win,COALESCE(q.q_win,0) AS q_win,
 COALESCE(a.ambiguous_rows,0) AS ambiguous_rows,COALESCE(a.no_eligible_rows,0) AS no_eligible_rows,
 (a_rows!=COALESCE(a.a_input,0) OR p_rows!=COALESCE(a.p_input,0)) AS bad_action_counts,
 COALESCE(c.strict_chain,0) AS strict_chain,COALESCE(c.fixed_chain,0) AS fixed_chain,
 COALESCE(c.inclusive_add,0) AS inclusive_add,COALESCE(c.inclusive_chain,0) AS inclusive_chain
 FROM sessions s LEFT JOIN a_session a USING(sid) LEFT JOIN q_wins q USING(sid) LEFT JOIN chains c USING(sid)
), stages AS (
 SELECT *, (n2_flag AND a_win>0) AS n3_flag,(n2_flag AND a_win>0 AND strict_chain) AS n4_flag FROM base
), diag AS (
 SELECT *, (n2_flag AND inclusive_add AND NOT n3_flag) AS tie_n3_only,
 (n2_flag AND inclusive_chain AND NOT n4_flag) AS tie_inclusive_n4_only,
 (n2_flag AND fixed_chain AND NOT n4_flag) AS tie_fixed_n4_only FROM stages
)
SELECT sid,b_rows,q_rows,a_rows,p_rows,i_rows,e_rows,c_rows,empty_rows,
 in_h,n2_flag,n3_flag,n4_flag,tie_n3_only,tie_inclusive_n4_only,tie_fixed_n4_only,
 (tie_inclusive_n4_only OR tie_fixed_n4_only) AS tie_n4_only,
 a_win,p_win,q_win,ambiguous_rows,no_eligible_rows,bad_action_counts FROM diag;
CREATE UNIQUE INDEX classified_sid ON classified(sid);
