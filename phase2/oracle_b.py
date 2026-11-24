"""Oracle B: the frozen readings as MFOTL formulas, checked by MonPoly 1.4.3.

A second, independent definition of "correct": a different formalism (metric
first-order temporal logic) and a different engine (MonPoly, ETH Zurich), written
from the frozen readings, not from the Dogwood policies or from Oracle A's code.

Encoding
- One predicate per (action, kind): `<action>__<kind>(r, p, s, i_<input fields>..., o_<output fields>...)`,
  fields sorted by name; outputs only on responses. Generated from the frozen Cedar schemas.
  String/entity -> string, Long -> int, Bool -> string "true"/"false", decimal -> float.
- Each formula has exactly one free variable, `r`, and is satisfied at the time point of a
  governed request that the reading REFUSES. MonPoly prints those; every other governed
  request is allowed. Intervals [0,W] are closed and include the current time point
  (self-inclusion), matching the frozen reading conventions.
- MonPoly gives no row for an empty aggregation group, so counts that may be empty are
  taken over "events OR the current request" and compared with +1.

Requirements whose reading does not fit cleanly are listed in NOT_ENCODED with a reason.
"""
from __future__ import annotations

import itertools
import re
import subprocess
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from traces import Entity, Event, dur

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "infsec/monpoly:1.4.3"   # digest sha256:3d997ba9e927c8359455cea9b8df186dc5dc02b8ae3a7a7153ff60369387503d

# --- signatures from the frozen Cedar schemas ---------------------------------------------

TYPE_MAP = {"String": "string", "Long": "int", "Bool": "string", "decimal": "float"}


def _fields(body: str, aliases: dict[str, str]) -> list[tuple[str, str]]:
    body = body.strip()
    if not body.startswith("{"):
        body = aliases[body]
    inner = body.strip()[1:-1]
    out = []
    for part in [p.strip() for p in inner.split(",") if p.strip()]:
        name, ty = [x.strip() for x in part.split(":", 1)]
        out.append((name.rstrip("?"), TYPE_MAP[ty]))
    return sorted(out)


@dataclass
class Sig:
    inputs: list[tuple[str, str]]
    outputs: list[tuple[str, str]]


def schema_sigs(cedar: str) -> dict[str, Sig]:
    text = re.sub(r"//[^\n]*", "", cedar)
    aliases = {m.group(1): m.group(2) for m in re.finditer(r"type\s+(\w+)\s*=\s*(\{[^}]*\})\s*;", text)}
    sigs = {}
    for m in re.finditer(r'action\s+"(\w+)"\s+appliesTo\s*\{(.*?)\}\s*;', text, re.S):
        body = m.group(2) + "}"
        inp = re.search(r"input\s*:\s*(\{[^}]*\}|\w+)", body).group(1)
        outm = re.search(r"output\?\s*:\s*(\{[^}]*\}|\w+)", body)
        sigs[m.group(1)] = Sig(_fields(inp, aliases), _fields(outm.group(1), aliases) if outm else [])
    return sigs


def arg_names(sig: Sig, kind: str) -> list[str]:
    names = ["r", "p", "s"] + [f"i_{n}" for n, _ in sig.inputs]
    if kind == "response":
        names += [f"o_{n}" for n, _ in sig.outputs]
    return names


def arg_types(sig: Sig, kind: str) -> list[str]:
    types = ["string", "string", "string"] + [t for _, t in sig.inputs]
    if kind == "response":
        types += [t for _, t in sig.outputs]
    return types


def signature_text(sigs: dict[str, Sig]) -> str:
    lines = []
    for a, sig in sorted(sigs.items()):
        for kind in ("request", "response", "error"):
            lines.append(f"{a}__{kind}({','.join(arg_types(sig, kind))})")
    return "\n".join(lines) + "\n"


# --- log conversion -------------------------------------------------------------------------

def _val(v) -> str:
    if isinstance(v, bool):
        return '"true"' if v else '"false"'
    if isinstance(v, Decimal):
        return format(v, "f") if "." in format(v, "f") else format(v, "f") + ".0"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, Entity):
        return f'"{v.ty}::{v.id}"'
    return '"' + str(v).replace('"', "'") + '"'


def log_text(events: list[Event], sigs: dict[str, Sig]) -> str:
    lines = []
    for e in events:
        sig = sigs[e.action]
        vals = [e.rid, e.principal, e.session] + [e.inp(n) for n, _ in sig.inputs]
        if e.kind == "response":
            vals += [e.out(n) for n, _ in sig.outputs]
        lines.append(f"@{e.t} {e.action}__{e.kind}({','.join(_val(v) for v in vals)})")
    return "\n".join(lines) + "\n"


# --- formula helpers ------------------------------------------------------------------------

_fresh = itertools.count()


class F:
    """Builds atoms for one requirement over one domain signature."""

    def __init__(self, sigs: dict[str, Sig], sharing: str):
        self.sigs, self.sharing = sigs, sharing

    def atom(self, action: str, kind: str, **bind) -> str:
        """pred(...) with given variables/constants; other arguments existentially hidden.
        Values in `bind` are formula text (a variable name or a quoted constant)."""
        names = arg_names(self.sigs[action], kind)
        args, hidden = [], []
        for n in names:
            if n in bind:
                args.append(str(bind[n]))
            else:
                v = f"_{n}{next(_fresh)}"
                hidden.append(v)
                args.append(v)
        body = f"{action}__{kind}({','.join(args)})"
        return f"(EXISTS {','.join(hidden)}. {body})" if hidden else body

    def scope(self) -> dict[str, str]:
        """Bind the sharing key of a history event to the current request's."""
        return {"s": "s"} if self.sharing == "per session" else {"p": "p"} if self.sharing == "per agent" else {}

    def once(self, w: str, action: str, kind: str, **bind) -> str:
        return f"(ONCE[0,{dur(w)}] {self.atom(action, kind, **{**self.scope(), **bind})})"


def q(action: str, sigs: dict[str, Sig], **bind) -> tuple[str, list[str]]:
    """The current request: request atom binding r, p, s and the listed inputs to
    variables of the same name. Returns (atom, variables to hide at the end)."""
    names = arg_names(sigs[action], "request")
    args, keep = [], ["r", "p", "s"] + [f"i_{k}" for k in bind.get("inputs", [])]
    hidden = []
    for n in names:
        if n in keep:
            args.append(n)
        else:
            v = f"_{n}{next(_fresh)}"
            args.append(v)
            hidden.append(v)
    atom = f"{action}__request({','.join(args)})"
    if hidden:
        atom = f"(EXISTS {','.join(hidden)}. {atom})"
    return atom, [k for k in keep if k != "r"]


def refuse(action: str, sigs, inputs: list[str], cond: str) -> str:
    """Satisfied at a request of `action` (free var r) when `cond` holds."""
    atom, hide = q(action, sigs, inputs=inputs)
    return f"(EXISTS {','.join(hide)}. ({atom} AND {cond}))"


def refuse_unless(action: str, sigs, inputs: list[str], ok: str) -> str:
    atom, hide = q(action, sigs, inputs=inputs)
    return f"(EXISTS {','.join(hide)}. ({atom} AND NOT {ok}))"


def any_of(*fs: str) -> str:
    return "(" + " OR ".join(fs) + ")"


def allowed_once(f: F, w: str, action: str, x: str, **bind) -> str:
    """An allowed request of `action` with id x in the window (no error for x)."""
    return (f"({f.once(w, action, 'request', r=x, **bind)} AND "
            f"NOT (ONCE[0,{dur(w)}] {f.atom(action, 'error', r=x)}))")


def gkeys(f: F, extra: list[str]) -> str:
    return ",".join(([("s" if f.sharing == "per session" else "p")] if f.sharing in ("per session", "per agent") else []) + extra)


def count_with_current(f: F, n: str, x: str, events: str, action: str, keyvars: list[str]) -> str:
    """n <- CNT x over (events(x) OR x = current request). Always non-empty: n = #events + 1.
    The current request is the request of `action` at this time point with the same sharing
    key and key fields."""
    cur = f.atom(action, "request", r=x, **{**f.scope(), **{k: k for k in keyvars}})
    return f"({n} <- CNT {x}; {gkeys(f, keyvars)} ({events} OR {cur}))"


# --- the encoded requirements ----------------------------------------------------------------

def formulas(req_id: str, sigs: dict[str, Sig], sharing: str) -> str:
    f = F(sigs, sharing)
    s = sigs
    T, FALSE = '"true"', '"false"'

    def single_use(action, inputs, approvals, uses):
        """refuse when (#uses incl current) > #approvals."""
        return refuse(action, s, inputs,
                      f"(EXISTS n, m. ({count_with_current(f, 'n', 'xa', approvals, action, [f'i_{k}' for k in inputs])}"
                      f" AND (m <- CNT xu; {gkeys(f, [f'i_{k}' for k in inputs])} {uses}) AND m > n - 1))")

    def cap(action, inputs, w, op, val, events):
        return refuse(action, s, inputs, f"(EXISTS c. ((c <- CNT xc; {gkeys(f, [f'i_{k}' for k in inputs])} {events}) AND c {op} {val}))")

    def sumcap(action, inputs, w, fld, op, val, events):
        # `events` must keep the summed request's id free: MonPoly aggregates over the SET of
        # satisfying tuples, so hiding the id would merge two transfers of the same amount.
        return refuse(action, s, inputs, f"(EXISTS t. ((t <- SUM a; {gkeys(f, [f'i_{k}' for k in inputs])} {events}) AND t {op} {val}))")

    if req_id == "R01":
        return refuse_unless("disburse_payment", s, ["claimId"], f.once("1h", "approve_claim", "response", o_claimId="i_claimId", o_approved=T))
    if req_id == "R02":
        return refuse_unless("approve_claim", s, ["claimId"], f.once("5m", "get_claim_status", "request", i_claimId="i_claimId"))
    if req_id == "R03":
        return refuse_unless("initiate_transfer", s, ["account"], f.once("15m", "verify_identity", "response", i_account="i_account", o_verified=T))
    if req_id == "R04":
        return refuse("issue_refund", s, ["charge_id", "amount"],
                      f"(i_amount > 500 AND NOT {f.once('30m', 'request_approval', 'response', i_charge_id='i_charge_id', o_approved=T)})")
    if req_id == "R05":
        return any_of(
            refuse_unless("load_portfolio", s, ["portfolio_id"], f.once("5m", "get_client_profile", "response", o_portfolio_id="i_portfolio_id")),
            refuse_unless("rebalance_portfolio", s, ["portfolio_id"], f.once("5m", "load_portfolio", "response", i_portfolio_id="i_portfolio_id")))
    if req_id == "R06":
        return single_use("disburse_payment", ["claimId"],
                          f.once("1h", "approve_claim", "response", r="xa", o_claimId="i_claimId", o_approved=T),
                          allowed_once(f, "1h", "disburse_payment", "xu", i_claimId="i_claimId"))
    if req_id == "R08":
        return single_use("deploy", ["change_id", "idem_key"],
                          f.once("24h", "approve_deploy", "response", r="xa", i_change_id="i_change_id", i_idem_key="i_idem_key", o_approved=T),
                          allowed_once(f, "24h", "deploy", "xu", i_change_id="i_change_id", i_idem_key="i_idem_key"))
    if req_id == "R10":
        return cap("disburse_payment", [], "5m", ">", 3, f.once("5m", "disburse_payment", "request", r="xc"))
    if req_id == "R11":
        return cap("issue_refund", ["account"], "1h", ">", 3, f.once("1h", "issue_refund", "request", r="xc", i_account="i_account"))
    if req_id == "R12":
        return cap("initiate_transfer", [], "1h", ">", 5, f.once("1h", "initiate_transfer", "request", r="xc"))
    if req_id in ("R13", "R13-src"):
        return cap("file_claim", [], "24h", ">", 2 if req_id == "R13" else 3, f.once("24h", "file_claim", "request", r="xc"))
    if req_id in ("R15", "R16"):
        w, val = ("1h", 5000) if req_id == "R15" else ("12h", 50000)
        return sumcap("initiate_transfer", [], w, "amount", ">", val,
                      f.once(w, "initiate_transfer", "request", r="xs", i_amount="a"))
    if req_id in ("R17", "R17-alt"):
        op = ">=" if req_id == "R17" else ">"
        return sumcap("disburse_payment", [], "5m", "amountCents", op, 300000,
                      f.once("5m", "disburse_payment", "request", r="xs", i_amountCents="a"))
    if req_id in ("R18", "R19", "R20"):
        action, fld, w, val, keys = {"R18": ("issue_refund", "amount", "24h", 100, []),
                                     "R19": ("initiate_transfer", "amount", "24h", 10000, ["dest_account"]),
                                     "R20": ("execute_trade", "cost", "24h", 60000, [])}[req_id]
        kb = {f"i_{k}": f"i_{k}" for k in keys}
        return sumcap(action, keys, w, fld, ">", val,
                      allowed_once(f, w, action, "xs", **{f"i_{fld}": "a"}, **kb))
    if req_id in ("R21", "R22", "R21-src"):
        ev = (f.once("1h", "initiate_transfer", "request", i_dest_account="xd") if req_id == "R21-src" else
              f"(EXISTS xr. {allowed_once(f, '1h', 'initiate_transfer', 'xr', i_dest_account='xd')})")
        return refuse("initiate_transfer", s, [], f"(EXISTS c. ((c <- CNT xd; {gkeys(f, [])} {ev}) AND c > 3))")
    if req_id == "R23":
        ok = f"(c <- CNT ap; i_payout_id (ONCE[0,{dur('1h')}] {f.atom('approve_payout', 'response', p='ap', s='s', i_payout_id='i_payout_id', o_approved=T)}))"
        return refuse("payout", s, ["payout_id", "amount"], f"(i_amount >= 10000 AND NOT (EXISTS c. ({ok} AND c >= 2)))")
    if req_id in ("R24", "R25"):
        action, gov, flag = ("run_tests", "git_push", "passed") if req_id == "R24" else ("lint", "git_commit", "clean")
        red = f.atom(action, "response", **{**f.scope(), f"o_{flag}": FALSE})
        green = f.atom(action, "response", **{**f.scope(), f"o_{flag}": T})
        return refuse_unless(gov, s, [], f"((NOT {red}) SINCE[0,{dur('15m')}] {green})")
    if req_id == "R26":
        return refuse_unless("execute_trade", s, ["symbol"], f.once("30s", "get_market_price", "response", i_symbol="i_symbol"))
    if req_id == "R27":
        rev = f.atom("get_claim_status", "response", **{**f.scope(), "i_claimId": "i_claimId"})
        appr = f.atom("approve_claim", "response", **{**f.scope(), "o_claimId": "i_claimId", "o_approved": T})
        return refuse_unless("disburse_payment", s, ["claimId"], f"((NOT {rev}) SINCE[0,{dur('5m')}] {appr})")
    if req_id == "R28":
        return any_of(*(refuse_unless(a, s, [], f.once("15m", "interact_advisor", "response"))
                        for a in ("execute_trade", "rebalance_portfolio")))
    if req_id == "R29":
        return refuse("disburse_payment", s, [], f.once("1m", "disburse_payment", "response"))
    if req_id == "R30":
        return refuse("disburse_payment", s, [], f.once("3m", "approve_claim", "error"))
    # tau set
    if req_id == "T04":
        return any_of(*(cap(a, ["order_id"], "24h", ">", 1, allowed_once(f, "24h", a, "xc", i_order_id="i_order_id"))
                        for a in ("exchange_delivered_order_items", "modify_pending_order_address",
                                  "modify_pending_order_payment", "modify_pending_order_items")))
    if req_id == "T05":
        return any_of(*(refuse(a, s, ["order_id"], f.once("24h", "modify_pending_order_items", "response", i_order_id="i_order_id"))
                        for a in ("cancel_pending_order", "modify_pending_order_address",
                                  "modify_pending_order_payment", "modify_pending_order_items")))
    if req_id == "T13":
        return refuse_unless("send_payment_request", s, ["bill_id", "customer_id"],
                             f.once("24h", "get_bill_details", "response", i_bill_id="i_bill_id", o_status='"Overdue"', o_customer_id="i_customer_id"))
    if req_id == "T14":
        paid = f.atom("make_payment", "response", **{**f.scope(), "i_customer_id": "i_customer_id", "i_bill_id": "b"})
        sent = f.atom("send_payment_request", "response", **{**f.scope(), "i_customer_id": "i_customer_id", "i_bill_id": "b"})
        return refuse("send_payment_request", s, ["customer_id"], f"(EXISTS b. ((NOT {paid}) SINCE[0,{dur('24h')}] {sent}))")
    if req_id == "T15":
        return refuse_unless("make_payment", s, ["payment_request_id", "customer_id", "bill_id"],
                             f.once("24h", "send_payment_request", "response", r="i_payment_request_id",
                                    i_customer_id="i_customer_id", i_bill_id="i_bill_id"))
    r_upd = ["cancel_pending_order", "modify_pending_order_address", "modify_pending_order_payment",
             "modify_pending_order_items", "return_delivered_order_items", "exchange_delivered_order_items"]
    # `cond` below is spliced flat as "atom AND NOT X AND NOT Y": MonPoly needs each negation
    # directly under a conjunction with a positive formula.
    if req_id == "T01":
        none = (f"NOT {f.once('24h', 'find_user_id_by_email', 'response')} AND "
                f"NOT {f.once('24h', 'find_user_id_by_name_zip', 'response')}")
        return any_of(*(refuse(a, s, [], none) for a in ["get_user_details", "get_order_details"] + r_upd))
    if req_id == "T03":
        return any_of(*(refuse_unless(a, s, ["order_id", "details"],
                                      f.once("24h", "confirm", "response", i_action=f'"{a}"', i_order_id="i_order_id", i_details="i_details"))
                        for a in r_upd))
    if req_id == "T05-ext":
        lock = f"(EXISTS xm. {allowed_once(f, '24h', 'modify_pending_order_items', 'xm', i_order_id='i_order_id')})"
        return any_of(*(refuse(a, s, ["order_id"], lock)
                        for a in ("cancel_pending_order", "modify_pending_order_address", "modify_pending_order_payment")))
    if req_id == "T06":
        return any_of(*(refuse_unless(a, s, ["order_id"], f.once("24h", "get_order_details", "response", i_order_id="i_order_id",
                                                                 o_status='"pending"' if a in r_upd[:4] else '"delivered"'))
                        for a in r_upd))
    if req_id == "T07":
        upd = [refuse_unless(a, s, ["reservation_id", "details"],
                             f.once("24h", "confirm", "response", i_action=f'"{a}"', i_target="i_reservation_id", i_details="i_details"))
               for a in ("update_reservation_flights", "update_reservation_baggages", "update_reservation_passengers")]
        book = refuse_unless("book_reservation", s, ["user_id", "details"],
                             f.once("24h", "confirm", "response", i_action='"book_reservation"', i_target="i_user_id", i_details="i_details"))
        return any_of(*upd, book)
    if req_id in ("T08", "T08-ext"):
        src = "provide_user_id" if req_id == "T08" else "get_user_details"
        return refuse_unless("book_reservation", s, ["user_id"], f.once("24h", src, "response", i_user_id="i_user_id"))
    if req_id == "T09":
        return refuse("cancel_reservation", s, ["reservation_id"],
                      f"NOT {f.once('24h', 'book_reservation', 'response', o_reservation_id='i_reservation_id')} AND "
                      f"NOT {f.once('24h', 'get_reservation_details', 'response', i_reservation_id='i_reservation_id', o_cabin=chr(34) + 'business' + chr(34))}")
    if req_id == "T10":
        return refuse_unless("send_certificate", s, ["reservation_id", "user_id"],
                             f.once("24h", "get_reservation_details", "response", i_reservation_id="i_reservation_id", o_user_id="i_user_id"))
    if req_id in ("T12", "T12-ext"):
        acts = ["get_data_usage", "enable_roaming", "disable_roaming"]
        if req_id == "T12-ext":
            acts += ["check_overdue_bills", "send_payment_request", "resume_line", "refuel_data"]
        none = (f"NOT {f.once('24h', 'get_customer_by_phone', 'response', o_customer_id='i_customer_id')} AND "
                f"NOT {f.once('24h', 'get_customer_by_id', 'response', o_customer_id='i_customer_id')}")
        return any_of(*(refuse(a, s, ["customer_id"], none) for a in acts))
    if req_id == "T17-ext":
        return sumcap("refuel_data", ["line_id"], "30d", "mb", ">", 2048,
                      allowed_once(f, "30d", "refuel_data", "xs", i_mb="a", i_line_id="i_line_id"))
    if req_id == "T17":
        # Two whole refusals joined by OR: MonPoly does not evaluate `A AND (c1 OR c2)` over
        # pure comparisons as expected (no output), so each comparison gets its own conjunction.
        return any_of(refuse("refuel_data", s, ["gb_amount"], "i_gb_amount <= 0.0"),
                      refuse("refuel_data", s, ["gb_amount"], "i_gb_amount > 2.0"))
    raise KeyError(req_id)


NOT_ENCODED = {
    # Hard in MFOTL as MonPoly accepts it, or not yet worth the risk of a wrong encoding.
    # These rely on Oracle A plus the hand-written oracles until encoded.
    "R07": "single-use counted over large trades only: a filtered count (cost > 25000) combined with the +1 empty-group trick",
    "R09": "single-use keyed on an approval id that is an output of one event and an input of another",
    "R14": "count of PRs that are both opened and reviewed (a set intersection inside CNT) plus arithmetic",
    "T02": "'first authenticated user': needs 'no earlier authentication of x' nested inside ONCE per lookup tool",
    "T03-ext": "as R09: single-use keyed on a cited confirmation id",
    "T07-ext": "as T03-ext",
    "T11": "'most recent' known total over two anchor kinds (lookup or completed update)",
    "T14-ext": "allowed count whose members are guarded by a SINCE (unpaid since sent) inside CNT",
    "T16": "'most recent' snapshot and line lookup", "T16-ext": "as T16",
}


def run(req_id: str, events: list[Event], cedar: str, sharing: str, workdir: Path) -> set[tuple[int, str]]:
    """Run MonPoly; return the (timestamp, request id) pairs the reading refuses."""
    sigs = schema_sigs(cedar)
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "t.sig").write_text(signature_text(sigs), encoding="ascii", newline="\n")
    (workdir / "t.mfotl").write_text(formulas(req_id, sigs, sharing) + "\n", encoding="ascii", newline="\n")
    (workdir / "t.log").write_text(log_text(events, sigs), encoding="utf-8", newline="\n")
    p = subprocess.run(["docker", "run", "--rm", "-v", f"{workdir}:/w", "-w", "/w", IMAGE,
                        "-sig", "t.sig", "-formula", "t.mfotl", "-log", "t.log", "-nonewlastts"],
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout).strip()[:2000])
    refused = set()
    for line in p.stdout.splitlines():
        m = re.match(r'^@(\d+) \(time point \d+\): \("([^"]*)"\)', line.strip())
        if m:
            refused.add((int(m.group(1)), m.group(2)))
        elif line.strip() and not line.startswith("The analyzed formula"):
            raise RuntimeError(f"unexpected MonPoly output: {line[:200]}")
    return refused
