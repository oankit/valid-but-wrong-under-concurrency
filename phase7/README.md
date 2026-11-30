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
