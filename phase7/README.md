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

## Main run (2026-12-13/14, Modal; scored on DeepGPU3)

**Models (decided by the author 2026-12-13: open-weight only).** Three vendors, pinned by
revision and per-file hash in `models.json`, all Apache-2.0 and ungated:

| Model | Weights | GPU | Run settings |
|---|---|---|---|
| `qwen3.5-27b-gptq-int4` | Qwen/Qwen3.5-27B-GPTQ-Int4 @ 8f0c09f | H100 | fp16, GDN prefill triton |
| `gemma-4-31b-it` | google/gemma-4-31B-it @ 842da37 | H200 | bf16 |
| `mistral-small-3.2-24b` | mistralai/Mistral-Small-3.2-24B-Instruct-2506 @ 95a6d26 | H100 | bf16, Mistral tokenizer format |

Design: 55 requirements (30 core, 25 tau-bench incl. `-ext`) × 3 templates × 5 samples × 3
models = 2,475 generations, with the frozen prompts (all 2,475 prompt hashes match
`FREEZE.json`), the pilot-2 repair turns (up to 3), thinking off, CUDA graphs on. Outputs:
`gen/main/<model>-{R,T}.jsonl`; Modal cost about $7. Each valid policy is scored twice
(`score.py`, 20 seeds, budget 160; frozen and `--consistent`), combined by `realism.py`
(`gen/main/*.realism.jsonl`), and summarised by `analyze.py` (`main-analysis.txt`).

*Deviations from the plan (section 12 of `research-plan.md`):* (1) three open-weight models
instead of two hosted and one open-weight (author's decision); (2) repair turns in the main
sample (decided after pilot 1); validity is reported at the first reply and after repair;
(3) 55 requirements instead of 47 (the 8 `-ext` variants are included); (4) DeepGPU3 rebooted
during scoring; `score.py` now saves each row and resumes (kill-and-resume test identical on
75 of 75 pilot-3 rows).

**Validity** (`dogwood validate`):

| Model | First reply | After repair |
|---|---|---|
| Qwen3.5-27B | 388/825 (47%) | 675/825 (82%) |
| Gemma 4 31B | 212/825 (26%) | 771/825 (93%) |
| Mistral Small 3.2 | 194/825 (24%) | 498/825 (60%) |

**Final labels** (realism rule):

| Model | fault (confirmed) | realism-dependent | consistent only | no fault found | invalid / no policy |
|---|---|---|---|---|---|
| Qwen3.5-27B | 494 | 16 | 0 | 165 | 150 |
| Gemma 4 31B | 392 | 6 | 15 | 358 | 54 |
| Mistral Small 3.2 | 386 | 6 | 0 | 106 | 327 |
| all | **1,272** | 28 | 15 | 629 | 531 |

**Valid but wrong.** 1,272 of 1,944 valid policies (65.4%) have a confirmed fault: Qwen 73%,
Mistral 78%, Gemma 51% of their valid policies. As a share of all generations: 51%.

**Fault classes (H4, first part).** Of the 1,272 confirmed faults, 1,249 are
sequential-detectable and **23 are concurrency-only** (all unsafe allows): R27 12, R09 9, R07 1,
T16 1 (Gemma 12, Qwen 9, Mistral 2). They are the same classes as the Phase 3 mutants:
- *Single use counted on completion* (R09, R07): the policy counts an approval as used only when
  the delete or trade completes, so a second call started while the first is in flight passes
  (the RF05c pattern).
- *Order of completion* (R27, T16): two calls complete in the other order from their start, and
  the policy takes "the latest" by completion where the reading takes it by request.
21 of the 23 are sequential on frozen traces, but every such frozen witness uses a trace that a
real system would not produce (12 have an output id that differs from the input id; in the
others the deletion cites an approval id before that id was issued). Under the realism rule,
the class comes from the consistent scoring.

**Variance breakdown (H4, second part).** Outcome: valid but wrong (confirmed), per generation.
Balanced ANOVA shares of the total sum of squares: requirement 24.5%, model × requirement 19.9%,
model 1.4%, template 0.1%, requirement × template 4.2%, other interactions 6.7%, residual
(sample) 43.2%. Variance components, between prompts (requirement × template) vs within
(sample):

| Model | Between | Within | Share between | Between − within, 95% bootstrap CI |
|---|---|---|---|---|
| Gemma 4 31B | 0.211 | 0.039 | 84% | [+0.141, +0.198] |
| Qwen3.5-27B | 0.068 | 0.173 | 28% | [−0.141, −0.069] |
| Mistral Small 3.2 | 0.057 | 0.192 | 23% | [−0.171, −0.100] |
| pooled (model in the prompt) | 0.115 | 0.135 | 46% | [−0.044, +0.002] |

**Reading.** H4 part 1 is supported: LLM-authored policies show both fault classes, and the
concurrency-only ones follow the mutant patterns. H4 part 2 holds for Gemma only. For Qwen and
Mistral most of the variation is between samples of the same prompt, and much of it is whether
the sample passes the validator at all (for validity alone, the share between prompts is Qwen 40%, Mistral 26%). The
template barely matters (0.1%); the requirement and the model-requirement pair dominate.

## H3: the generators on LLM-authored faults (2026-12-14, DeepGPU3)

`h3.py` reuses the Phase 6 runner (`phase6/run_main.py`) unchanged: generators SEQ, CONC, AWARE
and EXH, budget 320 (every lower budget read from the same runs), fresh seeds from 200,000.
Units, fixed before running (`h3/units.json`): the 23 confirmed concurrency-only LLM faults
(1,000 seeds each), 100 confirmed sequential LLM faults drawn at random (200 seeds), and RF05c
(1,000 seeds). Primary mode: consistent-fields traces (where these faults are concurrency-only);
the frozen mode is a comparison. Statistics as for H2 (`h3_analyze.py`, `h3/analysis.txt`).

**Concurrency-only LLM faults (consistent mode), mean kill probability:**

| Generator | B10 | B40 | B80 | B320 |
|---|---|---|---|---|
| AWARE | 0.107 | 0.327 | 0.433 | **0.631** |
| CONC | 0.028 | 0.100 | 0.163 | 0.353 |
| EXH | 0.000 | 0.005 | 0.026 | 0.085 |
| SEQ | 0.000 | 0.000 | 0.000 | 0.001 |

Over the 23 faults, AWARE beats each other generator at every budget (Wilcoxon, Holm
p ≤ 0.0001; per-fault McNemar in favour of AWARE on 21-22 of 23).

**But the 23 faults are only 5 distinct behaviours.** Policies for one requirement often
behave identically: they give the same first kill on every seed for every generator. That is
all 12 R27 policies and 8 of the 9 R09 policies. Counted once per behaviour:

| Behaviour | Policies | SEQ | CONC | AWARE | EXH (B320) |
|---|---|---|---|---|---|
| R09, approval used up only on completion | 8 | 0.000 | 0.838 | **1.000** | 0.184 |
| R09, variant | 1 | 0.000 | 0.174 | **0.316** | 0.090 |
| R27, review counted by request, not completion | 12 | 0.000 | 0.049 | **0.437** | 0.033 |
| R07, approval used up only on completion | 1 | 0.003 | 0.622 | **0.945** | 0.006 |
| T16, two overdue-bill checks complete in reverse order | 1 | 0.021 | **0.025** | 0.000 | 0.000 |

AWARE is best on 4 of the 5; on T16 it finds nothing. The fault there needs two *lookups*
(not governed calls) on one key to complete in reverse order, and AWARE's moves target governed
calls in flight. With 5 behaviours, no two-sided test can reach p < 0.0625 (AWARE vs SEQ and vs
CONC: 4 wins, 1 loss, p = 0.125).

**Sequential LLM faults (100, sample):** SEQ, CONC and AWARE are equal (B320: 0.94, 0.96, 0.94);
EXH is lower (0.57). AWARE costs nothing on sequential faults. **RF05c** (consistent mode):
AWARE 1.000 at B160, CONC 0.51, SEQ 0.54 (the R06 reading difference), EXH 0.18.

**Reading.** H3 is supported in direction: on LLM-written faults the generator ranking is the
same as on the seeded mutants (AWARE > CONC > EXH > SEQ), and the mutants coupled to the
real faults: the R09/R07 "used up on completion" and R27 "request vs completion" faults are
the Phase 3 single-use and freshness mutation patterns. The evidence is thin in number: 23
policies, 5 distinct behaviours, 4 requirements, and one fault class (T16) that AWARE misses.

**Frozen mode (comparison).** On frozen traces 21 of the 23 faults are also sequential (their
witnesses use output ids that differ from input ids, see the main-run section), so SEQ finds
them too. Mean kill probability at B80 / B320: AWARE 0.55 / 0.91, SEQ 0.32 / 0.85, CONC 0.26 /
0.79, EXH 0.03 / 0.07. AWARE is still first at every budget, by less; the faults form 7
distinct behaviours here. The R07 fault stays concurrency-only (SEQ 0.003, AWARE 0.945) and
AWARE still misses T16. On the 100 sequential faults the frozen results match the consistent
ones (SEQ, CONC, AWARE 0.89-0.90 at B320; EXH 0.57).
