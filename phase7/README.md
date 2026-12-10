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
