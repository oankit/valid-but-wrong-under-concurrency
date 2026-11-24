# Phase 3: Fault benchmark (in progress)

## Seeded mutants (`mutate.py`, output `mutants/`)

836 validator-passing mutants of the 58 frozen reference policies (`mutants/index.json`,
counts in `mutate.txt`). Validity uses the same check as `dogwood validate` (lower and
type-check) through `dw-serve`; lowering alone was found to accept unknown actions and fields.

| Operator | Candidates | Valid | Note |
|---|---|---|---|
| REQ_RESP | 129 | 74 | swapping to `::request` is invalid where the predicate reads an output |
| BOUND | 45 | 45 | |
| WIN_M1 / WIN_P1 | 135 / 135 | 135 / 23 | +1s beyond a 24h window exceeds the default `max_window` |
| DROP_KEY | 136 | 112 | |
| DROP_FILTER | 43 | 43 | |
| DROP_GUARD | 9 | 9 | |
| DROP_ERR | 28 | 28 | turns an `allowed` count into an `attempt` count |
| POLARITY | 86 | 86 | |
| EFFECT | 89 | 89 | |
| CLAUSE_T | 86 | 86 | |
| CLAUSE_F | 86 | **0** | Cedar's validator rejects them: "policy is impossible" (always false). Statically caught, so out of scope |
| PIN | 114 | 106 | same policy under another event schema |

## Still to do

- Remove equivalent mutants (bounded exhaustive comparison with the reference policy).
- Label each mutant sequential-detectable or concurrency-only.
- Reproduce the candidate real faults (F4-F7 and the published-policy candidates) with our own traces.
