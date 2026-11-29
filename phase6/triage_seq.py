"""Triage the SEQ (sequential) kills on Phase 3 'concurrency-only' mutants seen in Phase 6.

For each such mutant, take the first seed where SEQ killed it at B320, reproduce the run in
oracle mode, shrink the counterexample, and replay the shrunk trace against the frozen
reference policy too:
  - reference agrees with Oracle A there  -> a real sequential witness: the mutant is not
    concurrency-only (its Phase 3 label was bounded by the B80 search)
  - reference also disagrees with Oracle A -> an oracle/reference artifact (bin 2), not a
    mutant kill
Writes phase6/triage_seq.json.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase4"))
from generators import run_gen  # noqa: E402
from harness import P1, Runner, Template, load_engine  # noqa: E402
from shrink import Replay, calls_of, shrink  # noqa: E402


def main() -> int:
    units = {u["unit"]: u for u in json.loads((ROOT / "phase6" / "units.json").read_text(encoding="utf-8"))["units"]}
    out = []
    for u in [u for u in units.values() if u["class"] == "concurrency-only"]:
        rows = list(csv.DictReader((ROOT / "phase6" / "results" / f"{u['unit']}__SEQ.csv").open(encoding="utf-8")))
        hit = [r for r in rows if r["first_kill"]]
        if not hit:
            continue
        seed = int(hit[0]["seed"])
        tpl = Template.of(u["req"])
        src = u.get("policy") or (ROOT / u["policy_file"]).read_text(encoding="utf-8")
        es = (P1 / "event-schemas" / f"{u['event_schema']}.dwschema").read_text(encoding="utf-8") if u.get("event_schema") else None
        mut = load_engine(tpl, src, es)
        r = Runner(tpl, [mut], "oracle")
        res = run_gen("SEQ", r, 320, seed)
        lines, size = shrink(r, res.trace)
        ref = load_engine(tpl, (P1 / "policies" / f"{u['req']}.dw").read_text(encoding="utf-8"))
        calls = calls_of(lines)
        rres = Runner(tpl, [ref], "oracle").run(Replay(calls), budget=len(calls), seed=0)
        verdict = "artifact (reference also disagrees with Oracle A)" if rres.mismatch else "real sequential witness"
        span = max(c.t_req for c in calls) - min(c.t_req for c in calls)
        out.append({"unit": u["unit"], "seq_kills": len(hit), "of": len(rows), "seed": seed, "shrunk": size,
                    "span_seconds": span, "verdict": verdict, "witness": lines})
        print(f"{u['unit']:26} SEQ kills {len(hit):4}/{len(rows)}  shrunk {size['calls']} calls, span {span}s  -> {verdict}", flush=True)
        mut.close()
        ref.close()
    (ROOT / "phase6" / "triage_seq.json").write_text(json.dumps(out, indent=1), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
