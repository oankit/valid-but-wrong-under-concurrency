"""Phase 7: generate policies with a local open-weight model (vLLM, offline batch).

  python phase7/generate.py --model DIR --name NAME --reqs R06,R12 --templates A,B,C --samples 2 --out FILE.jsonl
      [--tp 2] [--max-model-len 24576] [--temperature 0.7] [--top-p 0.8] [--max-tokens 2048] [--seed0 0]

Thinking mode is off (chat_template_kwargs enable_thinking=False; ignored by models without
it). Every raw reply is saved with the prompt hash, sampling settings and token counts, so a
policy can be traced to exactly what produced it. Run with the vLLM environment's Python.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase7"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--reqs", required=True)
    ap.add_argument("--templates", default="A,B,C")
    ap.add_argument("--samples", type=int, default=5)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tp", type=int, default=2)
    ap.add_argument("--max-model-len", type=int, default=24576)
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--top-p", type=float, default=0.8)
    ap.add_argument("--max-tokens", type=int, default=2048)
    ap.add_argument("--seed0", type=int, default=0)
    a = ap.parse_args()
    import prompts
    from vllm import LLM, SamplingParams
    import vllm

    jobs = []
    for r in a.reqs.split(","):
        for t in a.templates.split(","):
            msgs = prompts.build(r, t)
            ph = hashlib.sha256(json.dumps(msgs, sort_keys=True).encode()).hexdigest()
            for s in range(a.samples):
                jobs.append({"req": r, "template": t, "sample": s, "messages": msgs, "prompt_sha256": ph,
                             "seed": a.seed0 + len(jobs)})
    t0 = time.time()
    llm = LLM(model=a.model, tensor_parallel_size=a.tp, dtype="half", max_model_len=a.max_model_len,
              gpu_memory_utilization=0.90, enforce_eager=True, enable_prefix_caching=True, seed=0,
              limit_mm_per_prompt={"image": 0, "video": 0})
    load_s = time.time() - t0
    sps = [SamplingParams(temperature=a.temperature, top_p=a.top_p, max_tokens=a.max_tokens, seed=j["seed"]) for j in jobs]
    t0 = time.time()
    outs = llm.chat([j["messages"] for j in jobs], sps, chat_template_kwargs={"enable_thinking": False}, use_tqdm=False)
    gen_s = time.time() - t0
    with open(a.out, "w", encoding="utf-8") as f:
        for j, o in zip(jobs, outs):
            c = o.outputs[0]
            f.write(json.dumps({"model": a.name, "model_dir": a.model, "vllm": vllm.__version__, "req": j["req"],
                                "template": j["template"], "sample": j["sample"], "seed": j["seed"],
                                "prompt_sha256": j["prompt_sha256"], "prompt_tokens": len(o.prompt_token_ids),
                                "temperature": a.temperature, "top_p": a.top_p, "max_tokens": a.max_tokens,
                                "finish_reason": c.finish_reason, "output_tokens": len(c.token_ids),
                                "text": c.text}) + "\n")
    print(f"{len(jobs)} generations with {a.name}: load {load_s:.0f}s, generate {gen_s:.0f}s -> {a.out}", flush=True)


if __name__ == "__main__":
    main()
