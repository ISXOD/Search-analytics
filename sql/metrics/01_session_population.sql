/*
Search Analytics | Stage 06.1
Session-level population built from analytics.stg_browsing and analytics.stg_search.

Grain: exactly one row per valid session_id_hash in B UNION S.
No date filter is applied: the population is defined on the full observed snapshot.

Preconditions:
1) Stage-04 DQ and staging verification have passed.
2) Technical keys (source_file_version, source_row_number) are unique in each fact.
3) Staging columns match docs/data_dictionary.md and docs/metrics_spec.md.

Important:
- Invalid session IDs are excluded from the analytical population, not silently repaired.
- Repeated payload rows are preserved. COUNT() counts source records; it does not deduplicate payload.
- Do not join raw/staging browsing rows directly to search rows by session_id_hash.
*/

/* 1. Reusable intermediate view: one row per session. */
CREATE OR REPLACE VIEW analytics.int_session_population AS
WITH
    b_sessions AS
    (
        SELECT
            session_id_hash,
            count() AS browsing_rows,
            toUInt8(1) AS has_browsing
        FROM analytics.stg_browsing
        WHERE match(session_id_hash, '^[0-9a-fA-F]{64}$')
        GROUP BY session_id_hash
    ),
    q_sessions AS
    (
        SELECT
            session_id_hash,
            count() AS search_queries,
            toUInt8(1) AS has_search
        FROM analytics.stg_search
        WHERE match(session_id_hash, '^[0-9a-fA-F]{64}$')
        GROUP BY session_id_hash
    ),
    all_sessions AS
    (
        SELECT session_id_hash FROM b_sessions
        UNION DISTINCT
        SELECT session_id_hash FROM q_sessions
    )
SELECT
    u.session_id_hash AS session_id_hash,
    ifNull(b.has_browsing, toUInt8(0)) AS has_browsing,
    ifNull(q.has_search, toUInt8(0)) AS has_search,
    ifNull(b.browsing_rows, toUInt64(0)) AS browsing_rows,
    ifNull(q.search_queries, toUInt64(0)) AS search_queries
FROM all_sessions AS u
LEFT JOIN b_sessions AS b
    ON u.session_id_hash = b.session_id_hash
LEFT JOIN q_sessions AS q
    ON u.session_id_hash = q.session_id_hash;


/* 2. Population summary. Expected invariant: U = B + S - H. */
SELECT
    count() AS union_sessions,
    countIf(has_browsing = 1) AS browsing_sessions,
    countIf(has_search = 1) AS search_sessions,
    countIf(has_browsing = 1 AND has_search = 1) AS both_sessions,
    countIf(has_browsing = 1 AND has_search = 0) AS browsing_only_sessions,
    countIf(has_browsing = 0 AND has_search = 1) AS search_only_sessions,
    sum(browsing_rows) AS total_browsing_rows,
    sum(search_queries) AS total_search_queries,
    countIf(has_browsing = 0 AND has_search = 0) AS impossible_state_sessions,
    count() = uniqExact(session_id_hash) AS unique_session_id_check,
    count() =
        countIf(has_browsing = 1)
        + countIf(has_search = 1)
        - countIf(has_browsing = 1 AND has_search = 1)
        AS set_identity_check
FROM analytics.int_session_population;


/* 3. Reconciliation: session-level sums must preserve every valid-ID source row. */
SELECT
    *,
    valid_source_rows = rows_in_session_population AS reconciliation_pass
FROM
(
    SELECT
        'browsing' AS source,
        countIf(match(session_id_hash, '^[0-9a-fA-F]{64}$')) AS valid_source_rows,
        (SELECT sum(browsing_rows) FROM analytics.int_session_population) AS rows_in_session_population
    FROM analytics.stg_browsing

    UNION ALL

    SELECT
        'search' AS source,
        countIf(match(session_id_hash, '^[0-9a-fA-F]{64}$')) AS valid_source_rows,
        (SELECT sum(search_queries) FROM analytics.int_session_population) AS rows_in_session_population
    FROM analytics.stg_search
)
ORDER BY source;

