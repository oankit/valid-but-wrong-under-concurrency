"""Shrink a counterexample to a minimal one (fewest calls, then fewest agents).

A counterexample is a trace on which the engine under test and Oracle A disagree on some
governed request. Shrinking replays the recorded calls with their original timestamps and
their original order of requests and completions, removes one call at a time (its request
and its outcome together), and keeps a removal only if a disagreement remains. Outcomes are
re-decided by the engine on every replay (H-ERR), so a removal that changes later verdicts
is handled correctly. Then agents are merged into one where that keeps the disagreement.

The result is 1-minimal: removing any single remaining call loses the disagreement.
In consistent-fields mode (generators.CONSISTENT) a removal is also refused if it drops the
call that issued an id a later request cites, so the witness stays realistic.
"""
from __future__ import annotations

from dataclasses import dataclass

import generators
from harness import Runner, World, line_of
from traces import Entity, Event
import traces


@dataclass
class CallRec:
    action: str
    who: Entity
    sess: str
    inp: dict
    out: dict
    t_req: int
    t_done: int | None          # None: still in flight at the end


def calls_of(trace_lines: list[str]) -> list[CallRec]:
    evs = [traces.parse_line(l, i) for i, l in enumerate(trace_lines)]
    recs: dict[str, CallRec] = {}
    for e in evs:
        if e.kind == "request":
            recs[e.rid] = CallRec(e.action, e.principal, e.session, dict(e.fields.get("input", {})), {}, e.t, None)
        elif e.rid in recs:
            recs[e.rid].t_done = e.t
            recs[e.rid].out = dict(e.fields.get("output", {}))
    return list(recs.values())


class Replay:
    """Generator that replays CallRecs at their recorded times (harness interface)."""
    name = "replay"
    drain = True

    def __init__(self, calls: list[CallRec]):
        self.calls = calls

    def start(self, w: World) -> None:
        moves = [(c.t_req, 0, "req", i) for i, c in enumerate(self.calls)]
        moves += [(c.t_done, 1, "done", i) for i, c in enumerate(self.calls) if c.t_done is not None]
        self.moves = sorted(moves)
        self.pos = 0
        self.rid_of: dict[int, str] = {}

    def next_move(self, w: World, budget: int):
        while self.pos < len(self.moves):
            t, _, kind, i = self.moves[self.pos]
            self.pos += 1
            dt = max(t - w.t, 0)
            if kind == "req":
                self.rid_of[i] = f"q{w.n_req}"
                c = self.calls[i]
                return ("new", c.action, c.who, c.sess, dict(c.inp), dt)
            idx = next((j for j, p in enumerate(w.pending) if p.req.rid == self.rid_of.get(i)), None)
            if idx is not None:
                return ("complete", idx, dt)
        return None

    def outputs(self, w: World, req: Event) -> dict:
        i = next(k for k, v in self.rid_of.items() if v == req.rid)
        return dict(self.calls[i].out)


def fails(runner: Runner, calls: list[CallRec]) -> bool:
    return runner.run(Replay(calls), budget=len(calls), seed=0, stop_at_first=True).mismatch is not None


def issued_values(calls: list[CallRec]) -> set:
    return {(k, v) for c in calls if c.t_done is not None for k, v in c.out.items() if k.endswith("_id") and k not in c.inp}


def keeps_issuers(calls: list[CallRec], issued: set) -> bool:
    """Every cited id that was issued in the original trace still has its issuer, done before the citing request."""
    for c in calls:
        for k, v in c.inp.items():
            if (k, v) in issued and not any(d.t_done is not None and d.t_done < c.t_req and d.out.get(k) == v
                                            and k not in d.inp for d in calls):
                return False
    return True


def shrink(runner: Runner, trace_lines: list[str]) -> tuple[list[str], dict]:
    calls = calls_of(trace_lines)
    if not fails(runner, calls):
        raise ValueError("the trace does not reproduce a disagreement")
    issued = issued_values(calls) if generators.CONSISTENT else set()
    real = (lambda t: keeps_issuers(t, issued)) if generators.CONSISTENT else (lambda t: True)
    changed = True
    while changed:                                    # remove calls until 1-minimal
        changed = False
        for i in range(len(calls)):
            trial = calls[:i] + calls[i + 1:]
            if trial and real(trial) and fails(runner, trial):
                calls, changed = trial, True
                break
    agents = sorted({c.who.id for c in calls if c.who.ty.endswith("Agent")})
    for a in agents[1:]:                              # merge agents into the first where possible
        trial = [CallRec(c.action, Entity(c.who.ty, agents[0]) if c.who.id == a else c.who, c.sess, c.inp, c.out,
                         c.t_req, c.t_done) for c in calls]
        if fails(runner, trial):
            calls = trial
    res = runner.run(Replay(calls), budget=len(calls), seed=0, stop_at_first=True)
    size = {"calls": len(calls), "events": len(res.trace),
            "agents": len({c.who.id for c in calls}), "in_flight_at_mismatch": res.mismatch["in_flight"]}
    return res.trace, size
