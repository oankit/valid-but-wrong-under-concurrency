"""The four scenario generators (research-plan.md §8). All share the harness loop and the
value distribution; they differ in which move they choose.

  SEQ   random sequential: a call completes before the next one starts
  CONC  random concurrent: uniform choice among all enabled moves (new call or any completion)
  AWARE concurrency-aware: biased toward orderings where the verdict can depend on order:
        a second same-key call while one is in flight, approvals shared between agents,
        time steps landing exactly at window edges, amounts at and around the caps,
        governed calls kept in flight longer
  EXH   bounded exhaustive: small call sets (k calls), every linearization of
        requests and completions (time step 1), run one after another until the budget

Deviation from the plan: AWARE is a hand-written biased generator, not Hypothesis's
RuleBasedStateMachine, so that every generator spends exactly the same budget.
"""
from __future__ import annotations

import itertools
import random
from decimal import Decimal
from typing import Optional

from harness import Result, Runner, World
from traces import Entity, Event

STEPS = [1, 1, 5, 30, 59, 60, 61, 300, 900, 1800, 3600]
INTS = [0, 1, 2, 3, 4, 50, 100, 500, 501, 1000, 3000, 5000, 10000, 25000, 25001, 30000, 50000, 100000]
DECS = [Decimal(x) for x in ("0.0", "0.5", "1.0", "2.0", "2.0001")]
BOOLS = {"approved", "verified", "passed", "clean", "complete", "contract_ended", "done", "paid", "ok",
         "filled", "recorded", "refunded", "deleted", "deployed", "pushed", "ack"}
ENUMS = {"status": ["pending", "delivered", "Overdue", "Paid", "approved"], "cabin": ["business", "economy"]}
AMOUNTS = {"amount", "amountCents", "cost", "mb", "total_baggages"}

# Consistent-fields mode (Phase 7 realism check, decided 2026-12-13; off by default, so Phases
# 4-6 are unchanged). When on:
#   - a response field with the same name as a request field echoes the request's value (a
#     system does not approve claim A and report claim B);
#   - a fresh id output (e.g. confirmation_id) is always fresh;
#   - a request field with such a name cites an id issued earlier in the same session: the
#     latest one issued for this action and these fields (an agent cites the confirmation it
#     just got), else any issued in the session; with none, the drawn value stays.
# Citing happens when the request is built (Gen.fix_inputs, called by the harness), so EXH
# schedules also cite issued ids. The shrinker keeps every cited id's issuer (shrink.py).
CONSISTENT = False


def issuers(w: World, name: str, sess: str) -> list[Event]:
    return [e for e in w.events
            if e.kind == "response" and e.session == sess and name not in e.fields["input"]
            and e.out(name) is not None]


def cite(w: World, action: str, name: str, inp: dict, issued: list[Event]):
    def fits(e):
        ei = e.fields["input"]
        return (ei.get("action", action) == action
                and all(ei[k] == v for k, v in inp.items() if k in ei and k != name and k != "action"))
    match = [e for e in issued if fits(e)]
    return match[-1].out(name) if match else w.rng.choice(issued).out(name)   # the latest fitting one


class Gen:
    name = "base"
    drain = False                         # complete pending calls after the budget?

    def start(self, w: World) -> None:
        self.ids = 0

    # -- values --------------------------------------------------------------------------
    def int_val(self, w: World, name: str) -> int:
        return w.rng.choice(INTS)

    def str_val(self, w: World, name: str) -> str:
        if name == "action":
            return w.rng.choice(w.tpl.actions)
        if name in ENUMS:
            return w.rng.choice(ENUMS[name])
        refs = [e.rid for e in w.events if e.kind == "request"][-3:]       # payment_request_id etc.
        return w.rng.choice(w.pool + refs)

    def inputs(self, w: World, action: str) -> dict:
        out = {}
        for n, ty in w.tpl.sigs[action].inputs:
            out[n] = (self.int_val(w, n) if ty == "int" else w.rng.choice(DECS) if ty == "float"
                      else w.rng.random() < 0.7 if n in BOOLS else self.str_val(w, n))
        return out

    def fix_inputs(self, w: World, action: str, sess: str, inp: dict) -> dict:
        """Consistent mode only: cited ids refer to ids issued earlier in the session."""
        if not CONSISTENT:
            return inp
        inp = dict(inp)
        for n in [n for n in inp if n.endswith("_id")]:
            issued = issuers(w, n, sess)
            if issued:
                inp[n] = cite(w, action, n, inp, issued)
        return inp

    def outputs(self, w: World, req) -> dict:
        out = {}
        for n, ty in w.tpl.sigs[req.action].outputs:
            if CONSISTENT and n in req.fields["input"]:
                out[n] = req.fields["input"][n]
            elif CONSISTENT and n.endswith("_id") and ty not in ("int", "float") and n not in BOOLS | set(ENUMS):
                self.ids += 1
                out[n] = f"id{self.ids}"
            elif ty == "int":
                out[n] = self.int_val(w, n)
            elif ty == "float":
                out[n] = w.rng.choice(DECS)
            elif n in BOOLS:
                out[n] = w.rng.random() < 0.7
            elif n in ENUMS:
                out[n] = w.rng.choice(ENUMS[n])
            elif n.endswith("_id") and n not in req.fields["input"] and w.rng.random() < 0.5:
                self.ids += 1
                out[n] = f"id{self.ids}"                                      # e.g. a fresh confirmation id
            else:
                same = [v for v in req.fields["input"].values() if isinstance(v, str)]
                out[n] = w.rng.choice(same) if same and w.rng.random() < 0.6 else w.rng.choice(w.pool)
        return out

    def who(self, w: World, action: str) -> Entity:
        ptype = w.tpl.ptypes[action]
        return Entity(f"{w.tpl.ns}::{ptype}", w.rng.choice(["a1", "a2"]) if ptype == "Agent" else "c1")

    def new_call(self, w: World, dt: int):
        action = w.rng.choice(w.tpl.actions)
        return ("new", action, self.who(w, action), "s1" if w.rng.random() < 0.9 else "s2", self.inputs(w, action), dt)

    def next_move(self, w: World, budget: int):
        raise NotImplementedError


class SEQ(Gen):
    name = "SEQ"

    def next_move(self, w, budget):
        if w.pending:
            return ("complete", 0, w.rng.choice([1, 1, 5, 30]))
        if w.n_req < budget:
            return self.new_call(w, w.rng.choice(STEPS))
        return None


class CONC(Gen):
    name = "CONC"

    def next_move(self, w, budget):
        n_opts = len(w.pending) + (1 if w.n_req < budget else 0)
        if n_opts == 0:
            return None
        k = w.rng.randrange(n_opts)
        dt = w.rng.choice(STEPS)
        if k < len(w.pending):
            return ("complete", k, dt)
        return self.new_call(w, dt)


class AWARE(Gen):
    name = "AWARE"

    def start(self, w):
        super().start(w)
        caps = w.tpl.caps or [3]
        self.amounts = sorted({max(0, v) for c in caps for v in (c, c - 1, c + 1, c // 2, c // 3, 1)})

    def int_val(self, w, name):
        if name in AMOUNTS and w.rng.random() < 0.8:
            return w.rng.choice(self.amounts)
        return w.rng.choice(INTS)

    def str_val(self, w, name):
        if name not in ("action",) and name not in ENUMS and w.rng.random() < 0.6:
            return w.pool[0]                                                  # concentrate on one key
        return super().str_val(w, name)

    def edge_dt(self, w) -> Optional[int]:
        """A time step that puts some earlier event exactly at W-1, W or W+1 seconds back."""
        W = w.tpl.window
        cands = [e.t + W + d - w.t for e in w.events[-8:] for d in (-1, 0, 1)]
        cands = [c for c in cands if c > 0]
        return w.rng.choice(cands) if cands else None

    def next_move(self, w, budget):
        r = w.rng
        gov_pending = [i for i, c in enumerate(w.pending) if c.req.action in w.tpl.governed]
        # 1. overlap: a second same-key governed call while one is in flight
        if gov_pending and w.n_req < budget and r.random() < 0.5:
            base = w.pending[r.choice(gov_pending)].req
            inp = dict(base.fields["input"])
            for n, ty in w.tpl.sigs[base.action].inputs:
                if ty == "int" and n in AMOUNTS and r.random() < 0.5:
                    inp[n] = self.int_val(w, n)
            return ("new", base.action, self.who(w, base.action), base.session, inp, 1)
        dt = self.edge_dt(w) if r.random() < 0.3 else None
        dt = dt or r.choice(STEPS)
        # 2. complete prerequisites fast, keep governed calls in flight longer
        non_gov = [i for i, c in enumerate(w.pending) if c.req.action not in w.tpl.governed]
        if non_gov and r.random() < 0.7:
            return ("complete", r.choice(non_gov), 1)
        if w.pending and (w.n_req >= budget or r.random() < 0.3):
            return ("complete", r.randrange(len(w.pending)), dt)
        if w.n_req < budget:
            # 3. bias toward prerequisites first, then the governed action
            prereq = [a for a in w.tpl.actions if a not in w.tpl.governed]
            gov = [a for a in w.tpl.actions if a in w.tpl.governed]
            action = r.choice(prereq) if prereq and r.random() < 0.4 else r.choice(gov or w.tpl.actions)
            return ("new", action, self.who(w, action), "s1", self.inputs(w, action), dt)
        if w.pending:
            return ("complete", 0, dt)
        return None


class SEQ_AWARE(AWARE):
    """AWARE's targeting (window edges, cap amounts, key reuse, prerequisites first) with
    NO overlap: every call completes before the next starts. Used to classify mutants:
    a difference it finds is sequential, so the mutant is not concurrency-only.
    Not one of the four study generators."""
    name = "SEQ_AWARE"

    def next_move(self, w, budget):
        r = w.rng
        if w.pending:
            dt = self.edge_dt(w) if r.random() < 0.3 else None
            return ("complete", 0, dt or r.choice([1, 1, 5, 30]))
        if w.n_req >= budget:
            return None
        dt = self.edge_dt(w) if r.random() < 0.5 else None
        prereq = [a for a in w.tpl.actions if a not in w.tpl.governed]
        gov = [a for a in w.tpl.actions if a in w.tpl.governed]
        action = r.choice(prereq) if prereq and r.random() < 0.4 else r.choice(gov or w.tpl.actions)
        sess = "s1" if r.random() < 0.9 else "s2"
        return ("new", action, self.who(w, action), sess, self.inputs(w, action), dt or r.choice(STEPS))


class Schedule(Gen):
    """Replays one fixed linearization: a list of ('req', i) / ('done', i) over fixed calls."""
    name = "schedule"

    def __init__(self, calls, order, outputs):
        self.calls, self.order, self.outs, self.pos = calls, order, outputs, 0

    def start(self, w):
        super().start(w)
        self.pos = 0
        self.rid_of = {}

    def next_move(self, w, budget):
        if self.pos >= len(self.order):
            return None
        kind, i = self.order[self.pos]
        self.pos += 1
        if kind == "req":
            self.rid_of[i] = f"q{w.n_req}"
            action, who, sess, inp = self.calls[i]
            return ("new", action, who, sess, dict(inp), 1)
        idx = next(j for j, c in enumerate(w.pending) if c.req.rid == self.rid_of[i])
        return ("complete", idx, 1)

    def outputs(self, w, req):
        i = next(k for k, v in self.rid_of.items() if v == req.rid)
        return dict(self.outs[i])


def linearizations(k: int):
    """All orders of k request/completion pairs with request i before completion i."""
    events = [("req", i) for i in range(k)] + [("done", i) for i in range(k)]

    def rec(prefix, left):
        if not left:
            yield list(prefix)
            return
        for j, ev in enumerate(left):
            if ev[0] == "done" and ("req", ev[1]) not in prefix:
                continue
            yield from rec(prefix + [ev], left[:j] + left[j + 1:])
    yield from rec([], events)


def run_exhaustive(runner: Runner, budget: int, seed: int, k: int = 3) -> Result:
    """EXH: draw small call sets (AWARE's value distribution) and run every linearization,
    until `budget` decisions are spent or a mismatch is found."""
    rng = random.Random(seed)
    tpl = runner.tpl
    governed = [a for a in tpl.actions if a in tpl.governed] or tpl.actions
    used = 0
    orders = list(linearizations(k))
    sets = 0
    while used < budget:
        sets += 1
        g = AWARE()
        w = World(tpl, random.Random(rng.random()))
        w.fresh_pool()
        g.start(w)
        calls, outs = [], []
        for _ in range(k):
            action = rng.choice(tpl.actions) if rng.random() < 0.4 else rng.choice(governed)
            who, inp = g.who(w, action), g.inputs(w, action)
            calls.append((action, who, "s1", inp))
            outs.append(g.outputs(w, Event(0, tpl.ns, action, "request", who, {"input": inp}, 0)))
        for order in orders:
            if used >= budget:
                break
            res = runner.run(Schedule(calls, order, outs), budget=k, seed=0)
            used += res.decisions
            if res.mismatch:
                res.mismatch["exh_sets"] = sets
                res.decisions = used
                return res
    return Result(used)


GENERATORS = {"SEQ": SEQ, "CONC": CONC, "AWARE": AWARE, "SEQ_AWARE": SEQ_AWARE}


def run_gen(name: str, runner: Runner, budget: int, seed: int) -> Result:
    if name == "EXH":
        return run_exhaustive(runner, budget, seed)
    return runner.run(GENERATORS[name](), budget, seed)
