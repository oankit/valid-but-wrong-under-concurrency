# Labeler LLM-2: results (2026-12-12)

**Labeler:** Qwen3.5-9B (Alibaba Qwen family, a different family from LLM-1), run with
`phase2/labeling/llm_label.py` on DeepGPU3 (vLLM 0.34.0, TP4). Kit v2, 56 items, one item per
request, without the key. Thinking on; Qwen's recommended thinking sampling (temperature 0.6,
top-p 0.95, top-k 20), seed = item index, at most 24,576 output tokens. The label is read only
from the text after `</think>`. Labels: `labels-llm-2.json`. This is an AI annotation, not a human
one, and is reported separately from human labels.

**Run 1 (kept, not used):** greedy decoding with an 8,192-token limit left 24 of 56 items
unlabeled (the thinking did not end), and 7 more labels came from unfinished thinking. That run
is in `labels-llm-2-run1-greedy8k.json`. We changed the settings before we looked at agreement.

## Agreement

`python phase2/kappa.py phase2/labeling/labels-llm-2.json phase2/labeling/labels-llm-1.json`

| Pair | Items | Agree | Cohen's kappa |
|---|---|---|---|
| LLM-2 vs Oracle A | 50 | 47 | **0.878** |
| LLM-2 vs LLM-1 | 49 | 45 | 0.831 |
| LLM-1 vs Oracle A (for reference) | 55 | 54 | 0.963 |

Target: kappa >= 0.8. LLM-2 marked no item "ambiguous".

**Coverage:** 6 of 56 items have no label (I005, I007, I015, I018, I030, I031). In each, the
thinking went into a repeat loop ("Wait, ... one more time") until it reached 24,576 tokens. The
median output was 6,247 tokens. If we count the 6 unlabeled items as disagreements, LLM-2 agrees
with Oracle A on 47 of 56 items and kappa = 0.674. Both numbers are reported; the 0.878 figure
is on labeled items only.

## The three disagreements with Oracle A

All three are labeler errors. Oracle A's verdict stands in each case. None shows a kit-wording
gap.

| Item | Req | Oracle A | LLM-2 | Analysis |
|---|---|---|---|---|
| I044 | R15 | ALLOW | DENY | Under `counts = attempt`, each REQUEST counts once. The labeler also added the ERROR rows as new attempts: it counted q1 (1,024) twice, and it counted q0 (25,001) through its ERROR, although q0's REQUEST is 1.01h old and outside the 1h window. Correct total in s1: 1,024 + 50 + 4 = 1,078 <= 5,000. |
| I045 | T05 | ALLOW | DENY | The lock starts on an *items* modification. The trace has only address modifications. The labeler noted this ("the rule text says items have been modified") and then applied the lock anyway. |
| I047 | T03-ext | DENY | ALLOW | The cited confirmation names `cancel_pending_order`, not `modify_pending_order_payment`, so it does not authorize this call. Also, under `sharing = per session`, session s2 has no confirmation at all. The labeler used the session scope only for the use count, not for the confirmation itself. |

LLM-2 also disagrees with LLM-1 on I049 (T02). There LLM-2 agrees with Oracle A, and kit v2's
note on T02 is the clarification that LLM-1's result led to.

## Result

Both AI annotators reach the kappa >= 0.8 target against Oracle A on the items they labeled
(LLM-1 0.963, LLM-2 0.878), and they agree with each other at 0.831. No disagreement in either
run is an Oracle A error. The weak point of LLM-2 is coverage (6 unlabeled items), not accuracy
on the items it labeled.
