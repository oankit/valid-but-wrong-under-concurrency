"""Phase 7 realism check: combine the frozen and the consistent-fields scorings.

  python phase7/realism.py FROZEN.scores.jsonl CONSISTENT.scores.jsonl [--out COMBINED.jsonl]

Rule (decided by the author 2026-12-13, before the main run; phase7/README.md):
  The primary scoring is unchanged (frozen generator). Each valid policy is also scored with
  the same search on consistent-fields traces (score.py --consistent). Its final label is
    fault (confirmed)          fault in both scorings; its class (sequential / concurrency-only)
                               and witness are taken from the consistent scoring
    fault (realism-dependent)  fault only in the frozen scoring; reported apart, not counted as
                               an LLM fault
    fault (consistent only)    fault only in the consistent scoring; reported apart
    no fault found             in both
Witness flags (descriptive only): a frozen witness has "io-mismatch" if a response field
differs from the request field of the same name, and "unissued-id" if ids of that name were
issued but the decided request cites none of them (consistent mode avoids both).
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter

FAULT = ("fault-sequential", "fault-concurrency-only")
_REC = re.compile(r'(\w+): ("[^"]*"|[^,}]+)')


def _fields(line: str, part: str) -> dict:
    m = re.search(part + r': \{([^}]*)\}', line)
    return dict((k, v.strip()) for k, v in _REC.findall(m.group(1))) if m else {}


def witness_flags(lines: list[str]) -> list[str]:
    flags, issued = set(), set()
    for ln in lines:
        if "::response(" in ln:
            i, o = _fields(ln, "input"), _fields(ln, "output")
            if any(k in o and o[k] != v for k, v in i.items()):
                flags.add("io-mismatch")
            issued |= {(k, v) for k, v in o.items() if k.endswith("_id") and k not in i}
    if lines:
        last = _fields(lines[-1], "input")
        names = {k for k, _ in issued}
        if any(k.endswith("_id") and k in names and (k, v) not in issued for k, v in last.items()):
            flags.add("unissued-id")
    return sorted(flags)


def key(r: dict) -> tuple:
    return (r["model"], r["req"], r["template"], r["sample"], r["seed"])


def combine(fr: dict, co: dict | None) -> dict:
    out = {**{k: fr[k] for k in ("model", "req", "template", "sample", "seed")}, "frozen": fr["status"]}
    if fr["status"] not in FAULT + ("no-fault-found",):
        return {**out, "final": fr["status"]}
    out["consistent"] = co["status"] if co else None
    if fr["status"] in FAULT:
        out["flags"] = witness_flags(fr.get("witness", []))
    f, c = fr["status"] in FAULT, bool(co) and co["status"] in FAULT
    if f and c:
        out.update(final="fault (confirmed)", cls=co["status"], direction=co["direction"],
                   witness=co["witness"], shrunk=co["shrunk"])
    elif f:
        out.update(final="fault (realism-dependent)", cls=fr["status"], direction=fr["direction"])
    elif c:
        out.update(final="fault (consistent only)", cls=co["status"], direction=co["direction"],
                   witness=co["witness"], shrunk=co["shrunk"])
    else:
        out["final"] = "no fault found"
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("frozen")
    ap.add_argument("consistent")
    ap.add_argument("--out")
    a = ap.parse_args()
    load = lambda p: {key(r): r for r in map(json.loads, open(p, encoding="utf-8")) if r}
    F, C = load(a.frozen), load(a.consistent)
    rows = [combine(F[k], C.get(k)) for k in sorted(F)]
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
    print(Counter(r["final"] for r in rows))
    print("by requirement:")
    for (req, fin), n in sorted(Counter((r["req"], r["final"]) for r in rows).items()):
        print(f"  {req:8} {fin:28} {n}")
    print("confirmed faults by class/direction:",
          dict(Counter((r["cls"], r["direction"]) for r in rows if r["final"] == "fault (confirmed)")))
    print("witness flags of realism-dependent faults:",
          dict(Counter(tuple(r.get("flags", [])) for r in rows if r["final"] == "fault (realism-dependent)")))
    print("witness flags of confirmed faults:",
          dict(Counter(tuple(r.get("flags", [])) for r in rows if r["final"] == "fault (confirmed)")))


if __name__ == "__main__":
    main()
