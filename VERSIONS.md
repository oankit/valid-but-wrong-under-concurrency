# Pinned versions

Recorded at Phase 0 (2026-11-20). Change a pin only with a note here and a rerun of
`phase0/conformance.py` and `phase0/run_bundles.py`.

## System under test

| Component | Pin | Notes |
|---|---|---|
| Dogwood (language + CLI) | tag `v1.2.0`, commit `8ffd2106daf08cc3350a45b36866d75b41234ca3` (2026-11-18) | Cloned to `external/dogwood` (git-ignored). `main` was at `c7124710a8ba6dc748b11c00ed3b662c4438161a` (2026-11-19) when cloned; not used |
| `dogwood` CLI reference build | Docker image `dogwood-cli:v1.2.0`, built from `phase0/Dockerfile.dogwood`, `--features experimental-arithmetic` | v1.2.0 ships no `Cargo.lock`; the resolved lock file is saved as `phase0/Cargo.lock.v1.2.0`. Rust toolchain: `rustc 1.100.0 (0ef1bc386 2026-11-09)` from `rust:1-bookworm`. Image ID `sha256:632eb1ac680aa31b11710ee73749ce6f81e698c1374ef5e4fe30561f641c76ef`. `dogwood --version` prints `dogwood 1.2.0` |
| `dogwood-local-engine` | 1.1.2 (crates.io), with `dogwood-language` =1.2.0 and `experimental-arithmetic` | Race harness in `phase0/local-engine` (lock file committed). Built and run in `rust:1-bookworm` via Docker |
| Event schemas | `phase0/schemas/{pinned,session-pinned,unpinned}.dwschema`, copied from `dogwood-language/configuration/event-schemas/` at v1.2.0 | |

## Secondary engine binding

| Component | Pin | Notes |
|---|---|---|
| `dogwood-py` | 0.0.12 (PyPI), prebuilt Windows wheel with native extension | **Third-party** (`abhishektiwari/dogwood-py`), not published by AWS. Bundles `cedar-policy` 4.11.0; the bound `dogwood-language` version is not stated. Built without `experimental-arithmetic` and its `replay` takes no `providers.json`. Prints `true`/`false` and numbers every event as a time point (the v1.2.0 CLI prints `ALLOW`/`DENY` and numbers decisions) |

## Not in the pipeline (recorded for provenance)

| Component | Version seen | Status |
|---|---|---|
| Anchor | Docker `public.ecr.aws/v4q7x8t1/anchor:latest`, digest `sha256:29de4ac02497dd98f0e43e6c0ab9156c728f64fcbee6bcbeddcb8f4c360a3d8b` (created 2026-11-19), reports `Anchor 0.1.5+ee29fe4f5312020fb3273f8f40fb2b39a0687dd2` | **Dropped** (low trust: single-author hackathon project, not peer-reviewed; wrong verdicts in Phase 0). Run once on 2026-11-20 for orientation, outputs in `phase0/anchor/`, image removed afterwards. Repo kept in `external/anchor` at `fd7543a5` for reading its docs only |

## Harness

| Component | Pin |
|---|---|
| Python | 3.12.0 (`.venv`) |
| hypothesis | 6.151.9 |
| pytest | 8.3.5 |
| Docker | 28.3.2 |
