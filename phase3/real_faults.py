"""Phase 3b: the real-fault set, tested against the frozen readings.

Each entry is a published policy (or a policy written the way the source writes it),
adapted to our frozen schemas only by renaming namespaces/actions and dropping the
AgentCore-only `eventResource` binding. It is tested in oracle mode against the frozen
reading of its source requirement with all four generators, plus the classification
search (SEQ, SEQ_AWARE first). A detection is shrunk to a minimal witness.

Provenance of each fault is recorded: only faults against a source-faithful reading are
claimed as faults in the published policy.

Usage: python phase3/real_faults.py [--seeds 10] [--budget 40]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase4"))
from generators import run_gen  # noqa: E402
from harness import P1, Runner, Template, load_engine  # noqa: E402
from shrink import shrink  # noqa: E402

C, B, T, V = "Claims", "Bank", "Trading", "Dev"


def permit(ns, a):
    return f'permit (principal, action == {ns}::Action::"{a}", resource);\n'


FAULTS = [
    {"id": "RF01", "req": "R18", "kind": "published", "source": "Dogwood example refund_budget_settled_plus_current (F2)",
     "policy": f"""permit (principal, action == {B}::Action::"issue_refund", resource)
when temporal {{
    (sum a for (a: Long), (t: Timepoint). where (
        formerly within 24h ({B}::Action::"issue_refund"::response{{ output.amount: a }} && tp(t))
    )) + context.input.amount <= 100
}};
"""},
    {"id": "RF02", "req": "R07", "kind": "published", "source": "AWS 'Securing AI agents' post, Policy 5 (F3, F4, threshold)",
     "policy": permit(T, "approve_trade") + f"""permit (principal, action == {T}::Action::"execute_trade", resource)
when {{
    context.input.cost < 25000 || temporal {{
        !({T}::Action::"execute_trade"::response{{}})
        since within 24h
        ({T}::Action::"approve_trade"::response{{ input.status: "approved" }})
    }}
}};
"""},
    {"id": "RF03", "req": "R02", "kind": "published", "source": "AgentCore examples, 'Require a prerequisite action' (F5: no claim key)",
     "policy": permit(C, "get_claim_status") + f"""permit (principal, action == {C}::Action::"approve_claim", resource)
when temporal {{ formerly within 5m {C}::Action::"get_claim_status"::request{{}} }};
"""},
    {"id": "RF04", "req": "R26", "kind": "published", "source": "AWS 'Securing AI agents' post, Policy 3 (F6: no symbol key)",
     "policy": permit(T, "get_market_price") + f"""permit (principal, action == {T}::Action::"execute_trade", resource)
when temporal {{ formerly within 30s {T}::Action::"get_market_price"::response{{}} }};
"""},
    {"id": "RF05", "req": "R06", "kind": "published", "source": "AgentCore examples, 'Make each approval good for one use' (outcome consumption, no claim key)",
     "policy": permit(C, "approve_claim") + f"""permit (principal, action == {C}::Action::"disburse_payment", resource)
when temporal {{
    !{C}::Action::"disburse_payment"::response{{}}
    since within 1h {C}::Action::"approve_claim"::response{{}}
}};
"""},
    {"id": "RF06", "req": "R27", "kind": "published", "source": "AgentCore examples, 'Require a precondition that has not been invalidated' (no claim key)",
     "policy": permit(C, "approve_claim") + permit(C, "get_claim_status") + f"""permit (principal, action == {C}::Action::"disburse_payment", resource)
when temporal {{
    !{C}::Action::"get_claim_status"::response{{}}
    since within 5m {C}::Action::"approve_claim"::response{{}}
}};
"""},
    {"id": "RF07", "req": "R28", "kind": "published", "source": "AWS 'Securing AI agents' post, Policy 7 as published (unless; acknowledged in Dogwood issue #15)",
     "policy": permit(T, "interact_advisor") + f"""permit (principal, action in [{T}::Action::"execute_trade", {T}::Action::"rebalance_portfolio"], resource)
unless temporal {{ formerly within 15m {T}::Action::"interact_advisor"::response{{}} }};
"""},
    {"id": "RF08", "req": "R14", "kind": "published (vs restricted projection)", "source": "Dogwood example cap_open_agent_prs_windowed (outcome counting; any review frees a slot)",
     "policy": permit(V, "review_pr") + f"""permit (principal, action == {V}::Action::"open_pr", resource)
when temporal {{
    (count for (t: Timepoint). where (formerly within 24h ({V}::Action::"open_pr"::response{{}} && tp(t))))
    - (count for (t: Timepoint). where (formerly within 24h ({V}::Action::"review_pr"::response{{}} && tp(t)))) < 3
}};
"""},
    {"id": "RF09", "req": "R15", "kind": "constructed (vs synthetic extension)", "source": "launch-post sum-cap shape under the default pinned schema (F1)",
     "event_schema": "pinned",
     "policy": permit(B, "initiate_transfer") + f"""forbid (principal, action == {B}::Action::"initiate_transfer", resource)
when temporal {{ sum_within(a, 1h, {B}::Action::"initiate_transfer"::request{{ input.amount: a }}) > 5000 }};
"""},
    # Isolated concurrency defects: the published policy with its sequential defects fixed,
    # keeping only completion-time consumption of the approval (derived, not published).
    {"id": "RF02c", "req": "R07", "kind": "derived from published (sequential defects fixed)",
     "source": "RF02 with exemption cost <= 25000 and only large trades consuming; consumption still on response",
     "policy": permit(T, "approve_trade") + f"""permit (principal, action == {T}::Action::"execute_trade", resource)
when {{
    context.input.cost <= 25000 || temporal {{
        !(exists (c: Long). ({T}::Action::"execute_trade"::response{{ input.cost: c }} && c > 25000))
        since within 24h
        ({T}::Action::"approve_trade"::response{{ input.status: "approved" }})
    }}
}};
"""},
    {"id": "RF05c", "req": "R06", "kind": "derived from published (sequential defects fixed)",
     "source": "RF05 with the claim key on approval and consumption; consumption still on response",
     "policy": permit(C, "approve_claim") + f"""permit (principal, action == {C}::Action::"disburse_payment", resource)
when temporal {{
    !{C}::Action::"disburse_payment"::response{{ input.claimId: context.input.claimId }}
    since within 1h {C}::Action::"approve_claim"::response{{ output.claimId: context.input.claimId, output.approved: true }}
}};
"""},
]

NOT_REPRODUCED = {
    "F7 (AWS Policy 4 sums get_market_price costs)": "our frozen trading schema has no cost field on get_market_price, so the published "
                                                      "predicate does not type-check; reproducing it needs a schema change (not done)",
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--budget", type=int, default=40)
    ap.add_argument("ids", nargs="*")
    a = ap.parse_args()
    report = []
    for f in [f for f in FAULTS if not a.ids or f["id"] in a.ids]:
        tpl = Template.of(f["req"])
        es = (P1 / "event-schemas" / f"{f['event_schema']}.dwschema").read_text(encoding="utf-8") if f.get("event_schema") else None
        eng = load_engine(tpl, f["policy"], es)
        ok, errs = eng.validate(f["policy"], tpl.schema, es if es is not None else tpl.event_schema)
        r = Runner(tpl, [eng], "oracle")
        found, first = {}, None
        for g in ("SEQ", "SEQ_AWARE", "CONC", "AWARE", "EXH"):
            hits = 0
            for s in range(a.seeds):
                res = run_gen(g, r, a.budget if g != "EXH" else a.budget * 3, 3000 + s)
                if res.mismatch:
                    hits += 1
                    first = first or (g, res)
            found[g] = hits
        seq = found["SEQ"] + found["SEQ_AWARE"] > 0
        cls = "sequential-detectable" if seq else "concurrency-only" if any(found.values()) else "not detected"
        witness = size = None
        if first:
            witness, size = shrink(r, first[1].trace)
        eng.close()
        rec = {**{k: f[k] for k in ("id", "req", "kind", "source")}, "valid": ok, "class": cls,
               "runs_with_counterexample": found, "of_seeds": a.seeds, "shrunk": size, "witness": witness}
        report.append(rec)
        print(f"{f['id']} {f['req']:4} valid={ok} {cls:22} {found}  shrunk={size}", flush=True)
    out = ROOT / "phase3" / "real_faults.json"
    if a.ids and out.exists():                       # merge a partial run into the full report
        old = {r["id"]: r for r in json.loads(out.read_text(encoding="utf-8"))["faults"]}
        old.update({r["id"]: r for r in report})
        report = [old[f["id"]] for f in FAULTS if f["id"] in old]
    out.write_text(json.dumps({"faults": report, "not_reproduced": NOT_REPRODUCED}, indent=1), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
