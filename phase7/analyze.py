"""Phase 7 main-run analysis (H4): validity, fault labels, fault classes and variance breakdown.

  python phase7/analyze.py [--dir phase7/gen/main] [--out phase7/main-analysis.txt]

Inputs, per part P (e.g. qwen3.5-27b-gptq-int4-R): P.jsonl (generations) and P.realism.jsonl
(realism.py: frozen + consistent scorings combined). One generation = one (model, req, template,
sample). Outcomes per generation:
  valid        the policy passes `dogwood validate` (after up to 3 repair turns)
  valid1       valid at the first reply (no repair)
  vbw          valid but wrong: valid and a confirmed fault (the realism rule's primary label)
  vbw_any      valid and any fault in the frozen scoring (confirmed or realism-dependent)

Variance breakdown. The design is balanced: every (model, req, template) cell has the same number
of samples. So the sums of squares of the full factorial ANOVA (model M, requirement R,
template T, their interactions, and the residual = sample) add up to the total. "Prompt" is
(req, template): one fixed text per pair. H4 says the error rate varies more by prompt than by
sample; we estimate the one-way random-effects variance components (between prompts and
within prompts) per model, with a bootstrap over prompts for the difference.
"""
from __future__ import annotations

import argparse
import itertools
import math
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

KEY = ("model", "req", "template", "sample")


def load(d: Path) -> list[dict]:
    rows = []
    for gp in sorted(d.glob("*.jsonl")):
        if gp.name.count(".") != 1:  # skip *.scores.jsonl, *.realism.jsonl
            continue
        rp = gp.with_suffix(".realism.jsonl")
        if not rp.exists():
            raise SystemExit(f"missing {rp}")
        real = {tuple(r[k] for k in KEY): r for r in map(json.loads, open(rp, encoding="utf-8"))}
        for g in map(json.loads, open(gp, encoding="utf-8")):
            k = tuple(g[x] for x in KEY)
            r = real[k]
            fin = r["final"]
            rows.append({
                "model": g["model"], "req": g["req"], "template": g["template"], "sample": g["sample"],
                "stratum": "R (core)" if g["req"].startswith("R") else "T (tau-bench)",
                "valid": int(fin not in ("invalid", "no-policy")),
                "valid1": int(g.get("valid_round") == 0),
                "vbw": int(fin == "fault (confirmed)"),
                "vbw_any": int(fin in ("fault (confirmed)", "fault (realism-dependent)")),
                "final": fin, "cls": r.get("cls"), "direction": r.get("direction"),
                "frozen": r.get("frozen"), "consistent": r.get("consistent"),
            })
    if len({tuple(r[k] for k in KEY) for r in rows}) != len(rows):
        raise SystemExit("duplicate generations")
    return rows


def pct(a: int, b: int) -> str:
    return f"{a}/{b} ({100 * a / b:.1f}%)" if b else "0/0"


def anova(rows: list[dict], y: str, factors=("model", "req", "template")) -> list[tuple[str, float, int]]:
    """Balanced full-factorial sums of squares. Returns (term, SS, df), residual last."""
    mean = sum(r[y] for r in rows) / len(rows)
    levels = {f: sorted({r[f] for r in rows}) for f in factors}
    cells = Counter(tuple(r[f] for f in factors) for r in rows)
    n = set(cells.values())
    if len(n) != 1 or len(cells) != math.prod(len(v) for v in levels.values()):
        raise SystemExit(f"design not balanced for {y}: cell sizes {sorted(n)}")
    # SS of a set of factors S = sum over S-margins of count * (margin mean - grand mean)^2;
    # the interaction SS is that minus the SS of every proper subset term (inclusion-exclusion).
    def ss_marg(S):
        g = defaultdict(list)
        for r in rows:
            g[tuple(r[f] for f in S)].append(r[y])
        return sum(len(v) * (sum(v) / len(v) - mean) ** 2 for v in g.values())
    marg, term = {}, {}
    for k in range(1, len(factors) + 1):
        for S in itertools.combinations(factors, k):
            marg[S] = ss_marg(S)
            term[S] = marg[S] - sum(term[T] for j in range(1, k) for T in itertools.combinations(S, j))
    total = sum((r[y] - mean) ** 2 for r in rows)
    out = []
    for S, ss in term.items():
        df = 1
        for f in S:
            df *= len(levels[f]) - 1
        out.append((" x ".join(S), ss, df))
    out.append(("residual (sample)", total - marg[factors], len(rows) - len(cells)))
    return out


def components(rows: list[dict], y: str) -> tuple[float, float]:
    """One-way random effects over prompts (req, template): (between-prompt var, within-prompt var)."""
    g = defaultdict(list)
    for r in rows:
        g[(r["req"], r["template"])].append(r[y])
    k, n = len(g), len(next(iter(g.values())))
    mean = sum(r[y] for r in rows) / len(rows)
    msb = sum(n * (sum(v) / n - mean) ** 2 for v in g.values()) / (k - 1)
    msw = sum((x - sum(v) / n) ** 2 for v in g.values() for x in v) / (k * (n - 1))
    return max(0.0, (msb - msw) / n), msw


def boot_diff(rows: list[dict], y: str, B: int = 2000, seed: int = 0) -> tuple[float, float, float]:
    """Bootstrap over prompts of (between - within). Returns (low 2.5%, high 97.5%, share > 0)."""
    g = defaultdict(list)
    for r in rows:
        g[(r["req"], r["template"])].append(r)
    keys = sorted(g)
    rng = random.Random(seed)
    d = []
    for _ in range(B):
        pick = [rng.choice(keys) for _ in keys]
        rs = [dict(r, req=f"{i}:{r['req']}") for i, k in enumerate(pick) for r in g[k]]
        b, w = components(rs, y)
        d.append(b - w)
    d.sort()
    return d[int(0.025 * B)], d[int(0.975 * B) - 1], sum(x > 0 for x in d) / B


def report(rows: list[dict]) -> str:
    L = []
    p = L.append
    models = sorted({r["model"] for r in rows})
    tpls = sorted({r["template"] for r in rows})
    reqs = sorted({r["req"] for r in rows})
    p(f"Phase 7 main run: {len(rows)} generations; {len(models)} models x {len(reqs)} requirements x "
      f"{len(tpls)} templates x {len({r['sample'] for r in rows})} samples")
    p("")
    p("1. Validity (dogwood validate), first reply and after up to 3 repair turns")
    p(f"  {'model':24} {'tpl':3} {'first reply':>18} {'after repair':>18}")
    for m in models:
        for t in tpls + ["all"]:
            s = [r for r in rows if r["model"] == m and (t == "all" or r["template"] == t)]
            p(f"  {m:24} {t:3} {pct(sum(r['valid1'] for r in s), len(s)):>18} {pct(sum(r['valid'] for r in s), len(s)):>18}")
    p("")
    p("2. Final labels (realism rule) per model")
    labs = ["fault (confirmed)", "fault (realism-dependent)", "fault (consistent only)", "no fault found",
            "invalid", "no-policy"]
    p(f"  {'model':24} " + " ".join(f"{l[:18]:>18}" for l in labs))
    for m in models + ["all"]:
        c = Counter(r["final"] for r in rows if m == "all" or r["model"] == m)
        p(f"  {m:24} " + " ".join(f"{c[l]:>18}" for l in labs))
    p("")
    p("3. Valid but wrong (confirmed fault), per model and template")
    p(f"  {'model':24} {'tpl':3} {'of all generations':>20} {'of valid policies':>20} {'any fault, of valid':>20}")
    for m in models + ["all"]:
        for t in tpls + ["all"]:
            s = [r for r in rows if (m == "all" or r["model"] == m) and (t == "all" or r["template"] == t)]
            v = [r for r in s if r["valid"]]
            p(f"  {m:24} {t:3} {pct(sum(r['vbw'] for r in s), len(s)):>20} "
              f"{pct(sum(r['vbw'] for r in v), len(v)):>20} {pct(sum(r['vbw_any'] for r in v), len(v)):>20}")
    p("")
    p("4. Fault class and direction (H4: same fault classes as the mutants)")
    for fin in ("fault (confirmed)", "fault (realism-dependent)", "fault (consistent only)"):
        c = Counter((r["model"], r["cls"], r["direction"]) for r in rows if r["final"] == fin)
        p(f"  {fin}: {sum(c.values())}")
        for (m, cl, d), n in sorted(c.items()):
            p(f"    {m:24} {cl:24} {d:12} {n}")
    p("")
    p("5. By stratum")
    for st in sorted({r["stratum"] for r in rows}):
        for m in models:
            s = [r for r in rows if r["stratum"] == st and r["model"] == m]
            v = [r for r in s if r["valid"]]
            p(f"  {st:14} {m:24} valid {pct(len(v), len(s)):>18}  valid-but-wrong {pct(sum(r['vbw'] for r in s), len(s)):>18}"
              f"  of valid {pct(sum(r['vbw'] for r in v), len(v)):>18}")
    p("")
    p("6. By requirement (all models and templates; 45 generations each)")
    p(f"  {'req':8} {'valid':>7} {'confirmed':>9} {'realism-dep':>11} {'no fault':>8}  classes of confirmed")
    for q in reqs:
        s = [r for r in rows if r["req"] == q]
        c = Counter(r["final"] for r in s)
        cl = Counter(r["cls"] for r in s if r["final"] == "fault (confirmed)")
        p(f"  {q:8} {sum(r['valid'] for r in s):>7} {c['fault (confirmed)']:>9} {c['fault (realism-dependent)']:>11} "
          f"{c['no fault found']:>8}  {dict(cl)}")
    p("")
    p("7. Variance breakdown (balanced ANOVA, share of total sum of squares)")
    for y, what in (("vbw", "valid but wrong (confirmed)"), ("valid", "valid"), ("vbw_any", "valid and any frozen fault")):
        a = anova(rows, y)
        tot = sum(ss for _, ss, _ in a)
        p(f"  outcome: {what}; total SS {tot:.1f}")
        for term, ss, df in a:
            p(f"    {term:28} df {df:5}  SS {ss:8.2f}  share {100 * ss / tot:5.1f}%")
    p("")
    p("8. H4 variance components: between prompts (req x template) vs within prompts (sample)")
    p("   (one-way random effects; bootstrap 2,000 resamples of prompts for between - within)")
    for y, what in (("vbw", "valid but wrong (confirmed)"), ("valid", "valid")):
        p(f"  outcome: {what}")
        for m in models + ["pooled (model as part of the prompt)"]:
            s = [r for r in rows if r["model"] == m] if m in models else \
                [dict(r, template=f"{r['model']}/{r['template']}") for r in rows]
            b, w = components(s, y)
            lo, hi, pos = boot_diff(s, y)
            p(f"    {m:38} between {b:.4f}  within {w:.4f}  share between {100 * b / (b + w) if b + w else 0:5.1f}%"
              f"  diff 95% CI [{lo:+.4f}, {hi:+.4f}]  P(diff>0) {pos:.3f}")
    return "\n".join(L) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="phase7/gen/main")
    ap.add_argument("--out", default="phase7/main-analysis.txt")
    a = ap.parse_args()
    txt = report(load(Path(a.dir)))
    Path(a.out).write_text(txt, encoding="utf-8", newline="\n")
    print(txt)


if __name__ == "__main__":
    main()
