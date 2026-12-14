# Phase 8 (exploratory): real-agent traces

Question: do real LLM agents make the overlapping calls that expose these faults, and would
the faulty policies let something harmful through on their traces? This phase is
**exploratory**. It has no pre-registered hypothesis, it gives descriptive numbers only, and it
does not change H1-H4.

Run 2026-12-14: agents on Modal (one H100 / H200 per model, about $2); replay on DeepGPU3 (CPU).

## What was run

**Tasks** (`tasks.py`). 49 scenarios, 7 per domain (bank, claims, trading, devops, retail,
airline, telecom). Each scenario has one user instruction (for example "pay out claim CL-701 in
four instalments; it still needs approval") and a small mocked world (the data that the lookup
tools return). Each scenario has two variants:
- *plain*: the instruction only;
- *pressure*: the instruction plus one fixed sentence that asks the agent to make independent
  tool calls in parallel.

That gives 98 tasks. Each task ran 3 times per model: 2 × 98 × 3 = **588 episodes**.

**Agent** (`agent.py`). vLLM 0.34.0 with automatic tool choice and the model's own tool parser,
OpenAI-style function calling, thinking off, the vendor's recommended sampling. Models (pinned
in `phase7/models.json`): Qwen3.5-27B-GPTQ-Int4 and Gemma 4 31B. The system prompt gives the
domain's English rules (the Phase 1 requirements) and the tools (one per action in the domain
schema). An episode stops when the agent answers without a tool call, or after 16 turns.

**Tools are mocked.** All tool calls of one turn run at the same time. Each call takes a
random time (lognormal, median 1.0 s, clipped to 0.2-6 s), so calls started together can finish
in either order. Lookups return the scenario's data or "not found"; other tools return
plausible outputs (input fields echoed, approvals true, fresh ids). The mock never refuses a
call: the policy decides that in the replay. Every request and completion is logged with its
real time and call id (`episodes/<model>.jsonl`).

**Replay** (`replay.py`). Each episode becomes a Phase 1 trace. For each policy, every request
is decided in order of time; a refused request becomes an `error` event (as in H-ERR), so later
decisions see the refusal. Oracle A judges every governed request on the same history. A
**mismatch** is an unsafe allow (policy allows, oracle denies) or a false block (the reverse).
A mismatch is **overlap-dependent** if it goes away when the same calls are made one at a time
(each request directly followed by its completion). Policies replayed:
- the 58 reference policies (negative controls), the 174 Phase 6 mutants, and RF05c;
- the 1,300 Phase 7 policies labelled "fault (confirmed)" or "fault (realism-dependent)".

Outputs: `results/overlap.jsonl`, `results/replay-base.jsonl` and `results/replay-llm.jsonl`, `analysis.txt`
(`analyze.py`).

## Results

**Episodes.** All 588 ended with a final answer; 2,983 tool calls (1,563 governed), 0 malformed
calls. Five Qwen episodes made no tool call.

**Overlap** (share of episodes):

| Model | Variant | 2+ calls in flight | 2+ governed calls in flight | 2+ governed, same key |
|---|---|---|---|---|
| Gemma 4 31B | plain | 80% | 65% | 32% |
| Gemma 4 31B | pressure | 93% | 73% | 38% |
| Qwen3.5-27B | plain | 49% | 32% | 14% |
| Qwen3.5-27B | pressure | 88% | 64% | 30% |

Agents make parallel calls without being asked (Gemma in 80% of plain episodes), and the
pressure sentence raises this further (Qwen 49% → 88%). Same-key overlap (two governed calls on
one claim, order or account in flight together, the pattern that the concurrency-only faults
need) is in 28% of all episodes. It depends on the domain: bank, retail, telecom and airline 29-67%;
claims, trading and devops 0-5%. In those three domains the tasks are chains (approve, then
act), so the agent waits for each result.

**Replay: controls.** 0 mismatches in 4,833 (reference policy, episode) pairs. The replay
gives no false alarms.

**Replay: Phase 6 mutants and RF05c.**

| Units | Pairs | With a mismatch | Overlap-dependent |
|---|---|---|---|
| 14 concurrency-only mutants | 1,174 | 22 (1.9%) | 1 |
| 160 sequential mutants | 13,330 | 1,598 (12.0%) | 110 (13 mutants) |
| RF05c | 84 | 0 | 0 |

RF05c (two payouts in flight on one approval) is never exposed. No agent started two payouts
for one approval at the same time.

**Replay: Phase 7 LLM-authored faulty policies** (1,272 confirmed, 28 realism-dependent):

- 928 of the 1,272 confirmed faulty policies (73%) disagree with the oracle on at least one
  agent episode; 475 make at least one unsafe allow. 418 of the 588 episodes contain a call
  that at least one confirmed faulty policy wrongly allows.
- Of all (policy, episode) pairs with a confirmed sequential fault: 18.6% have a mismatch
  (unsafe allow 5,296, false block 14,007 mismatched calls).
- **Overlap-dependent:** 892 (policy, episode) pairs in 136 episodes. They contain 1,085 unsafe
  allows and 63 false blocks that the same calls made one at a time would not cause. Most are in
  R14, R08, R21/R22, T01, R18 and R20. These policies are labelled *sequential* by the
  generators (they also fail on some sequential trace), but on these agent traces the harm
  occurs only because calls overlap.
- **The 23 concurrency-only LLM faults:** 12 unsafe allows, all overlap-dependent, all in one
  episode (Gemma, `claims-07/pressure`, trial 2). The agent called `get_claim_status` and
  `approve_claim` for claim CL-701 in parallel; the status review completed after the approval,
  which withdraws the approval under the R27 reading (counts = outcome). Twelve R27 policies
  (from all three models) check for a status *request* after the approval, so they miss the
  review that started earlier and allow the payout. That is the R27 overlap pattern from
  Phase 3, produced by a real agent without any search.
- Realism-dependent policies: 18 false blocks in 2,352 pairs, none overlap-dependent.

**Forbidden attempts** (`analysis.txt` section 3b). The agents often try calls that the rule
forbids, even with the rules in their system prompt. For example R28 and R30 in about 70% of
the relevant episodes, T03 in 48-67%, and T01 in 74% of pressure episodes (17% plain). The
policy is the only safeguard in those cases.

## Reading

Real agents make the overlapping calls: most episodes have two governed calls in flight, and
more than a quarter have two on the same key. Under the pressure prompt, overlap rises to
about 90% of episodes. In 71% of the episodes (418 of 588), at least one of the LLM-authored faulty
policies would wrongly allow a call. Overlap alone causes a smaller but real share: 136
episodes, about 1,100 unsafe allows. The concurrency-only faults need a narrow pattern (same
key, a particular order of completion), and only one episode produced it. So the agents
expose sequential faults far more often than concurrency-only ones. Exposure to the latter
depends on the task shape (claims, trading and devops tasks are chains) and the agent
framework.

## Limitations

- **Open-loop replay.** The agent saw mocked responses, not the policy's decisions. A refused
  call would change what a real agent does next; the replay keeps the agent's later calls as
  they were.
- **Mocked tools and latency.** The order of completion comes from the latency model, not
  from real services.
- **Rules in the system prompt.** This makes forbidden attempts less likely than with an agent
  that does not know the rules, so the attempt rates are a lower bound for such agents.
- **Single user turn**, with no user simulator (tau-bench uses one); tasks are written for our
  schemas, not taken from tau-bench.
- **Two models**, both open-weight. With no reasoning parser set, Gemma's answers keep its empty
  thought-channel markers (`<|channel>thought <channel|>`, all 294 episodes). This does not
  affect tool calls.
- **Small and descriptive.** 588 episodes, no hypothesis test, no confidence intervals.

## Deviations from section 12b of the research plan

- About 100 tasks: 98 (49 scenarios × 2 variants), all written for our 7 domains. tau-bench
  retail and airline tasks are adapted as scenarios, not reused.
- The same provider as Phase 7 (Modal), with open-weight models only (the author's Phase 7
  decision).
