"""Check Oracle B (MonPoly) against Oracle A and the hand-written bundle oracles.

Only governed requests are compared: environment actions are setup, identical for
both oracles by construction.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import oracle_a
import oracle_b
import traces

ROOT = Path(__file__).resolve().parents[1]
B = ROOT / "phase1" / "bundles"
TMP = ROOT / "phase2" / "_mp"


def main(only: list[str]) -> int:
    ids = only or [i for i in sorted(oracle_a.SPECS) if i not in oracle_b.NOT_ENCODED]
    bad = 0
    for rid in ids:
        spec = oracle_a.SPECS[rid]
        ev = traces.load(B / rid / "trace.log")
        want = json.loads((B / rid / "run.json").read_text(encoding="utf-8-sig"))["oracle"]
        a_all = oracle_a.verdicts(rid, ev)
        cedar = (B / rid / "schema.cedarschema").read_text(encoding="utf-8")
        try:
            refused = oracle_b.run(rid, ev, cedar, spec.sharing, TMP / rid)
        except Exception as e:  # noqa: BLE001
            bad += 1
            print(f"ERROR    {rid}: {str(e).splitlines()[0][:300]}")
            continue
        b_all, i = [], 0
        for e in ev:
            if e.kind != "request":
                continue
            if e.action in spec.governed:
                b_all.append("DENY" if (e.t, e.rid) in refused else "ALLOW")
            else:
                b_all.append("DENY" if e.action in spec.env_deny else "ALLOW")
        a = [v for _, v in a_all]
        ok = a == b_all == want
        bad += 0 if ok else 1
        print(f"{'AGREE' if ok else 'DISAGREE':8} {rid}" + ("" if ok else f"\n  B: {b_all}\n  A: {a}\n  bundle: {want}"))
    enc = len(ids)
    print(f"Oracle B (MonPoly) = Oracle A = bundle oracle: {enc - bad} / {enc}; not encoded in B: {len(oracle_b.NOT_ENCODED)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
