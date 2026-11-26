"""Reproduce and shrink one mutant's classification witness (lockstep vs its reference).

Usage: python phase3/explain.py MUTANT_ID [GEN SEED [BUDGET]]
Without GEN/SEED, uses the generator and seed recorded in classification.json (or a partial
file). Prints the policy diff and the 1-minimal witness trace.
"""
from __future__ import annotations

import difflib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase4"))
from generators import run_gen  # noqa: E402
from harness import P1, Runner, Template, load_engine  # noqa: E402
from shrink import shrink  # noqa: E402


def record(mid: str) -> dict | None:
    for p in [ROOT / "phase3" / "classification.json", *sorted((ROOT / "phase3").glob("classification.partial-*.jsonl"))]:
        rows = (json.loads(p.read_text(encoding="utf-8")) if p.suffix == ".json"
                else [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()])
        hit = [r for r in rows if r["id"] == mid and r.get("by")]
        if hit:
            return hit[-1]
    return None


def main() -> int:
    mid = sys.argv[1]
    m = next(x for x in json.loads((ROOT / "phase3" / "mutants" / "index.json").read_text(encoding="utf-8")) if x["id"] == mid)
    rec = record(mid)
    gen = sys.argv[2] if len(sys.argv) > 2 else rec["by"]
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else rec["seed"]
    budget = int(sys.argv[4]) if len(sys.argv) > 4 else (rec or {}).get("rechecked", {}).get("budget", 80)
    tpl = Template.of(m["req"])
    ref = (P1 / "policies" / f"{m['req']}.dw").read_text(encoding="utf-8")
    mut = (ROOT / m["file"]).read_text(encoding="utf-8")
    es = (P1 / "event-schemas" / f"{m['event_schema']}.dwschema").read_text(encoding="utf-8")
    print("".join(difflib.unified_diff(ref.splitlines(True), mut.splitlines(True), "reference", mid, n=1)))
    r = Runner(tpl, [load_engine(tpl, mut, es), load_engine(tpl, ref)], "lockstep")
    res = run_gen(gen, r, budget if gen != "EXH" else budget * 3, seed)
    if not res.mismatch:
        print(f"no disagreement with {gen} seed {seed} budget {budget}")
        return 1
    print(f"{gen} seed {seed}: {res.mismatch}")
    lines, size = shrink(r, res.trace)
    print(f"shrunk: {size}")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
