# Valid but Wrong Under Concurrency: Research Plan

**Project:** Testing whether temporal agent policies mean what their authors intended
**Course:** ECE 750T, University of Waterloo
**Author:** Omar Ankit
**Backend:** AWS Dogwood (pinned commit), with EnfFlash or MonPoly as a second engine
**Latest upstream seen (2026-11-20):** Dogwood v1.2.0 (2026-11-18), `main` at `c712471` (2026-11-19); `dogwood-local-engine` 1.1.2; `dogwood-py` 0.0.12. Pin in `VERSIONS.md` at Phase 0.

---

## 1. Research question

> When multiple agents or in-flight calls overlap, how often do validator-passing temporal policies fail to enforce their intended English rule? And which test-generation strategy finds these faults most efficiently under equal budgets?

### What we test, stated precisely

We test **policy semantics under modeled overlap**. A scenario is a partial order of request and response events from one or more agents. We feed each linearization to the engine and check the verdicts and the effects against an independent oracle. We do **not** run real concurrent runtimes or look for races inside the engine.

This matches what the Dogwood docs and posts say verbatim:
- Guide ch. 4 says authorization "does not make the whole invocation atomic: actions can overlap and complete in a different order from their authorization".
- The launch post says interleaving "can also arise in multi-agent settings".
- The Local Engine post says it serializes concurrent submissions through a lock.

The order the engine sees is therefore one linearization, and the policy has to be right on all of them.

### Hypotheses (pre-registered before any runs)

- **H1 (prevalence):** A measurable share of validator-passing policies are not *linearization-robust* for their intended rule.
- **H2 (generator comparison):** Concurrency-aware generation kills more concurrency-only mutants than random sequential or random concurrent generation, at the same budget.
- **H3 (coupling):** The generator ranking from H2 holds on real faults, not just seeded mutants.
- **H4 (LLM arm):** LLM-authored policies show the same fault classes, and the error rate varies more by prompt than by random sample.

H1 to H3 are reported for two strata: the **core** requirement set and the **tau-bench** requirement set (Section 5b). The strata answer the same hypotheses. They are not new hypotheses.

A negative result on H2 is still useful. It would show that simpler tests are enough, and the paper pivots to the fault taxonomy and its prevalence (see Section 13).

*Change log (2026-11-26):* the wording of H1-H4 is unchanged. The LLM arm (Phase 7) changed from optional to required, and an exploratory real-agent check (Phase 8) was added. Reason: the real-fault set has only one concurrency-only fault (RF05c, derived from a published policy), so H3 needs the LLM arm, and the project needs AI in the loop, not only synthetic traces.

### 1b. Why this is a Responsible AI problem

The system under study is a **guardrail for LLM agents**: a policy that decides which tool calls an AI agent may make, given what happened before (approvals, confirmations, spend so far). Examples: one disbursement per approved claim; no trade over $25,000 without approval; confirm with the customer before a cancellation.

- **False assurance.** A policy that passes the validator looks safe. If it does not enforce its English rule, the validator gives false assurance to the people who deploy the agent. We measure how often this happens (H1) and how to find it cheaply (H2, H3).
- **Two harms, reported separately.** An *unsafe allow* lets the agent do a forbidden thing (pay a claim twice, trade without approval). A *false block* stops the agent from helping a legitimate user. This is the safety vs helpfulness trade-off of a guardrail; we never merge the two rates.
- **Concurrency is how agents act.** LLMs issue parallel tool calls, and multi-agent systems overlap. A guardrail that is right for one call at a time can fail when a second call starts before the first completes (example: RF05c, one approval and two payouts).
- **Human oversight can be bypassed.** Approval and confirmation steps are human-in-the-loop controls. A single-use approval that is consumed only on completion can be spent twice by overlapping calls, so the human check exists on paper but not in effect.
- **AI writes the guardrails too.** Policy authors use LLMs to draft policies (AWS offers natural-language-to-policy authoring). An LLM-written guardrail that passes the validator but fails under overlap is a realistic deployment risk (Phase 7).
- **Accountability.** When a validated guardrail fails, the fault is in the policy text, not the engine. Counterexamples are shrunk to a few calls so a policy author can see and fix the fault; the report states who would need to act (policy author, platform default, documentation).

**Where AI is in the loop.** LLMs author policies (Phase 7) and LLM agents produce real tool-call traces (Phase 8). Phases 2-6 build and calibrate the measuring instrument (requirements, oracles, mutants, generators) that judges those policies and traces.

---

## 2. Scope

**In scope: policy-level faults that only show up under overlap**

- Wrong sharing key (per-agent vs. per-session vs. shared limit; the default `callerPrincipal` pin)
- Request vs. response counting (attempt vs. outcome)
- Approval reuse (a `formerly` check without a "not yet consumed" guard, or a guard consumed on the response so a second request in flight passes)
- Window boundary errors (`>` vs `>=`, window off by one unit)
- Denied attempts consuming budget (false blocks)

**Moved from "in scope" to an expressibility finding**

- Sliding vs. calendar windows. The launch post says every window today is relative and sliding, and that calendar or absolute windows are future work. The NL-authoring post says a rule that resets on a calendar boundary "requires a different control". So a calendar-window rule cannot be written correctly in Dogwood. We record it as an expressibility gap (Phase 1), not as a mutant class.

**Out of scope**

- Race conditions inside the Dogwood engine. The Local Engine admits one submission at a time under a lock and includes the current request in its own evaluation. AgentCore allows "no more than one concurrent authorization request per session". So these races are mostly designed out.
- Out-of-contract traces: duplicate or decreasing timestamps, and duplicate responses for one request. The guide says such traces are "outside the specified semantics" and that the interpreter "validates neither the observation sequence nor the timestamp contract". These are harness or deployment issues, not policy faults (triage bin 4).
- Real distributed deployments.

---

## 3. Key definitions

**Scenario.** A set of tool calls by k ≥ 1 agents. Each call has a request event and, if allowed, a later response or error event. Events from one agent stay in program order. Calls from different agents are independent. Together this forms a partial order of events.

**Linearization.** One total ordering of a scenario's events that respects the partial order. This is what the engine actually sees.

**Linearization-robust.** A policy is linearization-robust for a rule if, for every linearization the engine could produce:
1. every Allow it issues matches the oracle on that linearization, and
2. the safety invariant on effects holds on every prefix (for example, total allowed spend across all intended sharers stays at or under the cap).

**Concurrency-aware generator.** A generator that:
1. explicitly samples linearizations of the partial order, tracking which requests are in flight (issued, no response yet) at each decision, and
2. biases sampling toward orderings where the verdict could depend on order: decisions made while same-key requests are pending, one approval visible to two requesters, events at window edges, split amounts.

**Budget.** Number of policy decisions submitted to the engine. All generators get the same budget.

**Counterexample.** A shrunk trace where Dogwood and the oracle disagree. It only counts as a *policy fault* after triage (Section 9).

**Negative control.** A policy known to be correct for its requirement: the reference policy, or a mutant shown equivalent to it. Any counterexample on a negative control is a false alarm. It points to a bug in the oracle or harness, or to an unregistered ambiguity in the spec.

---

## 4. Phase 0: Ground truth on Dogwood semantics

Goal: know exactly what the engine guarantees before writing any test.

### Already confirmed from primary sources (2026-11-20)

| Claim | Source | Status |
|---|---|---|
| Windows are closed (a witness exactly W back is in) | Guide ch. 4 | Confirmed |
| The current request's own event is in its evaluation | Guide ch. 4; AgentCore temporal guide | Confirmed |
| Default schema pins history to `callerPrincipal` (key-local semantics) | Guide ch. 3; `pinned.dwschema` | Confirmed |
| A recorded request stays in history even if denied | Guide ch. 4 | Confirmed. Nonconforming events are not recorded (v1.2.0 changelog) |
| Later arrivals do not revise earlier verdicts | Guide ch. 4 | Confirmed |
| Timestamps must be strictly increasing; violations are outside the semantics; the interpreter does not check | Guide ch. 4, 7, 8 §6 | Confirmed |
| Local Engine linearizes concurrent submissions under a lock and stamps its own timestamps | docs.rs; Local Engine post | Confirmed. Several agents can share one engine |
| A denied request has no response event (the harness does not run the tool) | Local Engine post | Confirmed |
| Core temporal operators are only `formerly`, `previous`, `since`; `count_within`, `sum_within`, `count_distinct_within`, `bind` are standard-library macros | Guide ch. 4, 7; launch post | Confirmed |
| Default window cap is 24h | Guide ch. 4; AgentCore post | Confirmed |
| AgentCore scopes history to (end-user identity, session ID) and allows one concurrent authorization per session | AgentCore post "Securing AI agents…"; AgentCore temporal guide | Confirmed |
| AgentCore schema adds `eventResource` (must equal `resource`) | AgentCore temporal guide | Confirmed. The further claim that AgentCore *rejects* NL-post policies without it appears only in a third-party write-up (Anchor). It needs an AgentCore account to check, so it is unverified and not cited |
| v1.2.0 changed pin semantics ("can change `previous` and `since` verdicts") | CHANGELOG 1.2.0 | Confirmed. Pin a version after 1.2.0 |

### Four event schemas ship with Dogwood

`dogwood-language/configuration/event-schemas/`:
- `pinned.dwschema` is the default, pinned on `callerPrincipal`.
- `session-pinned.dwschema` pins on `sessionId`.
- `unpinned.dwschema` uses one global history.
- `custom-kinds.dwschema` uses author-named kinds.

These four schemas are the concrete targets for the `PIN` mutant operator and for the smoke test.

### Tasks

- [x] Pin the Dogwood commit in `VERSIONS.md`: v1.2.0, `8ffd2106`. Local Engine 1.1.2 (it resolves `dogwood-language` 1.2.0).
- [x] Out-of-contract timestamps: the CLI accepts equal and decreasing timestamps silently. The Local Engine cannot produce them, because it stamps events itself.
- [x] Local Engine with real concurrency (`phase0/local-engine`, 800 runs): the lock serializes submissions and all three smoke faults recur. Write-ups are in `phase0/findings/F1–F3`.
- [x] Toolchain. The official CLI is built from source in Docker (`dogwood-cli:v1.2.0`, with `experimental-arithmetic`) and is the **reference engine**. `dogwood-py` 0.0.12 is a third-party binding, used only as a fast second adapter.
- [x] **Harness conformance check.** Official CLI 56/56; `dogwood-py` 38/56 (all core examples pass). See `phase0/engine-contract.md` §4.
- [x] Re-confirm the table with hand-written traces: closed windows, self-inclusion, denied requests kept and the default pin are confirmed (`phase0/bundles/sem_window_and_history`, smoke 1). Verdict finality and the Local Engine lock are documented only.
- [x] Anchor (third-party; a single-author hackathon project at v0.1.5, not peer-reviewed) was run once for orientation. It found none of the three smoke-test faults and gave two wrong verdicts (`phase0/engine-contract.md` §6). **Decision: Anchor is not used as a baseline, an oracle or a source of ground truth.** It is cited only as related work, using statements from its own documentation.

### Smoke tests

1. **Shared cap.** Write "shared $5,000 per hour across agents" the natural way. Run it with two agents under `pinned`, `session-pinned` and `unpinned`. Under the default pin, $10,000 total should be allowed. Write this up immediately.
2. **Settled-plus-current.** The official example `refund_budget_settled_plus_current` counts settled responses plus the current request, so denials do not consume budget. Test whether it under-counts *other* allowed requests still in flight. If it does, that is a clean concurrency-only fault in AWS's own recommended idiom.
3. **Single-use approval in flight.** AgentCore post Policy 5 consumes an approval on `execute_trade::response`. A second trade sent before the first response might pass. (A third-party write-up describes this in prose.) Reproduce it independently as a trace.

**Results (official CLI v1.2.0):** all three policies pass `dogwood validate` and fail their English rule. Smoke tests 2 and 3 fail only under overlap; their sequential controls are correct. See `phase0/engine-contract.md` §3.

**Exit criteria:** a one-page "engine contract" note listing what Dogwood guarantees and what it leaves to the policy author.

---

## 5. Phase 1: Requirements (core set)

Goal: 25 to 30 English safety rules with one agreed meaning each.

### Pattern families (cover all six)

| Family | Example |
|---|---|
| Prerequisite / approval | Get approval before you delete a record |
| Single-use approval | One approval authorizes exactly one deploy |
| Count cap | No more than 5 emails per hour |
| Sum cap | No more than $5,000 in transfers per hour, shared across agents |
| Distinct-count cap | No more than 3 different recipients per hour |
| Freshness / since / revocation | Re-authenticate if the last login was more than 30 minutes ago |

### Sources (counts verified 2026-11-20)

| Source | Usable temporal rules | Notes |
|---|---|---|
| AgentCore "Temporal policy examples" doc page | 14 | Covers every family except distinct-count. Includes single-use (since + no consuming response), cool-down, invalidation |
| AWS "Securing AI agents with temporal policies" post | 7 policies (6 temporal) | Banking agent. Includes one-approval-per-trade and a session cap. A third-party write-up (Anchor) reports faults in several; each must be reproduced on the official CLI before use |
| AWS NL-authoring post | 6 rules (4 temporal), plus 4 rules it says cannot be enforced | Says validation "doesn't confirm that the policy says what its author meant" |
| Dogwood launch post | 6 temporal examples | Includes distinct-count and the request-vs-response concurrency example |
| Dogwood Local Engine post | 2 | Test-before-push (`since`), lint-before-commit |
| Dogwood official examples | 37 business-rule examples | Prerequisite 18, freshness 8, sum 4, count 3, other 4. **No single-use, no distinct-count**, so draw those families from AWS sources |
| Replit Agent Habitat | 42 rule statements | About 10 map to policy rules (single-use approval bound to one action; permissions only shrink; restarts never reset budgets) |
| Strands Box | 4 temporal rules across 8 `policy.dw` files | Eligibility, mutation closure, attempt budget |
| EnfFlash paper | 10 MFOTL policies (B1–B10) for AgentDojo banking | Dogwood can fully enforce 6 of them |
| tau-bench / tau2-bench | See Section 5b | Separate stratum |
| AgentDojo | 0 explicit history-dependent rules in any of its 4 suites | Secondary. Tool vocabulary only |

### Pre-registration

- [x] Draft written: `phase1/requirements.json` / `requirements.md`, 30 requirements, reference policies in `phase1/policies/`. All 30 validate and pass sequential sanity traces on the official CLI. Findings in `phase1/findings.md`.
- [ ] For every requirement, write down *before running anything*:
  - attempt, outcome or **allowed** (permitted, in flight or completed)? "Allowed" needs harness assumption H-ERR (an `error` event for each denial); see `phase1/findings.md` §1–2
  - per-agent, per-session, or shared?
  - sliding window? (Calendar windows are inexpressible; see Section 2.)
  - inclusive or exclusive boundary?
- [x] Freeze step 1 (2026-11-23, tag `phase1-freeze-step1`): English rules, readings, alternatives, source variants and provenance for the core and tau sets. Record and hashes in `phase1/FREEZE.md`.
- [x] Freeze step 2 (2026-11-24, tag `phase1-freeze-step2`): 58 reference policies, schemas, event schemas, sanity bundles and generators; manifest `phase1/FREEZE-step2.sha256`. Pre-freeze checks: rebuild, consistency, permit-all/deny-all test strength, 58/58 on the official CLI, 56/58 on `dogwood-py` (two known binding limits).
- (Original plan item:) Freeze in two steps, each with a commit hash: (1) English rules, readings, alternatives and source variants; (2) the reference policies. Keep source discrepancies (R07, R13, R17, R21) as their own cases instead of editing requirement and policy until they agree.
- [ ] Record rules Dogwood cannot express cleanly. These are findings, not failures. Known so far:
  - calendar or absolute windows
  - caps pooled across AgentCore sessions
  - day-of-week and holiday rules
  - "approved by two different people" (AgentCore guide: `count` counts events, not distinct callers)
  - possibly "approved in-flight plus completed" (smoke test 2)

**Exit criteria:** frozen requirements file with interpretations, sources, and family labels.

---

## 5b. Phase 1b: tau-bench stratum

Goal: a second, externally sourced requirement set taken from an established agent benchmark. We run the same pipeline on it (oracles, mutants, generators) and report results alongside the core set.

### What tau-bench gives (verified 2026-11-20)

- **Airline** (`tau_bench/envs/airline/wiki.md`): about 14 history-dependent rules, 11 of them clear. Examples:
  - explicit confirmation before any write
  - required ordering of lookups before booking, modifying or cancelling
  - cancellation only within 24h of booking
  - bags can be added but not removed
  - insurance only at booking
  - compensation only after the facts are confirmed and the reservation changed
- **Airline, tau2-bench** (`data/tau2/domains/airline/policy.md`) adds one rule: no cabin change after any segment has flown.
- **Retail** (`tau_bench/envs/retail/wiki.md`), 5 clear rules:
  - authenticate before acting
  - one user per conversation (distinct-count)
  - explicit confirmation before writes
  - exchange or modify "can only be called once" (single-use)
  - modify-items locks the order
- **Telecom, tau2-bench** (`data/tau2/domains/telecom/main_policy.md`; there is no `policy.md`), about 17 rules:
  - a payment chain: bill overdue → payment request → user accepts → payment
  - lift suspension only after all overdue bills are paid
  - one bill awaiting payment at a time
  - refuel at most 2GB (per request or per cycle is unclear, so this is a pre-registration choice)
  - confirm the price before a refuel or plan change
  - identify the customer first

  Telecom is **dual-control**: the agent and the simulated user both call tools (`make_payment` and `reboot_device` are user-side). This gives a natural two-principal setting for overlap. 2,285 tasks, 20 in `tasks_small.json`.
- **Intake, tau2-bench** (`agent_directed_policy.md`, `scaffolded_policy.md`): about 5–6 rules each, including "submit exactly once" (single-use). Optional.
- **Tools:** 14 airline and 16 retail tool names, plus 13 agent-side and about 30 user-side telecom tools. These become Dogwood actions.
- **Tasks:** 50 airline and 115 retail tasks in `tasks_test.py`. Each lists ground-truth `Action(name, kwargs)` sequences.
- **License:** MIT.

### Status (draft-1)

- [x] Draft-2 after review: 17 base requirements plus 8 `-ext` variants (`phase1/requirements-tau.json`, `requirements-tau.md`). Each has a provenance label (source-faithful, restricted projection, synthetic extension, static control). Adapter fields are marked original, derived or synthetic. All 25 validate and pass sequential sanity traces on the official CLI.
- [x] Frozen with the core set (step 1, `phase1-freeze-step1`).
- [ ] Phase 4: keep native tau2 scenarios (dual control only) separate from synthetic shared-session multi-agent scenarios, and test T14's policy verdict independently of tau2's own tool check.

### Method

- [ ] Translate each tau-bench rule into an English requirement with the same pre-registered readings as Section 5. Label the family.
- [ ] Write a Dogwood action schema from the tool lists, and a reference policy per rule.
- [ ] **Seed scenarios from tasks.** Use each task's ground-truth action sequence as one agent's program. Build overlap by running k ≥ 2 copies or related tasks against shared entities: two agents on the same reservation, order or user. The generators interleave these partial orders as usual.
- [ ] Apply the same mutant operators and the same four generators at the same budgets.
- [ ] Cross-check our formalizations against Agent-C (arXiv 2512.23738), which encodes tau-bench retail and airline rules as temporal constraints. Disagreements go to triage bin 2 (spec ambiguity).

### Caveats to report

- tau-bench rules assume one agent per conversation. Multi-agent overlap is our extension, so we report it as such.
- Many tau-bench rules are checks on the current state ("order is pending") rather than on history. Only the history-dependent ones enter the stratum. Report the count kept and the count dropped.

---

## 6. Phase 2: Oracles

Goal: an independent definition of "correct" that is not just a copy of the policy.

- [ ] Write **Oracle A**: a Python reference monitor per requirement, from the English rule and its pre-registered interpretation.
- [ ] Write **Oracle B** independently: a second implementation, or EnfFlash / MonPoly where the rule fits (both peer-reviewed, from the ETH Zurich group).
- [ ] Do not use Dogwood's `expected.out` files as oracle ground truth. They are Dogwood's own output (Phase 0 harness check only).
- [ ] Build a hand-labeled trace set (stratified across families and edge cases).
- [ ] Get a second person to label a sample. Report Cohen's κ (target ≥ 0.8). *Deviation (2026-11-27):* labelers are AI annotators from different model families instead of two people, plus human adjudication of the items where they disagree with each other or with the oracle; reported as AI annotation, not human labels. **LLM-1 (GPT 6.2) done:** κ = 0.963 vs Oracle A on 55 of 56 items; its one disagreement (I049) and one "ambiguous" (I011) are kit-wording gaps, not oracle errors; the author adjudicated both in Oracle A's favour, and kit v2 adds a clarifying note to those requirements (`phase2/labeling/results-llm-1.md`). **LLM-2 (Qwen3.5-9B, kit v2) done 2026-12-12:** κ = 0.878 vs Oracle A on 50 of 56 items (6 unlabeled: the thinking looped until the 24,576-token limit; κ = 0.674 if those count as disagreements), κ = 0.831 vs LLM-1. Its 3 disagreements with Oracle A (I044, I045, I047) are labeler errors; no oracle error (`phase2/labeling/results-llm-2.md`). *Deviation:* the first LLM-2 run (greedy, 8,192 tokens) left 24 items unlabeled; the settings were changed before agreement was looked at, and that run is kept.
- [ ] Validate oracles with mutants: each oracle must reject known-bad traces. An oracle check that no mutant ever fails is suspect (OSS Verify: a property no change can make fail checks nothing).

**Exit criteria:** both oracles agree with each other and with human labels on the validation set.

---

## 7. Phase 3: Fault benchmark

### 7a. Seeded mutants (policy mutants, not engine mutants)

| Operator | What it changes |
|---|---|
| `REQ↔RESP` | Count requests instead of responses, or the reverse |
| `BOUND` | `>` ↔ `>=`, `<` ↔ `<=` |
| `WIN±1` | Window one unit longer or shorter |
| `DROP_KEY` | Remove a correlation key |
| `PIN` | Change the sharing key: swap among the `pinned` / `session-pinned` / `unpinned` schemas, or between `principal`, session and resource keys in the policy |
| `DROP_APPROVED` | Drop the `output.approved` condition |
| `FORMERLY↔SINCE` | Swap a `formerly` check for a `since` check, or the reverse |
| `DROP_GUARD` | Remove a "none since" (not-yet-consumed) guard |
| `POLARITY` | `when` ↔ `unless` on a temporal clause (real fault in AgentCore post Policy 7, acknowledged in Dogwood issue #15) |
| `CLAUSE_T` / `CLAUSE_F` | Replace a whole temporal clause with `true` / `false` (temporal version of Martin and Xie's RCT/RCF; it also models the vacuous-predicate fault in Strands Box PR #232) |
| `EFFECT` | `permit` ↔ `forbid` (Martin and Xie's CRE) |

Martin and Xie's other XACML operators do not carry over. CPC and CRC change combining algorithms, but Dogwood's combining rule is fixed (deny by default, forbid overrides). The target operators PSTT through RTF correspond roughly to widening or narrowing the scope (`principal`/`action`/`resource` in the policy head); add them only if the pilot shows scope faults. In their study, CPC and CRC were killed <11% of the time and Margrave-based equivalence detection was incomplete. So we use bounded exhaustive comparison to remove equivalent mutants, not change-impact analysis.

- [x] Target 150+ mutants across all requirements, in both strata. **Done: 836 validator-passing mutants** (325 core, 511 tau-bench) from 12 operators (`phase3/README.md`).
- [x] Remove equivalent mutants by bounded comparison against the original. **Done (2026-11-26):** lockstep search with SEQ, SEQ_AWARE, AWARE, CONC and EXH plus two heavier rechecks; 190 presumed equivalent within bounds. *Deviation:* they are **not** used as negative controls, because a later kill on one would be a missed classification, not a false alarm. Negative controls are the 58 reference policies only.
- [x] Label each mutant as *sequential-detectable* or *concurrency-only*. **Done:** 632 sequential-detectable, **14 concurrency-only** (5 core, 9 tau-bench; all with shrunk 3-4 call witnesses that need a call in flight). Pass 1 (light search) labeled 25 concurrency-only, of which 20 later had a sequential witness.
- [ ] Optional extra seeded mutants: a third party published 17 hand-written mutants of the NL-authoring-post policies (`AnchorFramework/tests/strands/semantic_mutants.py`). They may be reused as policy text only, after we label each one with our own oracles. Their author's detection numbers are not used.

### 7b. Real faults (for the coupling check)

Verified 2026-11-20. The set is small, so H3 also leans on the LLM arm.

| Source | Faults | Concurrency-only? |
|---|---|---|
| AgentCore "Securing" post | **Candidates** from a third-party write-up (Anchor, `AnchorFramework/examples/aws1`): empty-trajectory allow; Policy 7 polarity; Policy 2 keys on input not returned id; Policy 4 sums price-quote requests, not trades; action-name mismatch; one approval, two trades; off-by-one on $25,000. **Reproduced independently so far:** one approval, two trades (smoke 3). Policy 7 polarity is also acknowledged by a Dogwood maintainer (issue #15) | Only "one approval, two trades" |
| NL-authoring post | **Candidates** from the same write-up (`examples/aws2`): cap is per session (a new session resets it); refused attempts consume the cap. AWS says the second is deliberate, so it is bin 2, not bin 1. Not yet reproduced | No |
| Dogwood issue #15 | 8 findings. After withdrawals, Policy 7 polarity (acknowledged by a maintainer) remains. Refused-attempt counting is "by design" | No |
| Dogwood launch post | The response-summing transfer cap, shown by the authors as incorrect under concurrent requests | **Yes** |
| Strands Box PR #232 | A temporal predicate naming an action group validates but never matches (fail-open). Fixed by refusing such predicates; not reproducible on the canonical schema | No |
| LLM-authored policies (Phase 7) | To be generated | To be measured |

**Phase 3b results (2026-11-26, `phase3/README.md`):** 9 published or constructed policies (RF01-RF09) are all detected, and all are sequential-detectable: each published policy also has a sequential defect against its source-faithful reading. With those defects fixed, RF05c (single-use approval consumed on the response) is **concurrency-only** (AWARE 8/10 seeds, CONC 1/10, SEQ/SEQ_AWARE/EXH 0). RF02c stays sequential (accumulated approvals, a reading difference). F7 is not reproduced (needs a schema change). So the real-fault set has one concurrency-only item, which is why Phase 7 is required.

### 7c. Negative controls

- [x] Every reference policy is a negative control (all 58 agree with Oracle A under all four generators: `phase4/smoke.txt`). Presumed-equivalent mutants are not used (see 7a).
- [ ] Every generator runs on them at the same budget. Any bin-1 counterexample on a negative control is a false alarm.

**Exit criteria:** frozen mutant set, real-fault set and negative-control set, each with a ground-truth label.

---

## 8. Phase 4: Generators and harness ("dogtooth")

### Generators (all at equal budget)

1. **Random sequential:** each call completes before the next starts.
2. **Random concurrent:** uniform random linearizations of the same scenarios.
3. **Concurrency-aware PBT:** Hypothesis stateful testing (`RuleBasedStateMachine`) with targeted strategies (in-flight decisions, shared approvals, window edges, split amounts).
4. **Bounded exhaustive:** our own enumerator that replays *every* linearization of small scenarios (bounded agents, calls and amounts) on the official CLI. It tests the real engine with no translation into another formalism, so every fault it reports can be checked directly. This answers "why test when you could enumerate?" (Anchor is not used here; see Phase 0.)

### Coverage knobs to report

- Max in-flight depth
- Number of agents and sessions
- Ordering-constraint depth (in the PCT sense)

### Harness

- [ ] Outcome-contract fault injection for H-ERR (`phase1/requirements.json`): missing outcome, error delayed past later decisions, duplicated outcome, tool failure after a side effect. Report each `allowed`-reading policy's behavior under each.
- [ ] Session semantics: "per session" means all modeled agents in one logical harness session. Do not claim it for authenticated AgentCore deployments, where a session is also bound to caller identity.
- [ ] Thin pytest plugin over Hypothesis
- [ ] Pluggable engine adapters: Dogwood interpreter, Local Engine, EnfFlash or MonPoly
- [ ] Pluggable oracles
- [ ] Shrinking to a minimal counterexample (fewest events, fewest agents)
- [ ] Log every run: seed, generator, budget, mutant, verdicts, time to first kill
- [ ] Note: the Local Engine stamps its own timestamps, but the interpreter takes caller timestamps. To probe window edges, use the interpreter adapter.

**Exit criteria:** all four generators run end to end on the smoke-test requirement and pass the Phase 0 example conformance check.

---

## 9. Counterexample triage

Every shrunk counterexample goes into exactly one bin:

| Bin | Meaning | Counts toward fault detection? |
|---|---|---|
| 1. Policy fault | In-contract trace, one agreed reading, Dogwood disagrees with the oracle | **Yes** |
| 2. Spec ambiguity | Verdict differs between defensible readings (e.g., attempts vs outcomes when the rule does not say) | No. Reported as a construct-validity finding |
| 3. Engine deviation | Interpreter, Local Engine, or docs disagree with each other | No. Reported upstream |
| 4. Out-of-contract trace | Bad timestamps, duplicate responses, missing or foreign events | No. Separate robustness note |
| 5. Oracle or harness bug | Oracles disagree, or human label says the oracle is wrong | No. Fix and rerun |

- [ ] Triage a stratified sample by two people. Report κ.

---

## 10. Phase 5: Pilot

Goal: estimate effect sizes so the main study is sized properly.

- [x] Run all generators on about 30 mutants plus their negative controls. **Done (2026-11-26):** all 14 concurrency-only mutants + 16 sequential-detectable ones (spanning 22 requirements, both strata), 30 seeds, B10-B80; negative controls from `phase4/smoke.txt`. *Deviation:* mutants chosen by class, not by 5 + 3 requirements, because only 14 concurrency-only mutants exist.
- [x] Estimate per-mutant kill probabilities and variance (`phase5/README.md`, `phase5/pilot-analysis.txt`). On concurrency-only mutants at B80: AWARE 0.15, CONC 0.08, EXH 0.01, SEQ 0.00.
- [ ] Decide final seed count and budget levels from the pilot. **Proposal awaiting approval** in `phase5/README.md`: budgets to B320, 1,000 seeds for concurrency-only mutants and RF05c, a 160-mutant stratified sequential subset at 200 seeds (a deviation from "all mutants × 1,000 seeds" in Phase 6, for compute), about 22 hours.

---

## 11. Phase 6: Main experiment

**Run 2026-11-27/28 on DeepGPU3 (`phase6/README.md`).** 234,400 runs. H2 supported against SEQ and EXH at every budget (Holm p ≤ 0.016, pre-registered set of 13 concurrency-only mutants); against CONC, AWARE kills about twice as often but is significant only at B40 (p = 0.018; B80/B320 p ≈ 0.07). Negative controls: 0 counterexamples on 57 of 58 references; REF-T02's are a 24h-horizon approximation artifact (bin 2). Four Phase 3 "concurrency-only" mutants have sequential witnesses at B320 (search-bounded labels). *Deviations:* 160-mutant sequential subset at 200 seeds instead of all mutants × 1,000; T02 units excluded from H2; second engine not run. **R06 reading defect (decided 2026-11-29: keep the frozen reading).** The R06 reading counts approvals and payouts in a sliding 1h window, so after approval → payout → fresh approval, a second payout is refused once the first approval leaves the window while its payout has not (a false block by the reading). *Correction (2026-12-10, kill-direction replay):* this explains 200 of RF05c's 706 SEQ kills; the other 506 are "accumulated approvals" (two approvals, one payout, a second payout: allowed by the frozen reading, refused by RF05c's `since`; the same reading difference as RF02c). So RF05c is sequential-detectable under the frozen reading. RF05c's concurrency defect (two payouts in flight on one approval) is unaffected. The reading is not amended, because readings are pre-registered. **Kill direction (all 98,020 Phase 6 kills replayed):** 61% (AWARE) to 73% (CONC) of the concurrency-only kills are unsafe allows; the rest are false blocks (`phase6/README.md`, `phase6/direction.txt`).

- [ ] All requirements (core and tau-bench) × all mutants and negative controls × all generators
- [ ] At least 1,000 seeds per (generator, mutant, budget)
- [ ] Several budget levels so results show as curves, not one point
- [ ] Repeat a subset on a second engine (EnfFlash or MonPoly) to test generality
- [ ] Run generators on the real-fault set (H3)

---

## 12. Phase 7 (required): LLM-authored policies

- [ ] 3 models × 3 prompt templates × 5 samples per requirement (both strata; 47 requirements, about 2,100 generations)
- [ ] Models: 2 hosted API models from different vendors and 1 open-weight model (pinned weights, hosted). Record exact model IDs, dates, temperature and all prompts
- [ ] Templates: the AWS authoring guidance, plain English, and plain English plus the schema and one worked example
- [ ] Each prompt gives the English rule, the Cedar schema and the event schema; the model returns one policy. No repair loop in the main sample (a repair loop is a separate, labeled condition if time allows)
- [ ] Keep only policies that pass the validator (report the pass rate per model and template)
- [ ] Run them through the same oracles and generators; classify each fault as sequential-detectable or concurrency-only (Phase 3 method)
- [ ] Report a variance breakdown: model vs. prompt vs. sample
- [ ] The validator-passing, oracle-failing policies join the real-fault set for H3 (labeled "LLM-authored", separate from published faults)
- [ ] Gate: provider, keys and a spending cap are approved by the author before any call; cost estimate from current pricing first

**Status change (2026-11-26): required.** The real-fault set (Phase 3b) has 11 entries; every published policy fails sequentially first, and only one fault is concurrency-only (RF05c, derived). Without this arm H3 has almost no power, and the project has no AI in the loop.

**Pilot 1 (2026-11-29, `phase7/README.md`):** templates frozen (`phase7/FREEZE.json`). Qwen3.5-9B on DeepGPU3, 5 requirements × 3 templates × 5 samples: only 5 of 75 policies pass `dogwood validate` (most errors are base Cedar syntax, e.g. a `namespace` wrapper); 2 of the 5 valid ones have a sequential fault. Open decision before the main run: how to raise validity (validator-feedback repair turns, a larger model, thinking mode).

**Pilot 2 (repair turns, decided 2026-11-29):** up to 3 validator-feedback turns (fixed text, templates unchanged). Validity 5 → 16 of 75 (21%); R15, T01 and T03 stay at or near 0. 7 of the 16 valid policies have a sequential fault (valid but wrong); none concurrency-only in this sample. *Deviation:* repair turns added after pilot 1, before the main run; validity is reported both at the first reply and after repair. Next decision: a larger model (Qwen3.5-27B, 4-bit).

**Pilot 3 (Qwen3.5-27B-GPTQ-Int4, 2026-12-13, `phase7/README.md`):** run on Modal (one H100) because DeepGPU3 had no free GPUs; same code, prompts, seeds and repair text, pinned weights checked by hash (about $0.45). Validity 59 of 75 (79%; first reply 40). 44 of the 59 have a sequential fault, none concurrency-only. Our check of the witnesses: 27 are clear faults; 17 depend on traces a real system would not produce (10 R06: the approval's output claim id differs from its input id; 7 T03: the cited confirmation id was never issued; the generator draws these fields independently). *Deviation:* generation moved from DeepGPU3 to Modal (tensor parallel 1, PyTorch sampler instead of FlashInfer, CUDA graphs on). **Realism rule (decided 2026-12-13, before the main run):** the frozen scoring stays primary; every valid policy is also scored on consistent-fields traces (responses echo request fields; cited ids are ones issued earlier in the session for that action; the shrinker keeps their issuers). A fault counts as an LLM fault only if both scorings find one ("confirmed"); frozen-only faults are reported as "realism-dependent" (`phase7/realism.py`, `phase7/README.md`). The mode is off in Phases 4-6 (a frozen rescoring of pilot 3 is identical on 75 of 75 rows). Under the rule: 27B 38 confirmed + 6 realism-dependent (all T03) of 59 valid; 9B 7 confirmed of 16. All confirmed faults are sequential. Open decision before the main run: the main-run models.

**Main run (2026-12-13/14, `phase7/README.md`).** Three open-weight models (Qwen3.5-27B GPTQ-Int4, Gemma 4 31B, Mistral Small 3.2 24B) on Modal, 55 requirements × 3 templates × 5 samples = 2,475 generations (about $7). Validity after repair: Gemma 93%, Qwen 82%, Mistral 60% (first reply 26%, 47%, 24%). 1,272 of 1,944 valid policies (65%) have a confirmed fault; 23 are concurrency-only (R27 12, R09 9, R07 1, T16 1; all unsafe allows), the first concurrency-only LLM faults in the project. **H4:** part 1 supported (both fault classes; the concurrency-only ones follow the Phase 3 single-use and freshness patterns). Part 2 (more variance between prompts than within) holds for Gemma only (84% between); Qwen 28%, Mistral 23%, pooled 46% (CI of the difference includes 0). The requirement and the model × requirement pair dominate; the template explains 0.1%. **H3 (`phase7/h3.py`, consistent mode):** on the 23 concurrency-only LLM faults the ranking is AWARE > CONC > EXH > SEQ at every budget (B320: 0.63, 0.35, 0.09, 0.00; Holm p ≤ 0.0001 over 23 faults). But the 23 are only 5 distinct behaviours (AWARE best on 4; it misses the T16 lookup-order fault), so no test over behaviours can reach significance (p = 0.125). Supported in direction, thin in number. Frozen mode: AWARE still first (B320 0.91 vs SEQ 0.85). *Deviations:* open-weight only instead of 2 hosted + 1 open (author's decision); repair turns in the main sample; 55 requirements (the 8 `-ext` variants included); scoring made resumable after a DeepGPU3 reboot.

---

## 12b. Phase 8 (exploratory): Real-agent traces

Question: do real LLM agents produce the overlap patterns that expose these faults, and would the faulty policies let something harmful through on their traces? This phase is **exploratory**: no pre-registered hypothesis, descriptive statistics only, and it does not change H1-H4.

- [ ] Agent: an LLM agent with parallel tool calling enabled, on mocked tools (no real money, accounts or users). Domains: tau-bench retail and airline tasks plus a few claims and banking tasks written for our schemas (for example "pay these two invoices", "refund both orders")
- [ ] Size: 2 models × about 100 tasks × 3 trials (much smaller than Phase 7)
- [ ] Record every tool call as request and response/error events with real timestamps and in-flight overlap, in the Phase 1 trace format
- [ ] Measure overlap: share of episodes with 2+ governed calls in flight; share with 2+ same-key governed calls in flight; gap between request and completion
- [ ] Replay the traces through the reference policies, the concurrency-only mutants, RF05c and the Phase 7 faulty policies; count unsafe allows and false blocks against Oracle A
- [ ] Report separately: episodes where the agent was simply asked to do two things, and episodes with induced pressure (prompts that invite parallel calls)
- [ ] Gate: same provider, key and budget approval as Phase 7

Threat: an agent that never overlaps calls would show low exposure; report that as a finding (exposure depends on the agent framework), not as proof of safety.

**Run 2026-12-14 (`phase8/README.md`).** Qwen3.5-27B and Gemma 4 31B on Modal (vLLM, parallel tool calls, mocked tools with random latency), 49 scenarios × 2 variants × 3 trials = 588 episodes, about $2. Overlap: 2+ governed calls in flight in 59% of episodes, 2+ on the same key in 28% (pressure raises Qwen from 49% to 88% of episodes with parallel calls). Replay: 0 mismatches on the 58 reference policies (4,833 pairs); RF05c never exposed; 73% of the 1,272 confirmed LLM-faulty policies disagree with the oracle on at least one episode, and 136 episodes contain overlap-dependent mismatches (1,085 unsafe allows that serial calls would not cause). The 23 concurrency-only LLM faults are exposed once: 12 R27 policies wrongly allow a payout in one Gemma episode in which the agent ran the status review and the approval in parallel. *Deviations:* 98 tasks written for our 7 domains (tau-bench tasks adapted, not reused); open-weight models only. *Limits:* open-loop replay, mocked tools, rules in the system prompt, single user turn.

---

## 13. Analysis plan

### Metrics

| Metric | Definition |
|---|---|
| Robustness failure rate | Among validator-passing policies, share that are not linearization-robust (with CI). Reported separately for sequential-only and concurrency-only faults, and per stratum |
| Kill probability | Per mutant, per generator, per budget |
| False-alarm rate | Per generator, share of runs on negative controls that produce a bin-1 counterexample (should be 0) |
| Time to first violation | Decisions until first bin-1 counterexample, censored at budget |
| Counterexample size | Events and agents in the shrunk trace |
| Unsafe-allow rate | Engine allows, oracle denies |
| False-block rate | Engine denies, oracle allows |

### Statistics

- **Provenance:** every result is reported separately for source-faithful, restricted-projection, synthetic-extension and static-control requirements. Only source-faithful results support claims about faults in published policies.
- **Unit of analysis:** (requirement, mutant) pair, not the trace. Requirements that share a `rule_group` (controlled variants of one rule, e.g. R21/R22) are clustered, not treated as independent samples
- **Per-mutant kill rates:** Fisher exact test
- **Paired kills on shared seeds:** McNemar's test
- **Across mutants:** Wilcoxon signed-rank on per-mutant detection rates, or a mixed-effects logistic model with random effects for requirement, mutant and stratum
- **Time to first violation:** Kaplan-Meier curves plus Vargha-Delaney A12
- **Multiple comparisons:** Holm correction
- **Confidence intervals:** bootstrap, clustered by requirement

### Decision points

- If H2 shows small or no differences: pivot to the fault taxonomy and its prevalence in LLM-authored policies.
- If the smoke test fails to show a shared-cap fault: check the schema and session scoping first, then lean on the settled-plus-current, approval-reuse and boundary classes.
- Add counterexample-guided repair only after the generator comparison is solid.

---

## 14. Threats to validity

| Threat | Mitigation |
|---|---|
| "Dogwood already prevents this" | State the engine contract up front. Target only policy and schema faults. Dogwood's own guide says invocations are not atomic |
| "It's just TOCTOU" | Use request vs. response as a calibration case (the launch post already shows it). Put novelty in scope, approval, settled-plus-current, boundary and false-block classes, plus the comparison |
| "You tested shuffled traces, not real races" | Say plainly that we test policy semantics under modeled overlap (Section 1) |
| Oracle circularity | Pre-registered readings, two independent oracles, human labels with κ. Dogwood's `expected.out` files are used only for harness checks |
| Generator that flags everything | Negative controls and a false-alarm rate |
| Too synthetic | Real-fault set, tau-bench stratum, LLM-authored policies |
| tau-bench rules adapted by us | Pre-registered readings; cross-check against Agent-C's encodings; report kept and dropped counts |
| Only about Dogwood | Repeat a subset on EnfFlash or MonPoly. Frame results for past-time MFOTL-style policies |
| Moving target | Pin commits and record them. v1.2.0 changed pin semantics |
| Seed sensitivity | 1,000+ seeds, report variance |
| Prompt sensitivity | Multiple templates in the LLM arm, variance breakdown |
| "Where is the AI?" (no AI in the loop) | LLMs author policies (Phase 7, required); real LLM-agent traces (Phase 8, exploratory). Phases 2-6 are the calibrated instrument that judges them |
| Model drift (hosted models change) | Record exact model IDs and dates; include one open-weight model with pinned weights |
| Mocked tools differ from production | State it; Phase 8 is exploratory and measures exposure, not incident rates |
| A frozen reading is itself wrong (found: R06 sliding-window false block) | Keep pre-registered readings unchanged; report each defect found, with its witness, and which results it affects |
| Search-based classification | "Concurrency-only" means no sequential witness found within stated bounds; heavier sequential recheck of that class; shrunk witnesses reported |

---

## 15. Novelty claim (use this wording)

> To our knowledge, this is the first controlled comparison of interleaving-aware, property-based trace generation against sequential and random baselines, and against bounded exhaustive checking, for exposing policy-level faults in history-dependent agent authorization policies. We also provide a taxonomy of temporal-policy faults that only appear under overlapping or multi-agent executions.

Avoid: "first tool to test Dogwood" or "first to show validated policies are wrong." Anchor, AWS's own posts and Dogwood issue #15 got there first.

---

## 16. Related work to position against

- **Closest:** Dogwood issue #15; AWS Dogwood, Local Engine, AgentCore and NL-authoring posts. Also a community TLA+ tool, Anchor: a single-author hackathon project, not peer-reviewed. Cite it only for what its own documentation states: it assumes each response is recorded before the next request and does not model several principals per session. Do not cite its verdicts
- **Valid but wrong, non-temporal:** AutoCedar (89.0% vs 66.0% equivalence to gold), RAISE / CedarInstruct, TLA+-Bench
- **NL to temporal logic:** nl2spec, NeuroNL2LTL (71.6% of its errors pass the satisfiability filter; that is about 52% of all instances, not 71.6%)
- **Agent enforcement:** Agent-C (uses tau-bench retail and airline), AgentSpec, AgentLTL, ContrAgent, CaMeLoT, Soteria, AgentMandate
- **Agent TOCTOU:** "Temporary Authority, Permanent Effects" (commit-time authorization)
- **Runtime verification:** MonPoly / MFOTL, out-of-order monitoring (Basin, Klaedtke, Zălinescu), EnfFlash (uses Dogwood as a baseline, including on AgentDojo banking)
- **Concurrency testing:** PCT, CHESS, Jepsen / Elle, Razzer
- **Policy mutation testing:** Martin and Xie (WWW 2007, XACML); survey by Hwang, Martin, Xie, Hu
- **Mutants as real-fault proxies:** Just et al. (FSE 2014)
- **Stats for randomized SE:** Arcuri and Briand
- **Measurement:** Jacobs and Wallach (construct validity)
- **Practitioner invariants:** Replit Agent Habitat; NVIDIA OpenShell prover as a static contrast

Dropped: FLARE and Themis. No matching agent-policy paper was found under either name.

---

## 17. Deliverables

- [ ] Engine contract note (Phase 0)
- [ ] Frozen requirements (core and tau-bench) with interpretations and a datasheet
- [ ] Two oracles plus validation report (κ)
- [ ] Mutant, real-fault and negative-control benchmark
- [ ] dogtooth: open-source pytest plugin with engine and oracle adapters
- [ ] Results: budget curves, kill rates, false-alarm rates, triage counts, fault taxonomy
- [ ] LLM-authored policy set with prompts, model IDs and per-policy verdicts (Phase 7)
- [ ] Real-agent trace set with overlap statistics and replay results (Phase 8)
- [ ] Final report

---

## 18. Open questions

Resolved by reading the sources (2026-11-20):

- *Does AgentCore use the same principal pin as open-source Dogwood?* No. AgentCore keys history on (end-user identity, session ID). Open-source Dogwood defaults to a `callerPrincipal` pin.
- *Can several principals share one AgentCore session?* No. Different identities with the same session ID are separate sessions. AgentCore allows one concurrent authorization request per session. A cap shared across agents or sessions cannot be enforced in AgentCore (NL-authoring post).
- *Does Anchor model multiple principals or in-flight requests?* No to both, by its own documentation. In Phase 0 it found none of the three smoke-test faults and gave two wrong verdicts. It is dropped as a baseline; generator 4 is our own enumerator on the official CLI.

Still open:

- Can Dogwood express "approved in-flight plus completed" cleanly? The official idiom is settled responses plus the current request. Smoke test 2 checks whether it misses other allowed requests still in flight, and at what cost (false blocks vs. unsafe allows).
- Does the Local Engine, used with several agents sharing one engine, behave like the unpinned or pinned schema for a given policy? Test this in Phase 0.
