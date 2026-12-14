# Stage 09.2b | Exact-law compressed bootstrap and worker benchmark

Protocol 0.1, KPI methodology 1.0. Pinned 092a `statistics_092a_20261214T030049Z_60fa31fb`, pinned 091b via its manifest. Run from repository root:

```powershell
.\.venv\Scripts\python.exe .\scripts\run_statistics_092b.py --approve-production
```

Without flag: synthetic only. Selftest before local production; requires Python 3.13 stdlib (uses `random.Random.binomialvariate`, available since 3.12). Windows spawn and `if __name__ == '__main__'`; no database calls, no third-party packages. Send only console statuses/timings/run directory. No real metrics, counts of patterns, files or hashes in chat.

## Algorithm and scope

Verify pinned 092a PASS, output hashes, anchored 091b plan/manifest/metadata and relevant code/protocol. Re-read compact contributions once, independently reconcile every marginal diagnostic and ordinal against 092a, and project the fixed comparison into sparse vectors of n/d per focal and peer. Prefer selected M28 (median reference), otherwise first selected comparison (pooled reference). If no candidates, use a deterministic artificial six-component workload for benchmark; do not make a new candidate. For pooled, aggregate peers inside each session. For median, preserve each peer separately. Discard only clusters with no denominator for *any* of the comparison's components (union G per protocol). Store distinct complete sparse vectors with exact frequency, no original IDs. Check projected n/d against frozen marginal totals. This is full population compression, not deduplication of actual sessions. Guard max 300k distinct vectors / 3m nonzero triplets, >=2 GiB available RAM when measurable and >=6 logical CPUs. If exceeded, STOP and revise implementation, not population.

For frequencies f_i and G=sum f_i, draw weights W ~ Multinomial(G; f_i/G). Sequential conditional binomials W_i ~ Binomial(remaining draws, f_i / remaining frequency), with final weight equal to remaining draws. This is distributionally equivalent to G independent draws from original session ordinals with replacement (up to ordinary floating PRNG probability arithmetic); no Gaussian/Poisson approximation to the weights. One draw uses the same W for all components. Integer weighted sums, exact Fraction rates, median peer rates recomputed, zero required d => undefined, retain central peer positions and ties. No naive independent query resampling. Seed for draw i is `(91001 << 64) + i`; production may use second base seed 91002 per protocol. Results deterministic across workers within same Python version. Do not equate exact-law bootstrap with exact CI coverage for median ties or real log population. Production inference will still need guards, full draw count, second seed, uncertainty diagnostics and post-selection caveats.

## Benchmark

Same fixed scenario, same canonical pattern order, 256 draws, batch size 8, 1/2/4/6 worker processes (including one-worker spawn baseline). If >20k full-population distinct patterns, select 20k full contributing cluster ordinals without replacement from expanded pattern frequencies with seed 92002 solely for speed benchmark; no partial sessions or selection by gap. Full patterns are retained separately; no inference on benchmark sample. 256 is not the protocol's 1999 pilot or 9999 final draws; no CI/p-value computed. For each configuration, measure wall including cold spawn and pool shutdown, sum of worker task CPU and parent CPU separately, throughput and relative speedup. Worker task CPU excludes startup/import/initializer CPU. Peak RAM not measured; available host RAM checked before projection. Report progress ~5 seconds during long benchmark waits and ~10 seconds during compact stream. Wall guard 240s per configuration, STOP on resource mismatch. One timing per configuration, not repeated performance study; choose fastest observed for this workload, not universal optimum. Windows spawn startup and synthetic fallback can distort extrapolation. 09.3 may use different workload/worker count with documented reason. No claim about end-to-end speedup vs earlier stages.

## Tests

Enumerate all 4^4 ordered synthetic session draws, compare exact multinomial mass by statistic to brute-force expanded sessions (including undefined). Check actual sampler frequency sanity, overlapping memberships, pooled projection, median ties, zero denominator, compact reconciliation, bounded sampling determinism, mismatched diagnostics rejection, 1/2 spawn result equality to direct draws. Production benchmark compares all 256 results exactly across all four configurations, not only summaries. PASS is computational validation, not a significance result.

## Outputs (private, ignored data/metrics/statistics_092b_*)

- `bootstrap_patterns.json`: schema_version, plan_sha256, comparison (record_id, segment_type, entry_index, rule, component_ids in focal-first order), width, patterns `[[[[projected_index,n,d],...],frequency],...]`, full_population=true. Pooled projection width=2 (0=focal,1=pooled peer); median indexes correspond to component_ids. Empty patterns and comparison=null if no selected candidate. Contains real derived data, do not publish. No benchmark subsample in this artifact.
- `benchmark.json`: benchmark kind, sample flag, counts, resources, timings and recommended workers, no CI/p-values. Contains private counts.
- `source_metadata.tsv`, `manifest.json`: exact anchored input/output hashes and PASS after checks. No live DB fingerprint, no deferred sensitivity validation. Failed run must not be used. Do not overwrite upstream files.

Next 09.3: pooled delta across whole eligible pooled family and selected median full-population bootstrap when guards allow; Holm with full frozen family and NULL p for unavailable comparisons. Keep untested/insufficient distinct from non-significant. Reuse 092b patterns only for matching comparison after hashes and exact reconciliation. Do not reuse benchmark draw results as inference.
