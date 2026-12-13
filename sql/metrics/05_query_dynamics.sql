/* Stage 06.5: query timestamps; NULL period dates are unknown. */
WITH
q_source AS (
    /*__Q_SOURCE__*/
),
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
dated AS (
    SELECT *, fromUnixTimestamp64Milli(if(timestamp_valid=1,event_epoch_ms,CAST(NULL AS Nullable(Int64))),'UTC') AS cohort_ts
    FROM query_flags
),
periodized AS (
    SELECT *,
        tupleElement(period_key,1) AS p_scope,
        tupleElement(period_key,2) AS p_start
    FROM (
        SELECT *, arrayJoin([
            tuple('day', toDate32(cohort_ts)),
            tuple('week', toDate32(toMonday(cohort_ts)))
        ]) AS period_key
        FROM dated
    ) AS periods
),
totals AS (
    SELECT p_scope,p_start,
        countIf(valid_id) AS q,
        countIf(NOT valid_id) AS invalid_ids,
        countIf(bad_row) AS bad_rows,
        countIf(valid_id AND clicked_skus_status='present') AS cp,
        countIf(valid_id AND clicked_skus_status='explicit_empty') AS ce,
        countIf(valid_id AND clicked_skus_status='missing') AS cm,
        countIf(valid_id AND clicked_skus_status='invalid') AS ci,
        countIf(valid_id AND product_skus_status='present') AS rp,
        countIf(valid_id AND product_skus_status='explicit_empty') AS re,
        countIf(valid_id AND product_skus_status='missing') AS rm,
        countIf(valid_id AND product_skus_status='invalid') AS ri,
        countIf(valid_id AND kc) AS known_click,
        countIf(valid_id AND kr) AS known_result,
        countIf(valid_id AND kc AND click_entries>0) AS positive_click,
        sumIf(click_entries, valid_id AND kc) AS entries,
        sumIf(unique_clicked_skus, valid_id AND kc) AS unique_entries,
        countIf(valid_id AND kc AND kr) AS comparable,
        countIf(valid_id AND kc AND kr AND click_entries>0) AS comparable_positive,
        countIf(valid_id AND kc AND kr AND click_entries>0 AND has_click_outside_results=1) AS outside_positive
    FROM periodized
    GROUP BY p_scope,p_start
),
expanded AS (
    SELECT p_scope,p_start,bad_rows,
        arrayJoin([
            tuple('M09',positive_click,toNullable(known_click),'percent'),
            tuple('M12',entries,toNullable(known_click),'entries_per_query'),
            tuple('M18',known_click,toNullable(q),'percent'),
            tuple('M19',unique_entries,toNullable(known_click),'entries_per_query'),
            tuple('M20',re,toNullable(known_result),'percent'),
            tuple('M21',known_result,toNullable(q),'percent'),
            tuple('M22',outside_positive,toNullable(comparable_positive),'percent'),
            tuple('D_Q',q,CAST(NULL AS Nullable(UInt64)),'queries'),
            tuple('D_INVALID_SESSION_ID_ROWS',invalid_ids,CAST(NULL AS Nullable(UInt64)),'rows'),
            tuple('D_BAD_ARRAY_ROWS',bad_rows,CAST(NULL AS Nullable(UInt64)),'rows'),
            tuple('D_CLICK_PRESENT',cp,toNullable(q),'percent'),
            tuple('D_CLICK_EXPLICIT_EMPTY',ce,toNullable(q),'percent'),
            tuple('D_CLICK_MISSING',cm,toNullable(q),'percent'),
            tuple('D_CLICK_INVALID',ci,toNullable(q),'percent'),
            tuple('D_RESULT_PRESENT',rp,toNullable(q),'percent'),
            tuple('D_RESULT_EXPLICIT_EMPTY',re,toNullable(q),'percent'),
            tuple('D_RESULT_MISSING',rm,toNullable(q),'percent'),
            tuple('D_RESULT_INVALID',ri,toNullable(q),'percent'),
            tuple('D_COMPARABLE_COVERAGE',comparable,toNullable(q),'percent'),
            tuple('D_COMPARABLE_CLICK_COVERAGE',comparable_positive,toNullable(positive_click),'percent'),
            tuple('D_CLICK_POSITIVE_LOWER',positive_click,toNullable(q),'percent'),
            tuple('D_CLICK_POSITIVE_UPPER',positive_click+cm+ci,toNullable(q),'percent'),
            tuple('D_RESULT_POSITIVE_LOWER',rp,toNullable(q),'percent'),
            tuple('D_RESULT_POSITIVE_UPPER',rp+rm+ri,toNullable(q),'percent')
        ]) AS item
    FROM totals
),
result_rows AS (
    SELECT tupleElement(item,1) AS record_id,
        if(startsWith(tupleElement(item,1),'M'),'metric','diagnostic') AS record_type,
        p_scope AS scope,
        'query_timestamp' AS date_basis,
        p_start AS period_start,
        addDays(p_start,if(p_scope='day',1,7)) AS period_end,
        toNullable(tupleElement(item,2)) AS numerator,
        tupleElement(item,3) AS denominator,
        if(tupleElement(item,4) IN ('queries','rows'),toNullable(toFloat64(tupleElement(item,2))),
           toFloat64(tupleElement(item,2))*if(tupleElement(item,4)='percent',100.0,1.0)/nullIf(tupleElement(item,3),0)) AS value,
        tupleElement(item,4) AS unit,
        '1.0' AS methodology_version,
        CAST(NULL AS Nullable(UInt64)) AS m08_search_numerator,
        CAST(NULL AS Nullable(UInt64)) AS m08_search_denominator,
        CAST(NULL AS Nullable(UInt64)) AS m08_nonsearch_numerator,
        CAST(NULL AS Nullable(UInt64)) AS m08_nonsearch_denominator,
        bad_rows AS quality_bad_rows
    FROM expanded
)
/*__FINAL_SELECT__*/
SETTINGS enable_extended_results_for_datetime_functions=1, max_threads=1, max_bytes_before_external_group_by=536870912,
    max_bytes_before_external_sort=536870912;
