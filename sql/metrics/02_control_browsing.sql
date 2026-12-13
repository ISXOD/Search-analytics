/* Independent browsing-side control: aggregate browsing only, then classify
   sessions by exact membership in the search ID set. No session-layer JOIN. */
SELECT
    count() AS b,
    countIf(in_search = 1) AS h,
    countIf(in_search = 0) AS n,
    countIf(a_rows > 0) AS ba,
    countIf(p_rows > 0) AS bp,
    countIf(p_rows > 0 AND in_search = 1) AS bp_h,
    countIf(p_rows > 0 AND in_search = 0) AS bp_n,
    sum(b_rows) AS browsing_total,
    sum(a_rows) AS add_total,
    sum(p_rows) AS purchase_total
FROM
(
    SELECT
        session_id_hash,
        b_rows,
        a_rows,
        p_rows,
        session_id_hash IN (
            SELECT session_id_hash
            FROM analytics.stg_search
            WHERE match(session_id_hash, '^[0-9a-fA-F]{64}$')
        ) AS in_search
    FROM
    (
        SELECT session_id_hash,
               count() AS b_rows,
               countIf(product_action_value = 'add') AS a_rows,
               countIf(product_action_value = 'purchase') AS p_rows
        FROM analytics.stg_browsing
        WHERE match(session_id_hash, '^[0-9a-fA-F]{64}$')
        GROUP BY session_id_hash
    ) AS browsing_groups
) AS classified
SETTINGS max_threads = 1,
         max_bytes_before_external_group_by = 536870912,
         max_bytes_before_external_sort = 536870912,
         max_bytes_in_set = 268435456,
         set_overflow_mode = 'throw';
