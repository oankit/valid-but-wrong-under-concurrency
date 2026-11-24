"""Differential test of the two oracles on random traces.

For each requirement encoded in Oracle B, generate random traces over the actions that
appear in its frozen sanity bundle: values are drawn near the thresholds the readings use,
timestamps jump across the windows, several agents and two sessions take part, and calls
overlap (a request may be issued while earlier calls are still in flight). Outcomes follow
assumption H-ERR, decided by Oracle A acting as the engine: an allowed call later gets a
response, a refused call gets an error.

Oracle B (MonPoly) then judges the finished trace. Every governed request must get the same
verdict from both oracles. A disagreement is a bug in one of them (or a spec ambiguity).

Usage: python phase2/diff_oracles.py [--traces N] [--seed S] [ids...]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from decimal import Decimal
from pathlib import Path

import oracle_a
import oracle_b
import traces
from traces import Entity, Event

ROOT = Path(__file__).resolve().parents[1]
B = ROOT / "phase1" / "bundles"
TMP = ROOT / "phase2" / "_diff"

INTS = [0, 1, 2, 3, 4, 50, 100, 500, 501, 512, 1024, 2048, 3000, 5000, 9999, 10000, 25000, 25001, 30000, 50000, 100000, 300000]
DECS = [Decimal(x) for x in ("0.0", "0.001", "0.5", "1.0", "2.0", "2.0001", "3.0")]
STRS = ["a", "b", "pending", "delivered", "Overdue", "Paid", "business", "economy", "approved"]
STEPS = [1, 1, 5, 30, 59, 60, 61, 300, 900, 1800, 3600, 86400]


def principal_types(cedar: str) -> dict[str, str]:
    import re
    text = re.sub(r"//[^\n]*", "", cedar)
    return {m.group(1): re.search(r"principal:\s*\[(\w+)\]", m.group(2)).group(1)
            for m in re.finditer(r'action\s+"(\w+)"\s+appliesTo\s*\{(.*?)\}\s*;', text, re.S)}


class Gen:
    def __init__(self, rid: str, rng: random.Random):
        b = B / rid
        self.rng = rng
        self.cedar = (b / "schema.cedarschema").read_text(encoding="utf-8")
        self.sigs = oracle_b.schema_sigs(self.cedar)
        self.ptypes = principal_types(self.cedar)
        seen = traces.load(b / "trace.log")
        self.ns = seen[0].ns
        self.actions = sorted({e.action for e in seen if e.kind == "request"})
        # values that appear in the bundle trace: keys like claim ids, users, details, confirmation ids
        self.seen_strs = sorted({v for e in seen for g in ("input", "output") for v in e.fields.get(g, {}).values() if isinstance(v, str)})
        self.rids: list[str] = []
        self.spec = oracle_a.SPECS[rid]
        self.rid = rid

    BOOLS = {"approved", "verified", "passed", "clean", "complete", "contract_ended", "done", "paid", "ok",
             "filled", "recorded", "refunded", "deleted", "deployed", "pushed", "ack"}
    ENUMS = {"status": ["pending", "delivered", "Overdue", "Paid", "approved"], "cabin": ["business", "economy"]}

    def new_trace_pool(self) -> None:
        """A small set of key values per trace, so keys (claim, account, order...) collide often."""
        self.pool = self.rng.sample(self.seen_strs, min(3, len(self.seen_strs))) + ["a"]

    def val(self, ty: str, name: str, inputs: dict | None = None):
        r = self.rng
        if ty == "int":
            return r.choice(INTS)
        if ty == "float":
            return r.choice(DECS)
        if name in self.BOOLS:
            return r.random() < 0.7
        if name == "action":
            return r.choice(self.actions)
        if name in self.ENUMS:
            return r.choice(self.ENUMS[name])
        if inputs and r.random() < 0.6:           # outputs often echo an input (e.g. claimId)
            same = [v for v in inputs.values() if isinstance(v, str)]
            if same:
                return r.choice(same)
        return r.choice(self.pool + self.rids[-2:])

    def fields(self, action: str, kind: str, rid: str, who: Entity, sess: str, inputs: dict | None) -> dict:
        sig = self.sigs[action]
        out = {"requestId": rid, "sessionId": sess, "callerPrincipal": who}
        out["input"] = inputs if inputs is not None else {n: self.val(t, n) for n, t in sig.inputs}
        if kind == "response":
            out["output"] = {n: self.val(t, n, out["input"]) for n, t in sig.outputs}
        return out

    def trace(self, n_calls: int) -> list[Event]:
        r = self.rng
        self.new_trace_pool()
        events: list[Event] = []
        pending: list[tuple[Event, bool]] = []
        t = 0
        calls = 0
        while calls < n_calls or pending:
            t += r.choice(STEPS)
            if pending and (calls >= n_calls or r.random() < 0.45):
                req, ok = pending.pop(r.randrange(len(pending)))
                kind = "response" if ok else "error"
                f = self.fields(req.action, kind, req.rid, req.principal, req.session, req.fields["input"])
                events.append(Event(t, self.ns, req.action, kind, req.principal, f, len(events)))
                continue
            action = r.choice(self.actions)
            ptype = self.ptypes[action]
            who = Entity(f"{self.ns}::{ptype}", r.choice(["a1", "a2", "a3"]) if ptype == "Agent" else "c1")
            sess = "s1" if r.random() < 0.85 else "s2"
            rid = f"q{calls}"
            self.rids.append(rid)
            req = Event(t, self.ns, action, "request", who, self.fields(action, "request", rid, who, sess, None), len(events))
            events.append(req)
            ok = dict(oracle_a.verdicts(self.rid, events))[t] == "ALLOW"
            pending.append((req, ok))
            calls += 1
        return events


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--traces", type=int, default=15)
    ap.add_argument("--calls", type=int, default=14)
    ap.add_argument("--seed", type=int, default=750)
    ap.add_argument("ids", nargs="*")
    a = ap.parse_args()
    ids = a.ids or [i for i in sorted(oracle_a.SPECS) if i not in oracle_b.NOT_ENCODED]
    total = mism = 0
    report = {}
    for rid in ids:
        spec = oracle_a.SPECS[rid]
        rng = random.Random(f"{a.seed}:{rid}")
        n_dec = n_bad = n_deny = 0
        for k in range(a.traces):
            g = Gen(rid, rng)
            ev = g.trace(a.calls)
            va = oracle_a.verdicts(rid, ev, governed_only=True)
            refused = oracle_b.run(rid, ev, g.cedar, spec.sharing, TMP / rid)
            gov = [e for e in ev if e.kind == "request" and e.action in spec.governed]
            for e, (_, v) in zip(gov, va):
                vb = "DENY" if (e.t, e.rid) in refused else "ALLOW"
                n_dec += 1
                n_deny += v == "DENY"
                if vb != v:
                    n_bad += 1
                    if n_bad <= 2:
                        (TMP / rid / f"mismatch_{k}.json").write_text(json.dumps(
                            {"t": e.t, "rid": e.rid, "A": v, "B": vb}, indent=1), encoding="utf-8")
        total += n_dec
        mism += n_bad
        report[rid] = (n_dec, n_deny, n_bad)
        print(f"{'OK ' if n_bad == 0 else 'BAD'} {rid}: {n_dec} governed decisions ({n_deny} DENY), mismatches {n_bad}", flush=True)
    print(f"\nTOTAL: {total} governed decisions over {len(ids)} requirements, {mism} mismatches between Oracle A and Oracle B")
    return 1 if mism else 0


if __name__ == "__main__":
    sys.exit(main())
