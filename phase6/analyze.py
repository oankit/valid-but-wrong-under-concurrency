"""Phase 6 analysis (plain Python). Reads phase6/results/*.csv, writes phase6/analysis.txt.

1. Kill probability by class x generator x budget: mean over units, with a 95% bootstrap CI
   clustered by requirement (2,000 resamples, fixed seed).
2. Negative controls: false-alarm rate per generator (must be 0).
3. Concurrency-only mutants: per-mutant table at B320; AWARE vs each other generator at every
   budget: exact Wilcoxon signed-rank across mutants (Holm-corrected over the 3 comparisons),
   and per-mutant exact McNemar on shared seeds.
4. RF05c (real fault) per generator.
5. Time to first violation: median decisions of killed runs, censored share, and
   Vargha-Delaney A12 (AWARE vs other; censored runs count as > budget).
6. Sequential-detectable subset: kill rates per generator and per operator at B320.
"""
from __future__ import annotations

import csv
import random
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase5"))
from analyze import binom_two_sided, wilcoxon_exact  # noqa: E402

GENS = ["SEQ", "CONC", "AWARE", "EXH"]
BUDGETS = [10, 20, 40, 80, 160, 320]
OUT: list[str] = []


def say(s: str = "") -> None:
    print(s)
    OUT.append(s)


def load():
    kills = defaultdict(dict)       # (unit, gen) -> {seed: first_kill or None}
    meta = {}
    for p in sorted((ROOT / "phase6" / "results").glob("*__*.csv")):
        for r in csv.DictReader(p.open(encoding="utf-8")):
            kills[(r["unit"], r["gen"])][int(r["seed"])] = int(r["first_kill"]) if r["first_kill"] else None
            meta[r["unit"]] = {"kind": r["kind"], "req": r["req"], "op": r["op"], "class": r["class"]}
    return kills, meta


def main() -> int:
    kills, meta = load()

    def p(u, g, b):
        ks = kills[(u, g)].values()
        return sum(k is not None and k <= b for k in ks) / len(ks)

    def units(cls, kind=None):
        return sorted(u for u, m in meta.items() if m["class"] == cls and (kind is None or m["kind"] == kind))

    def ci(us, g, b, n=2000):
        by_req = defaultdict(list)
        for u in us:
            by_req[meta[u]["req"]].append(p(u, g, b))
        reqs = sorted(by_req)
        rng = random.Random(6)
        means = []
        for _ in range(n):
            vals = [v for r in (rng.choice(reqs) for _ in reqs) for v in by_req[r]]
            means.append(st.mean(vals))
        means.sort()
        return means[int(0.025 * n)], means[int(0.975 * n) - 1]

    n_runs = sum(len(v) for v in kills.values())
    say(f"Phase 6: {len(meta)} units, {n_runs} runs, generators {GENS}, budgets {BUDGETS}")

    say("\n1. Mean kill probability [95% CI, bootstrap clustered by requirement]")
    groups = [("concurrency-only mutants", units("concurrency-only", "mutant")),
              ("sequential-detectable mutants", units("sequential-detectable")),
              ("negative controls", units("negative-control"))]
    for name, us in groups:
        say(f"  {name} ({len(us)} units, {len({meta[u]['req'] for u in us})} requirements)")
        for g in GENS:
            cells = []
            for b in BUDGETS:
                m = st.mean(p(u, g, b) for u in us)
                lo, hi = ci(us, g, b) if name != "negative controls" else (m, m)
                cells.append(f"B{b}: {m:.3f} [{lo:.2f},{hi:.2f}]" if name != "negative controls" else f"B{b}: {m:.3f}")
            say(f"    {g:6} " + "  ".join(cells))

    say("\n2. Negative controls (58 reference policies): false alarms")
    for g in GENS:
        fa = sum(k is not None for u in units("negative-control") for k in kills[(u, g)].values())
        tot = sum(len(kills[(u, g)]) for u in units("negative-control"))
        say(f"  {g:6} {fa} counterexamples in {tot} runs")

    conc = units("concurrency-only", "mutant")
    say("\n3a. Concurrency-only mutants: kill probability at B320 (and B80)")
    say("    " + f"{'mutant':26} {'op':11}" + "".join(f"{g:>14}" for g in GENS))
    for u in conc:
        say(f"    {u:26} {meta[u]['op']:11}" + "".join(f"{p(u, g, 320):8.3f} ({p(u, g, 80):.2f})" for g in GENS))

    # Sets for H2 (see phase6/README.md): T02 units are excluded because Oracle A and the T02
    # reference disagree once a trace spans more than the 24h "conversation" window
    # (triage_seq.py); the post-hoc set also drops mutants with a real sequential witness.
    excluded = {"T02__WIN_M1_05"}
    seq_witness = {"R21__WIN_P1_05", "T16__DROP_FILTER_10", "T16__EFFECT_15", "T16__PIN_17"}
    h2_sets = [("all 14 Phase 3 concurrency-only mutants (as labeled)", conc),
               ("pre-registered set: Phase 3 labels without T02 (artifact), 13 mutants", [u for u in conc if u not in excluded]),
               ("post-hoc confirmed set: no sequential witness in 1,000 SEQ seeds at B320, 9 mutants",
                [u for u in conc if u not in excluded | seq_witness])]
    for title, us in h2_sets:
        h2(title, us, p, kills)

    say("\n3c. Kill probability on the two H2 sets (mean over mutants)")
    for title, us in h2_sets[1:]:
        say(f"  {title}")
        for g in GENS:
            say(f"    {g:6} " + "  ".join(f"B{b}: {st.mean(p(u, g, b) for u in us):.3f}" for b in BUDGETS))

    say("\n2b. Negative controls after triage: REF-T02's 477 counterexamples are the 24h-horizon artifact "
        "(bin 2); the other 57 reference policies: "
        + ", ".join(f"{g} {sum(k is not None for u in units('negative-control') if u != 'REF-T02' for k in kills[(u, g)].values())}"
                    for g in GENS) + " counterexamples")
    rest(kills, meta, p, h2_sets[1][1])
    (ROOT / "phase6" / "analysis.txt").write_text("\n".join(OUT) + "\n", encoding="utf-8", newline="\n")
    return 0


def h2(title, conc, p, kills) -> None:
    say(f"\n3b. AWARE vs each generator: {title}")
    for b in BUDGETS:
        res = []
        for g in [g for g in GENS if g != "AWARE"]:
            diffs = [p(u, "AWARE", b) - p(u, g, b) for u in conc]
            pw, n = wilcoxon_exact(diffs)
            win = 0
            for u in conc:
                seeds = sorted(kills[(u, "AWARE")])
                ka = [kills[(u, "AWARE")][s] is not None and kills[(u, "AWARE")][s] <= b for s in seeds]
                kg = [kills[(u, g)][s] is not None and kills[(u, g)][s] <= b for s in seeds]
                n10 = sum(x and not y for x, y in zip(ka, kg))
                n01 = sum(y and not x for x, y in zip(ka, kg))
                win += binom_two_sided(min(n10, n01), n10 + n01) < 0.05 and n10 > n01
            res.append([g, st.mean(diffs), pw, n, win])
        order = sorted(range(len(res)), key=lambda i: res[i][2])          # Holm over the 3 tests
        adj, run = [0.0] * len(res), 0.0
        for rank, i in enumerate(order):
            run = max(run, min(1.0, res[i][2] * (len(res) - rank)))
            adj[i] = run
        for (g, d, pw, n, win), pa in zip(res, adj):
            say(f"  B{b:<3} AWARE vs {g:5}: mean diff {d:+.3f}; Wilcoxon p = {pw:.4f} (Holm {pa:.4f}, n = {n}); "
                f"McNemar p < 0.05 favouring AWARE on {win}/{len(conc)} mutants")


def rest(kills, meta, p, conc) -> None:
    say("\n4. Real fault RF05c (1,000 seeds): kill probability (sequential kills are the R06 window false block)")
    for g in GENS:
        say(f"  {g:6} " + "  ".join(f"B{b}: {p('RF05c', g, b):.3f}" for b in BUDGETS))

    say(f"\n5. Time to first violation, pre-registered concurrency-only set ({len(conc)} mutants, B320)")
    for g in GENS:
        ks = [k for u in conc for k in kills[(u, g)].values()]
        hit = sorted(k for k in ks if k is not None)
        say(f"  {g:6} median {st.median(hit) if hit else float('nan'):6.1f} decisions; censored {1 - len(hit) / len(ks):.3f}")
    for g in [g for g in GENS if g != "AWARE"]:
        a12s = []
        for u in conc:
            a = [k if k is not None else 10**9 for k in kills[(u, "AWARE")].values()]
            o = [k if k is not None else 10**9 for k in kills[(u, g)].values()]
            # A12 = P(AWARE finds it sooner) + 0.5 P(tie)
            sa, so = sorted(a), sorted(o)
            j = lo_ = 0
            gt = eq = 0
            for x in sa:
                while j < len(so) and so[j] < x:
                    j += 1
                lo_ = j
                while lo_ < len(so) and so[lo_] == x:
                    lo_ += 1
                gt += len(so) - lo_
                eq += lo_ - j
            a12s.append((gt + 0.5 * eq) / (len(sa) * len(so)))
        say(f"  A12 AWARE vs {g:5}: median over mutants {st.median(a12s):.3f} (0.5 = no difference, 1 = AWARE always sooner)")

    seq = sorted(u for u, m in meta.items() if m["class"] == "sequential-detectable")
    say("\n6. Sequential-detectable subset (160 mutants): kill probability at B320 by operator")
    ops = sorted({meta[u]["op"] for u in seq})
    say("    " + f"{'operator':12} {'n':>3}" + "".join(f"{g:>8}" for g in GENS))
    for op in ops:
        us = [u for u in seq if meta[u]["op"] == op]
        say(f"    {op:12} {len(us):3}" + "".join(f"{st.mean(p(u, g, 320) for u in us):8.3f}" for g in GENS))
    never = [u for u in seq if all(p(u, g, 320) == 0 for g in GENS)]
    say(f"  never killed in oracle mode by any generator at B320: {len(never)} {never[:12]}")


if __name__ == "__main__":
    raise SystemExit(main())
