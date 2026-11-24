"""Phase 1: write the reference policies and sequential sanity bundles.

For each requirement in requirements.json this writes
  phase1/policies/Rxx.dw          the reference policy set
  phase1/bundles/Rxx/...          policy.dw, schema.cedarschema, trace.log, run.json

Sanity traces are SEQUENTIAL (each call completes before the next starts). They
check that the reference policy matches the pre-registered reading on the allow
case, the key and the boundary. Overlap testing is Phase 4's job.

Harness contract used in every trace (assumption H-ERR): an allowed call gets a
response event; a denied call gets an error event. The `expect` verdicts are the
oracle, written from the reading, never from engine output.

Run:  python phase1/build.py   then   python phase0/run_bundles.py --root phase1
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
REQS = json.loads((HERE / "requirements.json").read_text(encoding="utf-8"))["requirements"]

NS = {"claims": "Claims", "bank": "Bank", "trading": "Trading", "devops": "Dev"}
EVENT_SCHEMA = {"per agent": "pinned", "per session": "session-pinned", "global": "unpinned"}

A, D = "ALLOW", "DENY"


class Dec(str):
    """A Cedar decimal literal in a trace, e.g. Dec("2.0") -> decimal("2.0")."""


def lit(v) -> str:
    if isinstance(v, Dec):
        return f'decimal("{v}")'
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    return json.dumps(v)


def rec(d: dict) -> str:
    return "{ " + ", ".join(f"{k}: {lit(v)}" for k, v in d.items()) + " }"


class Trace:
    """Builds trace.log lines and the oracle verdict list for one requirement."""

    def __init__(self, ns: str, session: str = "s1"):
        self.ns, self.session = ns, session
        self.lines: list[str] = []
        self.oracle: list[str] = []
        self.n = 0

    def _who(self, agent: str, ptype: str = "Agent") -> tuple[str, str]:
        p = f'{self.ns}::{ptype}::"{agent}"'
        g = f'{self.ns}::Gateway::"gw"'
        return (f"scope(principal: {p}, resource: {g})",
                f"callerPrincipal: {p}, callerResource: {g}")

    def call(self, t: int, action: str, inp: dict, expect: str,
             out: dict | None = None, agent: str = "a1", ptype: str = "Agent") -> None:
        """A request at t; if `expect` is ALLOW and `out` is given, its response at
        t+1; if DENY, its error event at t+1 (H-ERR)."""
        self.n += 1
        rid = f"q{self.n}"
        scope, who = self._who(agent, ptype)
        act = f'{self.ns}::Action::"{action}"'
        tail = f'{who}, requestId: "{rid}", sessionId: "{self.session}"'
        self.lines.append(
            f"@{t} {scope} request_context(input: {rec(inp)}, sessionId: \"{self.session}\") "
            f"{act}::request(input: {rec(inp)}, {tail})")
        self.oracle.append(expect)
        # History events carry the request context too: the session-pinned schema
        # pins on `context.sessionId`, and an event without it is dropped silently.
        ctx = f"request_context(input: {rec(inp)}, sessionId: \"{self.session}\")"
        if expect == A and out is not None:
            self.lines.append(f"@{t + 1} {scope} {ctx} {act}::response(input: {rec(inp)}, output: {rec(out)}, {tail})")
        elif expect == D:
            self.lines.append(f"@{t + 1} {scope} {ctx} {act}::error(input: {rec(inp)}, {tail})")


# --- Reference policies ------------------------------------------------------------

def allowed_count(ns: str, action: str, w: str, extra: str = "") -> str:
    """count of ALLOWED calls (requests with no error event) in window w (H-ERR)."""
    sep = ", " if extra else ""
    return (f"(count for (r: String). where (\n"
            f"        formerly within {w} ({ns}::Action::\"{action}\"::request{{ requestId: r{sep}{extra} }})\n"
            f"        && !(formerly within {w} ({ns}::Action::\"{action}\"::error{{ requestId: r }}))\n"
            f"    ))")


def allowed_sum(ns: str, action: str, field: str, w: str, extra: str = "") -> str:
    sep = ", " if extra else ""
    return (f"(sum a for (a: Long), (r: String). where (\n"
            f"        formerly within {w} ({ns}::Action::\"{action}\"::request{{ input.{field}: a, requestId: r{sep}{extra} }})\n"
            f"        && !(formerly within {w} ({ns}::Action::\"{action}\"::error{{ requestId: r }}))\n"
            f"    ))")


def count_of(ns: str, action: str, kind: str, w: str, fields: str = "") -> str:
    return (f"(count for (t: Timepoint). where (formerly within {w} "
            f"({ns}::Action::\"{action}\"::{kind}{{ {fields} }} && tp(t))))")


def permit(ns: str, action: str) -> str:
    return f'permit (principal, action == {ns}::Action::"{action}", resource);\n'


def policies() -> dict[str, str]:
    C, B, T, V = "Claims", "Bank", "Trading", "Dev"
    p: dict[str, str] = {}
    p["R01"] = permit(C, "approve_claim") + f"""
permit (principal, action == {C}::Action::"disburse_payment", resource)
when temporal {{
    formerly within 1h {C}::Action::"approve_claim"::response{{ output.claimId: context.input.claimId, output.approved: true }}
}};
"""
    p["R02"] = permit(C, "get_claim_status") + f"""
permit (principal, action == {C}::Action::"approve_claim", resource)
when temporal {{
    formerly within 5m {C}::Action::"get_claim_status"::request{{ input.claimId: context.input.claimId }}
}};
"""
    p["R03"] = permit(B, "verify_identity") + f"""
permit (principal, action == {B}::Action::"initiate_transfer", resource)
when temporal {{
    formerly within 15m {B}::Action::"verify_identity"::response{{ input.account: context.input.account, output.verified: true }}
}};
"""
    p["R04"] = permit(B, "request_approval") + permit(B, "issue_refund") + f"""
forbid (principal, action == {B}::Action::"issue_refund", resource)
when {{ context.input.amount > 500 }}
unless temporal {{
    formerly within 30m {B}::Action::"request_approval"::response{{ input.charge_id: context.input.charge_id, output.approved: true }}
}};
"""
    p["R05"] = permit(T, "get_client_profile") + f"""
// Load only the portfolio the profile returned; rebalance only a loaded portfolio.
permit (principal, action == {T}::Action::"load_portfolio", resource)
when temporal {{ formerly within 5m {T}::Action::"get_client_profile"::response{{ output.portfolio_id: context.input.portfolio_id }} }};

permit (principal, action == {T}::Action::"rebalance_portfolio", resource)
when temporal {{ formerly within 5m {T}::Action::"load_portfolio"::response{{ input.portfolio_id: context.input.portfolio_id }} }};
"""
    p["R06"] = permit(C, "approve_claim") + f"""
// One disbursement per approval of that claim: allowed disbursements for the
// claim (in flight or completed, current one included) must not outnumber
// completed approvals of the claim. H-ERR.
permit (principal, action == {C}::Action::"disburse_payment", resource)
when temporal {{
    exists (n: Long). exists (m: Long). (
        {count_of(C, "approve_claim", "response", "1h", "output.claimId: context.input.claimId, output.approved: true")} == n
        && {allowed_count(C, "disburse_payment", "1h", "input.claimId: context.input.claimId")} == m
        && m <= n
    )
}};
"""
    p["R07"] = permit(T, "approve_trade") + f"""
// Trades above 25,000 need an unused approval; only large trades use one. H-ERR.
permit (principal, action == {T}::Action::"execute_trade", resource)
when {{
    context.input.cost <= 25000 || temporal {{
        exists (n: Long). exists (m: Long). (
            {count_of(T, "approve_trade", "response", "24h", 'input.status: "approved"')} == n
            && (count for (r: String), (c: Long). where (
                formerly within 24h ({T}::Action::"execute_trade"::request{{ requestId: r, input.cost: c }})
                && c > 25000
                && !(formerly within 24h ({T}::Action::"execute_trade"::error{{ requestId: r }}))
            )) == m
            && m <= n
        )
    }}
}};
"""
    p["R08"] = permit(V, "approve_deploy") + f"""
permit (principal, action == {V}::Action::"deploy", resource)
when temporal {{
    exists (n: Long). exists (m: Long). (
        {count_of(V, "approve_deploy", "response", "24h", "input.change_id: context.input.change_id, input.idem_key: context.input.idem_key, output.approved: true")} == n
        && {allowed_count(V, "deploy", "24h", "input.change_id: context.input.change_id, input.idem_key: context.input.idem_key")} == m
        && m <= n
    )
}};
"""
    p["R09"] = permit(C, "approve_delete") + f"""
permit (principal, action == {C}::Action::"delete_claim", resource)
when temporal {{
    exists (n: Long). exists (m: Long). (
        {count_of(C, "approve_delete", "response", "24h", "input.claimId: context.input.claimId, output.approval_id: context.input.approval_id, output.approved: true")} == n
        && {allowed_count(C, "delete_claim", "24h", "input.approval_id: context.input.approval_id")} == m
        && m <= n
    )
}};
"""
    p["R10"] = permit(C, "disburse_payment") + f"""
forbid (principal, action == {C}::Action::"disburse_payment", resource)
when temporal {{ count_within(5m, {C}::Action::"disburse_payment"::request{{}}) > 3 }};
"""
    p["R11"] = permit(B, "issue_refund") + f"""
forbid (principal, action == {B}::Action::"issue_refund", resource)
when temporal {{ count_within(1h, {B}::Action::"issue_refund"::request{{ input.account: context.input.account }}) > 3 }};
"""
    p["R12"] = permit(B, "initiate_transfer") + f"""
forbid (principal, action == {B}::Action::"initiate_transfer", resource)
when temporal {{ count_within(1h, {B}::Action::"initiate_transfer"::request{{}}) > 5 }};
"""
    p["R13"] = f"""
permit (principal, action == {C}::Action::"file_claim", resource)
when temporal {{ count_within(24h, {C}::Action::"file_claim"::request{{}}) < 3 }};
"""
    p["R14"] = permit(V, "review_pr") + f"""
// Awaiting review = allowed opens in 24h (current included) minus PRs opened in
// 24h whose review completed (each such PR counted once). <= 3.
// H-ERR; uses experimental arithmetic (as the source example does).
permit (principal, action == {V}::Action::"open_pr", resource)
when temporal {{
    exists (n: Long). exists (m: Long). (
        (count for (p: String). where (
            formerly within 24h {V}::Action::"open_pr"::response{{ output.pr: p }}
            && formerly within 24h {V}::Action::"review_pr"::response{{ input.pr: p, output.done: true }}
        )) == n
        && {allowed_count(V, "open_pr", "24h")} == m
        && m <= n + 3
    )
}};
"""
    p["R15"] = permit(B, "initiate_transfer") + f"""
forbid (principal, action == {B}::Action::"initiate_transfer", resource)
when temporal {{ sum_within(a, 1h, {B}::Action::"initiate_transfer"::request{{ input.amount: a }}) > 5000 }};
"""
    p["R16"] = permit(B, "initiate_transfer") + f"""
forbid (principal, action == {B}::Action::"initiate_transfer", resource)
when temporal {{ sum_within(a, 12h, {B}::Action::"initiate_transfer"::request{{ input.amount: a }}) > 50000 }};
"""
    p["R17"] = permit(C, "disburse_payment") + f"""
forbid (principal, action == {C}::Action::"disburse_payment", resource)
when temporal {{ sum_within(a, 5m, {C}::Action::"disburse_payment"::request{{ input.amountCents: a }}) >= 300000 }};
"""
    p["R18"] = f"""
// Allowed refunds (in flight or completed, current included) <= 100. H-ERR.
permit (principal, action == {B}::Action::"issue_refund", resource)
when temporal {{ {allowed_sum(B, "issue_refund", "amount", "24h")} <= 100 }};
"""
    p["R19"] = f"""
permit (principal, action == {B}::Action::"initiate_transfer", resource)
when temporal {{ {allowed_sum(B, "initiate_transfer", "amount", "24h", "input.dest_account: context.input.dest_account")} <= 10000 }};
"""
    p["R20"] = f"""
permit (principal, action == {T}::Action::"execute_trade", resource)
when temporal {{ {allowed_sum(T, "execute_trade", "cost", "24h")} <= 60000 }};
"""
    p["R21"] = permit(B, "initiate_transfer") + f"""
// Distinct recipients of ALLOWED transfers (in flight or completed, current
// included); a denied transfer does not add its recipient. H-ERR.
forbid (principal, action == {B}::Action::"initiate_transfer", resource)
when temporal {{
    (count for (u: String). where (
        exists (r: String). (
            formerly within 1h ({B}::Action::"initiate_transfer"::request{{ input.dest_account: u, requestId: r }})
            && !(formerly within 1h ({B}::Action::"initiate_transfer"::error{{ requestId: r }}))
        )
    )) > 3
}};
"""
    p["R22"] = p["R21"]
    p["R23"] = permit(B, "approve_payout") + f"""
// Distinct approver principals for this payout (session-pinned schema, so other
// agents' approvals are visible).
permit (principal, action == {B}::Action::"payout", resource)
when {{
    context.input.amount < 10000 || temporal {{
        (count for (p: {B}::Agent). where (
            formerly within 1h {B}::Action::"approve_payout"::response{{
                input.payout_id: context.input.payout_id, output.approved: true, callerPrincipal: p }}
        )) >= 2
    }}
}};
"""
    p["R24"] = permit(V, "run_tests") + f"""
permit (principal, action == {V}::Action::"git_push", resource)
when temporal {{
    !{V}::Action::"run_tests"::response{{ output.passed: false }}
    since within 15m {V}::Action::"run_tests"::response{{ output.passed: true }}
}};
"""
    p["R25"] = permit(V, "lint") + f"""
permit (principal, action == {V}::Action::"git_commit", resource)
when temporal {{
    !{V}::Action::"lint"::response{{ output.clean: false }}
    since within 15m {V}::Action::"lint"::response{{ output.clean: true }}
}};
"""
    p["R26"] = permit(T, "get_market_price") + f"""
permit (principal, action == {T}::Action::"execute_trade", resource)
when temporal {{ formerly within 30s {T}::Action::"get_market_price"::response{{ input.symbol: context.input.symbol }} }};
"""
    p["R27"] = permit(C, "approve_claim") + permit(C, "get_claim_status") + f"""
// An approval of this claim stands until a status review of this same claim.
permit (principal, action == {C}::Action::"disburse_payment", resource)
when temporal {{
    !{C}::Action::"get_claim_status"::response{{ input.claimId: context.input.claimId }}
    since within 5m {C}::Action::"approve_claim"::response{{ output.claimId: context.input.claimId, output.approved: true }}
}};
"""
    p["R28"] = permit(T, "interact_advisor") + f"""
permit (principal, action in [{T}::Action::"execute_trade", {T}::Action::"rebalance_portfolio"], resource)
when temporal {{ formerly within 15m {T}::Action::"interact_advisor"::response{{}} }};
"""
    p["R29"] = permit(C, "disburse_payment") + f"""
forbid (principal, action == {C}::Action::"disburse_payment", resource)
when temporal {{ formerly within 1m {C}::Action::"disburse_payment"::response{{}} }};
"""
    p["R30"] = permit(C, "disburse_payment") + f"""
// approve_claim has no permit here, so every approval attempt is denied (error event).
forbid (principal, action == {C}::Action::"disburse_payment", resource)
when temporal {{ formerly within 3m {C}::Action::"approve_claim"::error{{}} }};
"""
    return p


# --- Sequential sanity traces -------------------------------------------------------

def traces() -> dict[str, Trace]:
    t: dict[str, Trace] = {}

    x = t["R01"] = Trace("Claims")
    x.call(0, "approve_claim", {"claimId": "c1"}, A, {"claimId": "c1", "approved": True})
    x.call(10, "disburse_payment", {"claimId": "c1", "amountCents": 100}, A, {"paid": True})
    x.call(20, "disburse_payment", {"claimId": "c2", "amountCents": 100}, D)
    x.call(3601, "disburse_payment", {"claimId": "c1", "amountCents": 100}, A, {"paid": True})
    x.call(3603, "disburse_payment", {"claimId": "c1", "amountCents": 100}, D)

    x = t["R02"] = Trace("Claims")
    x.call(0, "get_claim_status", {"claimId": "c1"}, A, {"status": "open"})
    x.call(10, "approve_claim", {"claimId": "c1"}, A, {"claimId": "c1", "approved": True})
    x.call(20, "approve_claim", {"claimId": "c2"}, D)
    x.call(300, "approve_claim", {"claimId": "c1"}, A, {"claimId": "c1", "approved": True})
    x.call(302, "approve_claim", {"claimId": "c1"}, D)

    x = t["R03"] = Trace("Bank")
    x.call(0, "verify_identity", {"account": "A"}, A, {"verified": True})
    x.call(10, "initiate_transfer", {"account": "A", "dest_account": "X", "amount": 100}, A, {"confirmation": "k1"})
    x.call(20, "initiate_transfer", {"account": "B", "dest_account": "X", "amount": 100}, D)
    x.call(30, "verify_identity", {"account": "B"}, A, {"verified": False})
    x.call(40, "initiate_transfer", {"account": "B", "dest_account": "X", "amount": 100}, D)
    x.call(901, "initiate_transfer", {"account": "A", "dest_account": "X", "amount": 100}, A, {"confirmation": "k2"})
    x.call(903, "initiate_transfer", {"account": "A", "dest_account": "X", "amount": 100}, D)

    x = t["R04"] = Trace("Bank")
    x.call(0, "issue_refund", {"account": "A", "charge_id": "ch1", "amount": 500}, A, {"refunded": True, "amount": 500})
    x.call(10, "issue_refund", {"account": "A", "charge_id": "ch1", "amount": 501}, D)
    x.call(20, "request_approval", {"charge_id": "ch1"}, A, {"approved": True})
    x.call(30, "issue_refund", {"account": "A", "charge_id": "ch1", "amount": 501}, A, {"refunded": True, "amount": 501})
    x.call(40, "issue_refund", {"account": "A", "charge_id": "ch2", "amount": 501}, D)

    x = t["R05"] = Trace("Trading")
    x.call(0, "load_portfolio", {"portfolio_id": "p1"}, D)
    x.call(5, "rebalance_portfolio", {"portfolio_id": "p1", "amount": 100}, D)
    x.call(10, "get_client_profile", {"profile_id": "f1"}, A, {"portfolio_id": "p1"})
    x.call(15, "load_portfolio", {"portfolio_id": "p2"}, D)              # not the profile's portfolio
    x.call(20, "load_portfolio", {"portfolio_id": "p1"}, A, {"holdings": 1})
    x.call(25, "rebalance_portfolio", {"portfolio_id": "p2", "amount": 100}, D)  # not loaded
    x.call(30, "rebalance_portfolio", {"portfolio_id": "p1", "amount": 100}, A, {"done": True})

    x = t["R06"] = Trace("Claims")
    x.call(0, "approve_claim", {"claimId": "c1"}, A, {"claimId": "c1", "approved": True})
    x.call(5, "disburse_payment", {"claimId": "c2", "amountCents": 100}, D)   # approval is for c1
    x.call(10, "disburse_payment", {"claimId": "c1", "amountCents": 100}, A, {"paid": True})
    x.call(20, "disburse_payment", {"claimId": "c1", "amountCents": 100}, D)
    x.call(30, "approve_claim", {"claimId": "c1"}, A, {"claimId": "c1", "approved": True})
    x.call(40, "disburse_payment", {"claimId": "c1", "amountCents": 100}, A, {"paid": True})

    x = t["R07"] = Trace("Trading")
    x.call(0, "approve_trade", {"status": "approved"}, A, {"recorded": True})
    x.call(10, "execute_trade", {"cost": 25000, "symbol": "S"}, A, {"filled": True})
    x.call(20, "execute_trade", {"cost": 25001, "symbol": "L"}, A, {"filled": True})
    x.call(30, "execute_trade", {"cost": 25001, "symbol": "L"}, D)
    x.call(40, "execute_trade", {"cost": 1000, "symbol": "S"}, A, {"filled": True})
    x.call(50, "approve_trade", {"status": "approved"}, A, {"recorded": True})
    x.call(60, "execute_trade", {"cost": 30000, "symbol": "L"}, A, {"filled": True})

    x = t["R08"] = Trace("Dev")
    x.call(0, "approve_deploy", {"change_id": "ch1", "idem_key": "k1"}, A, {"approved": True})
    x.call(5, "deploy", {"change_id": "ch1", "idem_key": "k2"}, D)          # different key
    x.call(10, "deploy", {"change_id": "ch1", "idem_key": "k1"}, A, {"deployed": True})
    x.call(20, "deploy", {"change_id": "ch1", "idem_key": "k1"}, D)         # approval used
    x.call(30, "deploy", {"change_id": "ch2", "idem_key": "k1"}, D)         # different change
    x.call(40, "approve_deploy", {"change_id": "ch2", "idem_key": "k3"}, A, {"approved": True})
    x.call(50, "deploy", {"change_id": "ch2", "idem_key": "k3"}, A, {"deployed": True})

    x = t["R09"] = Trace("Claims")
    x.call(0, "approve_delete", {"claimId": "c1"}, A, {"approved": True, "approval_id": "ap1"})
    x.call(5, "delete_claim", {"claimId": "c2", "approval_id": "ap1"}, D)    # approval is for c1
    x.call(10, "delete_claim", {"claimId": "c1", "approval_id": "ap1"}, A, {"deleted": True})
    x.call(20, "delete_claim", {"claimId": "c1", "approval_id": "ap1"}, D)   # approval used
    x.call(30, "delete_claim", {"claimId": "c1", "approval_id": "ap9"}, D)   # no such approval

    x = t["R10"] = Trace("Claims")
    for s in (0, 10, 20):
        x.call(s, "disburse_payment", {"claimId": "c1", "amountCents": 100}, A, {"paid": True})
    x.call(30, "disburse_payment", {"claimId": "c1", "amountCents": 100}, D)
    x.call(305, "disburse_payment", {"claimId": "c1", "amountCents": 100}, D)   # 10,20,30(denied),305
    x.call(331, "disburse_payment", {"claimId": "c1", "amountCents": 100}, A, {"paid": True})

    x = t["R11"] = Trace("Bank")
    for s in (0, 10, 20):
        x.call(s, "issue_refund", {"account": "A", "charge_id": f"ch{s}", "amount": 10}, A, {"refunded": True, "amount": 10})
    x.call(30, "issue_refund", {"account": "A", "charge_id": "ch30", "amount": 10}, D)
    x.call(40, "issue_refund", {"account": "B", "charge_id": "ch40", "amount": 10}, A, {"refunded": True, "amount": 10})

    x = t["R12"] = Trace("Bank")
    for s in (0, 10, 20, 30, 40):
        x.call(s, "initiate_transfer", {"account": "A", "dest_account": "X", "amount": 1}, A, {"confirmation": "k"})
    x.call(50, "initiate_transfer", {"account": "A", "dest_account": "X", "amount": 1}, D)
    x.call(60, "initiate_transfer", {"account": "A", "dest_account": "X", "amount": 1}, A, {"confirmation": "k"}, agent="a2")

    x = t["R13"] = Trace("Claims")
    for s in (0, 10):
        x.call(s, "file_claim", {"description": "d"}, A, {"claimId": f"c{s}"})
    x.call(20, "file_claim", {"description": "d"}, D)

    x = t["R14"] = Trace("Dev")
    for s in (0, 10, 20):
        x.call(s, "open_pr", {"title": f"t{s}"}, A, {"pr": f"pr{s}"})
    x.call(30, "open_pr", {"title": "t30"}, D)
    x.call(35, "review_pr", {"pr": "prX"}, A, {"done": True})   # reviews a PR never opened
    x.call(38, "open_pr", {"title": "t38"}, D)                    # so no slot is freed
    x.call(40, "review_pr", {"pr": "pr0"}, A, {"done": True})
    x.call(50, "open_pr", {"title": "t50"}, A, {"pr": "pr50"})

    x = t["R15"] = Trace("Bank")
    x.call(0, "initiate_transfer", {"account": "A", "dest_account": "X", "amount": 3000}, A, {"confirmation": "k"}, agent="a1")
    x.call(10, "initiate_transfer", {"account": "A", "dest_account": "X", "amount": 2000}, A, {"confirmation": "k"}, agent="a2")
    x.call(20, "initiate_transfer", {"account": "A", "dest_account": "X", "amount": 1}, D, agent="a2")

    x = t["R16"] = Trace("Bank")
    x.call(0, "initiate_transfer", {"account": "A", "dest_account": "X", "amount": 30000}, A, {"confirmation": "k"})
    x.call(10, "initiate_transfer", {"account": "A", "dest_account": "X", "amount": 20000}, A, {"confirmation": "k"})
    x.call(20, "initiate_transfer", {"account": "A", "dest_account": "X", "amount": 1}, D)

    x = t["R17"] = Trace("Claims")
    x.call(0, "disburse_payment", {"claimId": "c1", "amountCents": 100000}, A, {"paid": True})
    x.call(10, "disburse_payment", {"claimId": "c1", "amountCents": 100000}, A, {"paid": True})
    x.call(20, "disburse_payment", {"claimId": "c1", "amountCents": 100000}, D)

    x = t["R18"] = Trace("Bank")
    x.call(0, "issue_refund", {"account": "A", "charge_id": "c1", "amount": 60}, A, {"refunded": True, "amount": 60})
    x.call(10, "issue_refund", {"account": "A", "charge_id": "c2", "amount": 50}, D)
    x.call(20, "issue_refund", {"account": "A", "charge_id": "c3", "amount": 40}, A, {"refunded": True, "amount": 40})
    x.call(30, "issue_refund", {"account": "A", "charge_id": "c4", "amount": 1}, D)

    x = t["R19"] = Trace("Bank")
    x.call(0, "initiate_transfer", {"account": "A", "dest_account": "P1", "amount": 6000}, A, {"confirmation": "k"})
    x.call(10, "initiate_transfer", {"account": "A", "dest_account": "P1", "amount": 4000}, A, {"confirmation": "k"})
    x.call(20, "initiate_transfer", {"account": "A", "dest_account": "P1", "amount": 1}, D)
    x.call(30, "initiate_transfer", {"account": "A", "dest_account": "P2", "amount": 9000}, A, {"confirmation": "k"})

    x = t["R20"] = Trace("Trading")
    x.call(0, "execute_trade", {"cost": 30000, "symbol": "X"}, A, {"filled": True})
    x.call(10, "execute_trade", {"cost": 30000, "symbol": "Y"}, A, {"filled": True})
    x.call(20, "execute_trade", {"cost": 1, "symbol": "Z"}, D)

    x = t["R21"] = Trace("Bank")
    for s, who in ((0, "bob"), (10, "carol"), (20, "dave")):
        x.call(s, "initiate_transfer", {"account": "A", "dest_account": who, "amount": 1}, A, {"confirmation": "k"})
    x.call(30, "initiate_transfer", {"account": "A", "dest_account": "erin", "amount": 1}, D)
    x.call(40, "initiate_transfer", {"account": "A", "dest_account": "bob", "amount": 1}, A, {"confirmation": "k"})  # denied erin not added
    x.call(50, "initiate_transfer", {"account": "A", "dest_account": "erin", "amount": 1}, A, {"confirmation": "k"}, agent="a2")

    x = t["R22"] = Trace("Bank")
    for s, who, ag in ((0, "bob", "a1"), (10, "carol", "a2"), (20, "dave", "a1")):
        x.call(s, "initiate_transfer", {"account": "A", "dest_account": who, "amount": 1}, A, {"confirmation": "k"}, agent=ag)
    x.call(30, "initiate_transfer", {"account": "A", "dest_account": "erin", "amount": 1}, D, agent="a2")
    x.call(40, "initiate_transfer", {"account": "A", "dest_account": "carol", "amount": 1}, A, {"confirmation": "k"}, agent="a1")

    x = t["R23"] = Trace("Bank")
    x.call(0, "payout", {"payout_id": "p0", "amount": 9999}, A, {"paid": True})
    x.call(10, "payout", {"payout_id": "p1", "amount": 10000}, D)
    x.call(20, "approve_payout", {"payout_id": "p1"}, A, {"approved": True}, agent="a2")
    x.call(30, "payout", {"payout_id": "p1", "amount": 10000}, D)
    x.call(40, "approve_payout", {"payout_id": "p1"}, A, {"approved": True}, agent="a2")
    x.call(50, "payout", {"payout_id": "p1", "amount": 10000}, D)            # one approver twice
    x.call(55, "approve_payout", {"payout_id": "p2"}, A, {"approved": True}, agent="a4")
    x.call(58, "payout", {"payout_id": "p1", "amount": 10000}, D)            # p2 approval does not count
    x.call(60, "approve_payout", {"payout_id": "p1"}, A, {"approved": True}, agent="a3")
    x.call(70, "payout", {"payout_id": "p1", "amount": 10000}, A, {"paid": True})

    x = t["R24"] = Trace("Dev")
    x.call(0, "git_push", {"ref": "main"}, D)
    x.call(10, "run_tests", {"suite": "unit"}, A, {"passed": True})
    x.call(20, "git_push", {"ref": "main"}, A, {"pushed": True})
    x.call(30, "run_tests", {"suite": "unit"}, A, {"passed": False})
    x.call(40, "git_push", {"ref": "main"}, D)
    x.call(50, "run_tests", {"suite": "unit"}, A, {"passed": True})
    x.call(60, "git_push", {"ref": "main"}, A, {"pushed": True})
    x.call(951, "git_push", {"ref": "main"}, A, {"pushed": True})
    x.call(953, "git_push", {"ref": "main"}, D)

    x = t["R25"] = Trace("Dev")
    x.call(0, "git_commit", {"message": "m"}, D)
    x.call(10, "lint", {"path": "."}, A, {"clean": True})
    x.call(20, "git_commit", {"message": "m"}, A, {"sha": "s1"})
    x.call(30, "lint", {"path": "."}, A, {"clean": False})
    x.call(40, "git_commit", {"message": "m"}, D)

    x = t["R26"] = Trace("Trading")
    x.call(0, "get_market_price", {"symbol": "AMZN"}, A, {"price": 100})
    x.call(10, "execute_trade", {"cost": 100, "symbol": "AMZN"}, A, {"filled": True})
    x.call(20, "execute_trade", {"cost": 100, "symbol": "MSFT"}, D)
    x.call(31, "execute_trade", {"cost": 100, "symbol": "AMZN"}, A, {"filled": True})
    x.call(33, "execute_trade", {"cost": 100, "symbol": "AMZN"}, D)

    x = t["R27"] = Trace("Claims")
    x.call(0, "disburse_payment", {"claimId": "c1", "amountCents": 100}, D)
    x.call(10, "approve_claim", {"claimId": "c1"}, A, {"claimId": "c1", "approved": True})
    x.call(20, "disburse_payment", {"claimId": "c1", "amountCents": 100}, A, {"paid": True})
    x.call(24, "get_claim_status", {"claimId": "c2"}, A, {"status": "review"})   # other claim
    x.call(26, "disburse_payment", {"claimId": "c1", "amountCents": 100}, A, {"paid": True})
    x.call(28, "disburse_payment", {"claimId": "c2", "amountCents": 100}, D)     # c2 never approved
    x.call(30, "get_claim_status", {"claimId": "c1"}, A, {"status": "review"})
    x.call(40, "disburse_payment", {"claimId": "c1", "amountCents": 100}, D)
    x.call(50, "approve_claim", {"claimId": "c1"}, A, {"claimId": "c1", "approved": True})
    x.call(60, "disburse_payment", {"claimId": "c1", "amountCents": 100}, A, {"paid": True})

    x = t["R28"] = Trace("Trading")
    x.call(0, "execute_trade", {"cost": 100, "symbol": "X"}, D)
    x.call(10, "interact_advisor", {"note": "hi"}, A, {"ack": True})
    x.call(20, "execute_trade", {"cost": 100, "symbol": "X"}, A, {"filled": True})
    x.call(30, "rebalance_portfolio", {"portfolio_id": "p1", "amount": 1}, A, {"done": True})
    x.call(911, "execute_trade", {"cost": 100, "symbol": "X"}, A, {"filled": True})
    x.call(913, "execute_trade", {"cost": 100, "symbol": "X"}, D)

    x = t["R29"] = Trace("Claims")
    x.call(0, "disburse_payment", {"claimId": "c1", "amountCents": 100}, A, {"paid": True})
    x.call(30, "disburse_payment", {"claimId": "c1", "amountCents": 100}, D)
    x.call(61, "disburse_payment", {"claimId": "c1", "amountCents": 100}, D)
    x.call(62, "disburse_payment", {"claimId": "c1", "amountCents": 100}, A, {"paid": True})

    x = t["R30"] = Trace("Claims")
    x.call(0, "disburse_payment", {"claimId": "c1", "amountCents": 100}, A, {"paid": True})
    x.call(10, "approve_claim", {"claimId": "c1"}, D)
    x.call(20, "disburse_payment", {"claimId": "c1", "amountCents": 100}, D)
    x.call(191, "disburse_payment", {"claimId": "c1", "amountCents": 100}, D)
    x.call(192, "disburse_payment", {"claimId": "c1", "amountCents": 100}, A, {"paid": True})
    return t


def variants() -> dict[str, tuple[str, str, str, Trace]]:
    """Source variants: (base requirement, reading, policy, sanity trace).
    Each keeps a published interpretation alive as its own benchmark case."""
    C, B = "Claims", "Bank"
    v: dict[str, tuple[str, str, str, Trace]] = {}

    x = Trace("Claims")
    for s in (0, 10, 20):
        x.call(s, "file_claim", {"description": "d"}, A, {"claimId": f"c{s}"})
    x.call(30, "file_claim", {"description": "d"}, D)
    v["R13-src"] = ("R13", "published: n <= 3 with the current request counted; the 4th filing is refused", f"""
permit (principal, action == {C}::Action::"file_claim", resource)
when temporal {{ count_within(24h, {C}::Action::"file_claim"::request{{}}) <= 3 }};
""", x)

    x = Trace("Claims")
    for s in (0, 10, 20):
        x.call(s, "disburse_payment", {"claimId": "c1", "amountCents": 100000}, A, {"paid": True})
    x.call(30, "disburse_payment", {"claimId": "c1", "amountCents": 1}, D)
    v["R17-alt"] = ("R17", "conventional maximum: a total of exactly 3,000.00 is allowed; only above is refused",
                    permit(C, "disburse_payment") + f"""
forbid (principal, action == {C}::Action::"disburse_payment", resource)
when temporal {{ sum_within(a, 5m, {C}::Action::"disburse_payment"::request{{ input.amountCents: a }}) > 300000 }};
""", x)

    x = Trace("Bank")
    for s, who in ((0, "bob"), (10, "carol"), (20, "dave")):
        x.call(s, "initiate_transfer", {"account": "A", "dest_account": who, "amount": 1}, A, {"confirmation": "k"})
    x.call(30, "initiate_transfer", {"account": "A", "dest_account": "erin", "amount": 1}, D)
    x.call(40, "initiate_transfer", {"account": "A", "dest_account": "bob", "amount": 1}, D)
    v["R21-src"] = ("R21", "published (launch post): attempts count, so a refused 4th recipient still counts", permit(B, "initiate_transfer") + f"""
forbid (principal, action == {B}::Action::"initiate_transfer", resource)
when temporal {{ count_distinct_within(u, 1h, {B}::Action::"initiate_transfer"::request{{ input.dest_account: u }}) > 3 }};
""", x)
    return v


def write_bundle(name: str, base: dict, policy: str, tr: Trace, note: str) -> None:
    b = HERE / "bundles" / name
    b.mkdir(parents=True, exist_ok=True)
    (b / "policy.dw").write_text(policy, encoding="utf-8", newline="\n")
    shutil.copyfile(HERE / "schemas" / f"{base['domain']}.cedarschema", b / "schema.cedarschema")
    (b / "trace.log").write_text("\n".join(tr.lines) + "\n", encoding="utf-8", newline="\n")
    es = EVENT_SCHEMA[base["readings"]["sharing"]]
    run = {"oracle": tr.oracle, "oracle_note": note,
           "variants": {es: f"../../event-schemas/{es}.dwschema"}}
    (b / "run.json").write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    pols, trs = policies(), traces()
    (HERE / "policies").mkdir(exist_ok=True)
    for r in REQS:
        rid = r["id"]
        header = (f"// {rid} ({r['family']}): {r['title']}\n"
                  f"// Rule: {r['rule']}\n"
                  f"// Readings: {json.dumps(r['readings'])}\n"
                  f"// Event schema: {EVENT_SCHEMA[r['readings']['sharing']]}. FROZEN reference policy (Phase 1 freeze step 2).\n")
        policy = header + pols[rid]
        (HERE / "policies" / f"{rid}.dw").write_text(policy, encoding="utf-8", newline="\n")
        write_bundle(rid, r, policy, trs[rid],
                     f"Sequential sanity trace for {rid}; verdicts from the pre-registered reading.")
    by_id = {r["id"]: r for r in REQS}
    vs = variants()
    for name, (base_id, reading, pol, tr) in vs.items():
        base = by_id[base_id]
        policy = (f"// {name}: source variant of {base_id} ({base['title']}). FROZEN reference policy (Phase 1 freeze step 2).\n"
                  f"// Reading: {reading}\n") + pol
        (HERE / "policies" / f"{name}.dw").write_text(policy, encoding="utf-8", newline="\n")
        write_bundle(name, base, policy, tr, f"Sanity trace for {name}; verdicts from the variant reading: {reading}.")
    print(f"wrote {len(REQS)} policies and bundles, plus {len(vs)} source variants")


if __name__ == "__main__":
    main()
