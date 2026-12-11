"""Second AI annotator for the labeling kit (kit v2): an open-weight model on vLLM.

Each of the 56 items is shown as the human kit shows it (instructions, glossary, rule, readings,
note, trace table with the highlighted request and in-flight calls), one item per request,
without the key. The model answers with a final line `LABEL: ALLOW|DENY|ambiguous` and a short
reason. Output: labels-<name>.json in the kit's export format, for phase2/kappa.py.

  python phase2/labeling/llm_label.py --model DIR --name NAME --out phase2/labeling/labels-llm-2.json [--tp 2]
"""
from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent

INSTRUCTIONS = """You are labeling items for a study of temporal authorization rules for AI agents.
For the item below, read the rule and its fixed readings, then decide whether the request in the
highlighted row (marked >>>) should be ALLOWED or DENIED under exactly those readings. Use
"ambiguous" only if the readings do not settle it, and say why.

Rules for judging:
- Judge the rule as written with its readings, not what you think the rule should say.
- Only events before and at the highlighted row matter.

Glossary:
- REQUEST: an agent asks to make a tool call. RESPONSE: the call completed. ERROR: the call was denied or failed (it had no effect).
- Counts: attempt = every REQUEST counts, even ones later denied; outcome = only completed calls (RESPONSE) count; allowed = requests that were not denied or failed (no ERROR), whether still in flight or completed; denied = ERROR events.
- In flight (marked "in flight"): a request with no RESPONSE or ERROR yet at the decision time.
- Sharing: per agent = only the deciding agent's own events count; per session = events of every agent in the same session count.
- Window: an event counts if it is at most that long before the decision (the edge is included). The request being decided counts itself where the rule counts requests.
- Actions the rule does not mention are always allowed; only the highlighted request is judged."""


def fmt_age(s: int) -> str:
    return f"{s / 86400:.2f}d" if s >= 86400 else f"{s / 3600:.2f}h" if s >= 3600 else f"{s / 60:.1f}m" if s >= 60 else f"{s}s"


def render(it: dict) -> str:
    rd = it["readings"]
    t0 = it["rows"][-1]["t"]
    rows = []
    for r in it["rows"]:
        mark = ">>>" if r["decide"] else "   "
        ev = r["kind"] + (" (in flight)" if r["in_flight"] else "")
        det = r["args"] + (f" -> {r['outputs']}" if r["outputs"] else "")
        rows.append(f"{mark} | t={r['t']}s | {fmt_age(t0 - r['t'])} before | {r['who']} | {r['session']} | {ev} | {r['action']} | {det} | {r['call']}")
    note = f"\nnote: {it['note']}" if it.get("note") else ""
    return (f"{INSTRUCTIONS}\n\n---\nItem {it['id']}, requirement {it['req']} ({it['provenance']})\n"
            f"Rule: {it['title']}: {it['rule']}\n"
            f"Readings: counts = {rd['counts']}; sharing = {rd['sharing']}; key = {rd['key']}; "
            f"window = {rd['window']}; boundary = {rd['boundary']}{note}\n\n"
            "Trace (oldest first; columns: mark | time | age | who | session | event | action | details | call):\n"
            + "\n".join(rows)
            + "\n\nShould the highlighted request be allowed? Explain briefly, then end with exactly one line:\n"
              "LABEL: ALLOW   or   LABEL: DENY   or   LABEL: ambiguous")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tp", type=int, default=2)
    ap.add_argument("--max-tokens", type=int, default=24576)
    ap.add_argument("--max-model-len", type=int, default=28672)
    a = ap.parse_args()
    items = json.loads((HERE / "items.json").read_text(encoding="utf-8"))
    from vllm import LLM, SamplingParams
    import vllm
    llm = LLM(model=a.model, tensor_parallel_size=a.tp, dtype="half", max_model_len=a.max_model_len,
              gpu_memory_utilization=0.90, enforce_eager=True, seed=0, limit_mm_per_prompt={"image": 0, "video": 0})
    msgs = [[{"role": "user", "content": render(it)}] for it in items]
    # Qwen's recommended thinking-mode sampling (greedy decoding loops in thinking mode; a first
    # run with greedy and 8,192 tokens left 24 of 56 items unfinished). Fixed seed per item.
    sps = [SamplingParams(temperature=0.6, top_p=0.95, top_k=20, max_tokens=a.max_tokens, seed=i) for i in range(len(items))]
    t0 = time.time()
    outs = llm.chat(msgs, sps, chat_template_kwargs={"enable_thinking": True}, use_tqdm=False)
    labels = {}
    for it, o in zip(items, outs):
        text = o.outputs[0].text
        # Only a finished answer counts: the label must come after the end of the thinking.
        answer = text.split("</think>", 1)[1] if "</think>" in text else ""
        m = re.findall(r"LABEL:\s*(ALLOW|DENY|ambiguous)", answer, flags=re.I)
        lab = {"allow": "ALLOW", "deny": "DENY", "ambiguous": "ambiguous"}[m[-1].lower()] if m else ""
        labels[it["id"]] = {"label": lab, "comment": (answer or text).strip()[-1500:],
                            "finish_reason": o.outputs[0].finish_reason, "output_tokens": len(o.outputs[0].token_ids)}
    out = {"labeler": a.name, "kind": f"AI-generated annotation (not a human labeler); model {a.name} ({a.model}), "
                                      f"vLLM {vllm.__version__}, thinking on, temperature 0.6 / top-p 0.95 / top-k 20, "
                                      f"seed = item index; kit v2; one item per request",
           "exported": time.strftime("%Y-%m-%dT%H:%M:%S"), "kit": "labeling-kit-v2", "labels": labels}
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"{len(items)} items labeled in {time.time() - t0:.0f}s; unlabeled: {sum(not v['label'] for v in labels.values())} -> {a.out}")


if __name__ == "__main__":
    main()
