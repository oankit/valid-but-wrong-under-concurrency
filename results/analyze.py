"""Kill rates and tests for the overlap-only cohorts (H2, H3) and the negative controls.

  python results/analyze.py        # reads results/results-{h2,nc,h3}, writes results/analysis.txt

For each cohort: mean kill rate per generator and budget; AWARE vs each generator with an exact
Wilcoxon signed-rank test (exact sign-flip distribution, average ranks for ties, zero
differences dropped), Holm over the 3 comparisons. H3 also merges faults that behave
identically (same first kill on every seed and generator) into distinct behaviours.
Cohorts are listed in results/cohorts.json.
"""
from __future__ import annotations

import csv
import json
import statistics as st
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GENS = ["SEQ", "CONC", "AWARE", "EXH"]
BUDGETS = [10, 20, 40, 80, 160, 320]
OUT: list[str] = []


def say(s: str = "") -> None:
    print(s)
    OUT.append(s)


def load(d: Path, units=None):
    kills, meta = defaultdict(dict), {}
    for p in sorted(d.glob("*__*.csv")):
        for r in csv.DictReader(p.open(encoding="utf-8")):
            if units is not None and r["unit"] not in units:
                continue
            kills[(r["unit"], r["gen"])][int(r["seed"])] = int(r["first_kill"]) if r["first_kill"] else None
            meta[r["unit"]] = {"req": r["req"], "class": r["class"]}
    return kills, meta


def wilcoxon_exact(diffs):
    """Two-sided exact signed-rank p (average ranks for ties, zeros dropped)."""
    d = [x for x in diffs if abs(x) > 1e-12]
    n = len(d)
    if n == 0:
        return 1.0, 0
    order = sorted(range(n), key=lambda i: abs(d[i]))
    rank2 = [0] * n                                  # doubled ranks, integers
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(abs(d[order[j + 1]]) - abs(d[order[i]])) < 1e-12:
            j += 1
        for k in range(i, j + 1):
            rank2[order[k]] = i + j + 2               # 2 * average of (i+1 .. j+1)
        i = j + 1
    total = sum(rank2)
    dist = {0: 1}
    for r in rank2:
        nd = defaultdict(int)
        for s, c in dist.items():
            nd[s] += c
            nd[s + r] += c
        dist = nd
    wplus = sum(r for r, x in zip(rank2, d) if x > 0)
    dev = abs(wplus - total / 2)
    tail = sum(c for s, c in dist.items() if abs(s - total / 2) >= dev - 1e-9)
    return min(1.0, tail / 2 ** n), n


def holm(ps):
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    adj, run = [0.0] * len(ps), 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, ps[i] * (len(ps) - rank)))
        adj[i] = run
    return adj


def rate(kills, u, g, b):
    ks = kills[(u, g)].values()
    return sum(k is not None and k <= b for k in ks) / len(ks)


def compare(title, units, kills, groups=False):
    say(f"\n=== {title} ({len(units)} units) ===")
    say("  mean kill rate at B320 (B40)")
    for g in GENS:
        say(f"    {g:5} {st.mean(rate(kills, u, g, 320) for u in units):.3f}   "
            f"({st.mean(rate(kills, u, g, 40) for u in units):.3f})")
    say("  AWARE vs each generator: exact Wilcoxon, Holm over 3")
    for b in BUDGETS:
        others = [g for g in GENS if g != "AWARE"]
        res = [wilcoxon_exact([rate(kills, u, "AWARE", b) - rate(kills, u, g, b) for u in units]) for g in others]
        adj = holm([r[0] for r in res])
        say(f"    B{b:<3} " + "; ".join(f"vs {g}: p={r[0]:.4f} Holm {a:.4f} (n={r[1]})" for g, r, a in zip(others, res, adj)))
    if groups:
        grp = defaultdict(list)
        for u in units:
            grp[tuple(tuple(sorted(kills[(u, g)].items())) for g in GENS)].append(u)
        reps = [us[0] for us in grp.values()]
        say(f"  distinct behaviours: {len(reps)}")
        for us in grp.values():
            say(f"    {len(us):2} x e.g. {us[0]}: " + "  ".join(f"{g} {rate(kills, us[0], g, 320):.3f}" for g in GENS))
    say("  per unit at B320: SEQ CONC AWARE EXH")
    for u in units:
        say(f"    {u[:58]:58} " + " ".join(f"{rate(kills, u, g, 320):.2f}" for g in GENS))


def main() -> int:
    a = ROOT / "results"
    coh = json.loads((a / "cohorts.json").read_text(encoding="utf-8"))
    k2, meta2 = load(a / "results-h2")
    if meta2:
        seq, _ = load(ROOT / "phase6" / "results", set(meta2))
        for u in meta2:                      # two SEQ runs come from phase6/results
            if (u, "SEQ") not in k2:
                k2[(u, "SEQ")] = seq[(u, "SEQ")]
        compare("H2, overlap-only planted mutants", coh["h2"], k2)
        with_t02 = sorted(u for u in meta2 if u != "RF05c")
        compare("H2 with the T02 mutant kept", with_t02, k2)
        compare("H2, mutants with no SEQ kill", [u for u in coh["h2"] if rate(k2, u, "SEQ", 320) == 0], k2)
        compare("RF05c", ["RF05c"], k2)
    kn, metan = load(a / "results-nc")
    if metan:
        fa = {(u, g): sum(k is not None for k in kn[(u, g)].values()) for u in metan for g in GENS}
        bad = {k: v for k, v in fa.items() if v}
        say(f"\n=== negative controls: {len(metan)} reference policies ===")
        say(f"  units with any false alarm: {sorted({u for u, _ in bad})}  ({sum(bad.values())} runs)")
    k3, meta3 = load(a / "results-h3")
    if meta3:
        compare("H3, overlap-only LLM faults (consistent traces)", coh["h3"], k3, groups=True)
    (a / "analysis.txt").write_text("\n".join(OUT) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
