# Phase 5: Pilot

`pilot.py` runs every generator on 30 mutants in **oracle mode** (engine with the mutant vs
Oracle A, governed requests only), 30 seeds each, one run per (mutant, generator, seed) at the
largest budget. Because every generator makes the same moves before the budget is reached, the
first-kill decision count gives the result at every smaller budget too (EXH: counted at total
requests spent, so it never gets more than the budget). `analyze.py` (plain Python, exact
tests) writes `pilot-analysis.txt`. Raw rows: `pilot.csv`. Run log: `pilot.txt`.

Mutants: all 14 concurrency-only mutants (Phase 3 final labels) plus 16 sequential-detectable
mutants sampled round-robin across operators. 0 engine error-denies in all 3,600 runs.

## Results

Mean kill probability over mutants (runs with a counterexample):

| Class | Generator | B10 | B20 | B40 | B80 |
|---|---|---|---|---|---|
| concurrency-only (14) | SEQ | 0.00 | 0.00 | 0.00 | 0.00 |
| | CONC | 0.01 | 0.02 | 0.05 | 0.08 |
| | **AWARE** | **0.03** | **0.05** | **0.09** | **0.15** |
| | EXH | 0.00 | 0.00 | 0.01 | 0.01 |
| sequential-detectable (16) | SEQ | 0.45 | 0.53 | 0.60 | 0.67 |
| | CONC | 0.43 | 0.52 | 0.59 | 0.65 |
| | AWARE | 0.42 | 0.50 | 0.56 | 0.60 |
| | EXH | 0.29 | 0.29 | 0.33 | 0.34 |

Paired across the 14 concurrency-only mutants at B80 (exact Wilcoxon signed-rank on per-mutant
kill rates): AWARE > SEQ p = 0.002, AWARE > EXH p = 0.002, AWARE > CONC p = 0.023 (mean
differences +0.15, +0.13, +0.07). At B40 the AWARE-vs-CONC difference is not significant
(p = 0.063). Per-mutant McNemar tests with 30 seeds are mostly underpowered (1-3 of 14 mutants).

## What the pilot shows

1. **The H2 signal is there, but small and slow.** AWARE kills concurrency-only mutants about
   twice as often as CONC, and SEQ never kills them (as the labels require). Kill rates still
   rise roughly linearly at B80 and 85-99% of runs are censored, so **B80 is too small**.
2. **Four concurrency-only mutants were never killed** (T16 / T16-ext: DROP_FILTER ×2, EFFECT,
   PIN). Their Phase 3 witnesses do disagree with Oracle A on a governed request, and the
   reference agrees with the oracle there (checked by replay), so they are real but rare under
   these seeds. One sequential mutant (R05__WIN_P1_05) is also never killed.
3. **EXH is weak at equal budget.** Running all 90 orders of a 3-call set spends 270 requests
   per set, so it tries very few call sets. It is strong only when a tiny set suffices.
4. **AWARE's bias has a cost on some sequential faults.** It concentrates on one key, so faults
   that need two different keys (R24 DROP_GUARD 0.30 vs SEQ 0.70; T11 DROP_KEY 0.03 vs 0.93;
   T17-ext DROP_ERR 0.27 vs 1.00) are found less often. This is a real trade-off to report,
   not a bug.
5. **Variance.** Across mutants the spread is large (sd 0.18 for AWARE on concurrency-only at
   B80), so the unit of analysis must be the mutant (clustered by requirement), as planned.

## Proposed main experiment (Phase 6) — needs approval

Seeds per mutant to detect the pilot's AWARE gap with power 0.8 (one-sided, alpha 0.05):
median 69 (vs SEQ / EXH) and 150 (vs CONC) at B80, up to about 430 for the hardest mutants;
the gaps should widen at larger budgets.

| Item | Proposal | Reason |
|---|---|---|
| Budgets | 10, 20, 40, 80, 160, **320** (one run at 320 gives all) | B80 censors 85%+ of concurrency-only runs |
| Concurrency-only mutants | all 14, **1,000 seeds** per generator | matches the plan's "1,000+ seeds"; covers the 430-seed worst case |
| Sequential-detectable mutants | 160, stratified by operator and stratum, 200 seeds | H1/H2 context and the key-concentration trade-off; all 632 would cost about 4× more |
| Real fault | RF05c, 1,000 seeds | H3 (one concurrency-only real fault until Phase 7) |
| Negative controls | 58 reference policies, 200 seeds, B320 | false-alarm rate (must be 0) |
| Seeds | fresh range (100,000+), not reused from Phases 3-5 | no tuning on test seeds |

Estimated compute (measured: about 135 decisions/s per worker at B320, 300/s at B80, because
Oracle A re-evaluates the whole trace on each request; 4 workers):

| Part | Runs | Hours |
|---|---|---|
| Concurrency-only, 14 × 4 × 1,000 at B320 | 56,000 | ~9 |
| RF05c, 4 × 1,000 | 4,000 | ~0.7 |
| Sequential-detectable, 160 × 4 × 200 (most stop early) | 128,000 | ~4.5 |
| Negative controls, 58 × 4 × 200 at B320 | 46,400 | ~7.5 |
| **Total** | | **~22** |

A cheaper option: negative controls at 50 seeds and sequential at 100 seeds, **~14 hours**.
An incremental Oracle A (evaluate only the new request) could cut this by perhaps 2-4×; not
done yet. The run will be checkpointed and resumable like `classify.py`. The pilot itself
(3,600 runs at B80) took 3.5 minutes.
