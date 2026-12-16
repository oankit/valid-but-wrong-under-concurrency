"""Short demo (about 30 seconds): one LLM-written policy that is valid but wrong only under overlap.

The policy is one of the 20 concurrency-only faults from the Phase 7 main run: Qwen3.5-27B's
policy for R09 ("one deletion per delete approval", template C, sample 0), taken verbatim from
phase7/h3/units-consistent.json. The demo
  [1] runs the validator on it,
  [2] replays the same calls one at a time, then with the second deletion sent while the first
      is still in flight, scoring every request with the Dogwood engine (dogwood-py) and with
      Oracle A (phase2/oracle_a.py, the frozen R09 reading),
  [3] prints how often each generator found this fault in the H3 runs
      (results/results-h3: 1,000 seeds per generator, budget 320, consistent mode).

  .venv/Scripts/python.exe demo/demo.py           # with pauses
  .venv/Scripts/python.exe demo/demo.py --fast    # no pauses
"""
from __future__ import annotations

import csv
import json
import re
import sys
import time
from pathlib import Path

from dogwood import native

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase2"))
import oracle_a  # noqa: E402
import traces  # noqa: E402

UNIT = "P7:qwen3.5-27b-gptq-int4:R09:C:0"
BUNDLE = ROOT / "phase1/bundles/R09"
EVENT_SCHEMA = ROOT / "phase1/event-schemas/session-pinned.dwschema"
FAST = "--fast" in sys.argv
sys.stdout.reconfigure(encoding="utf-8")

BOLD, DIM, RED, GREEN, GOLD, END = "\033[1m", "\033[2m", "\033[91m", "\033[92m", "\033[93m", "\033[0m"
COL = {"AWARE": "\033[38;5;208m", "CONC": "\033[94m", "EXH": "\033[37m", "SEQ": GOLD}

SCOPE = 'scope(principal: Claims::Agent::"a1", resource: Claims::Gateway::"gw")'
CALLER = 'callerPrincipal: Claims::Agent::"a1", callerResource: Claims::Gateway::"gw"'


def pause(s: float) -> None:
    if not FAST:
        time.sleep(s)


def say(text: str = "", s: float = 0.6) -> None:
    print(text, flush=True)
    pause(s)


def line(t: int, action: str, kind: str, rid: str, inp: str, out: str = "") -> str:
    o = f"output: {{ {out} }}, " if out else ""
    return (f'@{t} {SCOPE} request_context(input: {{ {inp} }}, sessionId: "s1") '
            f'Claims::Action::"{action}"::{kind}(input: {{ {inp} }}, {o}{CALLER}, requestId: "{rid}", sessionId: "s1")')


APPROVE = [line(0, "approve_delete", "request", "q1", 'claimId: "c1"'),
           line(1, "approve_delete", "response", "q1", 'claimId: "c1"', 'approved: true, approval_id: "ap1"')]
DEL = 'claimId: "c1", approval_id: "ap1"'
SEQUENTIAL = APPROVE + [line(10, "delete_claim", "request", "q2", DEL),
                        line(20, "delete_claim", "response", "q2", DEL, "deleted: true"),
                        line(30, "delete_claim", "request", "q3", DEL),
                        line(31, "delete_claim", "error", "q3", DEL)]
OVERLAP = APPROVE + [line(10, "delete_claim", "request", "q2", DEL),
                     line(11, "delete_claim", "request", "q3", DEL),
                     line(20, "delete_claim", "response", "q2", DEL, "deleted: true"),
                     line(21, "delete_claim", "response", "q3", DEL, "deleted: true")]

LABEL = {("approve_delete", "request"): "approve delete of claim c1",
         ("approve_delete", "response"): "approval ap1 granted",
         ("delete_claim", "request"): "delete c1 citing ap1",
         ("delete_claim", "response"): "  deletion finishes",
         ("delete_claim", "error"): "  refused"}


def policy() -> str:
    units = json.loads((ROOT / "phase7/h3/units-consistent.json").read_text(encoding="utf-8"))["units"]
    return next(u["policy"] for u in units if u["unit"] == UNIT)


def show(pol: str, schema: str, es: str, lines: list[str]) -> bool:
    out = native.replay(pol, schema, "\n".join(lines) + "\n", es)
    engine = {int(t): v == "true" for t, v in re.findall(r"@(\d+) \(time point \d+\): (\w+)", out)}
    evs = [traces.parse_line(s, i) for i, s in enumerate(lines)]
    rule = dict(oracle_a.verdicts("R09", evs))
    ok = True
    for e in evs:
        what = LABEL[(e.action, e.kind)]
        if e.kind != "request":
            say(f"  {DIM}t={e.t:<3} {what}{END}", 0.35)
            continue
        eng, ora = ("ALLOW" if engine[e.t] else "DENY"), rule[e.t]
        agree = eng == ora
        ok &= agree
        mark = f"{GREEN}agree{END}" if agree else f"{RED}{BOLD}COUNTEREXAMPLE{END}"
        say(f"  t={e.t:<3} {what:<27} engine {eng:<5}  rule {ora:<5}  {mark}", 0.7)
    return ok


def kill_rates() -> dict[str, float]:
    hits: dict[str, list[int]] = {}
    for f in (ROOT / "results/results-h3").glob("*.csv"):
        with f.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r["unit"] != UNIT:
                    break
                h = hits.setdefault(r["gen"], [0, 0])
                h[0] += r["first_kill"] not in ("", "None", "-1")
                h[1] += 1
    return {g: a / b for g, (a, b) in hits.items()}


def main() -> None:
    pol = policy()
    schema = (BUNDLE / "schema.cedarschema").read_text(encoding="utf-8")
    es = EVENT_SCHEMA.read_text(encoding="utf-8")

    say(f"\n{BOLD}Valid but wrong under concurrency: demo{END}", 0.8)
    say(f'Rule R09: {GOLD}"Deleting a claim needs a human approval for that claim.{END}')
    say(f'{GOLD}  Each approval covers one deletion."{END}', 0.8)
    say(f"{DIM}Policy written by Qwen3.5-27B in the main run (one of the 20 overlap-only faults){END}", 1.2)

    res = native.validate_policy(pol, schema, es)
    status = f"{GREEN}PASSED{END}" if res["passed"] else f"{RED}FAILED{END}"
    say(f"\n{BOLD}[1] Validator:{END} {status}  ({len(res['errors'])} errors)", 1.5)

    say(f"\n{BOLD}[2] One call at a time{END} (the first deletion finishes before the second is sent)", 0.8)
    show(pol, schema, es, SEQUENTIAL)
    say(f"  {GREEN}-> every verdict matches the rule{END}", 1.8)

    say(f"\n{BOLD}[3] Same calls, second deletion sent while the first is in flight{END}", 0.8)
    show(pol, schema, es, OVERLAP)
    say(f"  {RED}{BOLD}-> one approval, two deletions: the policy marks it used only on completion{END}", 2.0)

    k = kill_rates()
    say(f"\n{BOLD}[4] How often each generator found this fault{END} {DIM}(1,000 seeds, 320 decisions){END}", 0.6)
    for g in ["AWARE", "CONC", "EXH", "SEQ"]:
        v = k[g]
        bar = "█" * round(v * 30) if v >= 0.005 else "·"
        say(f"  {COL[g]}{g:<6} {bar:<31}{END} {v:.2f}", 0.5)
    say(f"\n{BOLD}Sequential tests never find it; tracking in-flight calls always does.{END}\n", 0)


if __name__ == "__main__":
    main()
