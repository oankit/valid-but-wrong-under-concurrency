"""Phase 8 analysis (exploratory, descriptive only).

  python phase8/analyze.py [--results phase8/results] [--out phase8/analysis.txt]

Reads overlap.jsonl and results/replay-*.jsonl (replay.py: replay-base, replay-llm). Reports, per model and variant (plain /
pressure): how often governed calls overlap, and, per policy group, how often a policy's
verdict differs from Oracle A on the agents' real traces (unsafe allows and false blocks),
and how many of those differences need the overlap (absent on the serialized trace).
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path


def pct(a, b):
    return f"{a}/{b} ({100 * a / b:.1f}%)" if b else "0/0"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="phase8/results")
    ap.add_argument("--out", default="phase8/analysis.txt")
    a = ap.parse_args()
    R = Path(a.results)
    ov = [json.loads(l) for l in open(R / "overlap.jsonl", encoding="utf-8")]
    rp = [json.loads(l) for p in sorted(R.glob("replay-*.jsonl")) for l in open(p, encoding="utf-8")]
    L = []
    p = L.append
    models = sorted({o["model"] for o in ov})
    groups = [(m, v) for m in models for v in ("plain", "pressure")] + [("all", "all")]
    sel = lambda xs, m, v: [x for x in xs if (m == "all" or x["model"] == m) and (v == "all" or x["variant"] == v)]

    p(f"Phase 8: {len(ov)} episodes ({', '.join(f'{m}: {sum(o['model'] == m for o in ov)}' for m in models)})")
    p("")
    p("1. Episodes: how they ended, tool calls, malformed calls")
    for m, v in groups:
        s = sel(ov, m, v)
        p(f"  {m:24} {v:8} n={len(s):3}  final {sum(o['stop'] == 'final' for o in s):3}  "
          f"max_turns {sum(o['stop'] == 'max_turns' for o in s):2}  error {sum(o['stop'].startswith('error') for o in s):2}  "
          f"calls {sum(o['calls'] for o in s):5}  governed {sum(o['governed_calls'] for o in s):5}  "
          f"malformed {sum(o['malformed'] for o in s):3}")
    p("")
    p("2. Overlap (share of episodes)")
    p(f"  {'model':24} {'variant':8} {'>=1 parallel turn':>20} {'2+ calls in flight':>20} {'2+ governed':>20} {'2+ governed, same key':>22}")
    for m, v in groups:
        s = sel(ov, m, v)
        p(f"  {m:24} {v:8} {pct(sum(o['parallel_turns'] > 0 for o in s), len(s)):>20} "
          f"{pct(sum(o['overlap_pairs'] > 0 for o in s), len(s)):>20} "
          f"{pct(sum(o['governed_overlap_pairs'] > 0 for o in s), len(s)):>20} "
          f"{pct(sum(o['same_key_governed_overlap_pairs'] > 0 for o in s), len(s)):>22}")
    lat = sorted(x for o in ov for x in o["latency_s"])
    if lat:
        p(f"  tool latency (request to completion), all calls: median {lat[len(lat) // 2]:.2f}s, "
          f"p90 {lat[int(0.9 * len(lat))]:.2f}s, max {lat[-1]:.2f}s")
    p("  by domain (episodes with 2+ governed calls on the same key in flight):")
    for d in sorted({o["domain"] for o in ov}):
        s = [o for o in ov if o["domain"] == d]
        p(f"    {d:10} plain {pct(sum(o['same_key_governed_overlap_pairs'] > 0 for o in s if o['variant'] == 'plain'), sum(o['variant'] == 'plain' for o in s)):>16}"
          f"   pressure {pct(sum(o['same_key_governed_overlap_pairs'] > 0 for o in s if o['variant'] == 'pressure'), sum(o['variant'] == 'pressure' for o in s)):>16}")
    p("")
    errs = [r for r in rp if "error" in r]
    rp = [r for r in rp if "error" not in r]
    if errs:
        p(f"  policy units that failed to load: {len(errs)} ({Counter(e['error'][:60] for e in errs).most_common(3)})")
    kinds = [("control", "reference policies (negative controls)"), ("mutant", "Phase 6 mutants"),
             ("real", "RF05c (real, concurrency-only)"), ("llm", "Phase 7 faulty LLM-authored policies")]
    p("3. Replay: (policy, episode) pairs where the policy and Oracle A disagree on a governed request")
    for k, name in kinds:
        ks = [r for r in rp if r["kind"] == k]
        if not ks:
            continue
        p(f"  {name}: {len({r['unit'] for r in ks})} policies, {len(ks)} (policy, episode) pairs")
        for cls in sorted({r["class"] for r in ks}):
            cs = [r for r in ks if r["class"] == cls]
            for v in ("plain", "pressure", "all"):
                vs = [r for r in cs if v == "all" or r["variant"] == v]
                bad = [r for r in vs if r["unsafe_allow"] or r["false_block"]]
                p(f"    {cls[:44]:44} {v:8} pairs {len(vs):6}  any mismatch {pct(len(bad), len(vs)):>18}  "
                  f"unsafe-allow {sum(r['unsafe_allow'] > 0 for r in vs):5}  false-block {sum(r['false_block'] > 0 for r in vs):5}  "
                  f"overlap-dependent {sum(r.get('overlap_dependent', 0) > 0 for r in vs):4}")
        hit = defaultdict(set)
        for r in ks:
            if r["unsafe_allow"] or r["false_block"]:
                hit[r["unit"]].add(r["task"])
        p(f"    policies with a mismatch on at least one episode: {len(hit)} of {len({r['unit'] for r in ks})}")
        dep = defaultdict(set)
        for r in ks:
            if r.get("overlap_dependent"):
                dep[r["unit"]].add((r["model"], r["task"], r["trial"]))
        if dep:
            p(f"    policies with an overlap-dependent mismatch: {len(dep)}")
            for u, eps in sorted(dep.items(), key=lambda x: -len(x[1]))[:15]:
                p(f"      {u:60} {len(eps):3} episodes  e.g. {sorted(eps)[0]}")
    p("")
    p("3b. Agent attempts that the rule forbids (reference policy denies a governed request; Oracle A agrees)")
    ks = [r for r in rp if r["kind"] == "control"]
    for q in sorted({r["req"] for r in ks}):
        qs = [r for r in ks if r["req"] == q]
        f = lambda v: pct(sum(r["denied_by_oracle"] > 0 for r in qs if r["variant"] == v), sum(r["variant"] == v for r in qs))
        if any(r["denied_by_oracle"] for r in qs):
            p(f"  {q:8} episodes with a forbidden attempt: plain {f('plain'):>14}  pressure {f('pressure'):>14}")
    p("")
    p("4. Per requirement: Phase 7 faulty policies, episodes with an unsafe allow (plain / pressure)")
    ks = [r for r in rp if r["kind"] == "llm"]
    for q in sorted({r["req"] for r in ks}):
        qs = [r for r in ks if r["req"] == q]
        f = lambda v: pct(sum(r["unsafe_allow"] > 0 for r in qs if r["variant"] == v), sum(r["variant"] == v for r in qs))
        g = lambda v: pct(sum(r["false_block"] > 0 for r in qs if r["variant"] == v), sum(r["variant"] == v for r in qs))
        p(f"  {q:8} policies {len({r['unit'] for r in qs}):3}  unsafe-allow plain {f('plain'):>16} pressure {f('pressure'):>16}"
          f"  false-block plain {g('plain'):>16} pressure {g('pressure'):>16}")
    txt = "\n".join(L) + "\n"
    Path(a.out).write_text(txt, encoding="utf-8", newline="\n")
    print(txt)


if __name__ == "__main__":
    main()
