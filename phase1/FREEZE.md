# Phase 1 freeze record

## Step 1: requirements (2026-11-23)

**Frozen:** the English rules, pre-registered readings, alternative readings, source variants, provenance labels and assumptions of both requirement sets. Git tag: `phase1-freeze-step1`.

| File | SHA-256 |
|---|---|
| `phase1/requirements.json` | `7083974de8294ff29151cb6b3f3ee01b29bde112e6d56bdcab6ec04e6dc83796` |
| `phase1/requirements-tau.json` | `26450dc8ec3a657e44af4d965693c839a1d5c8ae3d0662846cb489d4e07cc927` |
| `phase1/requirements.md` (rendered) | `b909492715e6ddfeae44402bc1e398b6536ccd8a9e788f610b4a17cb8530a46d` |
| `phase1/requirements-tau.md` (rendered) | `af7226842ba7986dc78f094ccd1cfe8dc3e65169e224866e15f13d9a7330caa1` |

The `.json` files are the source of truth. The `.md` files are rendered from them by `phase1/render.py`.

**Contents at freeze**

| Set | Requirements | Provenance |
|---|---|---|
| Core | 30 (29 rule groups), plus source variants R13-src, R17-alt, R21-src | 25 source-faithful, 2 restricted projection, 3 synthetic extension |
| tau-bench | 17 base + 8 `-ext` variants | 11 source-faithful, 5 restricted projection, 8 synthetic extension, 1 static control |

Upstream pins: Dogwood v1.2.0 (`8ffd2106`); tau2-bench `c06b07dd`; tau-bench `59a200c6`.

**Not frozen in step 1:** the reference policies (`phase1/policies/`), the schemas (`phase1/schemas/`, `phase1/event-schemas/`) and the sanity bundles. They are in the same commit, marked DRAFT, and are frozen in step 2. At step 1 all 58 bundles (33 core, 25 tau) validate and agree with their oracles on the official v1.2.0 CLI (`sanity-cli.txt`, `sanity-tau-cli.txt`).

**Known open item:** a second reviewer has not yet labeled the readings (planned with the Phase 2 κ study). Disagreements found there are recorded as amendments, not silent edits.

## Step 2: reference policies and schemas (2026-11-24)

**Frozen:** the 58 reference policies (30 core, 3 core source variants, 25 tau), the 7 action schemas, the 4 event schemas, the 58 sanity bundles, and the two generator scripts that produce them. Git tag: `phase1-freeze-step2`.

| File | SHA-256 |
|---|---|
| `phase1/FREEZE-step2.sha256` (manifest of all 303 frozen files) | `af16db192681f5e4eb885fbce73602dfd094dd93e50359513970c9d9a6262cf3` |

Check a working tree against it with `sha256sum -c phase1/FREEZE-step2.sha256` (Git Bash).

**Pre-freeze checks (all passed; script `phase1/check_freeze.py`, output `phase1/freeze-checks.txt`):**

| Check | Result |
|---|---|
| Rebuild: `build.py` and `build_tau.py` regenerate every policy and bundle byte for byte | no diff |
| Consistency: one policy and one bundle per frozen requirement; policy headers state the frozen readings; bundle event schema matches the sharing reading; no stray files | OK, 58 / 58 |
| Test strength: every oracle expects both an ALLOW and a DENY; a permit-all and a deny-all policy each give a full verdict list and **disagree** with all 58 oracles | OK, 116 dummy runs |
| Official CLI (`dogwood-cli:v1.2.0`), after switching headers to FROZEN (only comment lines changed) | 58 / 58 agree (`sanity-all-cli.txt`) |
| Second engine, `dogwood-py` 0.0.12 | 56 / 58 agree (`sanity-dogwood-py.txt`). Expected exceptions, both binding limitations: R14 (built without `experimental-arithmetic`), T17 (parses `decimal("…")` trace values as strings, so every request fails closed; the official CLI is correct) |

**Meaning of the freeze.** A frozen policy is the reference implementation of its frozen reading. Phase 3 mutates these files, and they and their equivalent mutants are the negative controls. Agreement on the sequential sanity traces shows that each policy matches its reading on those traces. It does not show correctness under overlap: that is what Phases 4–6 test.

## Amendment rule

After a freeze, a frozen file changes only through an amendment, logged below **before** any result that depends on it is computed. Each amendment records:
- the date and the requirement IDs;
- what changed and why;
- whether any result had already been computed with the old version;
- the new file hashes.

A change that only re-renders the `.md` files from an unchanged `.json` is not an amendment.

## Amendments

_None._
