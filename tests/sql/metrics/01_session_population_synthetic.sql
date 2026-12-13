/*
Synthetic contract test for Stage 06.1.
The aliases S1...S12 are artificial and are not production identifiers.
SHA256(alias) converts them to deterministic HEX64 values so the production
identifier guard can be exercised without touching real Coveo data.

Expected:
U=12, B=11, S=10, H=9, B-only=2, S-only=1,
browsing rows=18, search rows=15.
*/

/* 1. Detail: exactly one row per synthetic session. */
WITH
    b_source AS
    (
        SELECT
            session_alias,
            lower(hex(SHA256(session_alias))) AS session_id_hash
        FROM
        (
            SELECT arrayJoin([
                'S1', 'S1', 'S1', 'S1',
                'S2', 'S2',
                'S3',
                'S4',
                'S5',
                'S6', 'S6',
                'S7', 'S7',
                'S8', 'S8',
                'S10',
                'S11',
                'S12'
            ]) AS session_alias
        )
    ),
    q_source AS
    (
        SELECT
            session_alias,
            lower(hex(SHA256(session_alias))) AS session_id_hash
        FROM
        (
            SELECT arrayJoin([
                'S1', 'S1',
                'S2',
                'S3',
                'S4', 'S4',
                'S5', 'S5',
                'S6',
                'S8', 'S8',
                'S9', 'S9',
                'S11',
                'S12'
            ]) AS session_alias
        )
    ),
    b_sessions AS
    (
        SELECT
            session_id_hash,
            any(session_alias) AS session_alias,
            count() AS browsing_rows,
            toUInt8(1) AS has_browsing
        FROM b_source
        WHERE match(session_id_hash, '^[0-9a-fA-F]{64}$')
        GROUP BY session_id_hash
    ),
    q_sessions AS
    (
        SELECT
            session_id_hash,
            any(session_alias) AS session_alias,
            count() AS search_queries,
            toUInt8(1) AS has_search
        FROM q_source
        WHERE match(session_id_hash, '^[0-9a-fA-F]{64}$')
        GROUP BY session_id_hash
    ),
    all_sessions AS
    (
        SELECT session_id_hash, session_alias FROM b_sessions
        UNION DISTINCT
        SELECT session_id_hash, session_alias FROM q_sessions
    ),
    session_population AS
    (
        SELECT
            u.session_alias AS session_alias,
            u.session_id_hash AS session_id_hash,
            ifNull(b.has_browsing, toUInt8(0)) AS has_browsing,
            ifNull(q.has_search, toUInt8(0)) AS has_search,
            ifNull(b.browsing_rows, toUInt64(0)) AS browsing_rows,
            ifNull(q.search_queries, toUInt64(0)) AS search_queries
        FROM all_sessions AS u
        LEFT JOIN b_sessions AS b
            ON u.session_id_hash = b.session_id_hash
        LEFT JOIN q_sessions AS q
            ON u.session_id_hash = q.session_id_hash
    )
SELECT
    session_alias,
    has_browsing,
    has_search,
    browsing_rows,
    search_queries
FROM session_population
ORDER BY session_alias;


/* 2. Aggregate contract: compare these values with the expected fixture. */
WITH
    b_source AS
    (
        SELECT
            session_alias,
            lower(hex(SHA256(session_alias))) AS session_id_hash
        FROM
        (
            SELECT arrayJoin([
                'S1', 'S1', 'S1', 'S1',
                'S2', 'S2',
                'S3',
                'S4',
                'S5',
                'S6', 'S6',
                'S7', 'S7',
                'S8', 'S8',
                'S10',
                'S11',
                'S12'
            ]) AS session_alias
        )
    ),
    q_source AS
    (
        SELECT
            session_alias,
            lower(hex(SHA256(session_alias))) AS session_id_hash
        FROM
        (
            SELECT arrayJoin([
                'S1', 'S1',
                'S2',
                'S3',
                'S4', 'S4',
                'S5', 'S5',
                'S6',
                'S8', 'S8',
                'S9', 'S9',
                'S11',
                'S12'
            ]) AS session_alias
        )
    ),
    b_sessions AS
    (
        SELECT
            session_id_hash,
            count() AS browsing_rows,
            toUInt8(1) AS has_browsing
        FROM b_source
        GROUP BY session_id_hash
    ),
    q_sessions AS
    (
        SELECT
            session_id_hash,
            count() AS search_queries,
            toUInt8(1) AS has_search
        FROM q_source
        GROUP BY session_id_hash
    ),
    all_sessions AS
    (
        SELECT session_id_hash FROM b_sessions
        UNION DISTINCT
        SELECT session_id_hash FROM q_sessions
    ),
    session_population AS
    (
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
            ON u.session_id_hash = q.session_id_hash
    ),
    summary AS
    (
        SELECT
            count() AS union_sessions,
            countIf(has_browsing = 1) AS browsing_sessions,
            countIf(has_search = 1) AS search_sessions,
            countIf(has_browsing = 1 AND has_search = 1) AS both_sessions,
            countIf(has_browsing = 1 AND has_search = 0) AS browsing_only_sessions,
            countIf(has_browsing = 0 AND has_search = 1) AS search_only_sessions,
            sum(browsing_rows) AS total_browsing_rows,
            sum(search_queries) AS total_search_queries
        FROM session_population
    )
SELECT
    *,
    union_sessions = 12 AS check_union_sessions,
    browsing_sessions = 11 AS check_browsing_sessions,
    search_sessions = 10 AS check_search_sessions,
    both_sessions = 9 AS check_both_sessions,
    browsing_only_sessions = 2 AS check_browsing_only_sessions,
    search_only_sessions = 1 AS check_search_only_sessions,
    total_browsing_rows = 18 AS check_browsing_rows,
    total_search_queries = 15 AS check_search_queries,
    (
        union_sessions = 12
        AND browsing_sessions = 11
        AND search_sessions = 10
        AND both_sessions = 9
        AND browsing_only_sessions = 2
        AND search_only_sessions = 1
        AND total_browsing_rows = 18
        AND total_search_queries = 15
    ) AS all_checks_pass
FROM summary;

