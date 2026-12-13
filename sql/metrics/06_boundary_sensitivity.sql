/* Stage 06.6: whole-session exclusion; global and per-log boundaries, inclusive. */
WITH
b_source AS ( /*__B_SOURCE__*/ ),
q_source AS ( /*__Q_SOURCE__*/ ),
query_flags AS (
    SELECT *,
        match(session_id_hash, '^[0-9a-fA-F]{64}$') AS valid_id,
        clicked_skus_status IN ('present','explicit_empty') AS kc,
        product_skus_status IN ('present','explicit_empty') AS kr,
        length(clicked_skus) AS click_entries,
        length(arrayDistinct(clicked_skus)) AS unique_clicked_skus,
        arrayExists(x -> NOT has(product_skus,x), clicked_skus) AS outside_expected,
        (
            clicked_skus_status NOT IN ('present','explicit_empty','missing','invalid')
            OR product_skus_status NOT IN ('present','explicit_empty','missing','invalid')
            OR (clicked_skus_status = 'present') != notEmpty(clicked_skus)
            OR (product_skus_status = 'present') != notEmpty(product_skus)
            OR lists_comparable != (kc AND kr)
            OR if(kc AND kr,
                ifNull(has_click_outside_results != outside_expected, 1),
                isNotNull(has_click_outside_results))
        ) AS bad_row
    FROM q_source
),
bounds_by_log AS (
    SELECT min(if(timestamp_valid=1,event_epoch_ms,CAST(NULL AS Nullable(Int64)))) AS b_lo,
           max(if(timestamp_valid=1,event_epoch_ms,CAST(NULL AS Nullable(Int64)))) AS b_hi,
           CAST(NULL AS Nullable(Int64)) AS q_lo, CAST(NULL AS Nullable(Int64)) AS q_hi
    FROM b_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$')
    UNION ALL
    SELECT CAST(NULL AS Nullable(Int64)), CAST(NULL AS Nullable(Int64)),
           min(if(timestamp_valid=1,event_epoch_ms,CAST(NULL AS Nullable(Int64)))),
           max(if(timestamp_valid=1,event_epoch_ms,CAST(NULL AS Nullable(Int64))))
    FROM q_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$')
),
bounds AS (
    SELECT min(b_lo) AS bound_b_lo, max(b_hi) AS bound_b_hi,
           min(q_lo) AS bound_q_lo, max(q_hi) AS bound_q_hi,
           least(bound_b_lo,bound_q_lo) AS global_lo,
           greatest(bound_b_hi,bound_q_hi) AS global_hi
    FROM bounds_by_log
),
events AS (
    SELECT session_id_hash, toUInt8(0) AS log_kind,
        if(timestamp_valid=1,event_epoch_ms,CAST(NULL AS Nullable(Int64))) AS valid_ms,
        toUInt64(ifNull(product_action_value='add',0)) AS is_add,
        toUInt64(ifNull(product_action_value='purchase',0)) AS is_purchase,
        toUInt64(0) AS x_cp,
        toUInt64(0) AS x_ce,
        toUInt64(0) AS x_cm,
        toUInt64(0) AS x_ci,
        toUInt64(0) AS x_rp,
        toUInt64(0) AS x_re,
        toUInt64(0) AS x_rm,
        toUInt64(0) AS x_ri,
        toUInt64(0) AS x_known_click,
        toUInt64(0) AS x_known_result,
        toUInt64(0) AS x_positive_click,
        toUInt64(0) AS x_entries,
        toUInt64(0) AS x_unique_entries,
        toUInt64(0) AS x_comparable,
        toUInt64(0) AS x_comparable_positive,
        toUInt64(0) AS x_outside_positive,
        toUInt64(0) AS x_bad_rows
    FROM b_source WHERE match(session_id_hash,'^[0-9a-fA-F]{64}$')
    UNION ALL
    SELECT session_id_hash, toUInt8(1) AS log_kind,
        if(timestamp_valid=1,event_epoch_ms,CAST(NULL AS Nullable(Int64))) AS valid_ms,
        toUInt64(0) AS is_add, toUInt64(0) AS is_purchase,
        toUInt64(ifNull(clicked_skus_status='present',0)) AS x_cp,
        toUInt64(ifNull(clicked_skus_status='explicit_empty',0)) AS x_ce,
        toUInt64(ifNull(clicked_skus_status='missing',0)) AS x_cm,
        toUInt64(ifNull(clicked_skus_status='invalid',0)) AS x_ci,
        toUInt64(ifNull(product_skus_status='present',0)) AS x_rp,
        toUInt64(ifNull(product_skus_status='explicit_empty',0)) AS x_re,
        toUInt64(ifNull(product_skus_status='missing',0)) AS x_rm,
        toUInt64(ifNull(product_skus_status='invalid',0)) AS x_ri,
        toUInt64(ifNull(kc,0)) AS x_known_click,
        toUInt64(ifNull(kr,0)) AS x_known_result,
        toUInt64(ifNull(kc AND click_entries>0,0)) AS x_positive_click,
        toUInt64(ifNull(if(kc,click_entries,0),0)) AS x_entries,
        toUInt64(ifNull(if(kc,unique_clicked_skus,0),0)) AS x_unique_entries,
        toUInt64(ifNull(kc AND kr,0)) AS x_comparable,
        toUInt64(ifNull(kc AND kr AND click_entries>0,0)) AS x_comparable_positive,
        toUInt64(ifNull(kc AND kr AND click_entries>0 AND has_click_outside_results=1,0)) AS x_outside_positive,
        toUInt64(ifNull(bad_row,0)) AS x_bad_rows
    FROM query_flags WHERE valid_id
),
session_groups AS (
    SELECT session_id_hash, countIf(log_kind=0) AS b_rows, countIf(log_kind=1) AS q_rows,
        sum(is_add) AS a_rows, sum(is_purchase) AS p_rows, countIf(isNull(valid_ms)) AS invalid_time_rows,
        min(if(log_kind=0,valid_ms,NULL)) AS b_first, max(if(log_kind=0,valid_ms,NULL)) AS b_last,
        min(if(log_kind=1,valid_ms,NULL)) AS q_first, max(if(log_kind=1,valid_ms,NULL)) AS q_last,
        sum(x_cp) AS sess_cp,
        sum(x_ce) AS sess_ce,
        sum(x_cm) AS sess_cm,
        sum(x_ci) AS sess_ci,
        sum(x_rp) AS sess_rp,
        sum(x_re) AS sess_re,
        sum(x_rm) AS sess_rm,
        sum(x_ri) AS sess_ri,
        sum(x_known_click) AS sess_known_click,
        sum(x_known_result) AS sess_known_result,
        sum(x_positive_click) AS sess_positive_click,
        sum(x_entries) AS sess_entries,
        sum(x_unique_entries) AS sess_unique_entries,
        sum(x_comparable) AS sess_comparable,
        sum(x_comparable_positive) AS sess_comparable_positive,
        sum(x_outside_positive) AS sess_outside_positive,
        sum(x_bad_rows) AS sess_bad_rows
    FROM events GROUP BY session_id_hash
),
sessions AS (
    SELECT * FROM session_groups
    UNION ALL
    SELECT '' AS session_id_hash, toUInt64(0) AS b_rows, toUInt64(0) AS q_rows,
        toUInt64(0) AS a_rows, toUInt64(0) AS p_rows, toUInt64(0) AS invalid_time_rows,
        CAST(NULL AS Nullable(Int64)) AS b_first, CAST(NULL AS Nullable(Int64)) AS b_last,
        CAST(NULL AS Nullable(Int64)) AS q_first, CAST(NULL AS Nullable(Int64)) AS q_last,
        toUInt64(0) AS sess_cp,
        toUInt64(0) AS sess_ce,
        toUInt64(0) AS sess_cm,
        toUInt64(0) AS sess_ci,
        toUInt64(0) AS sess_rp,
        toUInt64(0) AS sess_re,
        toUInt64(0) AS sess_rm,
        toUInt64(0) AS sess_ri,
        toUInt64(0) AS sess_known_click,
        toUInt64(0) AS sess_known_result,
        toUInt64(0) AS sess_positive_click,
        toUInt64(0) AS sess_entries,
        toUInt64(0) AS sess_unique_entries,
        toUInt64(0) AS sess_comparable,
        toUInt64(0) AS sess_comparable_positive,
        toUInt64(0) AS sess_outside_positive,
        toUInt64(0) AS sess_bad_rows
),
classified AS (
    SELECT *, multiIf(b_rows=0 OR q_rows=0,'outside_H',
        invalid_time_rows>0 OR isNull(b_last) OR isNull(q_last),'invalid_time',
        ifNull(b_last=q_last,0),'tie',ifNull(q_last>b_last,0),'terminal','nonterminal') AS time_class,
        least(b_first,q_first) AS session_first,
        greatest(b_last,q_last) AS session_last,
        arrayJoin([tuple('baseline',toInt64(0),toUInt8(0)),tuple('exclude_1h',toInt64(3600000),toUInt8(0)),
          tuple('exclude_24h',toInt64(86400000),toUInt8(0)),tuple('exclude_log_1h',toInt64(3600000),toUInt8(1)),
          tuple('exclude_log_24h',toInt64(86400000),toUInt8(1))]) AS scenario
    FROM sessions CROSS JOIN bounds
),
scenario_rows AS (
    SELECT *, tupleElement(scenario,1) AS p_scope, tupleElement(scenario,2) AS margin_ms,
        (b_rows+q_rows>0) AND NOT multiIf(margin_ms=0,0,
        tupleElement(scenario,3)=0,
        ifNull(session_first-global_lo<=margin_ms,0) OR ifNull(global_hi-session_last<=margin_ms,0),
        ifNull(b_first-bound_b_lo<=margin_ms,0) OR ifNull(bound_b_hi-b_last<=margin_ms,0)
          OR ifNull(q_first-bound_q_lo<=margin_ms,0) OR ifNull(bound_q_hi-q_last<=margin_ms,0)) AS keep_session
    FROM classified
),
totals AS (
    SELECT p_scope, countIf(keep_session) AS u,
           countIf(keep_session AND (b_rows > 0)) AS b,
           countIf(keep_session AND (q_rows > 0)) AS s,
           countIf(keep_session AND (b_rows > 0 AND q_rows > 0)) AS h,
           countIf(keep_session AND (b_rows > 0 AND q_rows = 0)) AS n,
           countIf(keep_session AND (b_rows = 0 AND q_rows > 0)) AS search_only,
           sumIf(b_rows, keep_session) AS browsing_total,
           sumIf(q_rows, keep_session) AS q,
           sumIf(a_rows, keep_session) AS add_total,
           sumIf(p_rows, keep_session) AS purchase_total,
           countIf(keep_session AND (b_rows > 0 AND a_rows > 0)) AS ba,
           countIf(keep_session AND (b_rows > 0 AND p_rows > 0)) AS bp,
           countIf(keep_session AND (b_rows > 0 AND q_rows > 0 AND p_rows > 0)) AS bp_h,
           countIf(keep_session AND (b_rows > 0 AND q_rows = 0 AND p_rows > 0)) AS bp_n,
           countIf(keep_session AND (time_class='terminal')) AS terminal,
           countIf(keep_session AND (time_class='nonterminal')) AS nonterminal,
           countIf(keep_session AND (time_class='tie')) AS ties,
           countIf(keep_session AND (time_class='invalid_time')) AS invalid_time,
           countIf(keep_session AND (time_class IN ('terminal','nonterminal'))) AS eligible,
        sumIf(sess_cp, keep_session) AS cp,
        sumIf(sess_ce, keep_session) AS ce,
        sumIf(sess_cm, keep_session) AS cm,
        sumIf(sess_ci, keep_session) AS ci,
        sumIf(sess_rp, keep_session) AS rp,
        sumIf(sess_re, keep_session) AS re,
        sumIf(sess_rm, keep_session) AS rm,
        sumIf(sess_ri, keep_session) AS ri,
        sumIf(sess_known_click, keep_session) AS known_click,
        sumIf(sess_known_result, keep_session) AS known_result,
        sumIf(sess_positive_click, keep_session) AS positive_click,
        sumIf(sess_entries, keep_session) AS entries,
        sumIf(sess_unique_entries, keep_session) AS unique_entries,
        sumIf(sess_comparable, keep_session) AS comparable,
        sumIf(sess_comparable_positive, keep_session) AS comparable_positive,
        sumIf(sess_outside_positive, keep_session) AS outside_positive,
        sumIf(sess_bad_rows, keep_session) AS bad_rows,
        sum(sess_bad_rows) AS all_bad_rows
    FROM scenario_rows GROUP BY p_scope
),
expanded AS (
    SELECT p_scope,bp_h,h,bp_n,n,all_bad_rows,
      arrayJoin([
        tuple('M01', toNullable(s), toNullable(u), 100.0*s/nullIf(u,0), 'percent'),
        tuple('M02', toNullable(q), toNullable(u), toFloat64(q)/nullIf(u,0), 'queries_per_session'),
        tuple('M03', toNullable(q), toNullable(s), toFloat64(q)/nullIf(s,0), 'queries_per_session'),
        tuple('M04', toNullable(ba), toNullable(b), 100.0*ba/nullIf(b,0), 'percent'),
        tuple('M05', toNullable(bp), toNullable(b), 100.0*bp/nullIf(b,0), 'percent'),
        tuple('M06', toNullable(bp_h), toNullable(h), 100.0*bp_h/nullIf(h,0), 'percent'),
        tuple('M07', toNullable(bp_n), toNullable(n), 100.0*bp_n/nullIf(n,0), 'percent'),
        tuple('M08', CAST(NULL AS Nullable(UInt64)), CAST(NULL AS Nullable(UInt64)),
              100.0*(toFloat64(bp_h)/nullIf(h,0)-toFloat64(bp_n)/nullIf(n,0)), 'percentage_points'),
        tuple('M11', toNullable(terminal),toNullable(eligible),100.0*terminal/nullIf(eligible,0),'percent'),
        tuple('D_H_TERMINAL',toNullable(terminal),CAST(NULL AS Nullable(UInt64)),toNullable(toFloat64(terminal)),'sessions'),
        tuple('D_H_NONTERMINAL',toNullable(nonterminal),CAST(NULL AS Nullable(UInt64)),toNullable(toFloat64(nonterminal)),'sessions'),
        tuple('D_H_TIE',toNullable(ties),CAST(NULL AS Nullable(UInt64)),toNullable(toFloat64(ties)),'sessions'),
        tuple('D_H_INVALID_TIME',toNullable(invalid_time),CAST(NULL AS Nullable(UInt64)),toNullable(toFloat64(invalid_time)),'sessions'),
        tuple('D_H_ELIGIBLE',toNullable(eligible),CAST(NULL AS Nullable(UInt64)),toNullable(toFloat64(eligible)),'sessions'),
        tuple('D_H_ELIGIBLE_COVERAGE',toNullable(eligible),toNullable(h),100.0*eligible/nullIf(h,0),'percent'),
        tuple('D_U', toNullable(u), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(u)), 'sessions'),
        tuple('D_B', toNullable(b), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(b)), 'sessions'),
        tuple('D_S', toNullable(s), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(s)), 'sessions'),
        tuple('D_H', toNullable(h), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(h)), 'sessions'),
        tuple('D_N', toNullable(n), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(n)), 'sessions'),
        tuple('D_SEARCH_ONLY', toNullable(search_only), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(search_only)), 'sessions'),
        tuple('D_Q', toNullable(q), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(q)), 'queries'),
        tuple('D_B_ROWS', toNullable(browsing_total), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(browsing_total)), 'rows'),
        tuple('D_BA', toNullable(ba), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(ba)), 'sessions'),
        tuple('D_BP', toNullable(bp), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(bp)), 'sessions'),
        tuple('D_ADD_ROWS', toNullable(add_total), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(add_total)), 'rows'),
        tuple('D_PURCHASE_ROWS', toNullable(purchase_total), CAST(NULL AS Nullable(UInt64)), toNullable(toFloat64(purchase_total)), 'rows'),
        tuple('D_ADOPTION_B', toNullable(h), toNullable(b), 100.0*h/nullIf(b,0), 'percent'),
        tuple('M09',toNullable(positive_click),toNullable(known_click),toFloat64(positive_click)*100.0/nullIf(toNullable(known_click),0),'percent'),
        tuple('M12',toNullable(entries),toNullable(known_click),toFloat64(entries)*1.0/nullIf(toNullable(known_click),0),'entries_per_query'),
        tuple('M18',toNullable(known_click),toNullable(q),toFloat64(known_click)*100.0/nullIf(toNullable(q),0),'percent'),
        tuple('M19',toNullable(unique_entries),toNullable(known_click),toFloat64(unique_entries)*1.0/nullIf(toNullable(known_click),0),'entries_per_query'),
        tuple('M20',toNullable(re),toNullable(known_result),toFloat64(re)*100.0/nullIf(toNullable(known_result),0),'percent'),
        tuple('M21',toNullable(known_result),toNullable(q),toFloat64(known_result)*100.0/nullIf(toNullable(q),0),'percent'),
        tuple('M22',toNullable(outside_positive),toNullable(comparable_positive),toFloat64(outside_positive)*100.0/nullIf(toNullable(comparable_positive),0),'percent'),
        tuple('D_BAD_ARRAY_ROWS',toNullable(bad_rows),CAST(NULL AS Nullable(UInt64)),toNullable(toFloat64(bad_rows)),'rows'),
        tuple('D_CLICK_PRESENT',toNullable(cp),toNullable(q),toFloat64(cp)*100.0/nullIf(toNullable(q),0),'percent'),
        tuple('D_CLICK_EXPLICIT_EMPTY',toNullable(ce),toNullable(q),toFloat64(ce)*100.0/nullIf(toNullable(q),0),'percent'),
        tuple('D_CLICK_MISSING',toNullable(cm),toNullable(q),toFloat64(cm)*100.0/nullIf(toNullable(q),0),'percent'),
        tuple('D_CLICK_INVALID',toNullable(ci),toNullable(q),toFloat64(ci)*100.0/nullIf(toNullable(q),0),'percent'),
        tuple('D_RESULT_PRESENT',toNullable(rp),toNullable(q),toFloat64(rp)*100.0/nullIf(toNullable(q),0),'percent'),
        tuple('D_RESULT_EXPLICIT_EMPTY',toNullable(re),toNullable(q),toFloat64(re)*100.0/nullIf(toNullable(q),0),'percent'),
        tuple('D_RESULT_MISSING',toNullable(rm),toNullable(q),toFloat64(rm)*100.0/nullIf(toNullable(q),0),'percent'),
        tuple('D_RESULT_INVALID',toNullable(ri),toNullable(q),toFloat64(ri)*100.0/nullIf(toNullable(q),0),'percent'),
        tuple('D_COMPARABLE_COVERAGE',toNullable(comparable),toNullable(q),toFloat64(comparable)*100.0/nullIf(toNullable(q),0),'percent'),
        tuple('D_COMPARABLE_CLICK_COVERAGE',toNullable(comparable_positive),toNullable(positive_click),toFloat64(comparable_positive)*100.0/nullIf(toNullable(positive_click),0),'percent'),
        tuple('D_CLICK_POSITIVE_LOWER',toNullable(positive_click),toNullable(q),toFloat64(positive_click)*100.0/nullIf(toNullable(q),0),'percent'),
        tuple('D_CLICK_POSITIVE_UPPER',toNullable(positive_click+cm+ci),toNullable(q),toFloat64(positive_click+cm+ci)*100.0/nullIf(toNullable(q),0),'percent'),
        tuple('D_RESULT_POSITIVE_LOWER',toNullable(rp),toNullable(q),toFloat64(rp)*100.0/nullIf(toNullable(q),0),'percent'),
        tuple('D_RESULT_POSITIVE_UPPER',toNullable(rp+rm+ri),toNullable(q),toFloat64(rp+rm+ri)*100.0/nullIf(toNullable(q),0),'percent')
      ]) AS item FROM totals
),
result_rows AS (
    SELECT tupleElement(item,1) AS record_id,
        if(startsWith(tupleElement(item,1),'M'),'metric','diagnostic') AS record_type,
        p_scope AS scope, 'full_snapshot_boundary_sensitivity' AS date_basis,
        CAST(NULL AS Nullable(Date)) AS period_start, CAST(NULL AS Nullable(Date)) AS period_end,
        tupleElement(item,2) AS numerator, tupleElement(item,3) AS denominator,
        tupleElement(item,4) AS value, tupleElement(item,5) AS unit, '1.0' AS methodology_version,
        if(tupleElement(item,1)='M08',toNullable(bp_h),NULL) AS m08_search_numerator,
        if(tupleElement(item,1)='M08',toNullable(h),NULL) AS m08_search_denominator,
        if(tupleElement(item,1)='M08',toNullable(bp_n),NULL) AS m08_nonsearch_numerator,
        if(tupleElement(item,1)='M08',toNullable(n),NULL) AS m08_nonsearch_denominator,
        all_bad_rows AS quality_bad_rows
    FROM expanded
)
/*__FINAL_SELECT__*/
SETTINGS max_threads=1, max_bytes_before_external_group_by=536870912,
    max_bytes_before_external_sort=536870912, least_greatest_legacy_null_behavior=0;
