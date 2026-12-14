"""H3 analysis: generator ranking on LLM-authored faults (phase7/h3.py results).

  python phase7/h3_analyze.py            # writes phase7/h3/analysis.txt

Same statistics as phase6/analyze.py (H2): kill probability per generator and budget, mean over
faults with a 95% bootstrap CI clustered by requirement; AWARE vs each other generator by an
exact Wilcoxon signed-rank test across faults (Holm over the 3 comparisons) and per-fault exact
McNemar tests on shared seeds. H3 holds if the H2 ranking (AWARE above SEQ and EXH; above CONC
at low budgets) is reproduced on the concurrency-only LLM faults.
"""
from __future__ import annotations

import csv
import importlib.util
import random
import statistics as st
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("p5analyze", ROOT / "phase5" / "analyze.py")
_p5 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_p5)
binom_two_sided, wilcoxon_exact = _p5.binom_two_sided, _p5.wilcoxon_exact

GENS = ["SEQ", "CONC", "AWARE", "EXH"]
BUDGETS = [10, 20, 40, 80, 160, 320]
OUT: list[str] = []


def say(s: str = "") -> None:
    print(s)
    OUT.append(s)


def load(mode: str):
    kills, meta = defaultdict(dict), {}
    for p in sorted((ROOT / "phase7" / "h3" / f"results-{mode}").glob("*__*.csv")):
        for r in csv.DictReader(p.open(encoding="utf-8")):
            kills[(r["unit"], r["gen"])][int(r["seed"])] = int(r["first_kill"]) if r["first_kill"] else None
            meta[r["unit"]] = {"req": r["req"], "model": r["op"], "class": r["class"]}
    return kills, meta


def section(mode: str) -> None:
    kills, meta = load(mode)
    if not meta:
        say(f"\n(no results for mode {mode})")
        return

    def p(u, g, b):
        ks = kills[(u, g)].values()
        return sum(k is not None and k <= b for k in ks) / len(ks)

    def ci(us, g, b, n=2000):
        by_req = defaultdict(list)
        for u in us:
            by_req[meta[u]["req"]].append(p(u, g, b))
        reqs = sorted(by_req)
        rng = random.Random(6)
        means = sorted(st.mean([v for r in (rng.choice(reqs) for _ in reqs) for v in by_req[r]]) for _ in range(n))
        return means[int(0.025 * n)], means[int(0.975 * n) - 1]

    units = lambda cls: sorted(u for u, m in meta.items() if m["class"] == cls)
    say(f"\n===== mode: {mode} ({len(meta)} units, {sum(len(v) for v in kills.values())} runs) =====")
    say("\n1. Mean kill probability [95% CI, bootstrap clustered by requirement]")
    for cls, name in (("llm-conc", "concurrency-only LLM faults"), ("llm-seq", "sequential LLM faults (sample)"),
                      ("real-conc", "RF05c")):
        us = units(cls)
        if not us:
            continue
        say(f"  {name} ({len(us)} units, {len({meta[u]['req'] for u in us})} requirements)")
        for g in GENS:
            cells = []
            for b in BUDGETS:
                m = st.mean(p(u, g, b) for u in us)
                lo, hi = ci(us, g, b) if len({meta[u]['req'] for u in us}) > 1 else (m, m)
                cells.append(f"B{b}: {m:.3f} [{lo:.2f},{hi:.2f}]")
            say(f"    {g:6} " + "  ".join(cells))
    conc = units("llm-conc")
    say("\n2. Concurrency-only LLM faults: kill probability at B320 (B80)")
    say("    " + f"{'fault':52}" + "".join(f"{g:>16}" for g in GENS))
    for u in conc:
        say(f"    {u[3:]:52}" + "".join(f"{p(u, g, 320):9.3f} ({p(u, g, 80):.2f})" for g in GENS))
    say("\n3. H3 test: AWARE vs each generator on the concurrency-only LLM faults")
    for b in BUDGETS:
        res = []
        for g in [g for g in GENS if g != "AWARE"]:
            diffs = [p(u, "AWARE", b) - p(u, g, b) for u in conc]
            pw, n = wilcoxon_exact(diffs)
            win = lose = 0
            for u in conc:
                seeds = sorted(kills[(u, "AWARE")])
                ka = [kills[(u, "AWARE")][s] is not None and kills[(u, "AWARE")][s] <= b for s in seeds]
                kg = [kills[(u, g)][s] is not None and kills[(u, g)][s] <= b for s in seeds]
                n10 = sum(x and not y for x, y in zip(ka, kg))
                n01 = sum(y and not x for x, y in zip(ka, kg))
                sig = binom_two_sided(min(n10, n01), n10 + n01) < 0.05
                win += sig and n10 > n01
                lose += sig and n01 > n10
            res.append([g, st.mean(diffs), pw, n, win, lose])
        order = sorted(range(len(res)), key=lambda i: res[i][2])
        adj, run = [0.0] * len(res), 0.0
        for rank, i in enumerate(order):
            run = max(run, min(1.0, res[i][2] * (len(res) - rank)))
            adj[i] = run
        for (g, d, pw, n, win, lose), pa in zip(res, adj):
            say(f"  B{b:<3} AWARE vs {g:5}: mean diff {d:+.3f}; Wilcoxon p = {pw:.4f} (Holm {pa:.4f}, n = {n}); "
                f"McNemar p < 0.05: AWARE better on {win}/{len(conc)}, worse on {lose}/{len(conc)}")
    # Many LLM policies for one requirement behave identically (same first kill on every seed
    # for every generator): they are the same fault written differently. Count each behaviour once.
    groups = defaultdict(list)
    for u in conc:
        groups[tuple(tuple(sorted(kills[(u, g)].items())) for g in GENS)].append(u)
    distinct = [us[0] for us in groups.values()]
    say(f"\n3d. Distinct behaviours: {len(distinct)} of {len(conc)} concurrency-only LLM faults "
        f"(identical first kills on every seed and generator are merged)")
    for us in groups.values():
        say(f"    {len(us):2} x {meta[us[0]]['req']:4} e.g. {us[0][3:]}: "
            + "  ".join(f"{g} {p(us[0], g, 320):.3f}" for g in GENS))
    for b in BUDGETS:
        cells = []
        for g in [g for g in GENS if g != "AWARE"]:
            diffs = [p(u, "AWARE", b) - p(u, g, b) for u in distinct]
            pw, n = wilcoxon_exact(diffs)
            cells.append(f"vs {g}: {sum(d > 0 for d in diffs)}+/{sum(d < 0 for d in diffs)}- (p = {pw:.3f}, n = {n})")
        say(f"  B{b:<3} AWARE " + "; ".join(cells))
    say(f"  (with {len(distinct)} distinct faults the smallest possible two-sided Wilcoxon p is {2 / 2 ** len(distinct):.4f})")

    say("\n4. Ranking by mean kill probability (concurrency-only LLM faults)")
    for b in BUDGETS:
        order = sorted(GENS, key=lambda g: -st.mean(p(u, g, b) for u in conc))
        say(f"  B{b:<3} " + " > ".join(f"{g} {st.mean(p(u, g, b) for u in conc):.3f}" for g in order))


def main() -> int:
    say("H3: Phase 6 generators on LLM-authored faults (phase7/h3.py; seeds from 200000, budget 320)")
    for mode in ("consistent", "frozen"):
        section(mode)
    (ROOT / "phase7" / "h3" / "analysis.txt").write_text("\n".join(OUT) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
