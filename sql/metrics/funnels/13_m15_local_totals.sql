-- Exact integer components, empty populations return zero counts.
SELECT COUNT(CASE WHEN b_rows>0 THEN 1 END) AS d_b,
 COALESCE(SUM(in_h),0) AS d_h,COALESCE(SUM(q_rows),0) AS d_q,
 COALESCE(SUM(a_rows),0) AS d_add_rows,COALESCE(SUM(p_rows),0) AS d_purchase_rows,
 COALESCE(SUM(CASE WHEN in_h THEN e_rows ELSE 0 END),0) AS d_e,
 COUNT(CASE WHEN in_h AND c_rows=0 AND empty_rows=q_rows THEN 1 END) AS d_h_known_empty,
 COUNT(CASE WHEN in_h AND c_rows=0 AND empty_rows<q_rows THEN 1 END) AS d_h_unknown,
 COALESCE(SUM(n2_flag),0) AS n2,COALESCE(SUM(n3_flag),0) AS n3,COALESCE(SUM(n4_flag),0) AS n4,
 COALESCE(SUM(tie_n3_only),0) AS d_tie_n3_only,COALESCE(SUM(tie_n4_only),0) AS d_tie_n4_only,
 COALESCE(SUM(tie_inclusive_n4_only),0) AS d_tie_inclusive_n4_only,COALESCE(SUM(tie_fixed_n4_only),0) AS d_tie_fixed_n4_only,
 COALESCE(SUM(a_win),0) AS d_attributed_add,COALESCE(SUM(p_win),0) AS d_attributed_purchase,
 COUNT(CASE WHEN p_win>0 AND b_rows>0 THEN 1 END) AS d_attributed_purchase_sessions,
 COALESCE(SUM(q_win),0) AS d_attributed_purchase_queries,
 COALESCE(SUM(ambiguous_rows),0) AS d_ambiguous_rows,COALESCE(SUM(no_eligible_rows),0) AS d_no_eligible_rows,
 COALESCE(SUM(bad_action_counts),0) AS d_bad_action_sessions
FROM classified;
