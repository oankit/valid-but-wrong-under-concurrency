"""H3 on LLM-authored faults: does the Phase 6 generator ranking hold on real (LLM-written) faults?

  python phase7/h3.py plan                       # write phase7/h3/units.json
  python phase7/h3.py run --mode consistent|frozen [--workers N]
  python phase7/h3.py status --mode ...

Same protocol as Phase 6 (phase6/run_main.py, reused): generators SEQ, CONC, AWARE, EXH, one run
per (unit, generator, seed) at budget 320, first-kill decision recorded, so every budget <= 320
is read from the same runs. Fresh seeds from 200000 (Phases 3-7 used below 200000).

Units (fixed before running):
  llm-conc  every confirmed concurrency-only fault of the Phase 7 main run (realism rule:
            the class is the consistent-fields scoring's class): 1,000 seeds
  llm-seq   100 confirmed sequential faults, a random sample (random.Random(0)): 200 seeds
  RF05c     the published-derived concurrency-only fault, 1,000 seeds (consistent mode only;
            its frozen-mode runs are in Phase 6)
Modes: consistent (primary: the faults are concurrency-only there) and frozen (the Phase 6
instrument, for comparison with H2).
"""
from __future__ import annotations

import argparse
import glob
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase6"))
sys.path.insert(0, str(ROOT / "phase4"))
import run_main as RM  # noqa: E402

HERE = ROOT / "phase7" / "h3"
UNITS = HERE / "units.json"


def plan() -> None:
    rows, pol = [], {}
    for f in sorted(glob.glob(str(ROOT / "phase7/gen/main/*.realism.jsonl"))):
        rows += [json.loads(l) for l in open(f, encoding="utf-8")]
    for f in sorted(glob.glob(str(ROOT / "phase7/gen/main/*.frozen.scores.jsonl"))):
        for s in map(json.loads, open(f, encoding="utf-8")):
            pol[(s["model"], s["req"], s["template"], s["sample"])] = s.get("policy")
    conf = [r for r in rows if r["final"] == "fault (confirmed)"]
    k = lambda r: (r["model"], r["req"], r["template"], r["sample"])
    name = lambda r: f"P7:{r['model']}:{r['req']}:{r['template']}:{r['sample']}"
    conc = sorted((r for r in conf if r["cls"] == "fault-concurrency-only"), key=k)
    seq = sorted((r for r in conf if r["cls"] == "fault-sequential"), key=k)
    seq = sorted(random.Random(0).sample(seq, 100), key=k)
    units = [{"unit": name(r), "kind": "llm", "req": r["req"], "op": r["model"], "class": "llm-conc",
              "policy": pol[k(r)], "event_schema": None, "seeds": 1000} for r in conc]
    units += [{"unit": name(r), "kind": "llm", "req": r["req"], "op": r["model"], "class": "llm-seq",
               "policy": pol[k(r)], "event_schema": None, "seeds": 200} for r in seq]
    p6 = json.loads((ROOT / "phase6/units.json").read_text(encoding="utf-8"))["units"]
    rf = next(u for u in p6 if u["unit"] == "RF05c")
    units.append({**rf, "class": "real-conc", "consistent_only": True})
    HERE.mkdir(parents=True, exist_ok=True)
    UNITS.write_text(json.dumps({"budget": RM.BUDGET, "seed0": 200_000, "generators": RM.GENS, "units": units},
                                indent=1), encoding="utf-8")
    print(f"{len(conc)} llm-conc, {len(seq)} llm-seq, 1 RF05c -> {UNITS}")


_INIT = RM.init


def _init_consistent() -> None:
    _INIT()
    RM.G.CONSISTENT = True


def run(mode: str, workers: int) -> int:
    spec = json.loads(UNITS.read_text(encoding="utf-8"))
    if mode == "frozen":
        spec["units"] = [u for u in spec["units"] if not u.get("consistent_only")]
    RM.UNITS = HERE / f"units-{mode}.json"
    RM.UNITS.write_text(json.dumps(spec, indent=1), encoding="utf-8")
    RM.RES = HERE / f"results-{mode}"
    RM.SEED0 = spec["seed0"]
    if mode == "consistent":
        RM.init = _init_consistent  # run_main.run starts its Pool with the module-level name `init`
    return RM.run(workers)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "run", "status"])
    ap.add_argument("--mode", choices=["consistent", "frozen"], default="consistent")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    if a.cmd == "plan":
        plan()
        return 0
    if a.cmd == "run":
        return run(a.mode, a.workers)
    RM.UNITS, RM.RES = HERE / f"units-{a.mode}.json", HERE / f"results-{a.mode}"
    RM.status()
    return 0


if __name__ == "__main__":
    sys.exit(main())
