"""Reproduce and shrink the witness of every concurrency-only mutant (lockstep vs reference).

Reads classification.json, replays the recorded (generator, seed, budget), shrinks the
disagreement to a 1-minimal trace and writes conc_witnesses.json with the size of each
witness (calls, events, agents, calls in flight at the disagreement) and the trace itself.

Usage: python phase3/shrink_conc.py [--workers 4]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase4"))


def max_in_flight(lines: list[str]) -> int:
    """Largest number of other calls in flight when some request starts."""
    import traces
    pending, best = set(), 0
    for i, l in enumerate(lines):
        e = traces.parse_line(l, i)
        if e.kind == "request":
            best = max(best, len(pending))
            pending.add(e.rid)
        else:
            pending.discard(e.rid)
    return best


def one(rec: dict) -> dict:
    from generators import run_gen
    from harness import P1, Runner, Template, load_engine
    from shrink import shrink
    m = next(x for x in json.loads((ROOT / "phase3" / "mutants" / "index.json").read_text(encoding="utf-8"))
             if x["id"] == rec["id"])
    budget = rec.get("rechecked", {}).get("budget", 40)
    tpl = Template.of(m["req"])
    es = (P1 / "event-schemas" / f"{m['event_schema']}.dwschema").read_text(encoding="utf-8")
    mut = load_engine(tpl, (ROOT / m["file"]).read_text(encoding="utf-8"), es)
    ref = load_engine(tpl, (P1 / "policies" / f"{m['req']}.dw").read_text(encoding="utf-8"))
    try:
        r = Runner(tpl, [mut, ref], "lockstep")
        res = run_gen(rec["by"], r, budget if rec["by"] != "EXH" else budget * 3, rec["seed"])
        if not res.mismatch:
            return {"id": rec["id"], "reproduced": False}
        lines, size = shrink(r, res.trace)
        size["max_in_flight"] = max_in_flight(lines)   # 0 would mean the witness is really sequential
        return {"id": rec["id"], "req": m["req"], "op": m["op"], "by": rec["by"], "reproduced": True,
                "size": size, "witness": lines}
    finally:
        mut.close()
        ref.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    cls = json.loads((ROOT / "phase3" / "classification.json").read_text(encoding="utf-8"))
    recs = [c for c in cls if c["class"] == "concurrency-only"]
    with Pool(a.workers) as pool:
        out = pool.map(one, recs, chunksize=1)
    (ROOT / "phase3" / "conc_witnesses.json").write_text(json.dumps(out, indent=1), encoding="utf-8", newline="\n")
    ok = [o for o in out if o["reproduced"]]
    print(f"{len(recs)} concurrency-only mutants, {len(ok)} witnesses reproduced and shrunk")
    print("calls in shrunk witness:", dict(sorted(Counter(o["size"]["calls"] for o in ok).items())))
    print("in flight at disagreement:", dict(sorted(Counter(o["size"]["in_flight_at_mismatch"] for o in ok).items())))
    print("agents:", dict(sorted(Counter(o["size"]["agents"] for o in ok).items())))
    seq = [o["id"] for o in ok if o["size"]["max_in_flight"] == 0]
    print(f"witnesses with no overlap at all (really sequential): {len(seq)} {seq}")
    for o in ok:
        print(f"  {o['id']:24} {o['op']:11} by {o['by']:5} {o['size']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
