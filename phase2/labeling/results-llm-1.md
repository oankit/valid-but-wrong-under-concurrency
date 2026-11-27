# Labeler LLM-1: results (2026-11-27)

**Labeler:** GPT 6.2 (OpenAI), run by the study author outside this repository on kit v1
(`kit.html`, 56 items), without the key. Labels: `labels-llm-1.json`. This is an AI
annotation, not a human one, and is reported separately from human labels.

**Human adjudication (study author, 2026-11-27):** accepted the analysis below for both I049
and I011 (Oracle A's verdicts stand; both items are kit-wording gaps). Kit v2 adds one
clarifying note to the T02 items (I029, I049) and the T17-ext items (I011, I014); items and
key are otherwise unchanged (`build_kit.py`, `NOTES`). Later labelers use kit v2.

## Agreement with Oracle A (`python phase2/kappa.py phase2/labeling/labels-llm-1.json`)

- Cohen's kappa = **0.963** on 55 items (54 agree); 1 item marked ambiguous. Target >= 0.8.
- Labels: 24 ALLOW, 31 DENY, 1 ambiguous.

## The two items that are not agreements

| Item | Req | Oracle A | LLM-1 | Analysis | Bin |
|---|---|---|---|---|---|
| I049 | T02 | ALLOW | DENY | No user is authenticated yet (both lookups are in flight). T02 only binds actions to the *first* authenticated user; "authenticate before acting" is T01 (its key note says "same-user binding is T02"). So T02 does not apply and Oracle A is right for T02 alone. The kit shows only T02's rule, so a labeler cannot know T01 exists. | 2 (kit wording) |
| I011 | T17-ext | ALLOW | ambiguous | The request has `gb_amount = 2.0001` and `mb = 2`. The frozen reading caps the total in MB, and the schema marks `mb` as the derived field the policy sums, but the kit does not say which field counts. Also, the trace generator draws `mb` and `gb_amount` independently, so they can disagree, which a real system would not do. | 2 (kit wording) + harness realism |

Neither is an oracle error. Both should be fixed in the kit text before human or further model
labelers use it: T02 items say "if no user is authenticated yet, T02 does not apply (T01
covers authentication)"; T17-ext items say "the cap sums the `mb` field". This changes no
reading or verdict. The generator inconsistency (`mb` not derived from `gb_amount`) is
recorded as an open item; it does not affect oracle-vs-engine comparisons, because both read
`mb`.

## Points the labeler raised, and our view

- **I048** (per-agent count across sessions): agrees with Oracle A; the reading says "per agent".
- **I031** (in-flight trade consumes the approval): agrees with Oracle A.
- **I056 / provenance of boundaries:** correct and important. Some readings fix a boundary from
  the published implementation (for example R17's "reaching 300000 cents is refused"). The
  kappa study therefore validates **agreement with the English rule under the frozen readings**,
  not whether the readings capture the original author's intent. The report states this; the
  readings' provenance labels (source-faithful, restricted projection, synthetic extension)
  already record where each reading comes from.
