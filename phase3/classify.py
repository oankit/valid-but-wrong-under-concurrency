"""Phase 3: classify every mutant against its reference policy (lockstep mode).

For each mutant, the mutant and the frozen reference policy are fed the same moves:
  1. SEQ and SEQ_AWARE runs (no overlap; SEQ_AWARE adds window-edge timing and cap
     amounts): a verdict difference => sequential-detectable
  2. otherwise AWARE, CONC, EXH runs (overlap): a difference => concurrency-only
  3. otherwise => presumed equivalent (within the bounds below)
The reference policies agree with Oracle A (negative controls), so a mutant that differs
from its reference on some trace also differs from the oracle there.

Usage: python phase3/classify.py [--workers 4] [--seq-seeds 8] [--seeds 8] [--budget 40]
Writes phase3/classification.json and prints a summary.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
import multiprocessing
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase4"))

ARGS = None


def init(args):
    global ARGS, H, G
    ARGS = args
    import generators as G_  # noqa: E402
    import harness as H_  # noqa: E402
    H, G = H_, G_
    start_engines()


def start_engines():
    global ENG
    from engine_client import Engine  # noqa: E402
    ENG = {"mut": Engine(), "ref": Engine()}
    ENG["loaded_ref"] = None


def classify_one(m: dict) -> dict:
    """Classify one mutant; if an engine container dies (seen twice: Docker dropped every
    container at the same instant, once after the PC woke from standby), restart both
    engines and redo this mutant from scratch."""
    from engine_client import EngineError  # noqa: E402
    for attempt in range(3):
        try:
            return _classify(m)
        except EngineError as e:
            if not str(e).startswith("engine exited"):
                raise                                 # a real engine rejection: do not hide it
            for k in ("mut", "ref"):
                try:
                    ENG[k].p.kill()
                except Exception:
                    pass
            time.sleep(10 * (attempt + 1))        # give Docker time to recover
            start_engines()
    return {"id": m["id"], "class": "error", "by": None}


def _classify(m: dict) -> dict:
    tpl = H.Template.of(m["req"])
    ref_src = (H.P1 / "policies" / f"{m['req']}.dw").read_text(encoding="utf-8")
    if ENG["loaded_ref"] != m["req"]:
        ENG["ref"].load(ref_src, tpl.schema, tpl.event_schema)
        ENG["loaded_ref"] = m["req"]
    es = (H.P1 / "event-schemas" / f"{m['event_schema']}.dwschema").read_text(encoding="utf-8")
    ENG["mut"].load((ROOT / m["file"]).read_text(encoding="utf-8"), tpl.schema, es)
    r = H.Runner(tpl, [ENG["mut"], ENG["ref"]], "lockstep")
    a = ARGS
    # Sequential search: random SEQ and SEQ_AWARE (targeted timing/values, never overlapping).
    for g in ("SEQ", "SEQ_AWARE"):
        for s in range(a.seq_seeds):
            res = G.run_gen(g, r, a.budget, 1000 + s)
            if res.mismatch:
                return {"id": m["id"], "class": "sequential-detectable", "by": g, "seed": 1000 + s, "witness": res.mismatch}
    for g in ("AWARE", "CONC", "EXH"):
        for s in range(a.seeds):
            res = G.run_gen(g, r, a.budget if g != "EXH" else a.budget * 3, 2000 + s)
            if res.mismatch:
                return {"id": m["id"], "class": "concurrency-only", "by": g, "seed": 2000 + s, "witness": res.mismatch}
    return {"id": m["id"], "class": "presumed-equivalent", "by": None}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seq-seeds", type=int, default=8)
    ap.add_argument("--seeds", type=int, default=8)
    ap.add_argument("--budget", type=int, default=40)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--recheck", choices=["presumed-equivalent", "concurrency-only"],
                    help="re-run only the mutants of this class (with the given, heavier settings) and merge")
    a = ap.parse_args()
    index = json.loads((ROOT / "phase3" / "mutants" / "index.json").read_text(encoding="utf-8"))
    cpath = ROOT / "phase3" / "classification.json"
    previous = json.loads(cpath.read_text(encoding="utf-8")) if a.recheck else []
    if a.recheck:
        ids = {o["id"] for o in previous if o["class"] == a.recheck}
        index = [m for m in index if m["id"] in ids]
        print(f"rechecking {len(index)} {a.recheck} mutants: seq-seeds {a.seq_seeds}, seeds {a.seeds}, budget {a.budget}")
    if a.limit:
        index = index[: a.limit]
    # keep one requirement's mutants together so each worker reloads its reference rarely
    index.sort(key=lambda m: m["req"])
    # checkpoint: every result is appended to a partial file; a re-run with the same
    # settings resumes from it (the partial file is removed when the run completes)
    tag = f"{a.recheck or 'all'}-{a.seq_seeds}-{a.seeds}-{a.budget}"
    part = ROOT / "phase3" / f"classification.partial-{tag}.jsonl"
    out = [json.loads(l) for l in part.read_text(encoding="utf-8").splitlines() if l.strip()] if part.exists() else []
    out = [o for o in out if o["class"] != "error"]          # retry engine failures on resume
    done = {o["id"] for o in out}
    todo = [m for m in index if m["id"] not in done]
    if done:
        print(f"resuming: {len(done)} already classified, {len(todo)} to go", flush=True)
    with Pool(a.workers, initializer=init, initargs=(a,)) as pool, part.open("a", encoding="utf-8", newline="\n") as pf:
        it = pool.imap(classify_one, todo)            # chunksize 1: an IMapIterator with next(timeout)
        for i in range(1, len(todo) + 1):
            try:
                res = it.next(timeout=900)            # watchdog: an engine pipe can hang after standby
            except multiprocessing.TimeoutError:
                print("no result for 15 minutes: stopping (re-run to resume from the checkpoint)", flush=True)
                pool.terminate()
                return 3
            out.append(res)
            pf.write(json.dumps(res) + "\n")
            pf.flush()
            if i % 10 == 0:
                print(f"  {len(out)}/{len(index)} classified", flush=True)
    by_id = {m["id"]: m for m in index}
    for o in out:
        o.update({k: by_id[o["id"]][k] for k in ("req", "op", "event_schema")})
    if a.recheck:
        prev = {o["id"]: o for o in previous}
        if a.recheck == "concurrency-only":
            # a recheck only looks for a sequential witness: a mutant that already has an
            # overlap witness never drops to presumed-equivalent because this run missed it
            out = [o if o["class"] != "presumed-equivalent" else dict(prev[o["id"]]) for o in out]
        changed = {o["id"]: o for o in out}
        moved = sum(1 for o in out if o["class"] != a.recheck)
        print(f"recheck: {moved} of {len(out)} {a.recheck} mutants changed class")
        for o in out:
            o["rechecked"] = {"from": a.recheck, "seq_seeds": a.seq_seeds, "seeds": a.seeds, "budget": a.budget}
        out = [changed.get(o["id"], o) for o in previous]
    else:
        order = {m["id"]: i for i, m in enumerate(index)}
        out.sort(key=lambda o: order[o["id"]])
    cpath.write_text(json.dumps(out, indent=1), encoding="utf-8", newline="\n")
    part.unlink()
    cls = Counter(o["class"] for o in out)
    print(f"\n{len(out)} mutants: " + ", ".join(f"{k} {v}" for k, v in cls.most_common()))
    per_op = defaultdict(Counter)
    for o in out:
        per_op[o["op"]][o["class"]] += 1
    print("\nper operator (sequential / concurrency-only / presumed-equivalent):")
    for op in sorted(per_op):
        c = per_op[op]
        print(f"  {op:12} {c['sequential-detectable']:4} {c['concurrency-only']:4} {c['presumed-equivalent']:4}")
    by = Counter(o["by"] for o in out if o["class"] == "concurrency-only")
    print("\nconcurrency-only mutants first found by:", dict(by))
    return 0


if __name__ == "__main__":
    sys.exit(main())
