"""Recover the direction of every Phase 6 kill (unsafe allow vs false block).

The Phase 6 rows store only the first-kill decision. This replays each killed run (same unit,
generator, seed and budget as run_main.py) and records the first counterexample's verdicts:
  engine ALLOW, Oracle A DENY -> unsafe-allow;  engine DENY, Oracle A ALLOW -> false-block.
`same` checks that the replay kills at the recorded decision (the runs are deterministic).
Writes phase6/results/direction/<unit>__<gen>.csv (one file per unit and generator, skipped if
it exists, so the run can be resumed) and, with `summary`, phase6/direction.txt.

  DW_SERVE_BIN=... python3 phase6/replay_direction.py run --workers 20
  python3 phase6/replay_direction.py summary
"""
from __future__ import annotations

import csv
import json
import os
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "phase6"))
RES = ROOT / "phase6" / "results"
OUT = RES / "direction"
FIELDS = ["unit", "gen", "seed", "first_kill", "replay_kill", "same", "action", "engine", "oracle", "direction", "in_flight"]


def init() -> None:
    global H, G, ENG, BUDGET
    import generators as G_
    import harness as H_
    from engine_client import Engine
    from run_main import BUDGET as B
    H, G, ENG, BUDGET = H_, G_, Engine(), B


def one(item: tuple[dict, str]) -> tuple[str, int]:
    u, gen = item
    src = RES / f"{u['unit']}__{gen}.csv"
    killed = [r for r in csv.DictReader(src.open(encoding="utf-8")) if r["first_kill"]]
    tpl = H.Template.of(u["req"])
    pol = u.get("policy") or (ROOT / u["policy_file"]).read_text(encoding="utf-8")
    es = ((H.P1 / "event-schemas" / f"{u['event_schema']}.dwschema").read_text(encoding="utf-8")
          if u.get("event_schema") else tpl.event_schema)
    ENG.load(pol, tpl.schema, es)
    r = H.Runner(tpl, [ENG], "oracle")
    rows = []
    for k in killed:
        res = G.run_gen(gen, r, BUDGET, int(k["seed"]))
        m = res.mismatch or {}
        eng, ora = m.get("engine", ""), m.get("oracle", "")
        rows.append({"unit": u["unit"], "gen": gen, "seed": k["seed"], "first_kill": k["first_kill"],
                     "replay_kill": res.decisions if m else "", "same": str(m != {} and str(res.decisions) == k["first_kill"]),
                     "action": m.get("action", ""), "engine": eng, "oracle": ora,
                     "direction": "unsafe-allow" if eng == "ALLOW" else ("false-block" if m else ""),
                     "in_flight": m.get("in_flight", "")})
    out = OUT / f"{u['unit']}__{gen}.csv"
    tmp = out.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, out)
    return out.name, len(rows)


def run(workers: int) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    units = json.loads((ROOT / "phase6" / "units.json").read_text(encoding="utf-8"))["units"]
    todo = []
    for u in units:
        for gen in ("SEQ", "CONC", "AWARE", "EXH"):
            src = RES / f"{u['unit']}__{gen}.csv"
            if (OUT / f"{u['unit']}__{gen}.csv").exists() or not src.exists():
                continue
            n = sum(1 for r in csv.DictReader(src.open(encoding="utf-8")) if r["first_kill"])
            if n:
                todo.append((n, u, gen))
    todo.sort(key=lambda t: -t[0])                 # longest first
    print(f"{len(todo)} unit/generator files to replay, {sum(t[0] for t in todo)} killed runs", flush=True)
    with Pool(workers, initializer=init) as pool:
        for i, (name, n) in enumerate(pool.imap_unordered(one, [(u, g) for _, u, g in todo], chunksize=1), 1):
            print(f"[{i}/{len(todo)}] {name} {n}", flush=True)


def summary() -> None:
    meta = {u["unit"]: u for u in json.loads((ROOT / "phase6" / "units.json").read_text(encoding="utf-8"))["units"]}
    c = defaultdict(Counter)
    bad = 0
    for p in sorted(OUT.glob("*.csv")):
        for r in csv.DictReader(p.open(encoding="utf-8")):
            u = meta[r["unit"]]
            grp = "concurrency-only" if u["class"] == "concurrency-only" and u["kind"] == "mutant" else (
                r["unit"] if u["kind"] != "mutant" else f"sequential {u['op']}")
            c[(grp, r["gen"])][r["direction"] or "no replay kill"] += 1
            bad += r["same"] != "True"
    lines = [f"Kill direction by group and generator (replayed; {bad} replays did not match the recorded first kill)"]
    for (grp, gen), cnt in sorted(c.items()):
        tot = sum(cnt.values())
        lines.append(f"  {grp:34} {gen:6} {tot:6} kills: unsafe-allow {cnt['unsafe-allow']:6} ({cnt['unsafe-allow'] / tot:.2f})"
                     f"  false-block {cnt['false-block']:6}" + (f"  other {tot - cnt['unsafe-allow'] - cnt['false-block']}" if tot - cnt['unsafe-allow'] - cnt['false-block'] else ""))
    (ROOT / "phase6" / "direction.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(lines))


if __name__ == "__main__":
    if sys.argv[1:2] == ["run"]:
        run(int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 8)
    else:
        summary()
