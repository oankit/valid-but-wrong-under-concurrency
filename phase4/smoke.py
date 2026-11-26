"""Phase 4 smoke run: every generator, oracle mode, on the reference policies (negative
controls: no counterexample expected) and on the three Phase 0 faulty policies (F1-F3:
counterexamples expected).

Usage: python phase4/smoke.py [--budget N] [--seeds S]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from generators import run_gen
from harness import P1, ROOT, Runner, Template, load_engine

# Phase 0 smoke policies, mapped to the frozen requirement whose reading they violate.
FAULTY = {
    "F1 shared cap, default pin (R15 reading)": ("R15", ROOT / "phase0/bundles/smoke1_shared_cap/policy.dw", "pinned"),
    "F2 settled+current refund (R18 reading)": ("R18", ROOT / "phase0/bundles/smoke2_settled_plus_current/policy.dw", None),
    "F3 AWS Policy 5 (R07 reading)": ("R07", ROOT / "phase0/bundles/smoke3_single_use_approval/policy.dw", None),
}
GENS = ["SEQ", "CONC", "AWARE", "EXH"]


def adapt(rid: str, src: str) -> str:
    """Rename the Phase 0 smoke policy's namespace/actions to the requirement's schema."""
    if rid == "R15":
        return src.replace('Bank::Action::"Transfer"', 'Bank::Action::"initiate_transfer"')
    if rid == "R18":
        return src.replace('Drupe::Action::"Refund"', 'Bank::Action::"issue_refund"').replace("output.amount", "output.amount")
    if rid == "R07":
        return (src.replace("Fin::", "Trading::"))
    return src


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=int, default=40)
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--reqs", nargs="*")
    a = ap.parse_args()
    rows = []
    reqs = a.reqs or sorted(p.name for p in (P1 / "bundles").iterdir())
    print("== negative controls: reference policy vs Oracle A (expect no counterexample)")
    for rid in reqs:
        tpl = Template.of(rid)
        eng = load_engine(tpl, (P1 / "policies" / f"{rid}.dw").read_text(encoding="utf-8"))
        r = Runner(tpl, [eng], "oracle")
        found = {g: sum(1 for s in range(a.seeds) if run_gen(g, r, a.budget, s).mismatch) for g in GENS}
        eng.close()
        bad = {g: n for g, n in found.items() if n}
        print(f"  {'OK ' if not bad else 'ALARM'} {rid}" + (f"  counterexamples per generator: {bad}" if bad else ""), flush=True)
        rows.append((rid, bad))
    print("\n== Phase 0 faulty policies vs the frozen reading (expect counterexamples)")
    for label, (rid, path, es) in FAULTY.items():
        tpl = Template.of(rid)
        src = adapt(rid, path.read_text(encoding="utf-8"))
        es_text = (P1 / "event-schemas" / f"{es}.dwschema").read_text(encoding="utf-8") if es else None
        eng = load_engine(tpl, src, es_text)
        r = Runner(tpl, [eng], "oracle")
        found = {g: sum(1 for s in range(a.seeds) if run_gen(g, r, a.budget, s).mismatch) for g in GENS}
        eng.close()
        print(f"  {label}: runs with a counterexample (of {a.seeds}) {found}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
