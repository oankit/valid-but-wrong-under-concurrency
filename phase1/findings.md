# Phase 1 findings so far (draft)

All results are on the official Dogwood v1.2.0 CLI unless stated.

## 1. A third reading is needed: "allowed"

The plan's "attempt or outcome?" question has two answers, and both are wrong for budgets under overlap:
- **attempt** (count requests): denied calls use up the budget, causing false blocks. AWS accepts this "by design".
- **outcome** (count responses): calls still in flight are missed, causing unsafe allows (F2, F3).

The reading a budget usually means is **allowed**: permitted calls, whether in flight or completed. The draft uses it for R06–R09, R14 and R18–R20.

## 2. "Allowed" is expressible, if the harness records denials

Probes `probes/p1_allowed_budget` and `probes/p2_allowed_single_use` count requests that have no `error` event for the same `requestId`:

```dogwood
(sum a for (a: Long), (r: String). where (
    formerly within 24h (X::request{ input.amount: a, requestId: r })
    && !(formerly within 24h (X::error{ requestId: r }))
)) <= cap
```

Both validate with no warnings and give the oracle's verdicts:
- **p1 (fix for F2):** a 50 refund while 60 is in flight is denied. After the denial, the error event releases the budget, so a later 10 is allowed.
- **p2 (fix for F3):** a second large trade while the first is in flight is denied. Small trades do not use the approval.

**Condition (assumption H-ERR):** the harness must record an `error` event for every denied or failed call. AgentCore does this. The Local Engine post only says a denied call has no response, so an open-source harness has to choose to do it. Without H-ERR, the best a policy can do is count attempts, which is safe but gives false blocks. So the F2 open question has an answer: **a linearization-robust budget exists, and it depends on a deployment contract, not only on the policy text.**

**Status after review round 1:** H-ERR is accepted only *provisionally*, as an explicit experimental harness contract (full text in `requirements.json`, `assumptions.H-ERR`). It is not a Dogwood or AgentCore guarantee. Its limits:
- Dogwood records the request before authorization; nothing in Dogwood forces a matching error event.
- The `error` kind does not separate a policy denial from a tool failure.
- A tool that failed after a real side effect would wrongly free budget under `request - error`.

We do not claim that `request - error` equals "permitted actions" in general. Phase 4 must inject missing, delayed, duplicated and failed outcomes and report how each policy behaves.

## 3. F4 (new): in AWS Policy 5, a small trade uses up the approval

The published "one approval per trade" policy treats the approval as used when *any* `execute_trade` response appears, including trades under $25,000.

| Trace (sequential) | AWS Policy 5 | Oracle |
|---|---|---|
| approve, small $1,000 trade completes, then a $30,000 trade | **DENY** | ALLOW |

This is a **false block with no overlap at all** (bundle `probes/p3_small_trade_consumes`). The p2 policy gives ALLOW. It joins F3 (unsafe allow under overlap) and the off-by-one at $25,000 as faults in the same published policy.

## 4. Harness rule: session pins silently drop events without the session context

Under `session-pinned.dwschema`, the pin reads `context.sessionId`. A response or error event logged without a `request_context` carrying `sessionId` is **dropped with no error**. The first sanity run failed 18 of 30 bundles this way. After adding the context to history events, 30 of 30 agree. A harness that forgets this gets a policy that silently ignores all completed calls. Recorded in the engine contract as L7.

## 5. Candidate faults found while reading the sources (not yet reproduced)

| ID | Source | Candidate | Class | Overlap? |
|---|---|---|---|---|
| F5 | AgentCore examples, "Require a prerequisite action" | Intent says "after someone looked up **its** status"; the policy has no claimId key, so a lookup of any claim counts | DROP_KEY | No |
| F6 | AgentCore "Securing" post, Policy 3 | "Market prices must be retrieved" before a trade; the policy accepts a fresh price for **any** security | DROP_KEY | No |
| F7 | AgentCore "Securing" post, Policy 4 | "Total trade value" cap sums `get_market_price` requests, not trades | wrong event | No |
| A1 | AgentCore examples, combined policy | Intent "fewer than three filings"; policy `n <= 3` (current included) allows a 3rd | boundary ambiguity (bin 2) | No |
| A2 | Dogwood launch post, distinct recipients | The post's own trace denies a repeat payment to an earlier recipient after a refused 4th recipient, because the refused attempt still counts | attempt-vs-allowed ambiguity (bin 2) | No |

These go into Phase 3 only after we reproduce each one with our own trace.

## 6. Review round 1 (applied in draft-2)

| Change | Requirements |
|---|---|
| Keys added or tightened | R05 (portfolio), R06 (claim), R08 (change + idempotency key), R09 (claim + approval ID), R27 (claim on both approval and review) |
| Boundaries settled | R04 ($500 exempt), R07 ($25,000 exempt), R13 (3rd filing refused, literal reading) |
| Counts changed to `allowed` | R21, R22 (a denied transfer does not add its recipient) |
| Scope narrowed to the window | R14 (24h horizon; reviews must match opened PRs), R20 (rolling 24h, not lifetime) |
| Wording clarified | R10, R15, R16 (attempted budget; denials consume), R18, R19 (reserved or authorized amounts), R30 (denied *or failed*) |
| Kept as their own cases | R13-src (4th refused), R17-alt (exactly 3,000.00 allowed), R21-src (attempt, as published); R07's published policy stays a known-fault case (F3, F4, threshold) |
| Marked | R29 as a negative-control scenario (no concurrency fault expected); R23 verified for distinct principals and payout-ID matching in the sanity trace |
| Dataset | `rule_group` added; R21 and R22 share group G21 (controlled sharing variants, not independent samples) |

After the changes: all 33 policies validate, and all 33 sequential sanity bundles agree with their oracles. This shows consistency between each policy and its written reading on those traces, not correctness against the source author's intent.

## 7. tau-bench stratum (Phase 1b, draft-1)

17 requirements from the tau2-bench airline (5), retail (6) and telecom (6) policies, pinned at `c06b07dd` (tau-bench v1 at `59a200c6` for wording). All 17 validate, and all 17 sequential sanity bundles agree with their oracles (`requirements-tau.md`, `sanity-tau-cli.txt`). Eight rule types were left out with reasons: static checks, database state, or no governing event.

Points that matter for the study:
1. **tau forbids the agent's own overlap.** tau2 says "only make one tool call at a time". So in this stratum, overlap comes only from more than one actor: the agent and the customer in telecom (dual control), or several agents in one session (our extension).
2. **Telecom is a natural two-principal case.** The agent sends the payment request, and the customer pays. Under the default per-principal schema, the customer never sees the agent's request, so a valid payment is **denied** (T15 replayed with `pinned.dwschema`: ALLOW expected, DENY observed). This mirrors F1: a wrong sharing key gives an unsafe allow there and a false block here.
3. **Confirmation needs an event.** tau's "explicit user confirmation (yes)" is a chat turn, not a tool call. It is modeled as a `confirm` event by the Customer through a trusted channel (assumption H-CONF).
4. **Wording drift between versions.** tau-bench v1 says exchange or modify tools "can only be called once"; tau2 says "once per order". Kept as alternative readings of T04.
5. **Partial expressibility.** T09 (cancel within 24h of booking) can only see bookings made in the session's history. T17 (2 GB per month) needs `max_window = 30d` and is a sliding approximation, because calendar months are not expressible.

## 8. tau review round 1 (applied in tau draft-2)

Every requirement now has a **provenance** label, and results are reported separately by label: source-faithful, restricted projection, synthetic extension, static control. Strengthened readings are kept as separate `-ext` variants, so that an intentional change to a rule is never counted as a fault in the original.

| Change | Requirements |
|---|---|
| Source-faithful versions written as the source says; strengthened versions kept as `-ext` | T03 / T03-ext (reusable vs single-use confirmation, bound by `confirmation_id`), T05 / T05-ext (lock after completion vs after allowance), T07 / T07-ext (cancellation included in -ext), T14 / T14-ext (outcome vs allowed) |
| Source corrected | T08 (a customer-provided user id, not a profile lookup; lookup kept as T08-ext), T12 (technical support only; broader rule kept as T12-ext), T17 (static `0 < gb_amount <= 2.0` on the original decimal field; cumulative 30-day cap kept as T17-ext) |
| Keys tightened | T02 (pinned to the FIRST authenticated user; a second authentication does not switch), T10 (reservation + user), T11 (most recent authoritative total, lookup required), T13 (bill + customer), T15 (payment request id + customer + bill, derived from the environment), T16 (most recent complete snapshot; line ownership) |
| Labeled restricted projection | T06, T09, T10, T11, T16 |
| Synthetic freshness value kept only as a variant | T16-ext (30m) |
| Adapters documented (original vs derived vs synthetic) | confirm, provide_user_id, details, confirmation_id, certificate reservation_id, split lookups, overdue snapshot, payment ids, mb |

**Verified in the pinned tau2 code:** `send_payment_request` itself refuses when "a bill is already awaiting payment", and the customer's `make_payment()` takes no argument and pays the one waiting request. So Phase 4 must test T14's policy verdict on its own, not end-to-end. The payment ids in T15 must come from the environment, not from the agent.

After the changes: all 25 tau policies validate and all 25 tau sanity bundles agree. The core set was rebuilt and its 33 bundles still agree.

**Core-set provenance:** tags are now PROPOSED for the 30 core requirements: 25 source-faithful, 2 restricted projections (R14, R20), 3 synthetic extensions (R05, R15, R22). Author confirmation needed.

## 9. Not done yet

- Author confirmation of the core-set provenance tags.
- Second reviewer for the readings.
- Freeze in two steps: (1) English rules, readings and alternatives; (2) reference policies.
