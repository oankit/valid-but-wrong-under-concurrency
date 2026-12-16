"""Runs the overlap-only cohorts: 1,000 seeds per generator at budget 320.

  h2: the planted overlap-only mutants and RF05c (phase6/units.json, frozen traces, seeds from 100000)
  nc: the 58 reference policies (negative controls), frozen traces, seeds from 100000
  h3: the overlap-only LLM faults (phase7/h3/units-consistent.json, consistent traces, seeds from 200000)

  python results/run.py h2 --seeds 1000 --workers 16
  python results/run.py h3 --seeds 1000 --workers 16
Results: results/results-<set>/<unit>__<gen>.csv (':' in unit names written as '_').
Needs Docker (dw-serve:v1.2.0) or DW_SERVE_BIN.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase4"))
BUDGET = 320
GENS = ["SEQ", "CONC", "AWARE", "EXH"]
FIELDS = ["unit", "kind", "req", "op", "class", "gen", "seed", "first_kill", "in_flight", "errors"]


def init(consistent: bool) -> None:
    global H, G, ENG
    import harness as H_
    import generators as G_
    from engine_client import Engine
    G_.CONSISTENT = consistent
    H, G, ENG = H_, G_, Engine()


def work(item):
    try:
        return _work(item)
    except StopIteration as e:  # would silently end Pool.imap_unordered
        raise RuntimeError(f"StopIteration in {item[0]['unit']} {item[1]}") from e


def _work(item):
    u, gen, seed0, seeds, out = item
    t0 = time.time()
    tpl = H.Template.of(u["req"])
    src = u.get("policy") or (ROOT / u["policy_file"]).read_text(encoding="utf-8")
    es = ((H.P1 / "event-schemas" / f"{u['event_schema']}.dwschema").read_text(encoding="utf-8")
          if u.get("event_schema") else tpl.event_schema)
    ENG.load(src, tpl.schema, es)
    r = H.Runner(tpl, [ENG], "oracle")
    rows = []
    for s in range(seeds):
        res = G.run_gen(gen, r, BUDGET, seed0 + s)
        rows.append({"unit": u["unit"], "kind": u["kind"], "req": u["req"], "op": u["op"], "class": u["class"],
                     "gen": gen, "seed": seed0 + s, "first_kill": res.decisions if res.mismatch else "",
                     "in_flight": res.mismatch["in_flight"] if res.mismatch else "", "errors": len(res.errors)})
    p = Path(out)
    tmp = p.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, p)
    return p.name, sum(r["first_kill"] != "" for r in rows), time.time() - t0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("set", choices=["h2", "h3", "nc"])
    ap.add_argument("--seeds", type=int, default=1000)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--units", nargs="*", help="restrict to these unit names")
    a = ap.parse_args()
    if a.set == "h2":
        units = [u for u in json.loads((ROOT / "phase6/units.json").read_text(encoding="utf-8"))["units"]
                 if u["class"] == "concurrency-only"]
        seed0, consistent = 100_000, False
    elif a.set == "nc":  # the 58 reference policies: any kill is a false alarm
        units = [u for u in json.loads((ROOT / "phase6/units.json").read_text(encoding="utf-8"))["units"]
                 if u["class"] == "negative-control"]
        seed0, consistent = 100_000, False
    else:
        units = [u for u in json.loads((ROOT / "phase7/h3/units-consistent.json").read_text(encoding="utf-8"))["units"]
                 if u["class"] == "llm-conc"]
        seed0, consistent = 200_000, True
    if a.units:
        units = [u for u in units if u["unit"] in a.units]
    out = ROOT / "results" / f"results-{a.set}"
    out.mkdir(parents=True, exist_ok=True)
    items = [(u, g, seed0, a.seeds, str(out / f"{u['unit'].replace(':', '_')}__{g}.csv"))
             for u in units for g in GENS if not (out / f"{u['unit'].replace(':', '_')}__{g}.csv").exists()]
    print(f"{len(units)} units, {len(items)} items to run, {a.seeds} seeds, {a.workers} workers", flush=True)
    t0 = time.time()
    with Pool(a.workers, initializer=init, initargs=(consistent,)) as pool:
        for i, (name, kills, dt) in enumerate(pool.imap_unordered(work, items), 1):
            print(f"[{time.strftime('%H:%M:%S')}] {i}/{len(items)} {name}: {kills} kills, {dt:.0f}s "
                  f"(elapsed {(time.time() - t0) / 60:.1f} min)", flush=True)
    print("DONE", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
