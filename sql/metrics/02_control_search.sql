/* Independent search-side control, no browsing joins. */
SELECT count() AS q, uniqExact(session_id_hash) AS s
FROM analytics.stg_search
WHERE match(session_id_hash, '^[0-9a-fA-F]{64}$')
SETTINGS max_threads = 1;
