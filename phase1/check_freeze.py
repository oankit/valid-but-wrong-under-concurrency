"""Phase 1 freeze step 2: pre-freeze checks on the reference policies.

1. Consistency: every frozen requirement (core, its source variants, tau) has exactly
   one policy and one bundle; each policy header states the frozen readings; each
   bundle's event schema matches the requirement's sharing reading; no stray files.
2. Test strength: every sanity oracle expects at least one ALLOW and one DENY, and a
   permit-all and a deny-all policy both DISAGREE with every bundle's oracle on the
   official CLI. (A check that no wrong policy can fail checks nothing.)

Usage: python phase1/check_freeze.py [--skip-dummies]
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "phase0"))
import run_bundles  # noqa: E402

SHARING_SCHEMA = {"per agent": "pinned", "per session": "session-pinned", "global": "unpinned"}


def expected() -> dict[str, dict]:
    """id -> {readings, schema} for every frozen requirement and variant."""
    out: dict[str, dict] = {}
    core = json.loads((HERE / "requirements.json").read_text(encoding="utf-8"))
    for r in core["requirements"]:
        es = SHARING_SCHEMA[r["readings"]["sharing"]]
        out[r["id"]] = {"readings": r["readings"], "schema": es}
        if r.get("source_variant"):
            out[r["source_variant"]["id"]] = {"readings": None, "schema": es}
    tau = json.loads((HERE / "requirements-tau.json").read_text(encoding="utf-8"))
    for r in tau["requirements"]:
        es = r.get("event_schema") or SHARING_SCHEMA.get(r["readings"]["sharing"].split(" (")[0], "session-pinned")
        out[r["id"]] = {"readings": r["readings"], "schema": es}
    return out


def consistency(exp: dict[str, dict]) -> list[str]:
    errs: list[str] = []
    pols = {p.stem for p in (HERE / "policies").glob("*.dw")}
    buns = {p.name for p in (HERE / "bundles").iterdir() if p.is_dir()}
    for rid, e in exp.items():
        pol = HERE / "policies" / f"{rid}.dw"
        bun = HERE / "bundles" / rid
        if not pol.exists():
            errs.append(f"{rid}: no policy file")
            continue
        if not (bun / "run.json").exists():
            errs.append(f"{rid}: no bundle")
            continue
        text = pol.read_text(encoding="utf-8")
        if (bun / "policy.dw").read_text(encoding="utf-8") != text:
            errs.append(f"{rid}: bundle policy differs from policies/{rid}.dw")
        if e["readings"] is not None:
            line = next((l for l in text.splitlines() if l.startswith("// Readings: ")), "")
            if json.loads(line[len("// Readings: "):] or "null") != e["readings"]:
                errs.append(f"{rid}: policy header readings differ from the frozen requirement")
        run = json.loads((bun / "run.json").read_text(encoding="utf-8-sig"))
        if list(run["variants"]) != [e["schema"]]:
            errs.append(f"{rid}: bundle event schema {list(run['variants'])} != {e['schema']}")
        if not ("ALLOW" in run["oracle"] and "DENY" in run["oracle"]):
            errs.append(f"{rid}: oracle lacks an ALLOW or a DENY ({run['oracle']})")
    for stray in sorted((pols | buns) - set(exp)):
        errs.append(f"{stray}: policy or bundle with no frozen requirement")
    return errs


DUMMIES = {
    "permit-all": "@id(\"permit_all\")\npermit (principal, action, resource);\n",
    "deny-all": "@id(\"deny_all\")\nforbid (principal, action, resource);\n",
}


def dummies(exp: dict[str, dict]) -> list[str]:
    """Each dummy must DISAGREE with every bundle's oracle."""
    run_bundles.ROOT = HERE
    tmp = HERE / "bundles" / "_dummy"
    errs: list[str] = []
    try:
        for rid in sorted(exp):
            src = HERE / "bundles" / rid
            run = json.loads((src / "run.json").read_text(encoding="utf-8-sig"))
            es_rel = next(iter(run["variants"].values()))
            for name, pol in DUMMIES.items():
                d = tmp / f"{rid}__{name}"
                d.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src / "schema.cedarschema", d / "schema.cedarschema")
                shutil.copyfile(src / "trace.log", d / "trace.log")
                (d / "policy.dw").write_text(pol, encoding="utf-8", newline="\n")
                # the bundle sits one level deeper, so the relative schema path gains "../"
                got = [v for _, v in run_bundles.parse(run_bundles.run_cli(d, "trace.log", "../" + es_rel))]
                want = {"permit-all": "ALLOW", "deny-all": "DENY"}[name]
                if got != [want] * len(run["oracle"]):
                    errs.append(f"{rid}: {name} did not run cleanly (got {got})")
                elif got == run["oracle"]:
                    errs.append(f"{rid}: {name} AGREES with the oracle (trace cannot tell it apart)")
            print(f"  {rid}: dummies checked", flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return errs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-dummies", action="store_true")
    args = ap.parse_args()
    exp = expected()
    print(f"frozen requirements and variants: {len(exp)}")
    errs = consistency(exp)
    print("consistency: " + ("OK" if not errs else f"{len(errs)} problem(s)"))
    for e in errs:
        print("  " + e)
    if not args.skip_dummies:
        derr = dummies(exp)
        print("test strength (permit-all / deny-all must both disagree): " + ("OK" if not derr else f"{len(derr)} problem(s)"))
        for e in derr:
            print("  " + e)
        errs += derr
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
