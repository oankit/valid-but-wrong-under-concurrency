"""Phase 8 replay: agent episodes -> Phase 1 traces -> policies vs Oracle A.

  python phase8/replay.py EPISODES.jsonl [...] --out phase8/results/replay.jsonl [--workers 12]
      [--p7 phase7/gen/main]         Phase 7 faulty policies (confirmed and realism-dependent)
  python phase8/replay.py EPISODES.jsonl [...] --overlap-only

Each episode's recorded tool calls become a trace (whole seconds since the episode start,
principal Agent "a1", one session). The trace is replayed through every policy for every
requirement of the episode's domain:
  reference policies (Phase 1; negative controls), Phase 6 mutants (concurrency-only and
  sequential), RF05c, and the Phase 7 faulty LLM-authored policies.
As in the Phase 4 harness, the policy under test decides each request, a denied call ends in
an error (H-ERR), and Oracle A judges each governed request on that same history. An allowed
call keeps its recorded result. Replay is open-loop: the agent's later moves are as recorded,
so they do not react to a denial (stated as a limitation).

Every mismatch is also checked on the serialized trace (each call completes, with its
recorded result, before the next call starts; same order of requests). A mismatch that is
present on the real trace and absent on the serialized one depends on the overlap.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "phase8"))
import harness as H  # noqa: E402
import oracle_a  # noqa: E402
from traces import Entity, Event  # noqa: E402

REQS = {}  # domain -> [rid]
for f in ("requirements.json", "requirements-tau.json"):
    for r in json.loads((ROOT / "phase1" / f).read_text(encoding="utf-8"))["requirements"]:
        REQS.setdefault(r["domain"], []).append(r["id"])


def _types(tpl: H.Template) -> dict:
    import agent
    return agent.schema(DOMAIN_OF[tpl.rid])


DOMAIN_OF = {rid: d for d, rs in REQS.items() for rid in rs}
for _v in ("R13-src", "R17-alt", "R21-src"):  # alternative-reading bundles (Phase 1) used by Phase 6 units
    DOMAIN_OF[_v] = DOMAIN_OF[_v.split("-")[0]]


def events_of(ep: dict, tpl: H.Template, serial: bool = False) -> list[tuple[str, Event]]:
    """(call id, Event) in trace order. serial: each request directly followed by its completion."""
    sch = _types(tpl)
    raw = sorted(enumerate(ep["events"]), key=lambda x: (x[1]["t"], x[0]))
    if serial:
        done = {e["call"]: e for _, e in raw if e["kind"] != "request"}
        seq = []
        for _, e in raw:
            if e["kind"] == "request":
                seq.append(e)
                if e["call"] in done:
                    seq.append({**done[e["call"]], "t": e["t"]})
        raw = list(enumerate(seq))
    out = []
    for _, e in raw:
        io = sch[e["action"]]
        conv = lambda d, ty: {k: (Decimal(str(v)) if ty.get(k) == "decimal" else v) for k, v in d.items()}
        f = {"input": conv(e["input"], io["in"]), "requestId": e["call"], "sessionId": "s1"}
        if "output" in e:
            f["output"] = conv(e["output"], io["out"])
        who = Entity(f"{tpl.ns}::{tpl.ptypes[e['action']]}", "a1" if tpl.ptypes[e["action"]] == "Agent" else "c1")
        f["callerPrincipal"] = who
        out.append((e["call"], Event(int(e["t"]), tpl.ns, e["action"], e["kind"], who, f, 0)))
    return out


def replay(eng, tpl: H.Template, evs: list[tuple[str, Event]]) -> list[dict]:
    """Feed the trace with outcomes gated by the policy; return governed decisions with both verdicts."""
    spec = oracle_a.SPECS[tpl.rid]
    eng.reset()
    hist, verdict, pending, out = [], {}, {}, []
    for cid, ev in evs:
        if ev.kind != "request":
            if cid not in verdict:
                continue
            pending.pop(cid, None)
            if verdict[cid] != "ALLOW":
                f = {k: v for k, v in ev.fields.items() if k != "output"}
                ev = Event(ev.t, ev.ns, ev.action, "error", ev.principal, f, len(hist))
            else:
                ev = Event(ev.t, ev.ns, ev.action, ev.kind, ev.principal, ev.fields, len(hist))
            hist.append(ev)
            eng.event(H.line_of(ev))
            continue
        ev = Event(ev.t, ev.ns, ev.action, ev.kind, ev.principal, ev.fields, len(hist))
        hist.append(ev)
        v = eng.event(H.line_of(ev))
        verdict[cid] = v
        if ev.action in spec.governed:
            want = "ALLOW" if spec.decide(oracle_a.scoped(hist, ev, spec.sharing), ev) else "DENY"
            vals = {x for x in ev.fields["input"].values() if isinstance(x, str)}
            same = sum(1 for p in pending.values() if p.action in spec.governed
                       and vals & {x for x in p.fields["input"].values() if isinstance(x, str)})
            out.append({"call": cid, "t": ev.t, "action": ev.action, "engine": v, "oracle": want,
                        "in_flight": len(pending), "in_flight_governed_same_key": same})
        pending[cid] = ev
    return out


# --- policy units -------------------------------------------------------------------------------

def units(p7: Path | None) -> list[dict]:
    u = json.loads((ROOT / "phase6" / "units.json").read_text(encoding="utf-8"))["units"]
    out = [{"unit": x["unit"], "kind": x["kind"], "req": x["req"], "class": x["class"],
            "policy": x.get("policy") or (ROOT / x["policy_file"]).read_text(encoding="utf-8"),
            "event_schema": x.get("event_schema")} for x in u]
    if p7:
        for rp in sorted(p7.glob("*.realism.jsonl")):
            pols = {}
            for s in map(json.loads, open(str(rp).replace(".realism.jsonl", ".frozen.scores.jsonl"), encoding="utf-8")):
                pols[(s["model"], s["req"], s["template"], s["sample"])] = s.get("policy")
            for r in map(json.loads, open(rp, encoding="utf-8")):
                if r["final"] in ("fault (confirmed)", "fault (realism-dependent)"):
                    k = (r["model"], r["req"], r["template"], r["sample"])
                    out.append({"unit": f"P7:{r['model']}:{r['req']}:{r['template']}:{r['sample']}", "kind": "llm",
                                "req": r["req"], "class": f"{r['final']}: {r.get('cls')}", "policy": pols[k],
                                "event_schema": None})
    return out


EPISODES: list[dict] = []


def _init(eps):
    global EPISODES
    EPISODES = eps


def run_unit(u: dict) -> list[dict]:
    tpl = H.Template.of(u["req"])
    es = ((H.P1 / "event-schemas" / f"{u['event_schema']}.dwschema").read_text(encoding="utf-8")
          if u.get("event_schema") else tpl.event_schema)
    try:
        eng = H.load_engine(tpl, u["policy"], es)
    except Exception as e:
        return [{"unit": u["unit"], "error": f"load: {str(e)[:200]}"}]
    res = []
    try:
        for ep in EPISODES:
            if DOMAIN_OF[u["req"]] != ep["domain"] or not ep["events"]:
                continue
            real = replay(eng, tpl, events_of(ep, tpl))
            bad = [d for d in real if d["engine"] != d["oracle"]]
            row = {"unit": u["unit"], "kind": u["kind"], "class": u["class"], "req": u["req"],
                   "model": ep["model"], "task": ep["task"], "variant": ep["variant"], "trial": ep["trial"],
                   "governed": len(real), "denied_by_policy": sum(d["engine"] != "ALLOW" for d in real),
                   "denied_by_oracle": sum(d["oracle"] != "ALLOW" for d in real),
                   "unsafe_allow": sum(d["engine"] == "ALLOW" for d in bad),
                   "false_block": sum(d["engine"] != "ALLOW" for d in bad)}
            if bad:
                ser = replay(eng, tpl, events_of(ep, tpl, serial=True))
                sbad = {(d["call"], d["engine"]) for d in ser if d["engine"] != d["oracle"]}
                row["mismatches"] = [{**d, "on_serialized": (d["call"], d["engine"]) in sbad} for d in bad]
                row["overlap_dependent"] = sum(not m["on_serialized"] for m in row["mismatches"])
            res.append(row)
    finally:
        eng.close() if hasattr(eng, "close") else None
    return res


# --- overlap statistics -------------------------------------------------------------------------

def overlap(ep: dict) -> dict:
    gov = set().union(*(oracle_a.SPECS[r].governed for r in REQS[ep["domain"]]))
    calls = {}
    for e in ep["events"]:
        c = calls.setdefault(e["call"], {"action": e["action"], "input": e["input"]})
        c["start" if e["kind"] == "request" else "end"] = e["t"]
    cs = [c for c in calls.values() if "start" in c]
    for c in cs:
        c.setdefault("end", c["start"])
    def pairs(filter_):
        n = 0
        for i, a in enumerate(cs):
            for b in cs[i + 1:]:
                if filter_(a, b) and a["start"] < b["end"] and b["start"] < a["end"]:
                    n += 1
        return n
    vals = lambda c: {v for v in c["input"].values() if isinstance(v, str)}
    turns = Counter(e["turn"] for e in ep["events"] if e["kind"] == "request")
    return {"calls": len(cs), "governed_calls": sum(c["action"] in gov for c in cs),
            "parallel_turns": sum(n >= 2 for n in turns.values()), "max_calls_per_turn": max(turns.values(), default=0),
            "overlap_pairs": pairs(lambda a, b: True),
            "governed_overlap_pairs": pairs(lambda a, b: a["action"] in gov and b["action"] in gov),
            "same_key_governed_overlap_pairs": pairs(lambda a, b: a["action"] in gov and b["action"] in gov
                                                     and bool(vals(a) & vals(b))),
            "latency_s": [round(c["end"] - c["start"], 3) for c in cs]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("episodes", nargs="+")
    ap.add_argument("--out", default="phase8/results/replay.jsonl")
    ap.add_argument("--p7", default="phase7/gen/main")
    ap.add_argument("--no-p7", action="store_true")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--overlap-only", action="store_true")
    ap.add_argument("--units", default="", help="comma-separated unit ids (test)")
    ap.add_argument("--kinds", default="", help="comma-separated unit kinds: control,mutant,real,llm (default all)")
    a = ap.parse_args()
    eps = [json.loads(l) for p in a.episodes for l in open(p, encoding="utf-8") if l.strip()]
    ov = [{"model": e["model"], "task": e["task"], "domain": e["domain"], "variant": e["variant"], "trial": e["trial"],
           "stop": e["stop"], "turns": e["turns"], "malformed": len(e["malformed"]), **overlap(e)} for e in eps]
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    op = Path(a.out).with_name("overlap.jsonl")
    with open(op, "w", encoding="utf-8", newline="\n") as f:
        for o in ov:
            f.write(json.dumps(o) + "\n")
    print(f"overlap -> {op}")
    if a.overlap_only:
        return 0
    us = units(None if a.no_p7 else Path(a.p7))
    if a.units:
        us = [u for u in us if u["unit"] in set(a.units.split(","))]
    if a.kinds:
        us = [u for u in us if u["kind"] in set(a.kinds.split(","))]
    print(f"{len(eps)} episodes, {len(us)} policy units ({dict(Counter(u['kind'] for u in us))})", flush=True)
    n = 0
    with open(a.out, "w", encoding="utf-8", newline="\n") as f, \
            Pool(a.workers, initializer=_init, initargs=(eps,)) as pool:
        for rows in pool.imap_unordered(run_unit, us, chunksize=1):
            for r in rows:
                f.write(json.dumps(r, default=str) + "\n")
            n += 1
            if n % 100 == 0:
                print(f"{n}/{len(us)} units", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
