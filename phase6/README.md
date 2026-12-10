# Phase 6: Main experiment

**Run:** `run_main.py` on DeepGPU3 (`deepgpu3`, Ubuntu 24.04, Python 3.12.3), 28 workers at low
priority, 2026-11-27 15:06 to 2026-11-28 02:05 (658 min). Engine: the `dw-serve` binary copied
out of the `dw-serve:v1.2.0` image (sha256 `11662349…5d39`), run natively (`DW_SERVE_BIN`).
Source commit `a1a4498`; run list `units.json` (sha256 `d700aed5…761d`). Manifest:
`results/manifest-*.json`. **Before the run**, the server reproduced this PC's results exactly:
`check_engine.py` 95/95, and the full Phase 5 pilot (3,600 runs) row for row.

**Design (frozen in `units.json`):** 233 units × 4 generators (SEQ, CONC, AWARE, EXH), oracle
mode against Oracle A, one run per (unit, generator, seed) at B320 (results at B10-B320 from the
first-kill decision), fresh seeds from 100000:

| Units | Count | Seeds |
|---|---|---|
| Phase 3 concurrency-only mutants | 14 | 1,000 |
| Real fault RF05c | 1 | 1,000 |
| Sequential-detectable mutants (balanced over stratum × operator) | 160 | 200 |
| Negative controls (frozen reference policies) | 58 | 200 |

234,400 runs in total. Analysis: `analyze.py` → `analysis.txt`; triage: `triage_seq.py` →
`triage_seq.json`.

## Triage before the hypothesis tests

1. **Negative controls.** 57 of 58 reference policies gave **0 counterexamples** in all 4 × 200
   runs. REF-T02 gave 477 (SEQ 200, CONC 200, AWARE 77), always after 100+ decisions. Shrunk
   witness: user `o2` authenticated, then 21h later user `id51`, then 7h later a request for
   `o2`. Oracle A takes "the first authenticated user" within 24h of the *decision* (now `id51`);
   the T02 reference measures its nested 24h window from the *second authentication* (when `o2`
   was still recent). Both are encodings of the frozen reading "24h (conversation
   approximation)"; they part only when a "conversation" spans more than 24 hours. **Bin 2
   (approximation artifact), not a bin-1 false alarm.** T02 units are excluded from H2.
2. **SEQ kills on Phase 3 concurrency-only mutants.** Replaying each shrunk SEQ witness against
   the reference (`triage_seq.py`):

   | Unit | SEQ kills / 1,000 | Verdict |
   |---|---|---|
   | R21__WIN_P1_05 | 18 | real sequential witness (window edge + 1 s) |
   | T16__DROP_FILTER_10 / EFFECT_15 / PIN_17 | 21 / 45 / 58 | real sequential witnesses |
   | T02__WIN_M1_05 | 1,000 | the T02 24h-horizon artifact |
   | RF05c | 706 | sequential under the frozen R06 reading (see below) |

   So the Phase 3 label "concurrency-only" was bounded by its search (B80, 128 + 128 sequential
   seeds); **9 mutants** have no sequential witness in 1,000 SEQ seeds at B320.

**H2 sets:** the **pre-registered set** is the Phase 3 labels minus the T02 artifact (13
mutants); the **post-hoc confirmed set** (9 mutants) also drops the four with a sequential
witness. Because the post-hoc set is chosen with Phase 6's own SEQ data, it favours AWARE over
SEQ; it is reported as a sensitivity check only.

## H2: generator comparison on concurrency-only mutants

Mean kill probability (pre-registered set, 13 mutants):

| Generator | B10 | B20 | B40 | B80 | B160 | B320 |
|---|---|---|---|---|---|---|
| SEQ | 0.000 | 0.000 | 0.000 | 0.001 | 0.004 | 0.011 |
| CONC | 0.002 | 0.010 | 0.027 | 0.062 | 0.115 | 0.183 |
| **AWARE** | **0.018** | **0.044** | **0.083** | **0.150** | **0.242** | **0.355** |
| EXH | 0.001 | 0.001 | 0.009 | 0.013 | 0.015 | 0.024 |

Exact Wilcoxon signed-rank on per-mutant kill rates, AWARE vs each, Holm-corrected over the 3
comparisons (pre-registered set):

| Budget | vs SEQ | vs CONC | vs EXH |
|---|---|---|---|
| B40 | +0.083, p = 0.0015 | +0.057, **p = 0.018** | +0.074, p = 0.0015 |
| B80 | +0.149, p = 0.002 | +0.088, p = 0.071 | +0.137, p = 0.0007 |
| B320 | +0.344, p = 0.016 | +0.171, p = 0.065 | +0.331, p = 0.0007 |

Per mutant (1,000 paired seeds, exact McNemar), AWARE beats CONC on 8 of 13 mutants; CONC
beats AWARE on T11__REQ_RESP_04 (0.70 vs 0.30) and on the three T16 mutants (all rare, at most
0.06 at B320).
Time to first violation: AWARE finds a violation sooner than CONC with median A12 = 0.59
(SEQ 0.65, EXH 0.65).

**Reading:** H2 is **supported against SEQ and EXH** at every budget, and **partly supported
against CONC**: AWARE kills concurrency-only mutants about twice as often, significantly at B40,
but not at B80 or B320 after correction (p ≈ 0.07). The test across mutants has only 13 units;
more concurrency-only faults (Phase 7) are what would raise its power, not more seeds.

## Other results

- **Sequential-detectable mutants (160):** SEQ 0.79, CONC 0.79, AWARE 0.74, EXH 0.35 at B320.
  AWARE is much weaker on DROP_ERR (0.06 vs 0.83) and PIN (0.40 vs 0.81), because it
  concentrates on one key and keeps governed calls in flight; it is much stronger on window
  mutants (WIN_M1 0.58 vs 0.18, WIN_P1 0.87 vs 0.20), because it aims time steps at window
  edges. The generators are complementary.
- **EXH is weak at equal budget** (0.35 on sequential, 0.02 on concurrency-only at B320): running
  all 90 orders of each 3-call set spends the budget on very few call sets.
- **RF05c** (1,000 seeds): AWARE 1.000 at B160, CONC 0.63, SEQ 0.71, EXH 0.14 at B320. Its 706
  SEQ kills have **two causes** (direction replay, below; corrected 2026-12-10, the first version
  of this note gave only the first):
  1. **R06 reading defect (200 kills; RF05c allows, Oracle A denies).** The reading counts
     approvals and payouts in a sliding 1h window, so after approval → payout → fresh approval, a
     second payout is refused once the first approval leaves the window while its payout has
     not. The English rule allows it, as RF05c does: the oracle is wrong here. **Decision
     (2026-11-29): the frozen R06 reading is kept** (readings are pre-registered; amending one
     after seeing results would be tuning); these kills are reported as reading artifacts, and
     the defect as a finding: a pre-registered reading can itself be valid but wrong (two counts
     that leave a sliding window independently), and no validator catches it.
  2. **Accumulated approvals (506 kills; RF05c denies, Oracle A allows).** Witness: two
     approvals of the claim, one payout, then a second payout. The frozen reading (each approval
     allows one payout) allows it; RF05c's `since` keeps only the latest approval, so it
     refuses. This is the same reading difference as RF02c in Phase 3 (a sequential false block
     by the frozen reading, not a race).

  So RF05c is **sequential-detectable** under the frozen R06 reading; its Phase 3
  "concurrency-only" label came from a 10-seed, B40 search. Its concurrency defect (two payouts
  in flight on one approval: AWARE's kills, 998 of 1,000 unsafe allows) is still real.
- **Budget matters:** concurrency-only kill rates rise steadily to B320 and 64-99% of runs are
  still censored there; B80 (Phase 5) understated every generator.
- Never killed by any generator at B320 among the 160 sequential mutants: 1
  (T07-ext__WIN_M1_23).

## Kill direction (replay, 2026-12-10)

The rows store only the first-kill decision, so `replay_direction.py` replayed all 98,020 killed
runs (same unit, generator, seed, budget) on DeepGPU3 and recorded the verdicts at the first
counterexample: **unsafe allow** = policy ALLOW, Oracle A DENY; **false block** = policy DENY,
Oracle A ALLOW. All 98,020 replays killed at the recorded decision. Full table:
`direction.txt`; per run: `results/direction/` (not in git, like `results/`).

| Group | Generator | Kills | Unsafe allow | False block |
|---|---|---|---|---|
| Pre-registered concurrency-only (13) | AWARE | 4,609 | 2,790 (61%) | 1,819 |
| | CONC | 2,383 | 1,739 (73%) | 644 |
| RF05c | AWARE | 1,000 | 998 | 2 |
| | SEQ | 706 | 200 (R06 window defect) | 506 (accumulated approvals) |
| Sequential BOUND mutants | all | 8,705 | 0 | 8,705 |
| Sequential DROP_ERR | all | 5,302 | 0 | 5,302 |
| Sequential DROP_FILTER | all | 7,374 | 7,374 | 0 |
| REF-T02 (artifact) | all | 477 | 477 | 0 |

Per concurrency-only mutant the direction is fixed by the mutation: the R06/R09 WIN_M1 mutants
(shorter window) give only unsafe allows; R06__WIN_P1_07 and R21__WIN_P1_05 (longer window) give
only false blocks; the REQ_RESP mutants (counting on the response instead of the request) give
both: mostly unsafe allows on T11 and T14 (66-86% with AWARE and CONC), the classic double use
while a call is in flight, but only 34-48% on R27. **61% (AWARE) to 73% (CONC) of the
concurrency-only kills are unsafe allows**, the safety-relevant direction; the rest are
availability failures (false blocks).

## Not measured in this run
- A second engine (plan item); Oracle B (MonPoly) was validated in Phase 2 only.
