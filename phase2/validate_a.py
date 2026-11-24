"""Check Oracle A against the hand-written oracle of every frozen Phase 1 bundle."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import oracle_a
import traces

BUNDLES = Path(__file__).resolve().parents[1] / "phase1" / "bundles"


def main() -> int:
    bad = 0
    for rid in sorted(oracle_a.SPECS):
        b = BUNDLES / rid
        want = json.loads((b / "run.json").read_text(encoding="utf-8-sig"))["oracle"]
        got = [v for _, v in oracle_a.verdicts(rid, traces.load(b / "trace.log"))]
        if got != want:
            bad += 1
            print(f"DISAGREE {rid}\n  oracle A: {got}\n  bundle:   {want}")
    missing = sorted({p.name for p in BUNDLES.iterdir() if p.is_dir()} - set(oracle_a.SPECS))
    print(f"Oracle A vs hand-written bundle oracles: {len(oracle_a.SPECS) - bad} / {len(oracle_a.SPECS)} agree"
          + (f"; bundles without a monitor: {missing}" if missing else ""))
    return 1 if bad or missing else 0


if __name__ == "__main__":
    sys.exit(main())
