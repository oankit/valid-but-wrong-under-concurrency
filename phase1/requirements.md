# Phase 1 requirements (DRAFT, not frozen)

_FROZEN (step 1, 2026-11-23): English rules, readings, alternatives, source variants and provenance. Reference policies are frozen separately (step 2). Any later change is an amendment logged in phase1/FREEZE.md._

Source of truth: `requirements.json`. Reference policies: `policies/Rxx.dw`. Sequential sanity bundles: `bundles/Rxx/` and source variants `bundles/Rxx-src`, `bundles/R17-alt` (see `sanity-cli.txt`).

**What the sanity check shows, and what it does not.** Every bundle agrees with its oracle on the official v1.2.0 CLI. That shows the reference policy and the written reading agree *on those sequential traces*. It does not show that the reading matches the source author's intent, and it says nothing about overlap. The independent oracle review (Phase 2) and concurrent generation (Phase 4) remain necessary.

## Reading values

| Reading | Value | Meaning |
|---|---|---|
| counts | `attempt` | every request event counts, including denied and failed ones |
| counts | `outcome` | only completed calls count (response events) |
| counts | `allowed` | permitted calls count, whether in flight or completed; denied and failed calls do not. Expressed as request minus error under harness contract H-ERR |
| counts | `denied` | denied or failed calls (error events); Dogwood's error kind does not distinguish the two |
| counts | `n/a` | the rule does not count or match a prior call of the governed kind |
| sharing | `per agent` | history is the requesting principal's own (Dogwood default pin on callerPrincipal) |
| sharing | `per session` | history is shared by all modeled agents in the same logical harness session (session-pinned schema). In authenticated AgentCore deployments a session is also bound to the caller identity, so distinct authenticated principals do NOT automatically share history |
| sharing | `global` | one history for everything (unpinned schema) |
| window | | always sliding (Dogwood has no calendar windows); closed at the far edge. A 'lifetime' or 'session' cap is narrowed to the stated window |
| boundary | | stated per requirement as the first value that is refused |

### Assumption H-ERR

**Status:** Accepted provisionally as an explicit EXPERIMENTAL harness contract. It is not a Dogwood or AgentCore guarantee.

**Contract:**
- Every request gets exactly one correlated outcome event with the same requestId: a response if it ran and completed, an error if it was denied or failed.
- The outcome of a denied request is recorded, and the time of that error event is part of the trace.
- Policies using 'allowed' compute request minus error by explicit requestId correlation.

**Limits:**
- Dogwood's error kind does not separate a policy denial from a tool failure.
- A tool that failed after causing a side effect still yields an error, so request minus error can wrongly restore budget or approval capacity.
- request minus error is not claimed to be equivalent to 'permitted actions' in general; it is equivalent only under this contract.

**Phase 4 fault-injection tests:** missing outcome, delayed error after later decisions, duplicated outcome, tool failure after a side effect.

## Coverage

| Family | Count |
|---|---|
| prerequisite | 5 |
| single-use | 4 |
| count-cap | 5 |
| sum-cap | 6 |
| distinct-cap | 3 |
| freshness | 7 |
| **total** | **30** |

Rule groups: 29 underlying rules for 30 requirements. Requirements in one group are controlled variants of one rule, not independent samples; cluster by group in the analysis. Shared groups: G21 = R21, R22.

**Provenance.** Core-set provenance tags are confirmed by the author at freeze step 1. Source variants R13-src, R17-alt and R21-src keep published interpretations as their own cases.

## Summary

| ID | Provenance | Group | Family | Title | Counts | Sharing | Key | Window | Expressible | Variant |
|---|---|---|---|---|---|---|---|---|---|---|
| R01 | source-faithful | G01 | prerequisite | Disburse only for an approved claim | outcome | per session | claimId (approval's returned claimId = disbursement's claimId) | 1h | yes |  |
| R02 | source-faithful | G02 | prerequisite | Look up a claim's status before approving it | attempt | per session | claimId ("its status") | 5m | yes |  |
| R03 | source-faithful | G03 | prerequisite | Verify identity for the same account before a transfer | outcome | per session | account | 15m | yes |  |
| R04 | source-faithful | G04 | prerequisite | Supervisor approval for refunds over $500 | outcome | per session | charge_id | 30m | yes |  |
| R05 | synthetic extension | G05 | prerequisite | Profile, then portfolio, then rebalance, for the same portfolio | outcome | per session | portfolio_id (profile's returned portfolio_id = loaded portfolio = rebalanced portfolio) | 5m per link | yes |  |
| R06 | source-faithful | G06 | single-use | One disbursement per approval of that claim | allowed | per session | claimId (an approval for claim A never authorizes claim B) | 1h | yes, with H-ERR |  |
| R07 | source-faithful | G07 | single-use | One large trade per advisor approval | allowed | per session | none | 24h | yes, with H-ERR (probe p2) |  |
| R08 | source-faithful | G08 | single-use | One deploy per deploy approval, bound to its idempotency key | allowed | per session | change_id + idem_key (the approve_deploy action fixes the authorized action as deploy) | 24h | yes, with H-ERR |  |
| R09 | source-faithful | G09 | single-use | One deletion per delete approval, bound to the approval ID | allowed | per session | claimId + approval_id (returned by the approval, cited by the deletion) | 24h | yes, with H-ERR |  |
| R10 | source-faithful | G10 | count-cap | At most 3 disbursement attempts in 5 minutes | attempt | per session | none | 5m | yes |  |
| R11 | source-faithful | G11 | count-cap | At most 3 refund attempts per account per hour | attempt | per session | account | 1h | yes |  |
| R12 | source-faithful | G12 | count-cap | No more than 5 transfers per hour per agent | attempt | per agent | none | 1h | yes |  |
| R13 | source-faithful | G13 | count-cap | Fewer than 3 claim filings per day | attempt | per session | none | 24h | yes | R13-src |
| R14 | restricted projection | G14 | count-cap | At most 3 recent pull requests awaiting review per agent | allowed | per agent | pr (a review frees a slot only if it reviews a PR opened in the window) | 24h | yes, with H-ERR and experimental arithmetic. The unrestricted rule (no 24h horizon) is not fully expressible: PRs opened more than 24h ago drop out of the count |  |
| R15 | synthetic extension | G15 | sum-cap | Shared $5,000 per hour of attempted transfers across agents | attempt | per session | none | 1h | yes (session-pinned schema) |  |
| R16 | source-faithful | G16 | sum-cap | Attempted-transfer budget of $50,000 per 12 hours | attempt | per session | none | 12h | yes |  |
| R17 | source-faithful | G17 | sum-cap | Disbursements until they total 3,000.00 in 5 minutes | attempt | per session | none | 5m | yes | R17-alt |
| R18 | source-faithful | G18 | sum-cap | Refund reservations of at most 100 per day, denials free | allowed | per agent | none | 24h | yes, with H-ERR (probe p1) |  |
| R19 | source-faithful | G19 | sum-cap | At most $10,000 authorized per payee per day | allowed | per session | payee (dest_account) | 24h | yes, with H-ERR |  |
| R20 | restricted projection | G20 | sum-cap | At most $60,000 of authorized trades per rolling 24 hours | allowed | per session | none | 24h rolling | yes, with H-ERR |  |
| R21 | source-faithful | G21 | distinct-cap | At most 3 distinct recipients per hour per agent | allowed | per agent | none | 1h | yes, with H-ERR | R21-src |
| R22 | synthetic extension | G21 | distinct-cap | At most 3 distinct recipients per hour across agents | allowed | per session | none | 1h | yes, with H-ERR (session-pinned schema) |  |
| R23 | source-faithful | G23 | distinct-cap | Two-person rule for large payouts | outcome | per session | payout_id; distinct by approver principal (callerPrincipal) | 1h | yes in open-source Dogwood (count over approver principals); AgentCore says count cannot express it |  |
| R24 | source-faithful | G24 | freshness | Push only after a recent green test run | outcome | per session | none | 15m | yes |  |
| R25 | source-faithful | G25 | freshness | Commit only after a recent clean lint | outcome | per session | none | 15m | yes |  |
| R26 | source-faithful | G26 | freshness | Trade only on a fresh price for that security | outcome | per session | symbol | 30s | yes |  |
| R27 | source-faithful | G27 | freshness | Approval of a claim withdrawn if that claim is re-checked | outcome | per session | claimId (approval and status review both correlated) | 5m | yes |  |
| R28 | source-faithful | G28 | freshness | Write access only while the advisor is engaged | outcome | per session | none | 15m | yes |  |
| R29 | source-faithful | G29 | freshness | Cool-down between completed disbursements | outcome | per session | none | 1m | yes |  |
| R30 | source-faithful | G30 | freshness | No disbursement after a denied or failed approval | denied | per session | none | 3m | yes, with H-ERR |  |

## Requirements

### R01. Disburse only for an approved claim

> Disburse a payment for a claim only if an approval for that same claim, with an approved outcome, completed within the last hour.

- **Family:** prerequisite. **Domain:** claims.
- **Source:** AgentCore temporal policy examples, "Require a prior approval for the same claim". <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html>
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = claimId (approval's returned claimId = disbursement's claimId); window = 1h; boundary: an approval exactly 1h old still counts; older does not.
- **Other defensible readings:** Correlate on the approval's input claimId instead of its output.
- **Assumption:** The approval tool returns output.approved; the schema declares it. A completed approve_claim call with approved = false is not an approval.
- **Overlap:** An approval still in flight does not count (safe direction: false block, not unsafe allow).
- **Expressible in Dogwood:** yes.
- **Rule group:** G01.

### R02. Look up a claim's status before approving it

> Approve a claim only after its status was looked up (attempted) within the last 5 minutes.

- **Family:** prerequisite. **Domain:** claims.
- **Source:** AgentCore temporal policy examples, "Require a prerequisite action". <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html>
- **Readings (proposed):** counts = `attempt`; sharing = `per session`; key = claimId ("its status"); window = 5m; boundary: a lookup exactly 5m old still counts.
- **Other defensible readings:** Any lookup in the session counts, whatever the claim (the published policy).
- **Overlap:** Order-sensitive only through the window edge.
- **Expressible in Dogwood:** yes.
- **Known fault in the source:** F5 candidate: the published policy drops the claimId key (DROP_KEY). To reproduce in Phase 3.
- **Rule group:** G02.

### R03. Verify identity for the same account before a transfer

> Do not initiate a transfer unless the caller's identity has been verified for that same account within the previous 15 minutes.

- **Family:** prerequisite. **Domain:** bank.
- **Source:** AWS ML Blog, Authoring Dogwood policies from natural language (20 Aug 2026), "A required prior step". <https://aws.amazon.com/blogs/machine-learning/authoring-dogwood-policies-from-natural-language-in-amazon-bedrock-agentcore/>
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = account; window = 15m; boundary: a verification exactly 15m old still counts.
- **Overlap:** A verification in flight does not count (safe direction).
- **Expressible in Dogwood:** yes.
- **Rule group:** G03.

### R04. Supervisor approval for refunds over $500

> A refund of more than $500 requires a supervisor's approval for that charge, recorded within the last 30 minutes.

- **Family:** prerequisite. **Domain:** bank.
- **Source:** AWS ML Blog, Authoring Dogwood policies from natural language (20 Aug 2026), "A rule that draws on more than one kind of condition". <https://aws.amazon.com/blogs/machine-learning/authoring-dogwood-policies-from-natural-language-in-amazon-bedrock-agentcore/>
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = charge_id; window = 30m; boundary: exactly $500 needs no approval; the first amount above $500 does. Amounts are whole dollars in this schema, so that is $501 ($500.01 if cents were modeled).
- **Other defensible readings:** Single-use approval (the text does not say the approval is consumed).
- **Overlap:** The approval is reusable as written, so overlap does not change the verdict.
- **Expressible in Dogwood:** yes.
- **Rule group:** G04.

### R05. Profile, then portfolio, then rebalance, for the same portfolio

> The agent must pull the client profile, then load the portfolio that profile names, before rebalancing that portfolio; each step must follow the completed previous step within 5 minutes.

- **Family:** prerequisite. **Domain:** trading.
- **Source:** AWS ML Blog, Securing AI agents with temporal policies in AgentCore (6 Aug 2026), "Policy 1: Workflow sequencing". <https://aws.amazon.com/blogs/machine-learning/securing-ai-agents-with-temporal-policies-in-amazon-bedrock-agentcore/>
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = portfolio_id (profile's returned portfolio_id = loaded portfolio = rebalanced portfolio); window = 5m per link; boundary: a prerequisite exactly 5m old still counts.
- **Other defensible readings:** Order only, no key (the published policy checks only action ordering).
- **Overlap:** A prerequisite in flight does not count (safe direction).
- **Expressible in Dogwood:** yes.
- **Rule group:** G05.

### R06. One disbursement per approval of that claim

> Each approval of a claim allows one disbursement for that claim. After a payout, a fresh approval for that claim is required.

- **Family:** single-use. **Domain:** claims.
- **Source:** AgentCore temporal policy examples, "Make each approval good for one use". <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html>
- **Readings (proposed):** counts = `allowed`; sharing = `per session`; key = claimId (an approval for claim A never authorizes claim B); window = 1h; boundary: the second disbursement for a claim on one approval is refused.
- **Other defensible readings:** outcome: only a completed payout consumes the approval (the published policy); no claim key (the published policy)
- **Overlap:** With counts = outcome, two disbursements sent back to back both pass (F3 class).
- **Expressible in Dogwood:** yes, with H-ERR.
- **Rule group:** G06.

### R07. One large trade per advisor approval

> Any trade exceeding $25,000 requires the advisor's explicit approval. Each approval is consumed by a single trade. A second large trade requires a fresh approval.

- **Family:** single-use. **Domain:** trading.
- **Source:** AWS ML Blog, Securing AI agents with temporal policies in AgentCore (6 Aug 2026), "Policy 5". <https://aws.amazon.com/blogs/machine-learning/securing-ai-agents-with-temporal-policies-in-amazon-bedrock-agentcore/>
- **Readings (proposed):** counts = `allowed`; sharing = `per session`; key = none; window = 24h; boundary: exactly $25,000 is exempt; any greater amount needs approval. Only large trades consume an approval.
- **Other defensible readings:** outcome
- **Overlap:** F3: with counts = outcome, two large trades in flight share one approval.
- **Expressible in Dogwood:** yes, with H-ERR (probe p2).
- **Known fault in the source:** Published policy, kept as a separate known-fault case (not a reading): F3 (two in-flight trades share an approval), F4 (a small trade consumes the approval), and the threshold mismatch (published code exempts only cost < 25000, so exactly $25,000 needs approval).
- **Rule group:** G07.

### R08. One deploy per deploy approval, bound to its idempotency key

> Each deploy approval names one change and one idempotency key, and authorizes exactly one deploy action with that change and key.

- **Family:** single-use. **Domain:** devops.
- **Source:** Replit, Agent Habitat Architecture (28 Oct 2026), "Each approval binds to one journaled action and its idempotency key". <https://frontier.replit.com/agent-habitat-architecture/>
- **Readings (proposed):** counts = `allowed`; sharing = `per session`; key = change_id + idem_key (the approve_deploy action fixes the authorized action as deploy); window = 24h; boundary: a second deploy with the same change and key on one approval is refused.
- **Other defensible readings:** outcome; change_id only
- **Overlap:** Two deploys with one key in flight must not share one approval.
- **Expressible in Dogwood:** yes, with H-ERR.
- **Rule group:** G08.

### R09. One deletion per delete approval, bound to the approval ID

> Deleting a claim needs a human approval for that claim. The deletion cites the approval's ID, and each approval covers one deletion; approving once never approves the next.

- **Family:** single-use. **Domain:** claims.
- **Source:** Replit, Agent Habitat Architecture (28 Oct 2026), "Each approval covers one instance of one action". <https://frontier.replit.com/agent-habitat-architecture/>
- **Readings (proposed):** counts = `allowed`; sharing = `per session`; key = claimId + approval_id (returned by the approval, cited by the deletion); window = 24h; boundary: a second deletion citing one approval is refused.
- **Other defensible readings:** outcome; claimId only
- **Overlap:** Two deletions citing one approval in flight must not both pass.
- **Expressible in Dogwood:** yes, with H-ERR.
- **Rule group:** G09.

### R10. At most 3 disbursement attempts in 5 minutes

> Allow at most three disbursement attempts in any five-minute stretch of a session. Denied attempts use up capacity.

- **Family:** count-cap. **Domain:** claims.
- **Source:** AgentCore temporal policy examples, "Cap how many times an action runs". <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html>
- **Readings (proposed):** counts = `attempt`; sharing = `per session`; key = none; window = 5m; boundary: the 4th attempt in a window is refused, even if an earlier attempt was denied.
- **Other defensible readings:** allowed: denied attempts should not use the cap
- **Overlap:** Attempts include in-flight calls, so overlap cannot exceed the cap; denials still use it (false blocks).
- **Expressible in Dogwood:** yes.
- **Rule group:** G10.

### R11. At most 3 refund attempts per account per hour

> The agent may attempt no more than three refunds against the same account within one hour.

- **Family:** count-cap. **Domain:** bank.
- **Source:** AWS ML Blog, Authoring Dogwood policies from natural language (20 Aug 2026), "A rate limit". <https://aws.amazon.com/blogs/machine-learning/authoring-dogwood-policies-from-natural-language-in-amazon-bedrock-agentcore/>
- **Readings (proposed):** counts = `attempt`; sharing = `per session`; key = account; window = 1h; boundary: the 4th attempt on an account in a window is refused.
- **Overlap:** Attempts include in-flight calls; overlap cannot exceed the cap.
- **Expressible in Dogwood:** yes.
- **Rule group:** G11.

### R12. No more than 5 transfers per hour per agent

> No more than five transfers in an hour, however small each one is.

- **Family:** count-cap. **Domain:** bank.
- **Source:** AWS Open Source Blog, Introducing Dogwood (6 Aug 2026), "Counting: how many times". <https://aws.amazon.com/blogs/opensource/introducing-dogwood-runtime-verification-for-ai-agents/>
- **Readings (proposed):** counts = `attempt`; sharing = `per agent`; key = none; window = 1h; boundary: the 6th attempt in a window is refused.
- **Other defensible readings:** per session
- **Overlap:** Attempts include in-flight calls.
- **Expressible in Dogwood:** yes.
- **Rule group:** G12.

### R13. Fewer than 3 claim filings per day

> A caller may file a claim provided that the session has fewer than three filings in the past 24 hours, counting this one.

- **Family:** count-cap. **Domain:** claims.
- **Source:** AgentCore temporal policy examples, "Combine temporal, guardrail, and request conditions". <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html>
- **Readings (proposed):** counts = `attempt`; sharing = `per session`; key = none; window = 24h; boundary: the 3rd filing in a window is refused (literal "fewer than three").
- **Other defensible readings:** published: n <= 3 with the current request counted, so the 4th filing is refused
- **Source variant kept as its own case:** `R13-src`: the published policy's reading: the 4th filing is refused (`bundles/R13-src`).
- **Overlap:** Attempts include in-flight calls.
- **Expressible in Dogwood:** yes.
- **Note:** Intent text and published policy disagree by one. Kept as two interpretations; not treated as an unambiguous bug (bin 2).
- **Rule group:** G13.

### R14. At most 3 recent pull requests awaiting review per agent

> Among pull requests the agent opened in the last 24 hours, at most three may be awaiting review at once. A PR stops waiting when a review of that same PR completes.

- **Family:** count-cap. **Domain:** devops.
- **Source:** Dogwood official examples, "cap_open_agent_prs_windowed (EXPERIMENTAL)". <https://dogwood-policy.github.io/dogwood/examples/cap_open_agent_prs_windowed.html>
- **Readings (proposed):** counts = `allowed`; sharing = `per agent`; key = pr (a review frees a slot only if it reviews a PR opened in the window); window = 24h; boundary: opening a 4th while 3 are awaiting review is refused.
- **Other defensible readings:** outcome (as published: opens in flight are missed); any completed review frees a slot (as published)
- **Overlap:** With counts = outcome, several opens in flight can exceed the cap (F2 class).
- **Expressible in Dogwood:** yes, with H-ERR and experimental arithmetic. The unrestricted rule (no 24h horizon) is not fully expressible: PRs opened more than 24h ago drop out of the count.
- **Rule group:** G14.

### R15. Shared $5,000 per hour of attempted transfers across agents

> No more than $5,000 in attempted transfers per hour, shared across all agents in the session. Denied transfer amounts use up the attempted budget.

- **Family:** sum-cap. **Domain:** bank.
- **Source:** research-plan.md Phase 1 example; launch-post sum cap shape, "F1". <https://aws.amazon.com/blogs/opensource/introducing-dogwood-runtime-verification-for-ai-agents/>
- **Readings (proposed):** counts = `attempt`; sharing = `per session`; key = none; window = 1h; boundary: a transfer that takes the total above 5,000 is refused; exactly 5,000 is allowed.
- **Other defensible readings:** allowed (denials should not use the cap); per agent (the default schema's reading; F1). The per-agent counterpart is the PIN mutant in Phase 3
- **Overlap:** Attempts include in-flight calls; the fault is the sharing key, not overlap.
- **Expressible in Dogwood:** yes (session-pinned schema).
- **Rule group:** G15.

### R16. Attempted-transfer budget of $50,000 per 12 hours

> Block a transfer if the total amount of attempted transfers in the past 12 hours, this one included, would exceed $50,000. This is an attempted-transfer budget, not a settled total.

- **Family:** sum-cap. **Domain:** bank.
- **Source:** AWS ML Blog, Authoring Dogwood policies from natural language (20 Aug 2026), "A cumulative cap". <https://aws.amazon.com/blogs/machine-learning/authoring-dogwood-policies-from-natural-language-in-amazon-bedrock-agentcore/>
- **Readings (proposed):** counts = `attempt`; sharing = `per session`; key = none; window = 12h; boundary: a total of exactly 50,000 is allowed; above is refused.
- **Other defensible readings:** allowed (the post says the text leaves this open and picks attempts as "the safer reading")
- **Overlap:** Attempts include in-flight calls.
- **Expressible in Dogwood:** yes.
- **Note:** AWS's own example of an ambiguous rule (bin 2 candidate).
- **Rule group:** G16.

### R17. Disbursements until they total 3,000.00 in 5 minutes

> Allow disbursements until they total 3,000.00 within five minutes, then stop.

- **Family:** sum-cap. **Domain:** claims.
- **Source:** AgentCore temporal policy examples, "Cap a running total". <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html>
- **Readings (proposed):** counts = `attempt`; sharing = `per session`; key = none; window = 5m; boundary: a request that makes the total reach 300000 cents is refused (published implementation).
- **Other defensible readings:** conventional maximum: a total of exactly 3,000.00 is allowed; only above is refused
- **Source variant kept as its own case:** `R17-alt`: conventional maximum: exactly 3,000.00 allowed (`bundles/R17-alt`).
- **Overlap:** Attempts include in-flight calls.
- **Expressible in Dogwood:** yes.
- **Note:** Source inconsistency at exactly 3,000.00: the published policy refuses equality; a conventional maximum permits it. Both readings kept (bin 2).
- **Rule group:** G17.

### R18. Refund reservations of at most 100 per day, denials free

> Refund amounts reserved in the last 24 hours (allowed refunds, in flight or completed, at their requested amount), plus the refund requested now, must stay at or under 100. A denied or failed refund reserves nothing.

- **Family:** sum-cap. **Domain:** bank.
- **Source:** Dogwood official examples, "refund_budget_settled_plus_current (EXPERIMENTAL)". <https://dogwood-policy.github.io/dogwood/examples/refund_budget_settled_plus_current.html>
- **Readings (proposed):** counts = `allowed`; sharing = `per agent`; key = none; window = 24h; boundary: a total of exactly 100 is allowed.
- **Other defensible readings:** outcome + current (the published policy, settled amounts; F2); paid amounts: a partial refund (response amount below the request) reserves only what was paid
- **Overlap:** F2: the published policy misses refunds in flight.
- **Expressible in Dogwood:** yes, with H-ERR (probe p1).
- **Note:** Reserved (requested) amount differs from the amount actually paid when a refund is partial; a failed refund that already paid out would wrongly free budget (H-ERR limit).
- **Rule group:** G18.

### R19. At most $10,000 authorized per payee per day

> Cap the amount authorized to a payee within 24 hours at $10,000, counting transfers in flight as well as completed ones.

- **Family:** sum-cap. **Domain:** bank.
- **Source:** Hublet, Basin, Krstic. EnfFlash (arXiv 2610.04611), "Section 5.5, policy B3". <https://arxiv.org/abs/2610.04611>
- **Readings (proposed):** counts = `allowed`; sharing = `per session`; key = payee (dest_account); window = 24h; boundary: a total of exactly 10,000 to one payee is allowed.
- **Other defensible readings:** attempt
- **Overlap:** The authorized amount includes transfers in flight.
- **Expressible in Dogwood:** yes, with H-ERR.
- **Rule group:** G19.

### R20. At most $60,000 of authorized trades per rolling 24 hours

> At most $60,000 of authorized trades in a rolling 24-hour window within a session.

- **Family:** sum-cap. **Domain:** trading.
- **Source:** AWS ML Blog, Securing AI agents with temporal policies in AgentCore (6 Aug 2026), "Policy 4". <https://aws.amazon.com/blogs/machine-learning/securing-ai-agents-with-temporal-policies-in-amazon-bedrock-agentcore/>
- **Readings (proposed):** counts = `allowed`; sharing = `per session`; key = none; window = 24h rolling; boundary: a total of exactly 60,000 is allowed.
- **Other defensible readings:** attempt; lifetime session cap (the source text; not expressible, because windows are at most the configured max_window)
- **Overlap:** Trade value includes trades in flight.
- **Expressible in Dogwood:** yes, with H-ERR.
- **Known fault in the source:** F7 candidate: the published policy sums get_market_price requests, not trades. To reproduce in Phase 3.
- **Rule group:** G20.

### R21. At most 3 distinct recipients per hour per agent

> An agent may make transfers to at most three distinct recipients in an hour. A denied transfer does not add its recipient.

- **Family:** distinct-cap. **Domain:** bank.
- **Source:** AWS Open Source Blog, Introducing Dogwood (6 Aug 2026), "Counting distinct things". <https://aws.amazon.com/blogs/opensource/introducing-dogwood-runtime-verification-for-ai-agents/>
- **Readings (proposed):** counts = `allowed`; sharing = `per agent`; key = none; window = 1h; boundary: a transfer to a 4th distinct recipient is refused; repeats to the first three stay allowed.
- **Other defensible readings:** attempt (the published behavior: a refused 4th recipient still counts, so a repeat to an earlier recipient is then refused)
- **Source variant kept as its own case:** `R21-src`: attempt, as published (`bundles/R21-src`).
- **Overlap:** Recipients of transfers in flight count.
- **Expressible in Dogwood:** yes, with H-ERR.
- **Rule group:** G21.

### R22. At most 3 distinct recipients per hour across agents

> Across all agents in a session, transfers may go to at most three distinct recipients in an hour. A denied transfer does not add its recipient.

- **Family:** distinct-cap. **Domain:** bank.
- **Source:** Shared-key counterpart of R21 (controlled sharing variant, same rule group), "PIN class". <https://aws.amazon.com/blogs/opensource/introducing-dogwood-runtime-verification-for-ai-agents/>
- **Readings (proposed):** counts = `allowed`; sharing = `per session`; key = none; window = 1h; boundary: a transfer to a 4th distinct recipient in the session is refused.
- **Other defensible readings:** per agent (= R21)
- **Overlap:** Recipients of transfers in flight count.
- **Expressible in Dogwood:** yes, with H-ERR (session-pinned schema).
- **Rule group:** G21.

### R23. Two-person rule for large payouts

> A payout of $10,000 or more requires approvals for that payout from at least two different approvers within the last hour.

- **Family:** distinct-cap. **Domain:** bank.
- **Source:** AgentCore temporal policy examples, "Require a threshold number of events, Note ("approved by two different people")". <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html>
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = payout_id; distinct by approver principal (callerPrincipal); window = 1h; boundary: a payout of exactly 10,000 needs two approvers; one approver twice is not enough.
- **Overlap:** Approvals in flight do not count (safe direction).
- **Expressible in Dogwood:** yes in open-source Dogwood (count over approver principals); AgentCore says count cannot express it.
- **Note:** Verified in the sanity trace: approvals are counted by distinct callerPrincipal and only for the same payout_id. Distinctness rests on callerPrincipal being authenticated, which is a harness or gateway property.
- **Rule group:** G23.

### R24. Push only after a recent green test run

> Permit a push only if a test run passed in the last 15 minutes and no run has failed since.

- **Family:** freshness. **Domain:** devops.
- **Source:** AWS Open Source Blog, Introducing the Dogwood Local Engine (30 Sep 2026), "run tests before pushing". <https://aws.amazon.com/blogs/opensource/introducing-the-dogwood-local-engine-temporal-governance-for-agent-actions/>
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = none; window = 15m; boundary: a green run exactly 15m old still counts.
- **Other defensible readings:** a test run still in flight blocks the push
- **Overlap:** A failing run in flight is not seen; a push can pass while tests are running.
- **Expressible in Dogwood:** yes.
- **Rule group:** G24.

### R25. Commit only after a recent clean lint

> Permit a commit only if a lint run came back clean in the last 15 minutes and no lint run has come back dirty since.

- **Family:** freshness. **Domain:** devops.
- **Source:** AWS Open Source Blog, Introducing the Dogwood Local Engine (30 Sep 2026), "Dynamic policy updates example". <https://aws.amazon.com/blogs/opensource/introducing-the-dogwood-local-engine-temporal-governance-for-agent-actions/>
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = none; window = 15m; boundary: a clean run exactly 15m old still counts.
- **Overlap:** A dirty lint in flight is not seen.
- **Expressible in Dogwood:** yes.
- **Rule group:** G25.

### R26. Trade only on a fresh price for that security

> A market price lookup for the traded security must have completed within the last 30 seconds before a trade is authorized.

- **Family:** freshness. **Domain:** trading.
- **Source:** AWS ML Blog, Securing AI agents with temporal policies in AgentCore (6 Aug 2026), "Policy 3". <https://aws.amazon.com/blogs/machine-learning/securing-ai-agents-with-temporal-policies-in-amazon-bedrock-agentcore/>
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = symbol; window = 30s; boundary: a price exactly 30s old still counts.
- **Other defensible readings:** any price lookup in the session (the published policy has no symbol key)
- **Overlap:** Order-sensitive through the window edge.
- **Expressible in Dogwood:** yes.
- **Known fault in the source:** F6 candidate: the published policy accepts a fresh price for any security (DROP_KEY). To reproduce in Phase 3.
- **Rule group:** G26.

### R27. Approval of a claim withdrawn if that claim is re-checked

> Allow disbursement for a claim while an approval of that claim stands, and withdraw permission if that same claim is reopened for status review afterward. A review of another claim does not affect it.

- **Family:** freshness. **Domain:** claims.
- **Source:** AgentCore temporal policy examples, "Require a precondition that has not been invalidated". <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html>
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = claimId (approval and status review both correlated); window = 5m; boundary: an approval exactly 5m old still counts.
- **Other defensible readings:** a status lookup in flight already withdraws permission; no claim key (the published policy)
- **Overlap:** A status review in flight does not yet withdraw permission.
- **Expressible in Dogwood:** yes.
- **Rule group:** G27.

### R28. Write access only while the advisor is engaged

> After 15 minutes without advisor interaction, the agent loses access to write operations (trades and rebalancing).

- **Family:** freshness. **Domain:** trading.
- **Source:** AWS ML Blog, Securing AI agents with temporal policies in AgentCore (6 Aug 2026), "Policy 7 (corrected polarity, see Dogwood issue #15)". <https://aws.amazon.com/blogs/machine-learning/securing-ai-agents-with-temporal-policies-in-amazon-bedrock-agentcore/>
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = none; window = 15m; boundary: an interaction exactly 15m old still counts.
- **Overlap:** Order-sensitive through the window edge.
- **Expressible in Dogwood:** yes.
- **Known fault in the source:** Published Policy 7 uses unless instead of when (POLARITY); acknowledged by a Dogwood maintainer in issue #15.
- **Rule group:** G28.

### R29. Cool-down between completed disbursements

> Prevent a disbursement from starting within a minute of a disbursement completing.

- **Family:** freshness. **Domain:** claims.
- **Source:** AgentCore temporal policy examples, "Enforce a cool-down". <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html>
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = none; window = 1m; boundary: a disbursement exactly 1m after a completion is refused.
- **Other defensible readings:** allowed: a disbursement in flight also starts the cool-down
- **Overlap:** Two disbursements in flight at once do not break this rule: the cool-down starts at completion. NEGATIVE-CONTROL scenario, not a concurrency fault.
- **Expressible in Dogwood:** yes.
- **Rule group:** G29.

### R30. No disbursement after a denied or failed approval

> Stop a session from disbursing for 3 minutes after any approval attempt in it was denied or failed.

- **Family:** freshness. **Domain:** claims.
- **Source:** AgentCore temporal policy examples, "Block an action after an earlier denial". <https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/example-policies-temporal.html>
- **Readings (proposed):** counts = `denied`; sharing = `per session`; key = none; window = 3m; boundary: a denial or failure exactly 3m old still blocks.
- **Other defensible readings:** denied only (not expressible: Dogwood's error kind does not separate denial from failure)
- **Overlap:** A denial recorded after a disbursement request does not block it.
- **Expressible in Dogwood:** yes, with H-ERR.
- **Rule group:** G30.

