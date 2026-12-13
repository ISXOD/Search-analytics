/* Independent profile: group by ID validity and both list statuses.
   No reuse of the main query's CTEs or outside-result flag for counting.
   Output is local only. */
SELECT
    toUInt8(match(session_id_hash, '^[0-9a-fA-F]{64}$')) AS valid_id,
    clicked_skus_status AS click_status,
    product_skus_status AS result_status,
    count() AS query_rows,
    countIf(notEmpty(clicked_skus)) AS click_nonempty,
    countIf(notEmpty(product_skus)) AS result_nonempty,
    sum(length(clicked_skus)) AS click_entries,
    sum(arrayUniq(clicked_skus)) AS unique_click_entries,
    countIf(arrayUniq(clicked_skus) > length(arrayIntersect(clicked_skus, product_skus))) AS outside_rows,
    countIf(lists_comparable = 1) AS comparable_true,
    countIf(lists_comparable = 0) AS comparable_false,
    countIf(isNull(has_click_outside_results)) AS outside_flag_null,
    countIf(has_click_outside_results = 1) AS outside_flag_true,
    countIf(has_click_outside_results = 0) AS outside_flag_false,
    countIf(ifNull(has_click_outside_results = toUInt8(arrayUniq(clicked_skus) > length(arrayIntersect(clicked_skus, product_skus))), 0)) AS outside_flag_matches
FROM analytics.stg_search
GROUP BY valid_id, click_status, result_status
ORDER BY valid_id, click_status, result_status
SETTINGS max_threads=1, max_bytes_before_external_group_by=536870912, max_bytes_before_external_sort=536870912;
