"""Phase 5 pilot analysis (pure Python, no numpy/scipy).

Reads phase5/pilot.csv and reports:
  1. per class / generator / budget: mean kill probability over mutants, and its spread
  2. per mutant at the max budget: kill probability per generator (seed-level Bernoulli)
  3. paired tests on concurrency-only mutants at each budget:
       - per mutant, exact McNemar on shared seeds (AWARE vs each other generator)
       - across mutants, exact Wilcoxon signed-rank on per-mutant kill rates
  4. time to first kill (median decisions, censored at the budget)
  5. a seeds-per-mutant estimate for the main experiment: per concurrency-only mutant, the
     n that detects the pilot's AWARE-vs-other gap (one-sided, alpha 0.05, power 0.8)
Writes phase5/pilot-analysis.txt.
"""
from __future__ import annotations

import csv
import itertools
import math
import statistics as st
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GENS = ["SEQ", "CONC", "AWARE", "EXH"]
BUDGETS = [10, 20, 40, 80]
OUT: list[str] = []


def say(s: str = "") -> None:
    print(s)
    OUT.append(s)


def binom_two_sided(k: int, n: int) -> float:
    """Exact two-sided binomial test p-value for k of n at p = 0.5 (McNemar exact)."""
    if n == 0:
        return 1.0
    pk = [math.comb(n, i) / 2 ** n for i in range(n + 1)]
    return min(1.0, sum(p for p in pk if p <= pk[k] + 1e-12))


def wilcoxon_exact(diffs: list[float]) -> tuple[float, int]:
    """Exact two-sided Wilcoxon signed-rank p-value (zeros dropped, average ranks for ties)."""
    d = [x for x in diffs if abs(x) > 1e-12]
    n = len(d)
    if n == 0:
        return 1.0, 0
    order = sorted(range(n), key=lambda i: abs(d[i]))
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(abs(d[order[j + 1]]) - abs(d[order[i]])) < 1e-12:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    w_plus = sum(r for r, x in zip(ranks, d) if x > 0)
    # exact null distribution of W+ over 2^n sign patterns (n is small here)
    if n > 20:
        mu, sd = n * (n + 1) / 4, math.sqrt(n * (n + 1) * (2 * n + 1) / 24)
        z = (w_plus - mu) / sd
        return math.erfc(abs(z) / math.sqrt(2)), n
    total = 0
    extreme = 0
    mu = sum(ranks) / 2
    for signs in itertools.product((0, 1), repeat=n):
        w = sum(r for r, s in zip(ranks, signs) if s)
        total += 1
        extreme += abs(w - mu) >= abs(w_plus - mu) - 1e-9
    return extreme / total, n


def seeds_needed(p1: float, p2: float, za: float = 1.645, zb: float = 0.8416) -> int | None:
    """Per-group n to detect p1 > p2 (one-sided alpha 0.05, power 0.8), Fleiss with
    continuity correction. Pilot rates of 0 or 1 are shrunk by 0.5 / (seeds + 1) so a gap
    is not overstated. None if p1 <= p2 (no gap in the pilot)."""
    if p1 <= p2:
        return None
    d = p1 - p2
    pb = (p1 + p2) / 2
    n0 = (za * math.sqrt(2 * pb * (1 - pb)) + zb * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2 / d ** 2
    return math.ceil(n0 / 4 * (1 + math.sqrt(1 + 4 / (n0 * d))) ** 2)


def main() -> int:
    rows = list(csv.DictReader((ROOT / "phase5" / "pilot.csv").open(encoding="utf-8")))
    seeds = sorted({r["seed"] for r in rows})
    bmax = BUDGETS[-1]
    kill = {}                                     # (mutant, gen, seed) -> first kill or None
    cls, op = {}, {}
    for r in rows:
        kill[(r["mutant"], r["gen"], r["seed"])] = int(r["first_kill"]) if r["first_kill"] else None
        cls[r["mutant"]], op[r["mutant"]] = r["class"], r["op"]
    muts = sorted(cls)

    def p(m, g, b):
        ks = [kill[(m, g, s)] for s in seeds]
        return sum(k is not None and k <= b for k in ks) / len(ks)

    say(f"pilot: {len(muts)} mutants, {len(seeds)} seeds, generators {GENS}, budgets {BUDGETS}")
    say("\n1. mean kill probability over mutants (sd across mutants)")
    for c in ("concurrency-only", "sequential-detectable"):
        ms = [m for m in muts if cls[m] == c]
        say(f"  {c} ({len(ms)} mutants)")
        for g in GENS:
            cells = []
            for b in BUDGETS:
                v = [p(m, g, b) for m in ms]
                cells.append(f"B{b}: {st.mean(v):.2f} ({st.pstdev(v):.2f})")
            say(f"    {g:6} " + "  ".join(cells))

    say(f"\n2. per-mutant kill probability at B{bmax}")
    say("    " + f"{'mutant':26} {'op':11}" + "".join(f"{g:>7}" for g in GENS))
    dead = []
    for c in ("concurrency-only", "sequential-detectable"):
        for m in [m for m in muts if cls[m] == c]:
            vs = [p(m, g, bmax) for g in GENS]
            if max(vs) == 0:
                dead.append(m)
            say(f"    {m:26} {op[m]:11}" + "".join(f"{v:7.2f}" for v in vs) + ("   *" if c == "concurrency-only" else ""))
    say("    (* concurrency-only)")
    if dead:
        say(f"  never killed in oracle mode by any generator: {dead}")
        say("  (lockstep also compares non-governed actions; oracle mode checks governed requests only)")

    say("\n3. paired tests on concurrency-only mutants: AWARE vs each generator")
    conc = [m for m in muts if cls[m] == "concurrency-only"]
    for b in BUDGETS:
        for g in [g for g in GENS if g != "AWARE"]:
            diffs = [p(m, "AWARE", b) - p(m, g, b) for m in conc]
            pw, n = wilcoxon_exact(diffs)
            sig = 0
            for m in conc:
                ka = [kill[(m, "AWARE", s)] is not None and kill[(m, "AWARE", s)] <= b for s in seeds]
                kg = [kill[(m, g, s)] is not None and kill[(m, g, s)] <= b for s in seeds]
                n10 = sum(x and not y for x, y in zip(ka, kg))
                n01 = sum(y and not x for x, y in zip(ka, kg))
                sig += binom_two_sided(min(n10, n01), n10 + n01) < 0.05 and n10 > n01
            say(f"  B{b:<3} AWARE vs {g:5}: mean diff {st.mean(diffs):+.2f}; Wilcoxon p = {pw:.4f} (n = {n}); "
                f"McNemar p < 0.05 favouring AWARE on {sig}/{len(conc)} mutants")

    say(f"\n4. median decisions to first kill (killed runs only) and censored share at B{bmax}")
    for c in ("concurrency-only", "sequential-detectable"):
        ms = [m for m in muts if cls[m] == c]
        for g in GENS:
            ks = [kill[(m, g, s)] for m in ms for s in seeds]
            hit = [k for k in ks if k is not None and k <= bmax]
            med = st.median(hit) if hit else float("nan")
            say(f"  {c:22} {g:6} median {med:5.1f}  censored {1 - len(hit) / len(ks):.2f}")

    say("\n5. seeds per mutant to detect the pilot's AWARE-vs-other gap on each concurrency-only")
    say("   mutant (one-sided, alpha 0.05, power 0.8; Fleiss sample size with continuity correction)")
    for b in (40, bmax):
        for g in [g for g in GENS if g != "AWARE"]:
            needs = []
            for m in conc:
                sh = lambda x: (x * len(seeds) + 0.5) / (len(seeds) + 1)   # noqa: E731
                needs.append(seeds_needed(sh(p(m, "AWARE", b)), sh(p(m, g, b))))
            fin = sorted(n for n in needs if n is not None)
            say(f"  B{b:<3} AWARE vs {g:5}: gap detectable on {len(fin)}/{len(conc)} mutants; "
                f"seeds needed median {st.median(fin) if fin else '-'}, max {max(fin) if fin else '-'}")
    (ROOT / "phase5" / "pilot-analysis.txt").write_text("\n".join(OUT) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
