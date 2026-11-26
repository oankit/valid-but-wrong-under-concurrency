"""Phase 5 pilot: estimate per-mutant kill probabilities and their variance, per generator.

Oracle mode (engine with the mutant vs Oracle A). Each (mutant, generator, seed) is run
once at the maximum budget and records the decision index of the first counterexample (or
censored). Before the budget is reached every generator makes the same moves whatever the
budget is, so `killed at budget B` == `first_kill <= B`; one run gives every budget level
and the time-to-first-violation data. (EXH can start a 3-call schedule with fewer than 3
requests left and so overspend by up to 2; counting its kill at the total spent is the
stricter, equal-budget reading.)

Usage: python phase5/pilot.py [--seeds 30] [--bmax 80] [--workers 4]
Writes phase5/pilot.csv and prints a summary.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
import time
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase4"))

GENS = ["SEQ", "CONC", "AWARE", "EXH"]
BUDGETS = [10, 20, 40, 80]


def select(n_target: int = 30, seed: int = 5) -> list[dict]:
    """Every concurrency-only mutant (14 after the Phase 3 rechecks), plus
    sequential-detectable ones sampled round-robin across operators, up to n_target."""
    cls = json.loads((ROOT / "phase3" / "classification.json").read_text(encoding="utf-8"))
    idx = {m["id"]: m for m in json.loads((ROOT / "phase3" / "mutants" / "index.json").read_text(encoding="utf-8"))}
    conc = [c for c in cls if c["class"] == "concurrency-only"]
    seq = [c for c in cls if c["class"] == "sequential-detectable"]
    rng = random.Random(seed)
    by_op = defaultdict(list)
    for c in seq:
        by_op[c["op"]].append(c)
    picked = list(conc)
    ops = sorted(by_op)
    while len(picked) < n_target and any(by_op.values()):
        for op in ops:
            if by_op[op] and len(picked) < n_target:
                picked.append(by_op[op].pop(rng.randrange(len(by_op[op]))))
    return [{**idx[c["id"]], "class": c["class"]} for c in picked]


ARGS = None


def init(args):
    global ARGS, H, G, ENG
    ARGS = args
    import generators as G_
    import harness as H_
    from engine_client import Engine
    H, G, ENG = H_, G_, Engine()


def run_mutant(m: dict) -> list[dict]:
    """Run one mutant; restart the engine and redo the mutant if its container dies."""
    global ENG
    from engine_client import Engine, EngineError
    for attempt in range(3):
        try:
            return _run_mutant(m)
        except EngineError as e:
            if not str(e).startswith("engine exited"):
                raise
            try:
                ENG.p.kill()
            except Exception:
                pass
            time.sleep(10 * (attempt + 1))
            ENG = Engine()
    raise RuntimeError(f"engine kept failing on {m['id']}")


def _run_mutant(m: dict) -> list[dict]:
    tpl = H.Template.of(m["req"])
    es = (H.P1 / "event-schemas" / f"{m['event_schema']}.dwschema").read_text(encoding="utf-8")
    ENG.load((ROOT / m["file"]).read_text(encoding="utf-8"), tpl.schema, es)
    r = H.Runner(tpl, [ENG], "oracle")
    rows = []
    for g in GENS:
        for s in range(ARGS.seeds):
            res = G.run_gen(g, r, ARGS.bmax, 10_000 + s)
            # total requests spent when the first counterexample appeared (for EXH this sums
            # over all schedules run so far; mismatch["decision"] is only the index in one)
            first = res.decisions if res.mismatch else None
            rows.append({"mutant": m["id"], "req": m["req"], "op": m["op"], "class": m["class"], "gen": g,
                         "seed": 10_000 + s, "first_kill": first if first is not None else "",
                         "in_flight": res.mismatch["in_flight"] if res.mismatch else "", "errors": len(res.errors)})
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=30)
    ap.add_argument("--bmax", type=int, default=80)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    muts = select()
    print(f"pilot: {len(muts)} mutants ({sum(m['class'] == 'concurrency-only' for m in muts)} concurrency-only) "
          f"x {len(GENS)} generators x {a.seeds} seeds, max budget {a.bmax}", flush=True)
    rows = []
    with Pool(a.workers, initializer=init, initargs=(a,)) as pool:
        for i, rs in enumerate(pool.imap_unordered(run_mutant, muts), 1):
            rows += rs
            print(f"  {i}/{len(muts)} mutants done", flush=True)
    out = ROOT / "phase5" / "pilot.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    # summary: kill rate per generator, class and budget
    agg = defaultdict(lambda: [0, 0])
    for r in rows:
        for b in BUDGETS:
            k = (r["class"], r["gen"], b)
            agg[k][1] += 1
            agg[k][0] += r["first_kill"] != "" and int(r["first_kill"]) <= b
    print("\nkill rate (runs with a counterexample) by class / generator / budget")
    for c in ("concurrency-only", "sequential-detectable"):
        print(f"  {c}")
        for g in GENS:
            print("    {:6}".format(g) + "  ".join(f"B{b}: {agg[(c, g, b)][0] / max(1, agg[(c, g, b)][1]):.2f}" for b in BUDGETS))
    print(f"engine error-denies in runs: {sum(int(r['errors']) for r in rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
