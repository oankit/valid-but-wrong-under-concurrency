"""Phase 7: score generated policies.

  python phase7/score.py GEN.jsonl [GEN2.jsonl ...] --out SCORES.jsonl [--seeds 20] [--budget 80] [--workers 8]

For each generation:
  1. extract the policy (last fenced block); none -> "no-policy"
  2. validate it with the pinned engine (same check as `dogwood validate`); fails -> "invalid"
  3. oracle mode against Oracle A (the same check as Phases 3-6):
       SEQ and SEQ_AWARE runs: a counterexample -> "fault-sequential"
       else AWARE, CONC, EXH runs: a counterexample -> "fault-concurrency-only"
       else -> "no-fault-found" (within the stated seeds and budget)
     The first counterexample is shrunk and labeled unsafe-allow (engine ALLOW, oracle DENY)
     or false-block (engine DENY, oracle ALLOW).
--consistent: the same search on consistent-fields traces (phase4/generators.py CONSISTENT);
phase7/realism.py combines the two scorings (rule decided 2026-12-13, phase7/README.md).
Set DW_SERVE_BIN to use the engine binary without Docker.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "phase7"))
ARGS = None


def init(args):
    global ARGS, ENG
    ARGS = args
    import generators
    generators.CONSISTENT = args.consistent
    from engine_client import Engine
    ENG = Engine()


def score(g: dict) -> dict:
    import prompts
    from generators import run_gen
    from harness import Runner, Template
    from shrink import shrink
    base = {k: g[k] for k in ("model", "req", "template", "sample", "seed", "finish_reason", "output_tokens")}
    base["fields"] = "consistent" if ARGS.consistent else "frozen"
    pol = prompts.extract(g["text"])
    if not pol:
        return {**base, "status": "no-policy"}
    tpl = Template.of(g["req"])
    ok, errs = ENG.validate(pol, tpl.schema, tpl.event_schema)
    if not ok:
        return {**base, "status": "invalid", "errors": [str(e)[:300] for e in errs][:3], "policy": pol}
    ENG.load(pol, tpl.schema, tpl.event_schema)
    r = Runner(tpl, [ENG], "oracle")
    found = None
    for phase, gens in (("fault-sequential", ("SEQ", "SEQ_AWARE")), ("fault-concurrency-only", ("AWARE", "CONC", "EXH"))):
        for gen in gens:
            for s in range(ARGS.seeds):
                res = run_gen(gen, r, ARGS.budget, 50_000 + s)
                if res.mismatch:
                    found = (phase, gen, s, res)
                    break
            if found:
                break
        if found:
            break
    if not found:
        return {**base, "status": "no-fault-found", "policy": pol}
    phase, gen, s, res = found
    lines, size = shrink(r, res.trace)
    m = res.mismatch
    return {**base, "status": phase, "by": gen, "seed_index": s, "policy": pol,
            "direction": "unsafe-allow" if m["engine"] == "ALLOW" else "false-block",
            "action": m["action"], "shrunk": size, "witness": lines}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("gens", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--budget", type=int, default=80)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--consistent", action="store_true",
                    help="consistent-fields traces (realism check; see phase4/generators.py CONSISTENT)")
    a = ap.parse_args()
    rows = [json.loads(l) for p in a.gens for l in open(p, encoding="utf-8") if l.strip()]
    # Each row is written as soon as it is scored, so a server restart loses at most the rows in
    # progress. On a rerun, rows already in --out are kept and skipped (a row's result depends only
    # on the row and the fixed seeds, not on its position or worker). A cut-off last line is dropped.
    key = lambda o: (o["model"], o["req"], o["template"], o["sample"])
    done = []
    if os.path.exists(a.out):
        for l in open(a.out, encoding="utf-8"):
            try:
                done.append(json.loads(l))
            except json.JSONDecodeError:
                pass
    have = {key(o) for o in done}
    todo = [g for g in rows if key(g) not in have]
    if done:
        print(f"resume: {len(done)} rows already scored, {len(todo)} to do", flush=True)
    with open(a.out, "w", encoding="utf-8") as f:
        for o in done:
            f.write(json.dumps(o) + "\n")
        f.flush()
        with Pool(a.workers, initializer=init, initargs=(a,)) as pool:
            for o in pool.imap(score, todo, chunksize=1):
                f.write(json.dumps(o) + "\n")
                f.flush()
    order = {key(g): i for i, g in enumerate(rows)}
    out = sorted((o for o in [json.loads(l) for l in open(a.out, encoding="utf-8")] if key(o) in order),
                 key=lambda o: order[key(o)])
    with open(a.out, "w", encoding="utf-8") as f:
        for o in out:
            f.write(json.dumps(o) + "\n")
    from collections import Counter
    for model in sorted({o["model"] for o in out}):
        c = Counter(o["status"] for o in out if o["model"] == model)
        print(model, dict(c))
    return 0


if __name__ == "__main__":
    sys.exit(main())
