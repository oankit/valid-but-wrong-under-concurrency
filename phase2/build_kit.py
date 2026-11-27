"""Build the Phase 2 labeling kit for the inter-rater agreement (Cohen's kappa) study.

Writes phase2/labeling/:
  items.json   the items, with no answers (what labelers see)
  key.json     Oracle A's verdict per item (kept apart; not for labelers)
  kit.html     a self-contained labeling page (open in a browser, export labels)
  README.md    instructions for the labelers

Items: for each selected requirement, random short traces (seeded) are generated with the
Oracle-differential generator; one decision point Oracle A ALLOWS and one it DENIES are
picked, preferring points with a call of the governed action in flight. The trace shown is
the whole prefix up to the decision, so nothing relevant is hidden.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

import diff_oracles
import oracle_a

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "phase2" / "labeling"
SEED = 2026

SELECTED = ["R01", "R02", "R04", "R05", "R06", "R07", "R08", "R10", "R12", "R13", "R14", "R15", "R17",
            "R18", "R19", "R21", "R23", "R24", "R27", "R29", "R30",
            "T02", "T03-ext", "T04", "T05", "T09", "T11", "T14", "T15", "T16", "T17-ext"]


def reqs() -> dict[str, dict]:
    out = {}
    for f in ("requirements.json", "requirements-tau.json"):
        for r in json.loads((ROOT / "phase1" / f).read_text(encoding="utf-8"))["requirements"]:
            out[r["id"]] = r
    return out


def fmt_val(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if hasattr(v, "id") and hasattr(v, "ty"):
        return v.id
    return str(v)


def render(ev, upto: int, spec) -> list[dict]:
    """Human-readable rows for events[0..upto]; marks calls still in flight at the decision."""
    done = {e.rid for e in ev[:upto] if e.kind in ("response", "error")}
    rows = []
    for e in ev[: upto + 1]:
        args = ", ".join(f"{k}={fmt_val(v)}" for k, v in e.fields.get("input", {}).items())
        outs = ", ".join(f"{k}={fmt_val(v)}" for k, v in e.fields.get("output", {}).items())
        rows.append({
            "t": e.t, "who": f"{e.principal.ty.split('::')[-1]} {e.principal.id}", "session": e.session,
            "kind": e.kind.upper(), "action": e.action, "args": args, "outputs": outs, "call": e.rid,
            "in_flight": e.kind == "request" and e.index < upto and e.rid not in done,
            "decide": e.index == upto,
        })
    return rows


def pick(rid: str, rng: random.Random) -> list[dict]:
    spec = oracle_a.SPECS[rid]
    want = {"ALLOW": None, "DENY": None}
    for _ in range(40):
        g = diff_oracles.Gen(rid, rng)
        ev = g.trace(rng.choice([5, 6, 7, 8]))
        verdicts = dict(oracle_a.verdicts(rid, ev))
        for e in ev:
            if e.kind != "request" or e.action not in spec.governed:
                continue
            v = verdicts[e.t]
            in_flight = sum(1 for x in ev[: e.index] if x.kind == "request" and x.action == e.action
                            and not any(y.rid == x.rid and y.kind != "request" for y in ev[: e.index]))
            score = in_flight + rng.random()
            if want[v] is None or score > want[v][0]:
                want[v] = (score, ev, e.index)
        if all(want.values()) and min(w[0] for w in want.values()) >= 1:
            break
    items = []
    for v, w in want.items():
        if w:
            _, ev, idx = w
            items.append({"verdict": v, "rows": render(ev, idx, spec)})
    return items


# Kit v2 (2026-11-27): clarifications added after labeler LLM-1 found two wording gaps
# (phase2/labeling/results-llm-1.md). They restate the frozen readings; no verdict changes.
NOTES = {
    "T02": "If no user has been authenticated yet, this rule does not apply "
           "(authenticating before acting is a separate rule, T01).",
    "T17-ext": "The cap sums the mb field (megabytes) of allowed refuels; gb_amount is not used by this rule.",
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rq = reqs()
    rng = random.Random(SEED)
    items, key = [], {}
    for rid in SELECTED:
        for it in pick(rid, rng):
            items.append({"req": rid, "rows": it["rows"], "_v": it["verdict"]})
    rng.shuffle(items)
    out_items = []
    for n, it in enumerate(items, 1):
        iid = f"I{n:03d}"
        r = rq[it["req"]]
        key[iid] = {"req": it["req"], "oracle_a": it["_v"]}
        out_items.append({
            "id": iid, "req": it["req"], "title": r["title"], "rule": r["rule"],
            "provenance": r.get("provenance", ""), "readings": r["readings"], "rows": it["rows"],
            **({"note": NOTES[it["req"]]} if it["req"] in NOTES else {}),
        })
    (OUT / "items.json").write_text(json.dumps(out_items, indent=1), encoding="utf-8", newline="\n")
    (OUT / "key.json").write_text(json.dumps(key, indent=1), encoding="utf-8", newline="\n")
    tpl = (ROOT / "phase2" / "kit_template.html").read_text(encoding="utf-8")
    (OUT / "kit.html").write_text(tpl.replace("/*ITEMS*/[]", json.dumps(out_items)), encoding="utf-8", newline="\n")
    n_allow = sum(1 for v in key.values() if v["oracle_a"] == "ALLOW")
    print(f"{len(out_items)} items from {len(SELECTED)} requirements ({n_allow} ALLOW / {len(out_items) - n_allow} DENY by Oracle A)")


if __name__ == "__main__":
    main()
