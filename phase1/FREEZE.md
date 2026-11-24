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

## Amendment rule

After a freeze, a frozen file changes only through an amendment, logged below **before** any result that depends on it is computed. Each amendment records:
- the date and the requirement IDs;
- what changed and why;
- whether any result had already been computed with the old version;
- the new file hashes.

A change that only re-renders the `.md` files from an unchanged `.json` is not an amendment.

## Amendments

_None._
