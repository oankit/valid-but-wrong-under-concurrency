"""Phase 4 harness ("dogtooth"): run scenario generators against the Dogwood engine.

A run builds one trace move by move. A move either starts a call (a request by some agent)
or completes a pending call. The engine under test decides each request when it is fed;
under assumption H-ERR the call later completes with a response if it was allowed and an
error if it was denied. Every generator shares this loop; they differ only in which move
they pick (generators.py).

Two modes:
  oracle   engine vs Oracle A on every governed request; a mismatch is a counterexample
  lockstep two engines (e.g. a mutant and its reference policy) fed the same moves;
           the first verdict difference shows the two are not equivalent

Budget = number of requests (policy decisions) fed to the engine.
"""
from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Optional
import os

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase2"))
import oracle_a  # noqa: E402
import oracle_b  # noqa: E402  (schema_sigs)
import traces  # noqa: E402
from traces import Entity, Event  # noqa: E402

from engine_client import Engine  # noqa: E402

P1 = ROOT / "phase1"


# --- trace lines ----------------------------------------------------------------------------

def lit(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, Decimal):
        return f'decimal("{v}")'
    if isinstance(v, int):
        return str(v)
    if isinstance(v, Entity):
        return f'{v.ty}::"{v.id}"'
    return json.dumps(v)


def rec(d: dict) -> str:
    return "{ " + ", ".join(f"{k}: {lit(v)}" for k, v in d.items()) + " }"


def line_of(e: Event) -> str:
    """The trace.log line for an event (same format as the Phase 1 bundles)."""
    gw = f'{e.ns}::Gateway::"gw"'
    who = lit(e.principal)
    inp = e.fields.get("input", {})
    parts = [f"input: {rec(inp)}"]
    if e.kind == "response":
        parts.append(f"output: {rec(e.fields.get('output', {}))}")
    parts += [f"callerPrincipal: {who}", f"callerResource: {gw}", f'requestId: "{e.rid}"', f'sessionId: "{e.session}"']
    return (f"@{e.t} scope(principal: {who}, resource: {gw}) "
            f'request_context(input: {rec(inp)}, sessionId: "{e.session}") '
            f'{e.ns}::Action::"{e.action}"::{e.kind}({", ".join(parts)})')


# --- requirement template ----------------------------------------------------------------------

@dataclass
class Template:
    """What a requirement's scenarios are made of, read from its frozen bundle."""
    rid: str
    ns: str
    schema: str
    event_schema_name: str
    event_schema: str
    sigs: dict
    ptypes: dict[str, str]
    actions: list[str]
    governed: set[str]
    seen_strs: list[str]
    window: int                     # main window of the reading, seconds
    caps: list[int]                 # numeric thresholds that appear in the reading/policy

    @classmethod
    def of(cls, rid: str) -> "Template":
        import re
        b = P1 / "bundles" / rid
        run = json.loads((b / "run.json").read_text(encoding="utf-8-sig"))
        es_name = next(iter(run["variants"]))
        cedar = (b / "schema.cedarschema").read_text(encoding="utf-8")
        seen = traces.load(b / "trace.log")
        text = re.sub(r"//[^\n]*", "", cedar)
        ptypes = {m.group(1): re.search(r"principal:\s*\[(\w+)\]", m.group(2)).group(1)
                  for m in re.finditer(r'action\s+"(\w+)"\s+appliesTo\s*\{(.*?)\}\s*;', text, re.S)}
        policy = (P1 / "policies" / f"{rid}.dw").read_text(encoding="utf-8")
        wins = [int(n) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[u] for n, u in re.findall(r"within (\d+)([smhd])\b", policy)]
        caps = sorted({int(x) for x in re.findall(r"(?<![\w.])(\d{2,7})(?![\w.])", re.sub(r"//[^\n]*", "", policy))} - {24})
        return cls(rid, seen[0].ns, cedar, es_name, (b / run["variants"][es_name]).resolve().read_text(encoding="utf-8"),
                   oracle_b.schema_sigs(cedar), ptypes, sorted({e.action for e in seen if e.kind == "request"}),
                   oracle_a.SPECS[rid].governed,
                   sorted({v for e in seen for g in ("input", "output") for v in e.fields.get(g, {}).values() if isinstance(v, str)}),
                   max(wins) if wins else 3600, caps)


# --- the world: one trace being built -----------------------------------------------------------

@dataclass
class Call:
    req: Event
    verdict: str                    # engine verdict at decision time


@dataclass
class World:
    tpl: Template
    rng: random.Random
    events: list[Event] = field(default_factory=list)
    pending: list[Call] = field(default_factory=list)
    t: int = 0
    n_req: int = 0
    pool: list[str] = field(default_factory=list)

    def fresh_pool(self) -> None:
        self.pool = self.rng.sample(self.tpl.seen_strs, min(3, len(self.tpl.seen_strs))) + ["a"]


@dataclass
class Result:
    decisions: int
    mismatch: Optional[dict] = None      # first counterexample, if any
    trace: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


# A denied request's error event is logged at request time, as a real gateway does; the call
# stays pending so generators make the same moves, and its later "complete" move logs nothing.
IMMEDIATE_DENY = True


class Runner:
    """Feeds moves to one or two engines and checks verdicts.

    mode="oracle":   engines = [sut]; compare sut with Oracle A on governed requests.
    mode="lockstep": engines = [a, b]; compare a with b on every request; outcomes follow a.
    """

    def __init__(self, tpl: Template, engines: list[Engine], mode: str):
        self.tpl, self.engines, self.mode = tpl, engines, mode
        self.spec = oracle_a.SPECS[tpl.rid]

    def run(self, gen, budget: int, seed: int, stop_at_first: bool = True) -> Result:
        rng = random.Random(seed)
        for e in self.engines:
            e.reset()
        w = World(self.tpl, rng)
        w.fresh_pool()
        gen.start(w)
        res = Result(0)
        while w.n_req < budget or (w.pending and gen.drain):
            mv = gen.next_move(w, budget)
            if mv is None:
                break
            if mv[0] == "complete":
                _, i, dt = mv
                call = w.pending.pop(i)
                w.t += dt
                if IMMEDIATE_DENY and call.verdict != "ALLOW":
                    continue  # its error was logged at request time
                kind = "response" if call.verdict == "ALLOW" else "error"
                f = {**call.req.fields}
                if kind == "response":
                    f["output"] = gen.outputs(w, call.req)
                else:
                    f.pop("output", None)
                ev = Event(w.t, self.tpl.ns, call.req.action, kind, call.req.principal, f, len(w.events))
                self._feed(ev, w, res)
                continue
            _, action, who, sess, inp, dt = mv
            if hasattr(gen, "fix_inputs"):
                inp = gen.fix_inputs(w, action, sess, inp)
            w.t += dt
            rid = f"q{w.n_req}"
            ev = Event(w.t, self.tpl.ns, action, "request", who,
                       {"input": inp, "requestId": rid, "sessionId": sess, "callerPrincipal": who}, len(w.events))
            verdicts = self._feed(ev, w, res)
            w.n_req += 1
            res.decisions = w.n_req
            w.pending.append(Call(ev, verdicts[0]))
            if IMMEDIATE_DENY and verdicts[0] != "ALLOW" and not (res.mismatch and stop_at_first):
                # log the denial now; the call stays pending so generators make the same moves,
                # and its later "complete" move logs nothing
                err = Event(w.t, self.tpl.ns, action, "error", who, dict(ev.fields), len(w.events))
                self._feed(err, w, res)
            if res.mismatch and stop_at_first:
                break
        res.trace = [line_of(e) for e in w.events]
        return res

    def _feed(self, ev: Event, w: World, res: Result) -> list[str]:
        w.events.append(ev)
        line = line_of(ev)
        verdicts = [eng.event(line) for eng in self.engines]
        if ev.kind != "request":
            return verdicts
        if any(v == "DENY_ERROR" for v in verdicts):
            res.errors.append(f"engine error-deny at {ev.t} ({ev.action})")
        if res.mismatch:
            return verdicts
        if self.mode == "oracle" and ev.action in self.spec.governed:
            want = oracle_a.verdicts(self.tpl.rid, w.events)[-1][1]
            if verdicts[0] != want:
                res.mismatch = {"at": ev.t, "decision": w.n_req + 1, "action": ev.action,
                                "engine": verdicts[0], "oracle": want, "in_flight": len(w.pending)}
        elif self.mode == "lockstep" and verdicts[0] != verdicts[1]:
            res.mismatch = {"at": ev.t, "decision": w.n_req + 1, "action": ev.action,
                            "a": verdicts[0], "b": verdicts[1], "in_flight": len(w.pending)}
        return verdicts


def load_engine(tpl: Template, policy: str, event_schema: Optional[str] = None) -> Engine:
    e = Engine()
    e.load(policy, tpl.schema, event_schema if event_schema is not None else tpl.event_schema)
    return e
