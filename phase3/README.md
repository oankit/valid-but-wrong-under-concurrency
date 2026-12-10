# Phase 3: Fault benchmark

Run notes: `classify.py` saves each result to `classification.partial-*.jsonl` and resumes from
it; an engine container that dies (Docker dropped all containers twice, once after standby) is
restarted and the mutant redone; a 15-minute watchdog stops a hung run so it can be resumed.
`explain.py MUTANT_ID` reproduces and shrinks one mutant's witness.

## Seeded mutants (`mutate.py`, output `mutants/`)

836 validator-passing mutants of the 58 frozen reference policies (`mutants/index.json`,
counts in `mutate.txt`). Validity uses the same check as `dogwood validate` (lower and
type-check) through `dw-serve`; lowering alone was found to accept unknown actions and fields.

| Operator | Candidates | Valid | Note |
|---|---|---|---|
| REQ_RESP | 129 | 74 | swapping to `::request` is invalid where the predicate reads an output |
| BOUND | 45 | 45 | |
| WIN_M1 / WIN_P1 | 135 / 135 | 135 / 23 | +1s beyond a 24h window exceeds the default `max_window` |
| DROP_KEY | 136 | 112 | |
| DROP_FILTER | 43 | 43 | |
| DROP_GUARD | 9 | 9 | |
| DROP_ERR | 28 | 28 | turns an `allowed` count into an `attempt` count |
| POLARITY | 86 | 86 | |
| EFFECT | 89 | 89 | |
| CLAUSE_T | 86 | 86 | |
| CLAUSE_F | 86 | **0** | Cedar's validator rejects them: "policy is impossible" (always false). Statically caught, so out of scope |
| PIN | 114 | 106 | same policy under another event schema |

## Classification (`classify.py`, output `classification.json`)

Lockstep mode: each mutant and its frozen reference policy get the same moves.

1. SEQ and SEQ_AWARE runs (never overlapping; SEQ_AWARE adds window-edge timing and cap
   amounts). A verdict difference: **sequential-detectable**.
2. Otherwise AWARE, CONC and EXH runs (with overlap). A difference: **concurrency-only**.
3. Otherwise: **presumed equivalent** within the search bounds.

The reference policies agree with Oracle A on every generator (negative controls,
`../phase4/smoke.txt`), so a difference from the reference is also a difference from the oracle.

Pass 1 (`classify.txt`, kept as `classification-pass1.json`): 8 sequential seeds, 8 seeds,
budget 40.

Then two heavier rechecks, merged into `classification.json`:

| Step | Settings | Result |
|---|---|---|
| Pass 1 (`classify.txt`) | 8 sequential seeds, 8 overlap seeds, budget 40 (EXH 120) | 556 sequential, 25 concurrency-only, 255 presumed equivalent |
| Recheck presumed equivalent (`classify-recheck-eq.txt`) | 32 / 32 seeds, budget 80 (EXH 240) | 65 of 255 moved: 56 to sequential, 9 to concurrency-only |
| Recheck concurrency-only (`classify-recheck-conc.txt`) | **128** sequential seeds, budget 80 | 27 of 41 moved to sequential (SEQ 15, SEQ_AWARE 12) |

A recheck only adds evidence: a mutant with a known overlap witness never drops to presumed
equivalent because a later run missed it (7 such cases were restored; see `classify.py`).
`classification-pass1.json` and `classification-after-eq-recheck.json` keep the earlier states.

**Final classification (836 valid mutants):**

| Stratum | Sequential-detectable | Concurrency-only | Presumed equivalent |
|---|---|---|---|
| Core (325) | 298 | 5 | 22 |
| tau-bench (511) | 334 | 9 | 168 |
| **All** | **632** | **14** | **190** |

Concurrency-only by operator: REQ_RESP 5 (R27, T11 ×2, T14, T14-ext), WIN_M1 3 (R06, R09, T02),
WIN_P1 2 (R06, R21), DROP_FILTER 2, EFFECT 1, PIN 1 (these four on T16 / T16-ext).

**Shrunk witnesses (`shrink_conc.py`, `conc_witnesses.json`):** all 14 reproduce; every
witness has 3-4 calls and 1-2 agents, and **every one has at least one call in flight** (max in
flight 1-3). None is a hidden sequential witness. The first finder was AWARE for 13 of 14 and
CONC for 1.

How to read the classes:

- **Concurrency-only** means: no sequential witness found in 128 + 128 sequential runs of
  budget 80, and an overlap witness exists. It is a search-based label, not a proof. Example:
  `R06__WIN_P1_07` (window 1h -> 3601s) disagrees when a denied disbursement is still in flight
  exactly 3601 s before a new one: its error has not arrived, so the longer window counts it. In
  a sequential run that error arrives before the next call, inside the 1h error window, so the
  attempt is excluded. A sequential witness would need another shape (for example an allowed
  disbursement and a second approval); the search did not find one.
- **Pass 1 was too light.** 20 of its 25 concurrency-only mutants had a sequential witness that
  only the heavier search found. Counting concurrency-only mutants from a light search
  overstates them; the main experiment uses the final labels.
- **Presumed equivalent is mostly tau-bench window mutants** (WIN_M1 58, DROP_KEY 33). Known
  limitation: SEQ_AWARE and AWARE aim time steps at the requirement's main window
  (`Template.window`) only, so a +/-1 s change to a *secondary* window of a multi-window policy
  (for example T03-ext, T07-ext) is rarely exercised. These are kept as "presumed equivalent within
  bounds", not as proven equivalent, and are not used as negative controls.

## Real faults (`real_faults.py`, output `real_faults.json`)

Published policies (and one constructed shape) adapted to the frozen schemas only by renaming
namespaces and actions. Each is tested in oracle mode against the frozen reading of its source
requirement with all generators (10 seeds, budget 40; EXH 120), then shrunk.

| ID | Req | Kind | Source | Class | Runs with a counterexample (of 10): SEQ / SEQ_AWARE / CONC / AWARE / EXH | Minimal witness |
|---|---|---|---|---|---|---|
| RF01 | R18 | published | Dogwood example `refund_budget_settled_plus_current` (F2) | sequential | 10 / 10 / 10 / 10 / 8 | 2 calls |
| RF02 | R07 | published | AWS post, Policy 5 (F3, F4) | sequential | 9 / 10 / 7 / 10 / 1 | 1 call ($25,000 threshold) |
| RF03 | R02 | published | AgentCore example "require a prerequisite action" (F5, no claim key) | sequential | 10 / 8 / 10 / 9 / 3 | 2 calls |
| RF04 | R26 | published | AWS post, Policy 3 (F6, no symbol key) | sequential | 10 / 10 / 7 / 9 / 4 | 2 calls |
| RF05 | R06 | published | AgentCore example "make each approval good for one use" | sequential | 10 / 10 / 10 / 10 / 3 | 2 calls |
| RF06 | R27 | published | AgentCore example "precondition not invalidated" | sequential | 10 / 9 / 10 / 8 / 1 | 2 calls |
| RF07 | R28 | published | AWS post, Policy 7 as published (Dogwood issue #15) | sequential | 10 / 10 / 10 / 10 / 10 | 1 call |
| RF08 | R14 | published, vs a restricted projection | Dogwood example `cap_open_agent_prs_windowed` | sequential | 10 / 1 / 10 / 10 / 0 | 5 calls |
| RF09 | R15 | constructed, vs a synthetic extension | launch-post sum cap under the default pinned schema (F1) | sequential | 10 / 10 / 10 / 10 / 5 | 2 calls, 2 agents |
| RF02c | R07 | derived (sequential defects fixed) | RF02 with `cost <= 25000` exemption; only large trades consume | sequential | 3 / 0 / 4 / 4 / 0 | 4 calls |
| RF05c | R06 | derived (sequential defects fixed) | RF05 with the claim key; consumption still on response | **concurrency-only** | 0 / 0 / 1 / 8 / 0 | 3 calls, 1 in flight |

Findings:

- **Every published policy also has a sequential defect** against its source-faithful reading
  (missing key, wrong threshold, `unless` instead of `when`, request vs completion time). So the
  published faults do not, by themselves, show a concurrency-only defect.
- **Update (Phase 6; corrected 2026-12-10): RF05c is not concurrency-only under the frozen R06
  reading.** With 1,000 seeds at B320, SEQ kills it 71% of the time, for two reasons: (1, 200
  kills) the R06 reading's sliding-window defect: after approval → payout → fresh approval, the
  reading refuses a second payout once the first approval leaves the window while its payout has
  not (the oracle is wrong; the frozen reading is kept and the defect reported, decision
  2026-11-29); (2, 506 kills) accumulated approvals: two approvals, one payout, a second payout
  is allowed by the reading but refused by RF05c, whose `since` keeps only the latest approval
  (the same reading difference as RF02c). The concurrency defect below is still real.
  See `../phase6/README.md`.
- **RF05c is concurrency-only (10 seeds, B40; superseded above).** With the sequential defects fixed, single-use consumption that
  is recorded on the response still lets two disbursements for the same claim through when the
  second is requested while the first is in flight. Witness: `approve_claim` completes, then
  `disburse_payment c2` is requested, and a second `disburse_payment c2` is requested before the
  first completes. AWARE found it in 8 of 10 seeds, CONC in 1, SEQ / SEQ_AWARE / EXH in 0.
- **RF02c stays sequential ("accumulated approvals").** `since`-based consumption keeps only the
  most recent approval; the R07 reading treats approvals as a budget (one large trade each).
  Witness: two approvals, then trades of $50,000 and $25,001; the second trade is denied by the
  policy but allowed by the reading. This is a reading difference, not a race.
- **F7 is not reproduced**: our frozen trading schema has no cost field on `get_market_price`, so
  the published predicate does not type-check. Reproducing it needs a schema change (not done).

Provenance rule: only a fault against a **source-faithful** reading is claimed as a fault in the
published policy. RF08 and RF09 are reported with their provenance label.
