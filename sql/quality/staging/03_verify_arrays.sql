SELECT product_skus_status AS result_status, clicked_skus_status AS click_status,
       count() AS n_rows, sum(length(product_skus)) AS result_occurrences,
       sum(length(clicked_skus)) AS click_occurrences,
       countIf(repeated_result_skus) AS queries_with_repeated_results,
       countIf(repeated_clicked_skus) AS queries_with_repeated_clicks
FROM analytics.stg_search
GROUP BY product_skus_status, clicked_skus_status;
