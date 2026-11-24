"""Cohen's kappa between labelers, and between each labeler and Oracle A.

Usage: python phase2/kappa.py labels-A.json [labels-B.json ...]
Items labeled 'ambiguous' are reported separately and left out of kappa (they are
spec-ambiguity candidates, triage bin 2).
"""
from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

KEY = Path(__file__).resolve().parent / "labeling" / "key.json"


def kappa(a: list[str], b: list[str]) -> float:
    n = len(a)
    if n == 0:
        return float("nan")
    cats = sorted(set(a) | set(b))
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def load(p: str) -> tuple[str, dict[str, str]]:
    d = json.loads(Path(p).read_text(encoding="utf-8"))
    return d.get("labeler") or Path(p).stem, {k: v.get("label") for k, v in d["labels"].items() if v.get("label")}


def pair(name_a, la, name_b, lb) -> None:
    common = sorted(set(la) & set(lb))
    amb = [i for i in common if "ambiguous" in (la[i], lb[i])]
    use = [i for i in common if i not in amb]
    k = kappa([la[i] for i in use], [lb[i] for i in use])
    agree = sum(la[i] == lb[i] for i in use)
    print(f"{name_a} vs {name_b}: kappa = {k:.3f} on {len(use)} items ({agree} agree); ambiguous by either: {len(amb)}")
    for i in use:
        if la[i] != lb[i]:
            print(f"    disagree {i}: {name_a}={la[i]} {name_b}={lb[i]}")


def main(paths: list[str]) -> None:
    key = {k: v["oracle_a"] for k, v in json.loads(KEY.read_text(encoding="utf-8")).items()}
    labelers = [load(p) for p in paths]
    for (na, la), (nb, lb) in itertools.combinations(labelers, 2):
        pair(na, la, nb, lb)
    for n, l in labelers:
        pair(n, l, "OracleA", key)
    print("target: kappa >= 0.8 (research-plan.md, Phase 2)")


if __name__ == "__main__":
    main(sys.argv[1:])
