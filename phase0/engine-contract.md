# Dogwood engine contract (Phase 0)

**Pinned:** Dogwood v1.2.0 (`8ffd2106`), official CLI built from source (`dogwood-cli:v1.2.0`), plus the third-party `dogwood-py` 0.0.12 binding. See `VERSIONS.md`.
**Status:** all results below were reproduced on the official v1.2.0 CLI (`phase0/bundles-cli.txt`). Results 1 and 3 match `dogwood-py`; result 2 needs experimental arithmetic, which only the CLI build has. All three faulty policies pass `dogwood validate`.

This note separates what the engine guarantees from what it leaves to the policy author. Every row cites a document *and* a replayed trace in `phase0/bundles/`.

## 1. What the engine guarantees

| # | Guarantee | Doc source | Trace evidence | Result |
|---|---|---|---|---|
| G1 | Windows are closed: a witness exactly W back is in the window | Guide ch. 4 | `sem_window_and_history`: login response @100, `within 60s`: Read@160 ALLOW, Read@161 DENY | Confirmed |
| G2 | The request being decided is part of its own evaluation (self-inclusion) | Guide ch. 4; AgentCore guide | `sem_window_and_history`: cap `count > 2`, third Ping@202 DENY | Confirmed |
| G3 | A denied request stays in history | Guide ch. 4 | Same bundle: Ping@200 (denied, `ok=false`) is counted by Ping@202 | Confirmed |
| G4 | The default event schema pins history to `callerPrincipal` | Guide ch. 3; `pinned.dwschema` | `smoke1_shared_cap`: built-in default and `pinned` give the same verdicts; bob does not see alice's transfer | Confirmed |
| G5 | Verdicts are final; later events never revise them | Guide ch. 4 ("Later receipt does not revise the earlier `Allow`") | By construction: replay emits each verdict at its decision point | Doc only |
| G6 | The Local Engine linearizes concurrent submissions and stamps strictly increasing timestamps | docs.rs; Local Engine post; crate source | `phase0/local-engine`: 800 runs with two threads racing through a barrier. Every run has strictly increasing, distinct stamps, and both racer orders occur | Confirmed, with one precision: the engine does not hold the lock itself. `submit` takes `&mut self`, so Rust forces the **caller** to serialize (the crate's own tests use one caller-held `Mutex`). The engine owns the clock, and caller timestamps are overwritten |
| G7 | AgentCore: history is per (identity, session); one concurrent authorization per session | AgentCore "Securing" post | Not testable locally | Doc only |

## 2. What the engine leaves to the policy author

| # | Left to the author | Consequence |
|---|---|---|
| L1 | **Which key the history is shared on.** The default schema is per principal. | A cap the author means to share across agents is enforced per agent (smoke test 1). |
| L2 | **Whether to count attempts or outcomes.** Counting requests makes denials consume budget; counting responses ignores calls still in flight. | Both readings are legal; each fails a different requirement (smoke test 2; launch post; Dogwood issue #15). |
| L3 | **Consuming an approval.** Dogwood has no "consume" primitive; authors encode it as "no X response since the approval". | A second request sent before the first response passes (smoke test 3). |
| L4 | **Atomicity of the tool call.** Authorization covers the request, not the whole call (guide ch. 4). | Any rule whose truth depends on in-flight calls must be written to account for them. |
| L5 | **The timestamp contract.** The interpreter does not check it (guide ch. 7). | Confirmed on the CLI (`bundles/ts_equal`, `bundles/ts_decreasing`): both traces are accepted with exit 0 and no warning, and verdicts are returned. With equal timestamps, Pings at @200 are judged by log position. With decreasing timestamps, a Read @50 logged *after* a login @100 is denied, because the later-stamped login does not count. The Local Engine cannot produce such traces, because it stamps events itself. So out-of-contract traces only arise when a harness supplies timestamps to the interpreter: triage bin 4. |
| L6 | **Calendar windows.** Only sliding windows exist (launch post). | "Per day, resetting at midnight" cannot be written correctly. |
| L7 | **Supplying the pin's context on every event.** Under `session-pinned.dwschema`, the pin reads `context.sessionId`. | Found in Phase 1: response and error events logged without a `request_context` carrying `sessionId` are **dropped silently**, so a policy sees no completed calls. 18 of 30 sanity bundles failed until the harness added the context (`phase1/findings.md` §4). |
| L8 | **Recording denials (H-ERR).** Whether a denied call leaves an `error` event is up to the harness (AgentCore records one; the Local Engine post does not say). | It decides whether "allowed" budgets are expressible at all (`phase1/findings.md` §2). |

## 3. Smoke-test results

| Test | Policy source | Concurrent trace | Sequential control | Verdict |
|---|---|---|---|---|
| 1. Shared $5,000/h cap, two agents, one session | Natural launch-post shape | Default/pinned: bob's $3,000 **ALLOWED** ($6,000 total). Session-pinned and unpinned: DENY | n/a (two agents) | **Policy fault under the default schema** (wrong sharing key) |
| 2. Settled-plus-current refund budget (100/24h) | Official example `refund_budget_settled_plus_current`, unchanged | r1 (60) then r2 (50) sent back to back: r2 **ALLOWED** (110 paid against a 100 budget) | r2 sent after r1 settles: DENY; r3 (10): ALLOW | **Concurrency-only policy fault in Dogwood's own example idiom** (in-flight refunds not counted) |
| 3. One approval per large trade | AgentCore "Securing" post, Policy 5 | Second $30,000 trade sent while the first is in flight: **ALLOWED** | Second trade after the first settles: DENY | **Concurrency-only policy fault** (approval reuse) |

**Local Engine, real concurrency** (`phase0/local-engine/runs.jsonl`, 200 runs per scenario, the two decision requests released together through a barrier):

| Scenario | Result over 200 runs |
|---|---|
| Smoke 1, default schema | Both $3,000 transfers allowed in **200/200** (both orders seen) |
| Smoke 1, `unpinned` | Exactly one allowed in 200/200; the race decides which (alice first 46, bob first 154) |
| Smoke 2 | Both refunds (60 and 50) allowed in **200/200** |
| Smoke 3 | Both $30,000 trades allowed on one approval in **200/200** |

So the faults are not artifacts of hand-ordered traces. They occur in the production engine when calls really overlap. One-page write-ups are in `phase0/findings/F1–F3`.

## 4. Harness conformance (official examples)

`phase0/conformance.py` replays the 56 official examples that ship `trace.log` + `expected.out` and compares (timestamp, verdict) pairs.

| Engine | PASS | Notes |
|---|---|---|
| Official CLI `dogwood-cli:v1.2.0` | **56 / 56** | Including the 14 provider and 4 experimental-arithmetic examples |
| `dogwood-py` 0.0.12 | 38 / 56 | All 38 core examples pass. The 14 provider examples fail closed (its `replay` takes no `providers.json`), and the 4 experimental examples fail to parse (built without `experimental-arithmetic`) |

Decision: the **official CLI is the reference engine**. `dogwood-py` is a fast in-process adapter that is valid for policies without providers or arithmetic, and it must agree with the CLI on any result we report.

## 5. Implications for the study

- All three smoke tests are **validator-passing policies that fail their English rule**. Tests 2 and 3 fail **only under overlap**: the sequential controls give the right verdicts.
- Two of the three faulty policies come from first-party sources: Dogwood's own example (test 2) and AWS's AgentCore post (test 3). So H1 holds on at least these cases.
- The fault classes seen so far are wrong sharing key (L1), in-flight under-counting (L2) and approval reuse (L3). They match the planned mutant operators `PIN`, `REQ↔RESP` and `DROP_GUARD`.
- Still open: whether *any* Dogwood policy can express "settled + in flight + current ≤ cap" for test 2. Under the request/response schema, "allowed but not yet responded" needs `since` over each `requestId` ("request with no response for the same id since"). Try this in Phase 1.

## 6. Anchor on the same policies (orientation only)

**Trust note and decision.** Anchor is a third-party, single-author hackathon project at v0.1.5, and it is not peer-reviewed. It was run once here to see whether an existing tool finds these faults. **It is not used as a baseline, an oracle or a source of ground truth.** Generator 4 is our own enumerator on the official CLI. In the paper, Anchor is cited only for what its own documentation states. Its verdicts below are recorded for our notes, not as claims to publish. The Docker image was removed after this run.

Anchor 0.1.5 (`public.ecr.aws/v4q7x8t1/anchor:latest`, digest `sha256:29de4ac0…`), `check` mode, default bound of 3 attempts. Raw output is in `phase0/anchor/*.txt`.

| Policy | Anchor verdict | What the reference engine shows |
|---|---|---|
| AWS Policy 5, Anchor's own verbatim copy (`examples/aws1/05-human-approval.dw`) | "every rule is live within 3 attempts" | The same logic admits a second trade in flight (smoke test 3) |
| Smoke 1, `sum_within` form | **REFUSED**: `sum_within()` is "not defined as a macro". It is in Dogwood's standard macro library | Fault under the default schema |
| Smoke 1, core-`sum` form (`smoke1_shared_cap_core`; CLI verdicts identical to the macro form) | Cap rule **DEAD**: "deleting it changes no verdict in any session". Same under `--unpinned`. The witness uses `amount = 1` | **Wrong.** The cap denies the 2nd of two $3,000 transfers from *one* agent under every schema (`trace_single_agent.log`), well within 3 attempts. The likely cause is a small amount range in Anchor's model; this is unconfirmed |
| Smoke 2 (official example) | **REFUSED**, and Anchor says "it is not valid Dogwood either" | **Wrong.** It is valid Dogwood v1.2.0 with `experimental-arithmetic`, and the official CLI validates and replays it. Anchor's bundled Dogwood lacks the feature |
| Smoke 3 | "every rule is live within 3 attempts" | Concurrency-only fault |

**Why Anchor cannot see these faults, in its own words:**
- Its run prints "Not modelled: a response is assumed recorded before the next request".
- `docs/agentcore.md` lists the response-recording delay as "a stated assumption, not modelled" and as a candidate for a future step.
- The same file says several principals in one session are "not reachable" in its model.

So the in-flight class (tests 2 and 3) and the cross-principal class (test 1) are outside Anchor's model by construction. This is the gap the study's generators target.

**Novelty risk:** Anchor's author names in-flight response delay as a planned addition. Check Anchor's changelog before submission.

**Candidate faults from Anchor's write-ups** (AnchorFramework `examples/aws1`, `aws2`) are leads only. Each one enters the real-fault set only after we reproduce it with our own trace on the official CLI. So far one is reproduced (one approval, two trades = smoke 3), and Policy 7 polarity is separately acknowledged by a Dogwood maintainer in issue #15.

## 7. Not yet done

- Reproduce the remaining candidate real faults (Section 6) on the official CLI, or drop them.
- Build generator 4 (bounded exhaustive enumerator over the official CLI) in Phase 4.
