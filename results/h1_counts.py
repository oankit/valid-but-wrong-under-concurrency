"""H1/H4 counts for the Phase 7 LLM policies. Scores come from phase7/gen/main; the 711 rows whose
label depends on overlap (no-fault-found or fault-concurrency-only in either mode) are scored in
results/p7/.

  python results/h1_counts.py     # prints the counts, writes results/p7/combined.jsonl
"""
import json, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase7"))
from realism import combine, key  # noqa: E402

def load(paths):
    d = {}
    for p in paths:
        for ln in open(p, encoding="utf-8"):
            if ln.strip():
                r = json.loads(ln); d[key(r)] = r
    return d

main = ROOT / "phase7" / "gen" / "main"
F = {**load(sorted(main.glob("*.frozen.scores.jsonl"))), **load([ROOT / "results/p7/todo.frozen.scores.jsonl"])}
C = {**load(sorted(main.glob("*.consistent.scores.jsonl"))), **load([ROOT / "results/p7/todo.consistent.scores.jsonl"])}

def summary(F, C, tag):
    rows = [combine(F[k], C.get(k)) for k in sorted(F)]
    fin = Counter(r["final"] for r in rows)
    valid = sum(v for k, v in fin.items() if k.startswith("fault") or k == "no fault found")
    conf = [r for r in rows if r["final"] == "fault (confirmed)"]
    print(f"== {tag}: {len(rows)} rows; valid {valid}; {dict(fin)}")
    print(f"   confirmed {len(conf)} = {len(conf)/valid:.1%} of valid; by class {dict(Counter(r['cls'] for r in conf))}")
    return rows

rows = summary(F, C, "Phase 7 main run")
conc = [r for r in rows if r["final"] == "fault (confirmed)" and r["cls"] == "fault-concurrency-only"]
print(f"confirmed overlap-only: {len(conc)}", dict(Counter((r["model"], r["req"]) for r in conc)))
with open(ROOT / "results/p7/combined.jsonl", "w", encoding="utf-8", newline="\n") as f:
    for r in rows: f.write(json.dumps(r) + "\n")
