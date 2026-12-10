SELECT count() AS comparable_queries, countIf(has_click_outside_results) AS queries_with_outside,
       sum(length(outside_result_skus)) AS outside_occurrences,
       sum(length(arrayDistinct(outside_result_skus))) AS outside_distinct_per_query,
       sum(length(clicked_skus)) AS all_comparable_click_occurrences
FROM analytics.stg_search WHERE lists_comparable;
