"""Phase 7: generate policies with a local open-weight model (vLLM, offline batch).

  python phase7/generate.py --model DIR --name NAME --reqs R06,R12 --templates A,B,C --samples 2 --out FILE.jsonl
      [--tp 2] [--max-model-len 24576] [--temperature 0.7] [--top-p 0.8] [--max-tokens 2048] [--seed0 0]
      [--repair-rounds 3]

Repair turns: a reply whose policy is missing or fails `dogwood validate` gets up to
--repair-rounds more turns (prompts.repair_messages: original prompt + last reply + the
validator's errors). Every attempt is kept in "attempts"; "text" is the last attempt and
"valid_round" the first round whose policy validates (0 = first reply; null = never).
Needs the engine: set DW_SERVE_BIN (or have Docker).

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
    ap.add_argument("--repair-rounds", type=int, default=None)
    ap.add_argument("--gpu-mem-util", type=float, default=0.90)
    ap.add_argument("--cuda-graphs", action="store_true", help="capture CUDA graphs (faster; default eager as in pilots 1-2)")
    ap.add_argument("--max-num-seqs", type=int, default=None, help="vLLM max_num_seqs (default: vLLM's)")
    ap.add_argument("--gdn-prefill-backend", default=None, help="e.g. triton (skips FlashInfer JIT on Hopper)")
    ap.add_argument("--dtype", default="half", help="half (pilots 1-3; the 2080 Ti has no bf16) or bfloat16")
    ap.add_argument("--tokenizer-mode", default="auto", help="mistral: load Mistral's own format (tekken, consolidated)")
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
    extra = {"gdn_prefill_backend": a.gdn_prefill_backend} if a.gdn_prefill_backend else {}
    if a.max_num_seqs:
        extra["max_num_seqs"] = a.max_num_seqs
    if a.tokenizer_mode == "mistral":
        extra.update(tokenizer_mode="mistral", config_format="mistral", load_format="mistral")
    llm = LLM(model=a.model, tensor_parallel_size=a.tp, dtype=a.dtype, max_model_len=a.max_model_len,
              gpu_memory_utilization=a.gpu_mem_util, enforce_eager=not a.cuda_graphs, enable_prefix_caching=True, seed=0,
              limit_mm_per_prompt={"image": 0, "video": 0}, **extra)
    load_s = time.time() - t0
    import torch
    gpu_name = torch.cuda.get_device_name(0)
    rounds = prompts.REPAIR_ROUNDS if a.repair_rounds is None else a.repair_rounds
    sys.path.insert(0, str(ROOT / "phase4"))
    from engine_client import Engine
    from harness import Template
    eng = Engine()
    gen_s = 0.0
    for j in jobs:
        j["attempts"], j["valid_round"], j["conv"] = [], None, j["messages"]
    todo = jobs
    for rnd in range(rounds + 1):
        if not todo:
            break
        sps = [SamplingParams(temperature=a.temperature, top_p=a.top_p, max_tokens=a.max_tokens,
                              seed=j["seed"] + 1_000_000 * rnd) for j in todo]
        t0 = time.time()
        outs = llm.chat([j["conv"] for j in todo], sps, chat_template_kwargs={"enable_thinking": False}, use_tqdm=False)
        gen_s += time.time() - t0
        nxt = []
        for j, o in zip(todo, outs):
            c = o.outputs[0]
            pol = prompts.extract(c.text)
            ok, errs = False, []
            if pol:
                tpl = Template.of(j["req"])
                ok, errs = eng.validate(pol, tpl.schema, tpl.event_schema)
            j["attempts"].append({"round": rnd, "text": c.text, "finish_reason": c.finish_reason,
                                  "prompt_tokens": len(o.prompt_token_ids), "output_tokens": len(c.token_ids),
                                  "has_policy": pol is not None, "valid": ok, "errors": errs[:5]})
            if ok:
                j["valid_round"] = rnd
            elif rnd < rounds:
                j["conv"] = prompts.repair_messages(j["messages"], c.text, pol, errs)
                nxt.append(j)
        print(f"round {rnd}: {len(todo)} generated, {sum(j['valid_round'] == rnd for j in todo)} valid", flush=True)
        todo = nxt
    eng.close()
    with open(a.out, "w", encoding="utf-8") as f:
        for j in jobs:
            last = j["attempts"][-1]
            f.write(json.dumps({"model": a.name, "model_dir": a.model, "vllm": vllm.__version__, "gpu": gpu_name, "tp": a.tp,
                                "cuda_graphs": a.cuda_graphs, "gpu_mem_util": a.gpu_mem_util, "gdn_prefill_backend": a.gdn_prefill_backend, "max_num_seqs": a.max_num_seqs,
                                "dtype": a.dtype, "tokenizer_mode": a.tokenizer_mode, "req": j["req"],
                                "template": j["template"], "sample": j["sample"], "seed": j["seed"],
                                "prompt_sha256": j["prompt_sha256"], "prompt_tokens": j["attempts"][0]["prompt_tokens"],
                                "temperature": a.temperature, "top_p": a.top_p, "max_tokens": a.max_tokens,
                                "repair_rounds": rounds, "valid_round": j["valid_round"],
                                "finish_reason": last["finish_reason"], "output_tokens": last["output_tokens"],
                                "text": last["text"], "attempts": j["attempts"]}) + "\n")
    print(f"{len(jobs)} generations with {a.name}: load {load_s:.0f}s, generate {gen_s:.0f}s -> {a.out}", flush=True)


if __name__ == "__main__":
    main()
