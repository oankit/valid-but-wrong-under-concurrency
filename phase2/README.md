# Phase 2: Oracles

Two independent definitions of "correct" for the 58 frozen requirements and variants, plus a
human-labeling kit for the agreement study.

## Oracle A: Python reference monitors (`oracle_a.py`)

- Written from the frozen readings (`phase1/requirements*.json`), not from the Dogwood policies.
- Own trace parser (`traces.py`); reads only logged fields and timestamps.
- Shared conventions: closed windows, self-inclusion, per-agent / per-session scoping, and the
  four `counts` values (attempt, outcome, allowed under H-ERR, denied).
- Covers all 58. **Agrees with all 58 hand-written sanity oracles** (`validate_a.py`).

## Oracle B: MFOTL formulas checked by MonPoly (`oracle_b.py`)

- MonPoly 1.4.3 (ETH Zurich), Docker `infsec/monpoly:1.4.3`,
  digest `sha256:3d997ba9e927c8359455cea9b8df186dc5dc02b8ae3a7a7153ff60369387503d` (amd64; 1.4.4 is arm64 only).
- Predicates and signatures are generated from the frozen Cedar schemas; each formula is
  satisfied exactly at the governed requests the reading refuses.
- **Encodes 48 of 58.** The other 10 are listed in `NOT_ENCODED` with reasons ("first
  authenticated user", "most recent" snapshots and totals, filtered single-use counts, a set
  intersection inside a count). They rely on Oracle A and the hand-written oracles.
- Two MonPoly properties had to be handled: aggregation is over the **set** of satisfying
  tuples (so summed request ids must stay free, or equal amounts merge), and an empty
  aggregation group yields **no row**, not 0 (so counts that can be empty include the
  current request and compare with +1). `A AND (c1 OR c2)` over pure comparisons gives no
  output, so disjunctions are written as OR of whole formulas.

## Agreement

| Check | Result |
|---|---|
| Oracle A vs hand-written oracles, 58 sanity bundles | 58 / 58 |
| Oracle B vs Oracle A vs hand-written oracles, 48 encoded | 48 / 48 (`validate_b.txt`) |
| Differential: Oracle A vs Oracle B on random traces (15 per requirement; overlap, several agents, two sessions, values at thresholds; outcomes by H-ERR) | **7,486 governed decisions, 0 mismatches** (`diff_oracles.txt`) |

The random traces are seeded (`--seed 750`) and reproducible.

## Labeling kit for the kappa study (`labeling/`)

- 56 items from 31 requirements (26 ALLOW / 30 DENY by Oracle A), every family, both sets,
  all provenance labels; decision points with calls in flight preferred. Seeded and reproducible
  (`build_kit.py`).
- `kit.html`: self-contained page; labelers pick ALLOW / DENY / ambiguous and export a JSON file.
- `key.json`: Oracle A's answers, kept apart from what labelers see.
- `kappa.py`: Cohen's kappa labeler vs labeler and labeler vs Oracle A. Target >= 0.8.
- **Needs two human labelers** (the study author and one independent person).

## Still open

- Human labels and kappa.
- Oracle B encodings for the 10 hard requirements (optional).
