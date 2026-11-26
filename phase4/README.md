# Phase 4: Generators and harness ("dogtooth")

## Engine: `dw-serve` (`engine/`)

The pinned Dogwood v1.2.0 crates (`dogwood-ops`, `dogwood-language` with
`experimental-arithmetic`) driven one trace line at a time over JSON lines:
`load`, `validate` (same check as `dogwood validate`), `reset`, `event`. Built in Docker
(`engine/Dockerfile`, image `dw-serve:v1.2.0`). Python client: `engine_client.py`.

- Agrees with reference verdicts on **95 / 95**: all 58 frozen bundles and the 37 official
  examples without providers or custom macros (`check_engine.py`).
- An error-driven deny (e.g. a nonconforming event) is reported as `DENY_ERROR`, never as a
  policy verdict.

## Harness (`harness.py`)

A run builds one trace move by move: start a call (request) or complete a pending call. The
engine decides each request when it is fed; under H-ERR the call later completes with a
response if allowed and an error if denied. Budget = number of requests fed to the engine.

- **oracle mode**: the engine vs Oracle A on every governed request.
- **lockstep mode**: two engines (a mutant and its reference) on the same moves; the first
  verdict difference shows they are not equivalent.

Every event is rendered as a trace line in the Phase 1 bundle format, so any counterexample can
be replayed with the official CLI.

## Generators (`generators.py`)

| Name | Scheduling | Targeting |
|---|---|---|
| SEQ | each call completes before the next starts | none |
| CONC | uniform choice among all enabled moves | none |
| AWARE | biased: second same-key governed call while one is in flight; prerequisites completed fast, governed calls kept in flight | window-edge time steps (W-1, W, W+1), amounts at and around the caps, one concentrated key |
| EXH | every linearization of small call sets (k = 3, 90 orders each) | call sets drawn with AWARE's values |

All share the value distribution (small per-trace key pools, threshold-near integers, decimals
around 2.0, outputs that often echo inputs).

`SEQ_AWARE` (AWARE's targeting, never overlapping) is used only to classify mutants in
Phase 3; it is not one of the four study generators.

**Deviation from the plan:** AWARE is a hand-written biased generator rather than
Hypothesis's `RuleBasedStateMachine`, so that every generator spends exactly the same budget.

## Shrinking (`shrink.py`)

Delta debugging over calls: replay recorded calls with their timestamps, remove one call at a
time while a disagreement remains (outcomes re-decided by the engine), then merge agents.
Result is 1-minimal. Reports calls, events, agents and calls in flight at the disagreement.

Shrunk witnesses for the Phase 0 faults against the frozen readings:

| Fault | Minimal witness |
|---|---|
| F1 (R15 reading, default pin) | 2 transfers by 2 agents |
| F2 (R18 reading) | 2 calls, **no overlap**: a refund requested at @300 completes 24h later; a new refund at @86701 disagrees, because the reading counts a refund from its request time and the published policy from its completion time |
| F3 (R07 reading) | 1 call: a trade of exactly $25,000 (threshold mismatch) |
| RF05c (R06 reading; see `../phase3/README.md`) | 3 calls, **1 in flight**: an approval completes, then two disbursements for the same claim, the second requested before the first completes |

## Smoke checks (`smoke.py`)

Negative controls (reference policies vs Oracle A, all generators) and the Phase 0 faulty
policies; output in `smoke.txt`.
