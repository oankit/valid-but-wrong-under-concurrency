# Phase 7: LLM-authored policies

Prompt templates A (guide chapter 4 without its authoring section), B (A + 3 official example
policies) and C (A + the guide's authoring section) are **frozen** (2026-11-29, `prompts.py`,
hashes in `FREEZE.json`; 55 requirements × 3 templates, all buildable). `generate.py` runs a
local open-weight model with vLLM; `score.py` extracts, validates and tests each policy in
oracle mode against Oracle A (SEQ / SEQ_AWARE first, then AWARE / CONC / EXH).

## Pilot 1 (2026-11-29, DeepGPU3)

Qwen3.5-9B (fp16, vLLM 0.34.0, tensor parallel 4 on RTX 2080 Ti, thinking off, temperature
0.7, top-p 0.8, max 2,048 output tokens), requirements R06, R12, R15, T01, T03 × templates A, B,
C × 5 samples = 75 generations. Load 214 s, generation 204 s. Prompts 14.2k-17.2k tokens; median
reply 425 tokens; 3 replies hit the 2,048-token limit. Scoring: 20 seeds per generator, B160.
Files: `gen/pilot-qwen3.5-9b.jsonl` (raw replies), `gen/pilot-qwen3.5-9b.scores.jsonl`.

| Status | Count |
|---|---|
| no policy (no code block) | 3 |
| **invalid** (fails `dogwood validate`) | **67** |
| valid, fault found (sequential) | 2 (R06 B, R12 B; both false blocks) |
| valid, no fault found | 3 (all R12) |

By template: A 3 valid of 25, B 2, C 1. By requirement: only R06 (1) and R12 (4) produced a
valid policy; R15, T01, T03 produced none.

Most common validator errors (first error per policy): a Cedar `namespace { ... }` wrapper (12);
unfinished expression at end of input (6); action scope without a namespaced action reference
(5); `!=` in the scope (4); wrong field-binding syntax (`tp`, `pin`, `|`; 10); a free variable in a
temporal condition (3). Most are **base Cedar syntax** errors, not temporal-logic errors: the
prompts contain only chapter 4 (temporal expressions), not the Cedar policy basics.

**Reading:** at about 7% validity, the main generation (2,475 prompts for 3 models) would give
too few valid policies to test H4. The protocol needs a decision before the main run (see the
research plan, Phase 7).

## Pilot 2: validator repair turns (2026-11-29, DeepGPU3; scored 2026-12-10)

Decision (author, 2026-11-29): add up to 3 repair turns. The templates are unchanged; the repair
text is fixed in `prompts.py` (`REPAIR_*`, `diagnose`, `repair_messages`): the model gets its
original prompt, its last reply, and the validator's errors (message, line and column span,
source lines, help; at most 3). Same model, requirements, templates and seeds as pilot 1.
`generate.py` keeps every attempt. Load 190 s, generation 1,146 s (4 rounds).
Files: `gen/pilot2-qwen3.5-9b-repair.jsonl`, `gen/pilot2-qwen3.5-9b-repair.scores.jsonl`.

| Round | Generated | Became valid |
|---|---|---|
| 0 (first reply) | 75 | 5 (same as pilot 1) |
| 1 | 70 | 3 |
| 2 | 67 | 4 |
| 3 | 63 | 4 |
| **Total** | | **16 of 75 (21%)** |

Valid by requirement: R12 9/15, R06 5/15, T01 1, T03 1, R15 0. By template: A 5, B 7, C 4. Of
the 59 never-valid generations, 13 kept the same first error in all 4 rounds.

**Oracle results for the 16 valid policies** (20 seeds per generator, B160):

| Result | Count | Detail |
|---|---|---|
| fault, sequential | **7** | R06 ×4 (3 unsafe allow, 1 false block), R12 ×3 (2 false block, 1 unsafe allow); all found by SEQ, shrunk witnesses of 1-6 calls, nothing in flight |
| fault, concurrency-only | 0 | |
| no fault found | 9 | R12 ×5, R06, T01, T03 (within the stated bounds) |

**Reading:** repair turns triple validity (5 → 16) but the harder requirements (R15 sum cap,
T01, T03) stay at or near 0 with a 9B model. Among the policies that pass the validator,
**7 of 16 (44%) are valid but wrong** already in sequential runs; no concurrency-only fault was
found in this small sample. Checked: the R12 "no fault found" policies that have no principal
filter are correct, because R12 uses the pinned event schema (`pin callerPrincipal`), which makes
every count per agent already.

## Pilot 3: Qwen3.5-27B, 4-bit, on Modal (2026-12-13)

DeepGPU3 had no 4 free GPUs for two days and then rebooted, so this pilot ran on Modal
(`modal_app.py`; one H100 80 GB; same `generate.py`, vLLM 0.34.0, prompts, seeds and repair
text as pilot 2). Model: `Qwen/Qwen3.5-27B-GPTQ-Int4` at the revision pinned in `models.json`;
every file was checked against the hashes of the DeepGPU3 copy (25 of 25 match). Scoring ran on
DeepGPU3 (CPU), with the same settings as pilot 2 (20 seeds per generator, B160).
Files: `gen/pilot3-qwen3.5-27b-modal.jsonl`, `gen/pilot3-qwen3.5-27b-modal.scores.jsonl`.

*Platform differences from pilots 1-2* (recorded in every row): tensor parallel 1 instead of 4;
CUDA graphs on; vLLM's PyTorch sampler instead of FlashInfer's (`VLLM_USE_FLASHINFER_SAMPLER=0`,
because FlashInfer could not compile its kernel in the image); the Triton kernel for the
linear-attention prefill; `max_num_seqs` 256. Sampling settings are unchanged. Prompt hashes
and seeds are identical to pilot 2 (checked). Load 165 s, generation 149 s; about 6 H100
minutes, about $0.45.

| Round | Generated | Became valid |
|---|---|---|
| 0 (first reply) | 75 | 40 |
| 1 | 35 | 13 |
| 2 | 22 | 5 |
| 3 | 17 | 1 |
| **Total** | | **59 of 75 (79%)** (9B: 16) |

Valid by requirement: R12 15/15, R06 15, T03 12, R15 13, T01 4. By template: A 19, B 20, C 20.
Of the 16 never-valid policies, 11 are T01; most stop on an invented `|` binding syntax inside
`exists` or a temporal block.

**Oracle results for the 59 valid policies:**

| Result | Count |
|---|---|
| fault, sequential | **44** (all found by SEQ; shrunk witnesses of 1-6 calls; nothing in flight) |
| fault, concurrency-only | 0 |
| no fault found | 15 (R12 8, T01 4, R15 2, R06 1) |

**Check of the 44 witnesses (author's analysis, 2026-12-13).** We read one witness per class:

| Class | Count | What the policy does | Verdict |
|---|---|---|---|
| R06 unsafe allow | 4 | counts approvals with `approved: false` | real fault |
| R12 false block | 5 | `count < 5` includes the current request: the 5th transfer is refused (4); one adds an amount cap | real fault |
| R12 unsafe allow | 2 | counts only transfers with the same account, destination and amount | real fault |
| R15 false block | 9 | the sum already includes the current request and adds it again: a single 5,000 transfer is refused | real fault |
| R15 / T03 unsafe allow | 2 / 5 | a blanket `permit(principal, action, resource)` allows everything | real fault |
| **R06 false block** | **10** | matches the approval by `input.claimId`; Oracle A and the reference use `output.claimId`. Every witness has an approval response whose output id differs from its input id | **harness realism** |
| **T03 false block** | **7** | requires the cited `confirmation_id` to equal the issued one; the frozen T03 key is action + order + details (the id binding is T03-ext). Every witness cites an id that no confirmation issued | **reading-dependent** |

The trace generator draws output fields independently of input fields, and draws the cited
confirmation id at random (the T17 `mb` / `gb_amount` note in `phase2/labeling/results-llm-1.md`
is the same class). A real system would not return a different claim id, and a real agent would
cite the id it received. Scoring stops at the first counterexample, so a flagged policy may
still have a real fault that was not reached.

## Realism rule (decided by the author 2026-12-13, before the main run)

The primary scoring is unchanged (frozen generator, pre-registered). In addition, every valid
policy is scored with the same search (same generators, seeds and budget) on
**consistent-fields traces** (`score.py --consistent`; `phase4/generators.py` `CONSISTENT`):

- a response field with the same name as a request field echoes the request's value;
- a fresh id output (for example `confirmation_id`) is always fresh;
- a request that cites such an id cites one issued earlier **in the same session**: the latest
  one issued for this action and these fields, else any issued in the session;
- the shrinker keeps the call that issued each cited id, so the witness stays realistic.

`realism.py` combines the two scorings. Final labels:

| Label | Meaning | Counted as an LLM fault |
|---|---|---|
| fault (confirmed) | fault in both scorings; class and witness from the consistent scoring | yes |
| fault (realism-dependent) | fault only on frozen traces | no (reported apart) |
| fault (consistent only) | fault only on consistent traces | reported apart |
| no fault found | in both | no |

Witness flags (`io-mismatch`, `unissued-id`) are descriptive only. With the mode off, the code
gives the same results as before: a frozen rescoring of pilot 3 matches the stored scores on 75
of 75 rows. Phases 4-6 do not use the mode.

Building the mode took three corrections, each found by reading witnesses: (1) the first
version let the agent cite any issued id, also one for another order; (2) the shrinker removed
the call that issued the cited id; (3) the agent could cite an older confirmation outside the
24h window, or one from another session. The rule above is the corrected version; it is now
fixed for the main run.

**Pilot results under the rule** (`gen/*.consistent.scores.jsonl`, `gen/*.realism.jsonl`):

| | 9B (pilot 2) | 27B (pilot 3) |
|---|---|---|
| valid policies | 16 | 59 |
| fault (confirmed) | 7 (all sequential) | **38** (all sequential: 21 false block, 17 unsafe allow) |
| fault (realism-dependent) | 0 | 6 (all T03 false blocks: the policy requires the cited confirmation id) |
| no fault found | 9 | 15 |

All 38 confirmed witnesses have no realism flag. The 10 R06 policies whose frozen witness had
an id mismatch are confirmed on consistent traces with other witnesses (for example two
approvals, one payout, and a refused second payout; the reading allows it).

**Reading:** the 27B model passes the validator 79% of the time (9B: 21%), and 64% of its
valid policies (38 of 59) have a confirmed sequential fault. No concurrency-only fault was
found in either pilot. Open decision before the main run: the main-run models.
