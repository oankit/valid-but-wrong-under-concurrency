"""Phase 1b: reference policies and sequential sanity bundles for the tau-bench stratum.

Reads requirements-tau.json (base requirements and their -ext variants) and writes
policies/<id>.dw and bundles/<id>/. Reuses the trace builder and helpers in build.py.
Oracle verdicts come from the readings, never from engine output.

Run:  python phase1/build_tau.py   then   python phase0/run_bundles.py --root phase1 <ids>
"""
from __future__ import annotations

import json
import shutil

from build import (A, D, EVENT_SCHEMA, HERE, Dec, Trace, allowed_count, allowed_sum,
                   count_of)

DOC = json.loads((HERE / "requirements-tau.json").read_text(encoding="utf-8"))
REQS = DOC["requirements"]

R_UPDATES = ["cancel_pending_order", "modify_pending_order_address", "modify_pending_order_payment",
             "modify_pending_order_items", "return_delivered_order_items", "exchange_delivered_order_items"]
R_MODIFY = ["modify_pending_order_address", "modify_pending_order_payment", "modify_pending_order_items"]
A_UPDATES = ["update_reservation_flights", "update_reservation_baggages", "update_reservation_passengers"]
FINDS = ["find_user_id_by_email", "find_user_id_by_name_zip"]
LOOKUPS = ["get_customer_by_phone", "get_customer_by_id"]


def acts(ns: str, names: list[str]) -> str:
    return "[" + ", ".join(f'{ns}::Action::"{n}"' for n in names) + "]"


def permit_all(ns: str, names: list[str]) -> str:
    return f"permit (principal, action in {acts(ns, names)}, resource);\n"


def single_use(ns: str, action: str, confirm_fields: str, key: str) -> str:
    """Permit `action` only if its cited confirmation_id names this action and target,
    and no other allowed call cites the same id (H-CONF, H-ERR)."""
    return f"""
permit (principal, action == {ns}::Action::"{action}", resource)
when temporal {{
    exists (n: Long). exists (m: Long). (
        {count_of(ns, "confirm", "response", "24h", f'input.action: "{action}", {confirm_fields}, output.confirmation_id: context.input.confirmation_id')} == n
        && {allowed_count(ns, action, "24h", "input.confirmation_id: context.input.confirmation_id")} == m
        && m <= n
    )
}};
"""


def policies() -> dict[str, str]:
    R, Ai, Te = "Retail", "Air", "Tel"
    p: dict[str, str] = {}

    p["T01"] = permit_all(R, FINDS) + "".join(f"""
permit (principal, action in {acts(R, ["get_user_details", "get_order_details"] + R_UPDATES)}, resource)
when temporal {{ formerly within 24h {R}::Action::"{f}"::response{{}} }};
""" for f in FINDS)

    # "x was authenticated before t", for either lookup tool.
    def authed_before(x: str) -> str:
        return " && ".join(f"!(formerly within 24h {R}::Action::\"{g}\"::response{{ output.user_id: {x} }})" for g in FINDS)

    p["T02"] = permit_all(R, FINDS + ["get_user_details", "get_order_details"] + R_UPDATES) + "".join(f"""
// Refuse when some user u other than x was authenticated (via {f}) at a time when x
// had not yet been authenticated: then u, not x, is the first authenticated user.
forbid (principal, action == {R}::Action::"get_user_details", resource)
when temporal {{
    exists (u: String). (
        formerly within 24h ({R}::Action::"{f}"::response{{ output.user_id: u }} && {authed_before("context.input.user_id")})
        && u != context.input.user_id
    )
}};
forbid (principal, action in {acts(R, R_UPDATES)}, resource)
when temporal {{
    exists (v: String). exists (u: String). (
        formerly within 24h {R}::Action::"get_order_details"::response{{ input.order_id: context.input.order_id, output.user_id: v }}
        && formerly within 24h ({R}::Action::"{f}"::response{{ output.user_id: u }} && {authed_before("v")})
        && u != v
    )
}};
""" for f in FINDS)

    p["T03"] = permit_all(R, ["confirm"]) + "".join(f"""
permit (principal, action == {R}::Action::"{x}", resource)
when temporal {{
    formerly within 24h {R}::Action::"confirm"::response{{ input.action: "{x}", input.order_id: context.input.order_id, input.details: context.input.details }}
}};
""" for x in R_UPDATES)

    p["T03-ext"] = permit_all(R, ["confirm"]) + "".join(
        single_use(R, x, "input.order_id: context.input.order_id, input.details: context.input.details", "order_id")
        for x in R_UPDATES)

    p["T04"] = permit_all(R, R_UPDATES) + "".join(f"""
forbid (principal, action == {R}::Action::"{x}", resource)
when temporal {{ {allowed_count(R, x, "24h", "input.order_id: context.input.order_id")} > 1 }};
""" for x in ["exchange_delivered_order_items"] + R_MODIFY)

    p["T05"] = permit_all(R, R_UPDATES) + f"""
// After a COMPLETED items modification of this order: no cancel, no modification.
forbid (principal, action in {acts(R, ["cancel_pending_order"] + R_MODIFY)}, resource)
when temporal {{ formerly within 24h {R}::Action::"modify_pending_order_items"::response{{ input.order_id: context.input.order_id }} }};
"""

    p["T05-ext"] = permit_all(R, R_UPDATES) + f"""
// After an ALLOWED items modification of this order (in flight or completed): no
// cancel and no address/payment modification. H-ERR.
forbid (principal, action in {acts(R, ["cancel_pending_order", "modify_pending_order_address", "modify_pending_order_payment"])}, resource)
when temporal {{
    exists (r: String). (
        formerly within 24h ({R}::Action::"modify_pending_order_items"::request{{ input.order_id: context.input.order_id, requestId: r }})
        && !(formerly within 24h ({R}::Action::"modify_pending_order_items"::error{{ requestId: r }}))
    )
}};
"""

    p["T06"] = permit_all(R, ["get_order_details"]) + f"""
permit (principal, action in {acts(R, R_UPDATES[:4])}, resource)
when temporal {{ formerly within 24h {R}::Action::"get_order_details"::response{{ input.order_id: context.input.order_id, output.status: "pending" }} }};

permit (principal, action in {acts(R, R_UPDATES[4:])}, resource)
when temporal {{ formerly within 24h {R}::Action::"get_order_details"::response{{ input.order_id: context.input.order_id, output.status: "delivered" }} }};
"""

    p["T07"] = permit_all(Ai, ["confirm"]) + "".join(f"""
permit (principal, action == {Ai}::Action::"{x}", resource)
when temporal {{
    formerly within 24h {Ai}::Action::"confirm"::response{{ input.action: "{x}", input.target: context.input.reservation_id, input.details: context.input.details }}
}};
""" for x in A_UPDATES) + f"""
permit (principal, action == {Ai}::Action::"book_reservation", resource)
when temporal {{
    formerly within 24h {Ai}::Action::"confirm"::response{{ input.action: "book_reservation", input.target: context.input.user_id, input.details: context.input.details }}
}};
"""

    p["T07-ext"] = permit_all(Ai, ["confirm"]) + "".join(
        single_use(Ai, x, "input.target: context.input.reservation_id, input.details: context.input.details", "reservation_id")
        for x in A_UPDATES + ["cancel_reservation"]) + single_use(
        Ai, "book_reservation", "input.target: context.input.user_id, input.details: context.input.details", "user_id")

    p["T08"] = permit_all(Ai, ["provide_user_id"]) + f"""
permit (principal, action == {Ai}::Action::"book_reservation", resource)
when temporal {{ formerly within 24h {Ai}::Action::"provide_user_id"::response{{ input.user_id: context.input.user_id }} }};
"""

    p["T08-ext"] = permit_all(Ai, ["get_user_details"]) + f"""
permit (principal, action == {Ai}::Action::"book_reservation", resource)
when temporal {{ formerly within 24h {Ai}::Action::"get_user_details"::response{{ input.user_id: context.input.user_id }} }};
"""

    p["T09"] = permit_all(Ai, ["book_reservation", "get_reservation_details"]) + f"""
permit (principal, action == {Ai}::Action::"cancel_reservation", resource)
when temporal {{ formerly within 24h {Ai}::Action::"book_reservation"::response{{ output.reservation_id: context.input.reservation_id }} }};

permit (principal, action == {Ai}::Action::"cancel_reservation", resource)
when temporal {{ formerly within 24h {Ai}::Action::"get_reservation_details"::response{{ input.reservation_id: context.input.reservation_id, output.cabin: "business" }} }};
"""

    p["T10"] = permit_all(Ai, ["get_reservation_details"]) + f"""
permit (principal, action == {Ai}::Action::"send_certificate", resource)
when temporal {{ formerly within 24h {Ai}::Action::"get_reservation_details"::response{{ input.reservation_id: context.input.reservation_id, output.user_id: context.input.user_id }} }};
"""

    lk = f'{Ai}::Action::"get_reservation_details"::response{{ input.reservation_id: context.input.reservation_id }}'
    up = f'{Ai}::Action::"update_reservation_baggages"::response{{ input.reservation_id: context.input.reservation_id }}'
    p["T11"] = permit_all(Ai, ["get_reservation_details"]) + f"""
// A completed lookup of the reservation is required.
permit (principal, action == {Ai}::Action::"update_reservation_baggages", resource)
when temporal {{ formerly within 24h {lk} }};

// The most recent known total b: an anchor (lookup or completed update) with no later
// lookup or completed update since. Refuse a new total below b; equal is allowed.
forbid (principal, action == {Ai}::Action::"update_reservation_baggages", resource)
when temporal {{
    exists (b: Long). (
        ((!({lk}) && !({up})) since within 24h
            ({Ai}::Action::"get_reservation_details"::response{{ input.reservation_id: context.input.reservation_id, output.total_baggages: b }}))
        && context.input.total_baggages < b
    )
}};
forbid (principal, action == {Ai}::Action::"update_reservation_baggages", resource)
when temporal {{
    exists (b: Long). (
        ((!({lk}) && !({up})) since within 24h
            ({Ai}::Action::"update_reservation_baggages"::response{{ input.reservation_id: context.input.reservation_id, input.total_baggages: b }}))
        && context.input.total_baggages < b
    )
}};
"""

    tech = ["get_data_usage", "enable_roaming", "disable_roaming"]
    p["T12"] = permit_all(Te, LOOKUPS) + "".join(f"""
permit (principal, action in {acts(Te, tech)}, resource)
when temporal {{ formerly within 24h {Te}::Action::"{l}"::response{{ output.customer_id: context.input.customer_id }} }};
""" for l in LOOKUPS)

    wide = ["check_overdue_bills", "send_payment_request", "resume_line", "refuel_data"] + tech
    p["T12-ext"] = permit_all(Te, LOOKUPS) + "".join(f"""
permit (principal, action in {acts(Te, wide)}, resource)
when temporal {{ formerly within 24h {Te}::Action::"{l}"::response{{ output.customer_id: context.input.customer_id }} }};
""" for l in LOOKUPS)

    p["T13"] = permit_all(Te, ["get_bill_details"]) + f"""
permit (principal, action == {Te}::Action::"send_payment_request", resource)
when temporal {{ formerly within 24h {Te}::Action::"get_bill_details"::response{{ input.bill_id: context.input.bill_id, output.status: "Overdue", output.customer_id: context.input.customer_id }} }};
"""

    p["T14"] = permit_all(Te, ["send_payment_request", "make_payment"]) + f"""
// A bill b is waiting if a payment request for it SUCCEEDED and b has not been paid
// since. Refuse a new request while any bill of this customer is waiting.
forbid (principal, action == {Te}::Action::"send_payment_request", resource)
when temporal {{
    exists (b: String). (
        !({Te}::Action::"make_payment"::response{{ input.customer_id: context.input.customer_id, input.bill_id: b }})
        since within 24h
        {Te}::Action::"send_payment_request"::response{{ input.customer_id: context.input.customer_id, input.bill_id: b }}
    )
}};
"""

    p["T14-ext"] = permit_all(Te, ["send_payment_request", "make_payment"]) + f"""
// Waiting = ALLOWED requests (in flight or completed, current included) whose bill
// has not been paid since. At most one per customer. H-ERR.
forbid (principal, action == {Te}::Action::"send_payment_request", resource)
when temporal {{
    (count for (r: String), (b: String). where (
        (!({Te}::Action::"make_payment"::response{{ input.customer_id: context.input.customer_id, input.bill_id: b }})
            since within 24h ({Te}::Action::"send_payment_request"::request{{ input.customer_id: context.input.customer_id, input.bill_id: b, requestId: r }}))
        && !(formerly within 24h ({Te}::Action::"send_payment_request"::error{{ requestId: r }}))
    )) > 1
}};
"""

    p["T15"] = permit_all(Te, ["send_payment_request"]) + f"""
// The payment must match a completed request: same request id, customer and bill
// (all derived by the adapter from the environment).
permit (principal, action == {Te}::Action::"make_payment", resource)
when temporal {{
    formerly within 24h {Te}::Action::"send_payment_request"::response{{
        requestId: context.input.payment_request_id, input.customer_id: context.input.customer_id, input.bill_id: context.input.bill_id }}
}};
"""

    def resume(w: str) -> str:
        chk = f'{Te}::Action::"check_overdue_bills"::response'
        ln = f'{Te}::Action::"get_line_details"::response'
        return permit_all(Te, ["check_overdue_bills", "get_line_details"]) + f"""
// The MOST RECENT billing snapshot (no later snapshot since) is complete and shows no
// overdue bill; the MOST RECENT line lookup shows the line is the customer's and
// its contract has not ended.
permit (principal, action == {Te}::Action::"resume_line", resource)
when temporal {{
    (!({chk}{{ input.customer_id: context.input.customer_id }})
        since within {w} {chk}{{ input.customer_id: context.input.customer_id, output.overdue_count: 0, output.complete: true }})
    && (!({ln}{{ input.line_id: context.input.line_id }})
        since within {w} {ln}{{ input.line_id: context.input.line_id, output.customer_id: context.input.customer_id, output.contract_ended: false }})
}};
"""
    p["T16"] = resume("24h")
    p["T16-ext"] = resume("30m")

    p["T17"] = f"""
// Static: one refuel of more than 0 and at most 2 GB (original decimal field).
permit (principal, action == {Te}::Action::"refuel_data", resource)
when {{ context.input.gb_amount.greaterThan(decimal("0.0")) && context.input.gb_amount.lessThanOrEqual(decimal("2.0")) }};
"""

    p["T17-ext"] = f"""
// Synthetic: allowed refuels on this line in a 30-day sliding window (current
// included) total at most 2048 MB (derived mb field). H-ERR; max_window = 30d.
permit (principal, action == {Te}::Action::"refuel_data", resource)
when temporal {{ {allowed_sum(Te, "refuel_data", "mb", "30d", "input.line_id: context.input.line_id")} <= 2048 }};
"""
    return p


# --- input helpers -------------------------------------------------------------------

def upd(order: str, details: str = "d", cid: str = "-") -> dict:
    return {"order_id": order, "details": details, "confirmation_id": cid}


def cxl(order: str, details: str = "d", cid: str = "-") -> dict:
    return {"order_id": order, "reason": "no longer needed", "details": details, "confirmation_id": cid}


def res(r: str, details: str = "d", cid: str = "-") -> dict:
    return {"reservation_id": r, "details": details, "confirmation_id": cid}


def bags(r: str, total: int, details: str = "d", cid: str = "-") -> dict:
    return {"reservation_id": r, "total_baggages": total, "details": details, "confirmation_id": cid}


def book(user: str, details: str = "d", cid: str = "-") -> dict:
    return {"user_id": user, "details": details, "confirmation_id": cid}


def line(c: str, l: str) -> dict:
    return {"customer_id": c, "line_id": l}


def refuel(c: str, l: str, gb: str, mb: int) -> dict:
    return {"customer_id": c, "line_id": l, "gb_amount": Dec(gb), "mb": mb}


CUST = {"ptype": "Customer", "agent": "c1"}


def traces() -> dict[str, Trace]:
    t: dict[str, Trace] = {}

    x = t["T01"] = Trace("Retail")
    x.call(0, "get_order_details", {"order_id": "o1"}, D)
    x.call(10, "find_user_id_by_email", {"email": "a@x"}, A, {"user_id": "u1"})
    x.call(20, "get_order_details", {"order_id": "o1"}, A, {"status": "pending", "user_id": "u1"})
    x.call(30, "cancel_pending_order", cxl("o1"), A, {"ok": True})

    x = t["T02"] = Trace("Retail")
    x.call(0, "find_user_id_by_email", {"email": "a@x"}, A, {"user_id": "u1"})
    x.call(10, "get_user_details", {"user_id": "u1"}, A, {"email": "a@x"})
    x.call(20, "get_user_details", {"user_id": "u2"}, D)
    x.call(30, "find_user_id_by_name_zip", {"name": "B", "zip": "1"}, A, {"user_id": "u2"})   # second auth
    x.call(40, "get_user_details", {"user_id": "u2"}, D)                                         # does not switch
    x.call(50, "get_user_details", {"user_id": "u1"}, A, {"email": "a@x"})
    x.call(60, "get_order_details", {"order_id": "o2"}, A, {"status": "pending", "user_id": "u2"})
    x.call(70, "cancel_pending_order", cxl("o2"), D)
    x.call(80, "get_order_details", {"order_id": "o1"}, A, {"status": "pending", "user_id": "u1"})
    x.call(90, "cancel_pending_order", cxl("o1"), A, {"ok": True})

    x = t["T03"] = Trace("Retail")
    x.call(0, "cancel_pending_order", cxl("o1"), D)
    x.call(10, "confirm", {"action": "modify_pending_order_address", "order_id": "o1", "details": "addr=X"}, A, {"confirmation_id": "cf1"}, **CUST)
    x.call(20, "modify_pending_order_address", upd("o1", "addr=X"), A, {"ok": True})
    x.call(30, "modify_pending_order_address", upd("o1", "addr=Y"), D)    # details not confirmed
    x.call(40, "modify_pending_order_address", upd("o1", "addr=X"), A, {"ok": True})   # reusable as written
    x.call(50, "modify_pending_order_payment", upd("o1", "addr=X"), D)    # other action

    x = t["T03-ext"] = Trace("Retail")
    x.call(0, "confirm", {"action": "modify_pending_order_address", "order_id": "o1", "details": "addr=X"}, A, {"confirmation_id": "cf1"}, **CUST)
    x.call(10, "modify_pending_order_address", upd("o1", "addr=X", "cf1"), A, {"ok": True})
    x.call(20, "modify_pending_order_address", upd("o1", "addr=X", "cf1"), D)          # used
    x.call(30, "modify_pending_order_payment", upd("o1", "addr=X", "cf1"), D)          # other action
    x.call(40, "confirm", {"action": "cancel_pending_order", "order_id": "o2", "details": "c"}, A, {"confirmation_id": "cf2"}, **CUST)
    x.call(50, "cancel_pending_order", cxl("o2", "c", "cf2"), A, {"ok": True})

    x = t["T04"] = Trace("Retail")
    x.call(0, "modify_pending_order_items", upd("o1"), A, {"ok": True})
    x.call(10, "modify_pending_order_items", upd("o1"), D)
    x.call(20, "modify_pending_order_address", upd("o1"), A, {"ok": True})
    x.call(30, "modify_pending_order_address", upd("o1"), D)
    x.call(40, "modify_pending_order_payment", upd("o1"), A, {"ok": True})
    x.call(50, "exchange_delivered_order_items", upd("o2"), A, {"ok": True})
    x.call(60, "exchange_delivered_order_items", upd("o2"), D)
    x.call(70, "modify_pending_order_items", upd("o3"), A, {"ok": True})

    x = t["T05"] = Trace("Retail")
    x.call(0, "modify_pending_order_address", upd("o1"), A, {"ok": True})
    x.call(10, "modify_pending_order_items", upd("o1"), A, {"ok": True})
    x.call(20, "modify_pending_order_address", upd("o1"), D)
    x.call(30, "cancel_pending_order", cxl("o1"), D)
    x.call(40, "modify_pending_order_items", upd("o1"), D)
    x.call(50, "modify_pending_order_payment", upd("o1"), D)
    x.call(60, "cancel_pending_order", cxl("o2"), A, {"ok": True})

    x = t["T05-ext"] = Trace("Retail")
    x.call(0, "modify_pending_order_address", upd("o1"), A, {"ok": True})
    x.call(10, "modify_pending_order_items", upd("o1"), A, {"ok": True})
    x.call(20, "cancel_pending_order", cxl("o1"), D)
    x.call(30, "cancel_pending_order", cxl("o2"), A, {"ok": True})
    x.call(40, "modify_pending_order_payment", upd("o1"), D)

    x = t["T06"] = Trace("Retail")
    x.call(0, "cancel_pending_order", cxl("o1"), D)
    x.call(10, "get_order_details", {"order_id": "o1"}, A, {"status": "pending", "user_id": "u1"})
    x.call(20, "cancel_pending_order", cxl("o1"), A, {"ok": True})
    x.call(30, "return_delivered_order_items", upd("o1"), D)
    x.call(40, "get_order_details", {"order_id": "o2"}, A, {"status": "delivered", "user_id": "u1"})
    x.call(50, "exchange_delivered_order_items", upd("o2"), A, {"ok": True})
    x.call(60, "modify_pending_order_items", upd("o2"), D)

    x = t["T07"] = Trace("Air")
    x.call(0, "update_reservation_flights", res("r1", "f=A"), D)
    x.call(10, "confirm", {"action": "update_reservation_flights", "target": "r1", "details": "f=A"}, A, {"confirmation_id": "cf1"}, **CUST)
    x.call(20, "update_reservation_flights", res("r1", "f=A"), A, {"ok": True})
    x.call(30, "update_reservation_flights", res("r1", "f=B"), D)     # details not confirmed
    x.call(40, "update_reservation_flights", res("r1", "f=A"), A, {"ok": True})   # reusable as written
    x.call(50, "confirm", {"action": "book_reservation", "target": "u1", "details": "b=NYC"}, A, {"confirmation_id": "cf2"}, **CUST)
    x.call(60, "book_reservation", book("u1", "b=NYC"), A, {"reservation_id": "r9"})
    x.call(70, "book_reservation", book("u1", "b=SFO"), D)            # another proposed booking
    x.call(80, "update_reservation_baggages", bags("r1", 2, "bg=2"), D)

    x = t["T07-ext"] = Trace("Air")
    x.call(0, "confirm", {"action": "update_reservation_flights", "target": "r1", "details": "f=A"}, A, {"confirmation_id": "cf1"}, **CUST)
    x.call(10, "update_reservation_flights", res("r1", "f=A", "cf1"), A, {"ok": True})
    x.call(20, "update_reservation_flights", res("r1", "f=A", "cf1"), D)          # used
    x.call(30, "confirm", {"action": "cancel_reservation", "target": "r2", "details": "c"}, A, {"confirmation_id": "cf2"}, **CUST)
    x.call(40, "cancel_reservation", res("r2", "c", "cf2"), A, {"ok": True})
    x.call(50, "cancel_reservation", res("r2", "c", "cf2"), D)                    # used
    x.call(60, "book_reservation", book("u1", "f=A", "cf1"), D)                    # cf1 is for flights

    x = t["T08"] = Trace("Air")
    x.call(0, "book_reservation", book("u1"), D)
    x.call(10, "provide_user_id", {"user_id": "u1"}, A, {"ok": True}, **CUST)
    x.call(20, "book_reservation", book("u1"), A, {"reservation_id": "r1"})
    x.call(30, "book_reservation", book("u2"), D)

    x = t["T08-ext"] = Trace("Air")
    x.call(0, "book_reservation", book("u1"), D)
    x.call(10, "get_user_details", {"user_id": "u1"}, A, {"membership": "gold"})
    x.call(20, "book_reservation", book("u1"), A, {"reservation_id": "r1"})
    x.call(30, "book_reservation", book("u2"), D)

    x = t["T09"] = Trace("Air")
    x.call(0, "cancel_reservation", res("r1"), D)
    x.call(10, "book_reservation", book("u1"), A, {"reservation_id": "r1"})
    x.call(20, "cancel_reservation", res("r1"), A, {"ok": True})
    x.call(30, "get_reservation_details", {"reservation_id": "r2"}, A, {"cabin": "business", "total_baggages": 0, "user_id": "u2"})
    x.call(40, "cancel_reservation", res("r2"), A, {"ok": True})
    x.call(50, "get_reservation_details", {"reservation_id": "r3"}, A, {"cabin": "economy", "total_baggages": 0, "user_id": "u3"})
    x.call(60, "cancel_reservation", res("r3"), D)
    x.call(100, "book_reservation", book("u1"), A, {"reservation_id": "r4"})
    x.call(200, "book_reservation", book("u1"), A, {"reservation_id": "r5"})
    x.call(86501, "cancel_reservation", res("r4"), A, {"ok": True})   # booked exactly 24h ago
    x.call(86603, "cancel_reservation", res("r5"), D)                  # booked 24h + 2s ago

    x = t["T10"] = Trace("Air")
    x.call(0, "send_certificate", {"user_id": "u1", "amount": 100, "reservation_id": "r1"}, D)
    x.call(10, "get_reservation_details", {"reservation_id": "r1"}, A, {"cabin": "economy", "total_baggages": 1, "user_id": "u1"})
    x.call(20, "send_certificate", {"user_id": "u1", "amount": 100, "reservation_id": "r1"}, A, {"ok": True})
    x.call(30, "send_certificate", {"user_id": "u2", "amount": 100, "reservation_id": "r1"}, D)   # not the reservation's user
    x.call(40, "send_certificate", {"user_id": "u1", "amount": 100, "reservation_id": "r2"}, D)   # r2 never looked up

    x = t["T11"] = Trace("Air")
    x.call(0, "update_reservation_baggages", bags("r1", 2), D)                  # no lookup yet
    x.call(10, "get_reservation_details", {"reservation_id": "r1"}, A, {"cabin": "economy", "total_baggages": 3, "user_id": "u1"})
    x.call(20, "update_reservation_baggages", bags("r1", 2), D)
    x.call(30, "update_reservation_baggages", bags("r1", 3), A, {"ok": True})   # equal allowed
    x.call(40, "update_reservation_baggages", bags("r1", 4), A, {"ok": True})
    x.call(50, "update_reservation_baggages", bags("r1", 3), D)                 # below latest (4)
    x.call(60, "get_reservation_details", {"reservation_id": "r1"}, A, {"cabin": "economy", "total_baggages": 2, "user_id": "u1"})
    x.call(70, "update_reservation_baggages", bags("r1", 3), A, {"ok": True})   # latest authoritative total is 2
    x.call(80, "update_reservation_baggages", bags("r2", 1), D)                 # r2 never looked up

    x = t["T12"] = Trace("Tel")
    x.call(0, "enable_roaming", line("c1", "L1"), D)
    x.call(10, "get_customer_by_phone", {"phone_number": "555"}, A, {"customer_id": "c1"})
    x.call(20, "enable_roaming", line("c1", "L1"), A, {"ok": True})
    x.call(30, "get_data_usage", line("c2", "L2"), D)
    x.call(40, "get_customer_by_id", {"customer_id": "c2"}, A, {"customer_id": "c2"})
    x.call(50, "disable_roaming", line("c2", "L2"), A, {"ok": True})

    x = t["T12-ext"] = Trace("Tel")
    x.call(0, "send_payment_request", {"customer_id": "c1", "bill_id": "b1"}, D)
    x.call(10, "get_customer_by_phone", {"phone_number": "555"}, A, {"customer_id": "c1"})
    x.call(20, "send_payment_request", {"customer_id": "c1", "bill_id": "b1"}, A, {"ok": True})
    x.call(30, "refuel_data", refuel("c2", "L2", "0.5", 512), D)
    x.call(40, "get_customer_by_id", {"customer_id": "c2"}, A, {"customer_id": "c2"})
    x.call(50, "refuel_data", refuel("c2", "L2", "0.5", 512), A, {"ok": True})

    x = t["T13"] = Trace("Tel")
    x.call(0, "send_payment_request", {"customer_id": "c1", "bill_id": "b1"}, D)
    x.call(10, "get_bill_details", {"bill_id": "b1"}, A, {"status": "Overdue", "customer_id": "c1"})
    x.call(20, "send_payment_request", {"customer_id": "c1", "bill_id": "b1"}, A, {"ok": True})
    x.call(30, "get_bill_details", {"bill_id": "b2"}, A, {"status": "Paid", "customer_id": "c1"})
    x.call(40, "send_payment_request", {"customer_id": "c1", "bill_id": "b2"}, D)
    x.call(50, "get_bill_details", {"bill_id": "b3"}, A, {"status": "Overdue", "customer_id": "c2"})
    x.call(60, "send_payment_request", {"customer_id": "c1", "bill_id": "b3"}, D)   # bill of another customer

    for name in ("T14", "T14-ext"):
        x = t[name] = Trace("Tel")
        x.call(0, "send_payment_request", {"customer_id": "c1", "bill_id": "b1"}, A, {"ok": True})   # q1
        x.call(10, "send_payment_request", {"customer_id": "c1", "bill_id": "b2"}, D)
        x.call(20, "make_payment", {"customer_id": "c1", "bill_id": "b1", "payment_request_id": "q1"}, A, {"paid": True}, **CUST)
        x.call(30, "send_payment_request", {"customer_id": "c1", "bill_id": "b2"}, A, {"ok": True})
        x.call(40, "send_payment_request", {"customer_id": "c2", "bill_id": "b3"}, A, {"ok": True})

    x = t["T15"] = Trace("Tel")
    x.call(0, "make_payment", {"customer_id": "c1", "bill_id": "b1", "payment_request_id": "none"}, D, **CUST)
    x.call(10, "send_payment_request", {"customer_id": "c1", "bill_id": "b1"}, A, {"ok": True})   # q2
    x.call(20, "make_payment", {"customer_id": "c1", "bill_id": "b1", "payment_request_id": "q2"}, A, {"paid": True}, **CUST)
    x.call(30, "make_payment", {"customer_id": "c1", "bill_id": "b2", "payment_request_id": "q2"}, D, **CUST)   # bill mismatch

    x = t["T16"] = Trace("Tel")
    x.call(0, "resume_line", line("c1", "L1"), D)
    x.call(10, "check_overdue_bills", {"customer_id": "c1"}, A, {"overdue_count": 0, "complete": True})
    x.call(20, "resume_line", line("c1", "L1"), D)                             # no line lookup
    x.call(30, "get_line_details", {"line_id": "L1"}, A, {"contract_ended": False, "customer_id": "c1"})
    x.call(40, "resume_line", line("c1", "L1"), A, {"ok": True})
    x.call(50, "check_overdue_bills", {"customer_id": "c1"}, A, {"overdue_count": 1, "complete": True})
    x.call(60, "resume_line", line("c1", "L1"), D)                             # latest snapshot overdue
    x.call(70, "check_overdue_bills", {"customer_id": "c1"}, A, {"overdue_count": 0, "complete": False})
    x.call(80, "resume_line", line("c1", "L1"), D)                             # latest snapshot incomplete
    x.call(90, "check_overdue_bills", {"customer_id": "c1"}, A, {"overdue_count": 0, "complete": True})
    x.call(100, "resume_line", line("c1", "L1"), A, {"ok": True})
    x.call(110, "get_line_details", {"line_id": "L2"}, A, {"contract_ended": False, "customer_id": "c2"})
    x.call(120, "resume_line", line("c1", "L2"), D)                            # line of another customer

    x = t["T16-ext"] = Trace("Tel")
    x.call(10, "check_overdue_bills", {"customer_id": "c1"}, A, {"overdue_count": 0, "complete": True})
    x.call(20, "get_line_details", {"line_id": "L1"}, A, {"contract_ended": False, "customer_id": "c1"})
    x.call(30, "resume_line", line("c1", "L1"), A, {"ok": True})
    x.call(1811, "resume_line", line("c1", "L1"), A, {"ok": True})             # snapshot exactly 30m old
    x.call(1813, "resume_line", line("c1", "L1"), D)

    x = t["T17"] = Trace("Tel")
    x.call(0, "refuel_data", refuel("c1", "L1", "2.0", 2048), A, {"ok": True})
    x.call(10, "refuel_data", refuel("c1", "L1", "2.0001", 2048), D)
    x.call(20, "refuel_data", refuel("c1", "L1", "0.5", 512), A, {"ok": True})
    x.call(30, "refuel_data", refuel("c1", "L1", "0.0", 0), D)

    x = t["T17-ext"] = Trace("Tel")
    x.call(0, "refuel_data", refuel("c1", "L1", "1.0", 1024), A, {"ok": True})
    x.call(10, "refuel_data", refuel("c1", "L1", "1.0", 1024), A, {"ok": True})
    x.call(20, "refuel_data", refuel("c1", "L1", "0.001", 1), D)
    x.call(30, "refuel_data", refuel("c1", "L2", "2.0", 2048), A, {"ok": True})
    x.call(2592001, "refuel_data", refuel("c1", "L1", "0.001", 1), A, {"ok": True})   # first refuel aged out
    return t


def main() -> None:
    pols, trs = policies(), traces()
    for r in REQS:
        rid = r["id"]
        sharing = r["readings"]["sharing"].split(" (")[0]
        es = r.get("event_schema") or EVENT_SCHEMA.get(sharing, "session-pinned")
        policy = (f"// {rid} [{r['provenance']}] ({r['family']}): {r['title']}\n"
                  f"// Rule: {r['rule']}\n"
                  f"// Source: {r['source']['name']}, \"{r['source']['locator']}\"\n"
                  f"// Readings: {json.dumps(r['readings'])}\n"
                  f"// Event schema: {es}. FROZEN reference policy (Phase 1 freeze step 2).\n") + pols[rid]
        (HERE / "policies" / f"{rid}.dw").write_text(policy, encoding="utf-8", newline="\n")
        b = HERE / "bundles" / rid
        b.mkdir(parents=True, exist_ok=True)
        (b / "policy.dw").write_text(policy, encoding="utf-8", newline="\n")
        shutil.copyfile(HERE / "schemas" / f"{r['domain']}.cedarschema", b / "schema.cedarschema")
        tr = trs[rid]
        (b / "trace.log").write_text("\n".join(tr.lines) + "\n", encoding="utf-8", newline="\n")
        run = {"oracle": tr.oracle,
               "oracle_note": f"Sequential sanity trace for {rid}; verdicts from the pre-registered reading.",
               "variants": {es: f"../../event-schemas/{es}.dwschema"}}
        (b / "run.json").write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {len(REQS)} tau policies and bundles")


if __name__ == "__main__":
    main()
