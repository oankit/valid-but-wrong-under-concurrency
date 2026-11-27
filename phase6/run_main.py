"""Phase 6 main experiment: every generator on the frozen run list, oracle mode, budget 320.

  python phase6/run_main.py plan            # write phase6/units.json (the frozen run list)
  python phase6/run_main.py run [--workers N]
  python phase6/run_main.py status

Run list (sizes approved 2026-11-27, see phase5/README.md):
  - all 14 concurrency-only mutants (Phase 3 final labels): 1,000 seeds
  - real fault RF05c: 1,000 seeds
  - 160 sequential-detectable mutants, balanced round-robin across (stratum, operator)
    cells with a fixed seed: 200 seeds
  - negative controls, the 58 frozen reference policies: 200 seeds (any kill is a false alarm)
Seeds start at 100000 (fresh: never used in Phases 3-5). One run per (unit, generator, seed)
at B320; because generators make the same moves whatever the budget, the first-kill decision
gives the result at every budget <= 320 (10, 20, 40, 80, 160, 320 are reported).

Each (unit, generator) work item writes phase6/results/<unit>__<generator>.csv atomically
when it finishes; `run` skips items whose file exists, so a stopped run resumes. Set
DW_SERVE_BIN to run the engine binary without Docker.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import random
import socket
import subprocess
import sys
import time
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase4"))
HERE = ROOT / "phase6"
UNITS = HERE / "units.json"
RES = HERE / "results"
GENS = ["SEQ", "CONC", "AWARE", "EXH"]
BUDGET = 320
SEED0 = 100_000
FIELDS = ["unit", "kind", "req", "op", "class", "gen", "seed", "first_kill", "in_flight", "errors"]


def plan() -> None:
    sys.path.insert(0, str(ROOT / "phase3"))
    from real_faults import FAULTS
    cls = json.loads((ROOT / "phase3" / "classification.json").read_text(encoding="utf-8"))
    idx = {m["id"]: m for m in json.loads((ROOT / "phase3" / "mutants" / "index.json").read_text(encoding="utf-8"))}
    units = []
    for c in cls:
        if c["class"] == "concurrency-only":
            m = idx[c["id"]]
            units.append({"unit": c["id"], "kind": "mutant", "req": m["req"], "op": m["op"], "class": c["class"],
                          "policy_file": m["file"], "event_schema": m["event_schema"], "seeds": 1000})
    rf = next(f for f in FAULTS if f["id"] == "RF05c")
    units.append({"unit": "RF05c", "kind": "real", "req": rf["req"], "op": "-", "class": "concurrency-only",
                  "policy": rf["policy"], "event_schema": None, "seeds": 1000})
    cells = defaultdict(list)
    for c in cls:
        if c["class"] == "sequential-detectable":
            cells[(c["req"][0], c["op"])].append(c["id"])
    rng = random.Random(750)
    for k in cells:
        rng.shuffle(cells[k])
    picked = []
    while len(picked) < 160 and any(cells.values()):
        for k in sorted(cells):
            if cells[k] and len(picked) < 160:
                picked.append(cells[k].pop())
    for mid in picked:
        m = idx[mid]
        units.append({"unit": mid, "kind": "mutant", "req": m["req"], "op": m["op"], "class": "sequential-detectable",
                      "policy_file": m["file"], "event_schema": m["event_schema"], "seeds": 200})
    for p in sorted((ROOT / "phase1" / "policies").glob("*.dw")):
        units.append({"unit": f"REF-{p.stem}", "kind": "control", "req": p.stem, "op": "-", "class": "negative-control",
                      "policy_file": str(p.relative_to(ROOT)).replace("\\", "/"), "event_schema": None, "seeds": 200})
    UNITS.write_text(json.dumps({"budget": BUDGET, "seed0": SEED0, "generators": GENS, "units": units}, indent=1),
                     encoding="utf-8", newline="\n")
    n = defaultdict(int)
    for u in units:
        n[u["kind"] + "/" + u["class"]] += 1
    print(f"{len(units)} units -> {UNITS}: {dict(n)}")


def init() -> None:
    global H, G, ENG, EngineError
    import generators as G_
    import harness as H_
    from engine_client import Engine, EngineError as EE
    H, G, ENG, EngineError = H_, G_, Engine(), EE


def run_item(item: tuple[dict, str]) -> tuple[str, int, float]:
    global ENG
    u, gen = item
    from engine_client import Engine
    for attempt in range(3):
        try:
            t0 = time.time()
            rows = _run(u, gen)
            out = RES / f"{u['unit']}__{gen}.csv"
            tmp = out.with_suffix(".tmp")
            with tmp.open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=FIELDS)
                w.writeheader()
                w.writerows(rows)
            os.replace(tmp, out)
            return out.name, sum(r["first_kill"] != "" for r in rows), time.time() - t0
        except EngineError as e:
            if not str(e).startswith("engine exited"):
                raise
            try:
                ENG.p.kill()
            except Exception:
                pass
            time.sleep(5 * (attempt + 1))
            ENG = Engine()
    raise RuntimeError(f"engine kept failing on {u['unit']} {gen}")


def _run(u: dict, gen: str) -> list[dict]:
    tpl = H.Template.of(u["req"])
    src = u.get("policy") or (ROOT / u["policy_file"]).read_text(encoding="utf-8")
    es = ((H.P1 / "event-schemas" / f"{u['event_schema']}.dwschema").read_text(encoding="utf-8")
          if u.get("event_schema") else tpl.event_schema)
    ENG.load(src, tpl.schema, es)
    r = H.Runner(tpl, [ENG], "oracle")
    rows = []
    for s in range(u["seeds"]):
        res = G.run_gen(gen, r, BUDGET, SEED0 + s)
        rows.append({"unit": u["unit"], "kind": u["kind"], "req": u["req"], "op": u["op"], "class": u["class"],
                     "gen": gen, "seed": SEED0 + s, "first_kill": res.decisions if res.mismatch else "",
                     "in_flight": res.mismatch["in_flight"] if res.mismatch else "", "errors": len(res.errors)})
    return rows


def manifest() -> dict:
    b = os.environ.get("DW_SERVE_BIN")
    git = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    return {"host": socket.gethostname(), "python": platform.python_version(), "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "engine": ({"binary": b, "sha256": hashlib.sha256(Path(b).read_bytes()).hexdigest()} if b else {"docker": "dw-serve:v1.2.0"}),
            "git_commit": git or "unknown (copied tree; see SOURCE_COMMIT)",
            "source_commit": (HERE / "SOURCE_COMMIT").read_text().strip() if (HERE / "SOURCE_COMMIT").exists() else None,
            "units_sha256": hashlib.sha256(UNITS.read_bytes()).hexdigest()}


def run(workers: int) -> int:
    spec = json.loads(UNITS.read_text(encoding="utf-8"))
    RES.mkdir(exist_ok=True)
    (RES / f"manifest-{time.strftime('%Y%m%d-%H%M%S')}.json").write_text(json.dumps(manifest(), indent=1), encoding="utf-8")
    items = [(u, g) for u in spec["units"] for g in spec["generators"] if not (RES / f"{u['unit']}__{g}.csv").exists()]
    # longest first, for load balance: runs that are rarely killed go to the full budget,
    # sequential-detectable runs usually stop early
    items.sort(key=lambda it: -it[0]["seeds"] * (60 if it[0]["class"] == "sequential-detectable" else BUDGET))
    total = len(spec["units"]) * len(spec["generators"])
    print(f"{total - len(items)} of {total} items already done; {len(items)} to run on {workers} workers", flush=True)
    t0 = time.time()
    with Pool(workers, initializer=init) as pool:
        for i, (name, kills, dt) in enumerate(pool.imap_unordered(run_item, items), 1):
            print(f"[{time.strftime('%H:%M:%S')}] {i}/{len(items)} {name}: {kills} kills, {dt:.0f}s "
                  f"(elapsed {(time.time() - t0) / 60:.0f} min)", flush=True)
    print("DONE", flush=True)
    return 0


def status() -> None:
    spec = json.loads(UNITS.read_text(encoding="utf-8"))
    total = len(spec["units"]) * len(spec["generators"])
    done = len(list(RES.glob("*__*.csv"))) if RES.exists() else 0
    print(f"{done}/{total} items done")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "run", "status"])
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.cmd == "plan":
        plan()
    elif a.cmd == "run":
        return run(a.workers)
    else:
        status()
    return 0


if __name__ == "__main__":
    sys.exit(main())
