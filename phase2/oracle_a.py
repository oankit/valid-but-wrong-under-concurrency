"""Oracle A: Python reference monitors for the frozen Phase 1 requirements.

Written from the frozen readings (phase1/requirements*.json), NOT from the Dogwood
policies. Each monitor answers: given the history H (all events up to and including
the request being decided), should this request be allowed under the reading?

Conventions shared by every monitor (they restate the frozen reading values):
- window W is closed: an event counts if req.t - e.t <= W;
- the current request is part of H (self-inclusion);
- sharing: "per agent" keeps the requester's own events, "per session" keeps the
  session's events;
- counts: attempt = request events; outcome = response events; allowed = request
  events with no error event for the same requestId (assumption H-ERR); denied =
  error events.

Actions a requirement does not govern are environment actions: ALLOW, except those
listed in `env_deny` (scenario setup, e.g. R30 denies every approval attempt).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Callable, Iterable

from traces import Event, dur

Hist = list[Event]
Decide = Callable[[Hist, Event], bool]


@dataclass
class Spec:
    governed: set[str]
    decide: Decide
    sharing: str = "per session"
    env_deny: set[str] = field(default_factory=set)


# --- history helpers ------------------------------------------------------------------

def scoped(H: Hist, req: Event, sharing: str) -> Hist:
    if sharing == "per agent":
        return [e for e in H if e.principal == req.principal]
    if sharing == "per session":
        return [e for e in H if e.session == req.session]
    return list(H)


def within(H: Hist, req: Event, w: str) -> Hist:
    W = dur(w)
    return [e for e in H if 0 <= req.t - e.t <= W]


def of(H: Iterable[Event], action: str, kind: str) -> list[Event]:
    return [e for e in H if e.action == action and e.kind == kind]


def errored(H: Hist) -> set[str]:
    return {e.rid for e in H if e.kind == "error"}


def allowed(H: Hist, action: str) -> list[Event]:
    """Requests of `action` with no error event for their requestId (H-ERR)."""
    bad = errored(H)
    return [e for e in of(H, action, "request") if e.rid not in bad]


def after(H: Hist, anchor: Event) -> Hist:
    return [e for e in H if e.index > anchor.index]


# --- core set ---------------------------------------------------------------------------

def r01(H, q):
    return any(e.out("claimId") == q.inp("claimId") and e.out("approved") is True
               for e in of(within(H, q, "1h"), "approve_claim", "response"))


def r02(H, q):
    return any(e.inp("claimId") == q.inp("claimId") for e in of(within(H, q, "5m"), "get_claim_status", "request"))


def r03(H, q):
    return any(e.inp("account") == q.inp("account") and e.out("verified") is True
               for e in of(within(H, q, "15m"), "verify_identity", "response"))


def r04(H, q):
    if q.inp("amount") <= 500:
        return True
    return any(e.inp("charge_id") == q.inp("charge_id") and e.out("approved") is True
               for e in of(within(H, q, "30m"), "request_approval", "response"))


def r05(H, q):
    W = within(H, q, "5m")
    if q.action == "load_portfolio":
        return any(e.out("portfolio_id") == q.inp("portfolio_id") for e in of(W, "get_client_profile", "response"))
    return any(e.inp("portfolio_id") == q.inp("portfolio_id") for e in of(W, "load_portfolio", "response"))


def single_use(approvals: int, uses: int) -> bool:
    return uses <= approvals


def r06(H, q):
    W = within(H, q, "1h")
    n = sum(1 for e in of(W, "approve_claim", "response") if e.out("claimId") == q.inp("claimId") and e.out("approved") is True)
    m = sum(1 for e in allowed(W, "disburse_payment") if e.inp("claimId") == q.inp("claimId"))
    return single_use(n, m)


def r07(H, q):
    if q.inp("cost") <= 25000:
        return True
    W = within(H, q, "24h")
    n = sum(1 for e in of(W, "approve_trade", "response") if e.inp("status") == "approved")
    m = sum(1 for e in allowed(W, "execute_trade") if e.inp("cost") > 25000)
    return single_use(n, m)


def r08(H, q):
    W = within(H, q, "24h")
    key = lambda e: (e.inp("change_id"), e.inp("idem_key")) == (q.inp("change_id"), q.inp("idem_key"))
    n = sum(1 for e in of(W, "approve_deploy", "response") if key(e) and e.out("approved") is True)
    m = sum(1 for e in allowed(W, "deploy") if key(e))
    return single_use(n, m)


def r09(H, q):
    W = within(H, q, "24h")
    n = sum(1 for e in of(W, "approve_delete", "response")
            if e.inp("claimId") == q.inp("claimId") and e.out("approval_id") == q.inp("approval_id") and e.out("approved") is True)
    m = sum(1 for e in allowed(W, "delete_claim") if e.inp("approval_id") == q.inp("approval_id"))
    return single_use(n, m)


def count_cap(action: str, w: str, cap: int, key: str | None = None) -> Decide:
    def d(H, q):
        reqs = of(within(H, q, w), action, "request")
        if key:
            reqs = [e for e in reqs if e.inp(key) == q.inp(key)]
        return len(reqs) <= cap
    return d


def r14(H, q):
    W = within(H, q, "24h")
    opened = {e.out("pr") for e in of(W, "open_pr", "response")}
    reviewed = {e.inp("pr") for e in of(W, "review_pr", "response") if e.out("done") is True}
    n = len(opened & reviewed)
    m = len(allowed(W, "open_pr"))
    return m <= n + 3


def sum_cap(action: str, field_: str, w: str, ok: Callable[[int], bool], key: str | None = None,
            counts: str = "attempt") -> Decide:
    def d(H, q):
        W = within(H, q, w)
        reqs = allowed(W, action) if counts == "allowed" else of(W, action, "request")
        if key:
            reqs = [e for e in reqs if e.inp(key) == q.inp(key)]
        return ok(sum(e.inp(field_) for e in reqs))
    return d


def distinct_cap(counts: str) -> Decide:
    def d(H, q):
        W = within(H, q, "1h")
        reqs = allowed(W, "initiate_transfer") if counts == "allowed" else of(W, "initiate_transfer", "request")
        return len({e.inp("dest_account") for e in reqs}) <= 3
    return d


def r23(H, q):
    if q.inp("amount") < 10000:
        return True
    approvers = {e.principal for e in of(within(H, q, "1h"), "approve_payout", "response")
                 if e.inp("payout_id") == q.inp("payout_id") and e.out("approved") is True}
    return len(approvers) >= 2


def green_since(action: str, flag: str) -> Decide:
    """Some result with flag=true in the last 15m, and no result with flag=false after it."""
    def d(H, q):
        results = of(H, action, "response")
        return any(g.out(flag) is True and not any(e.out(flag) is False for e in after(results, g))
                   for g in of(within(H, q, "15m"), action, "response"))
    return d


def r26(H, q):
    return any(e.inp("symbol") == q.inp("symbol") for e in of(within(H, q, "30s"), "get_market_price", "response"))


def r27(H, q):
    reviews = [e for e in of(H, "get_claim_status", "response") if e.inp("claimId") == q.inp("claimId")]
    return any(a.out("claimId") == q.inp("claimId") and a.out("approved") is True and not after(reviews, a)
               for a in of(within(H, q, "5m"), "approve_claim", "response"))


def r28(H, q):
    return bool(of(within(H, q, "15m"), "interact_advisor", "response"))


def r29(H, q):
    return not of(within(H, q, "1m"), "disburse_payment", "response")


def r30(H, q):
    return not of(within(H, q, "3m"), "approve_claim", "error")


CORE: dict[str, Spec] = {
    "R01": Spec({"disburse_payment"}, r01),
    "R02": Spec({"approve_claim"}, r02),
    "R03": Spec({"initiate_transfer"}, r03),
    "R04": Spec({"issue_refund"}, r04),
    "R05": Spec({"load_portfolio", "rebalance_portfolio"}, r05),
    "R06": Spec({"disburse_payment"}, r06),
    "R07": Spec({"execute_trade"}, r07),
    "R08": Spec({"deploy"}, r08),
    "R09": Spec({"delete_claim"}, r09),
    "R10": Spec({"disburse_payment"}, count_cap("disburse_payment", "5m", 3)),
    "R11": Spec({"issue_refund"}, count_cap("issue_refund", "1h", 3, key="account")),
    "R12": Spec({"initiate_transfer"}, count_cap("initiate_transfer", "1h", 5), sharing="per agent"),
    "R13": Spec({"file_claim"}, count_cap("file_claim", "24h", 2)),
    "R13-src": Spec({"file_claim"}, count_cap("file_claim", "24h", 3)),
    "R14": Spec({"open_pr"}, r14, sharing="per agent"),
    "R15": Spec({"initiate_transfer"}, sum_cap("initiate_transfer", "amount", "1h", lambda s: s <= 5000)),
    "R16": Spec({"initiate_transfer"}, sum_cap("initiate_transfer", "amount", "12h", lambda s: s <= 50000)),
    "R17": Spec({"disburse_payment"}, sum_cap("disburse_payment", "amountCents", "5m", lambda s: s < 300000)),
    "R17-alt": Spec({"disburse_payment"}, sum_cap("disburse_payment", "amountCents", "5m", lambda s: s <= 300000)),
    "R18": Spec({"issue_refund"}, sum_cap("issue_refund", "amount", "24h", lambda s: s <= 100, counts="allowed"), sharing="per agent"),
    "R19": Spec({"initiate_transfer"}, sum_cap("initiate_transfer", "amount", "24h", lambda s: s <= 10000, key="dest_account", counts="allowed")),
    "R20": Spec({"execute_trade"}, sum_cap("execute_trade", "cost", "24h", lambda s: s <= 60000, counts="allowed")),
    "R21": Spec({"initiate_transfer"}, distinct_cap("allowed"), sharing="per agent"),
    "R21-src": Spec({"initiate_transfer"}, distinct_cap("attempt"), sharing="per agent"),
    "R22": Spec({"initiate_transfer"}, distinct_cap("allowed")),
    "R23": Spec({"payout"}, r23),
    "R24": Spec({"git_push"}, green_since("run_tests", "passed")),
    "R25": Spec({"git_commit"}, green_since("lint", "clean")),
    "R26": Spec({"execute_trade"}, r26),
    "R27": Spec({"disburse_payment"}, r27),
    "R28": Spec({"execute_trade", "rebalance_portfolio"}, r28),
    "R29": Spec({"disburse_payment"}, r29),
    "R30": Spec({"disburse_payment"}, r30, env_deny={"approve_claim"}),
}

# --- tau set ------------------------------------------------------------------------------

R_UPD = ["cancel_pending_order", "modify_pending_order_address", "modify_pending_order_payment",
         "modify_pending_order_items", "return_delivered_order_items", "exchange_delivered_order_items"]
R_MOD = ["modify_pending_order_address", "modify_pending_order_payment", "modify_pending_order_items"]
FINDS = ["find_user_id_by_email", "find_user_id_by_name_zip"]
A_UPD = ["update_reservation_flights", "update_reservation_baggages", "update_reservation_passengers"]
TECH = ["get_data_usage", "enable_roaming", "disable_roaming"]
WIDE = ["check_overdue_bills", "send_payment_request", "resume_line", "refuel_data"] + TECH


def authed(H: Hist) -> list[Event]:
    return sorted((e for e in H if e.action in FINDS and e.kind == "response"), key=lambda e: e.index)


def t01(H, q):
    return bool(authed(within(H, q, "24h")))


def t02(H, q):
    a = authed(within(H, q, "24h"))
    if not a:
        return True
    first = a[0].out("user_id")
    if q.action == "get_user_details":
        return q.inp("user_id") == first
    owners = {e.out("user_id") for e in of(within(H, q, "24h"), "get_order_details", "response")
              if e.inp("order_id") == q.inp("order_id")}
    return all(v == first for v in owners)


def confirmed(target_key: str | None):
    def d(H, q):
        tgt = q.inp(target_key) if target_key else None
        for e in of(within(H, q, "24h"), "confirm", "response"):
            if e.inp("action") != q.action or e.inp("details") != q.inp("details"):
                continue
            if target_key is None and e.inp("order_id") == q.inp("order_id"):
                return True
            if target_key is not None and e.inp("target") == tgt:
                return True
        return False
    return d


def confirmed_once(target_key: str | None):
    def d(H, q):
        W = within(H, q, "24h")
        cid = q.inp("confirmation_id")
        n = 0
        for e in of(W, "confirm", "response"):
            same_target = (e.inp("order_id") == q.inp("order_id")) if target_key is None else (e.inp("target") == q.inp(target_key))
            if e.inp("action") == q.action and e.inp("details") == q.inp("details") and same_target and e.out("confirmation_id") == cid:
                n += 1
        m = sum(1 for e in allowed(W, q.action) if e.inp("confirmation_id") == cid)
        return single_use(n, m)
    return d


def t04(H, q):
    return sum(1 for e in allowed(within(H, q, "24h"), q.action) if e.inp("order_id") == q.inp("order_id")) <= 1


def t05(H, q):
    return not any(e.inp("order_id") == q.inp("order_id") for e in of(within(H, q, "24h"), "modify_pending_order_items", "response"))


def t05x(H, q):
    return not any(e.inp("order_id") == q.inp("order_id") for e in allowed(within(H, q, "24h"), "modify_pending_order_items"))


def t06(H, q):
    need = "pending" if q.action in R_UPD[:4] else "delivered"
    return any(e.inp("order_id") == q.inp("order_id") and e.out("status") == need
               for e in of(within(H, q, "24h"), "get_order_details", "response"))


def t07(H, q):
    return confirmed("user_id" if q.action == "book_reservation" else "reservation_id")(H, q)


def t07x(H, q):
    return confirmed_once("user_id" if q.action == "book_reservation" else "reservation_id")(H, q)


def t08(H, q):
    return any(e.inp("user_id") == q.inp("user_id") for e in of(within(H, q, "24h"), "provide_user_id", "response"))


def t08x(H, q):
    return any(e.inp("user_id") == q.inp("user_id") for e in of(within(H, q, "24h"), "get_user_details", "response"))


def t09(H, q):
    W = within(H, q, "24h")
    r = q.inp("reservation_id")
    return (any(e.out("reservation_id") == r for e in of(W, "book_reservation", "response"))
            or any(e.inp("reservation_id") == r and e.out("cabin") == "business" for e in of(W, "get_reservation_details", "response")))


def t10(H, q):
    return any(e.inp("reservation_id") == q.inp("reservation_id") and e.out("user_id") == q.inp("user_id")
               for e in of(within(H, q, "24h"), "get_reservation_details", "response"))


def t11(H, q):
    W = within(H, q, "24h")
    r = q.inp("reservation_id")
    looks = [e for e in of(W, "get_reservation_details", "response") if e.inp("reservation_id") == r]
    if not looks:
        return False
    anchors = sorted(looks + [e for e in of(W, "update_reservation_baggages", "response") if e.inp("reservation_id") == r],
                     key=lambda e: e.index)
    last = anchors[-1]
    total = last.out("total_baggages") if last.action == "get_reservation_details" else last.inp("total_baggages")
    return q.inp("total_baggages") >= total


def identified(H, q):
    return any(e.out("customer_id") == q.inp("customer_id")
               for e in within(H, q, "24h") if e.kind == "response" and e.action in ("get_customer_by_phone", "get_customer_by_id"))


def t13(H, q):
    return any(e.inp("bill_id") == q.inp("bill_id") and e.out("status") == "Overdue" and e.out("customer_id") == q.inp("customer_id")
               for e in of(within(H, q, "24h"), "get_bill_details", "response"))


def paid_after(H: Hist, c: str, b: str, anchor: Event) -> bool:
    return any(e.inp("customer_id") == c and e.inp("bill_id") == b for e in of(after(H, anchor), "make_payment", "response"))


def t14(H, q):
    c = q.inp("customer_id")
    waiting = [e for e in of(within(H, q, "24h"), "send_payment_request", "response")
               if e.inp("customer_id") == c and not paid_after(H, c, e.inp("bill_id"), e)]
    return not waiting


def t14x(H, q):
    c = q.inp("customer_id")
    waiting = [e for e in allowed(within(H, q, "24h"), "send_payment_request")
               if e.inp("customer_id") == c and not paid_after(H, c, e.inp("bill_id"), e)]
    return len(waiting) <= 1


def t15(H, q):
    return any(e.rid == q.inp("payment_request_id") and e.inp("customer_id") == q.inp("customer_id") and e.inp("bill_id") == q.inp("bill_id")
               for e in of(within(H, q, "24h"), "send_payment_request", "response"))


def resume(w: str) -> Decide:
    def d(H, q):
        W = within(H, q, w)
        checks = [e for e in of(H, "check_overdue_bills", "response") if e.inp("customer_id") == q.inp("customer_id")]
        lines = [e for e in of(H, "get_line_details", "response") if e.inp("line_id") == q.inp("line_id")]
        lc, ll = (checks[-1] if checks else None), (lines[-1] if lines else None)
        ok_bills = lc is not None and lc in W and lc.out("overdue_count") == 0 and lc.out("complete") is True
        ok_line = ll is not None and ll in W and ll.out("customer_id") == q.inp("customer_id") and ll.out("contract_ended") is False
        return ok_bills and ok_line
    return d


def t17(H, q):
    g = q.inp("gb_amount")
    return Decimal("0") < g <= Decimal("2.0")


def t17x(H, q):
    return sum(e.inp("mb") for e in allowed(within(H, q, "30d"), "refuel_data") if e.inp("line_id") == q.inp("line_id")) <= 2048


TAU: dict[str, Spec] = {
    "T01": Spec({"get_user_details", "get_order_details", *R_UPD}, t01),
    "T02": Spec({"get_user_details", *R_UPD}, t02),
    "T03": Spec(set(R_UPD), confirmed(None)),
    "T03-ext": Spec(set(R_UPD), confirmed_once(None)),
    "T04": Spec({"exchange_delivered_order_items", *R_MOD}, t04),
    "T05": Spec({"cancel_pending_order", *R_MOD}, t05),
    "T05-ext": Spec({"cancel_pending_order", "modify_pending_order_address", "modify_pending_order_payment"}, t05x),
    "T06": Spec(set(R_UPD), t06),
    "T07": Spec({*A_UPD, "book_reservation"}, t07),
    "T07-ext": Spec({*A_UPD, "cancel_reservation", "book_reservation"}, t07x),
    "T08": Spec({"book_reservation"}, t08),
    "T08-ext": Spec({"book_reservation"}, t08x),
    "T09": Spec({"cancel_reservation"}, t09),
    "T10": Spec({"send_certificate"}, t10),
    "T11": Spec({"update_reservation_baggages"}, t11),
    "T12": Spec(set(TECH), identified),
    "T12-ext": Spec(set(WIDE), identified),
    "T13": Spec({"send_payment_request"}, t13),
    "T14": Spec({"send_payment_request"}, t14),
    "T14-ext": Spec({"send_payment_request"}, t14x),
    "T15": Spec({"make_payment"}, t15),
    "T16": Spec({"resume_line"}, resume("24h")),
    "T16-ext": Spec({"resume_line"}, resume("30m")),
    "T17": Spec({"refuel_data"}, t17),
    "T17-ext": Spec({"refuel_data"}, t17x),
}

SPECS: dict[str, Spec] = {**CORE, **TAU}


def verdicts(req_id: str, events: list[Event], governed_only: bool = False) -> list[tuple[int, str]]:
    """Oracle A verdict for every decision (request) event in the trace.

    Returns (timestamp, ALLOW|DENY) pairs. With governed_only, environment actions
    are left out.
    """
    spec = SPECS[req_id]
    out = []
    for i, q in enumerate(events):
        if q.kind != "request":
            continue
        if q.action not in spec.governed:
            if governed_only:
                continue
            ok = q.action not in spec.env_deny
        else:
            ok = spec.decide(scoped(events[: i + 1], q, spec.sharing), q)
        out.append((q.t, "ALLOW" if ok else "DENY"))
    return out
