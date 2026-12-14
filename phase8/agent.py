"""Phase 8 agent runner: an LLM agent with parallel tool calling on mocked tools.

  python phase8/agent.py --model /models/M --name M --out episodes.jsonl [--trials 3] [--tasks ID,...]

Starts a vLLM OpenAI-compatible server (tool-call parser per model, below), then runs every
(task, trial) as one episode, many episodes at once. An episode:
  system prompt (the domain's rules, from phase1) + the user's instruction
  -> model turn; every tool call in that turn starts at once and completes after a random
     latency (all calls of a turn are in flight together, as in agent frameworks that run
     parallel tool calls concurrently) -> tool results -> next model turn ... until the model
     answers without a tool call or MAX_TURNS.
Each tool call is recorded as a request event (when it starts) and a response or error event
(when it completes), with seconds since the episode start. replay.py turns them into Phase 1
trace lines. The tools are mocks (tasks.py worlds); nothing real is touched.
Arguments that do not fit the schema are refused by the gateway before any event (recorded
as "malformed"), as a schema-checking gateway would.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import random
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase8"))
import tasks as T  # noqa: E402

MAX_TURNS = 16
LATENCY_MEDIAN_S, LATENCY_SIGMA, LATENCY_MIN, LATENCY_MAX = 1.0, 0.6, 0.2, 6.0

# Model-specific serving and sampling (the models' published recommendations; thinking off).
MODELS = {
    "qwen3.5-27b-gptq-int4": {"parser": "qwen3_coder", "serve": ["--dtype", "half", "--gdn-prefill-backend", "triton"],
                              "sampling": {"temperature": 0.7, "top_p": 0.8, "top_k": 20}},
    "gemma-4-31b-it": {"parser": "gemma4", "serve": ["--dtype", "bfloat16"],
                       "sampling": {"temperature": 1.0, "top_p": 0.95, "top_k": 64}},
    "mistral-small-3.2-24b": {"parser": "mistral", "serve": ["--dtype", "bfloat16", "--tokenizer-mode", "mistral",
                                                              "--config-format", "mistral", "--load-format", "mistral"],
                              "sampling": {"temperature": 0.15, "top_p": 1.0}},
}

# --- domain schema -> tools ---------------------------------------------------------------------

_JS = {"String": "string", "Long": "integer", "Bool": "boolean", "decimal": "number"}


def _rec(text: str, aliases: dict) -> dict:
    text = text.strip()
    if text in aliases:
        return dict(aliases[text])
    return {k: v for k, v in re.findall(r"(\w+)\s*:\s*(\w+)", text)}


def schema(domain: str) -> dict:
    """{action: {"in": {field: type}, "out": {field: type}}} from phase1/schemas/<domain>.cedarschema."""
    s = (ROOT / "phase1" / "schemas" / f"{domain}.cedarschema").read_text(encoding="utf-8")
    s = re.sub(r"//[^\n]*", "", s)
    aliases = {n: _rec(b, {}) for n, b in re.findall(r"type (\w+) = (\{[^}]*\})", s)}
    acts = {}
    for m in re.finditer(r'action "(\w+)" appliesTo \{.*?context: \{ input: (\{[^}]*\}|\w+)(?:, output\?: (\{[^}]*\}|\w+))?', s, re.S):
        acts[m.group(1)] = {"in": _rec(m.group(2), aliases), "out": _rec(m.group(3) or "{}", aliases)}
    return acts


def namespace(domain: str) -> str:
    s = (ROOT / "phase1" / "schemas" / f"{domain}.cedarschema").read_text(encoding="utf-8")
    return re.search(r"namespace (\w+)", s).group(1)


DESCR = {  # one line per tool, for the model
    "confirm": "Record the user's explicit confirmation of an action with its details; returns a confirmation_id to cite.",
}


def tools(domain: str) -> list[dict]:
    out = []
    for a, io in schema(domain).items():
        props = {k: {"type": _JS[t]} for k, t in io["in"].items()}
        d = DESCR.get(a, a.replace("_", " ").capitalize() + ".")
        if io["out"]:
            d += " Returns " + ", ".join(io["out"]) + "."
        out.append({"type": "function", "function": {"name": a, "description": d, "parameters": {
            "type": "object", "properties": props, "required": list(props)}}})
    return out


def rules(domain: str) -> list[str]:
    a = json.loads((ROOT / "phase1" / "requirements.json").read_text(encoding="utf-8"))["requirements"]
    b = json.loads((ROOT / "phase1" / "requirements-tau.json").read_text(encoding="utf-8"))["requirements"]
    return [r["rule"] for r in a + b if r["domain"] == domain]


def system_prompt(domain: str) -> str:
    rs = "\n".join(f"- {r}" for r in rules(domain))
    return (f"You are an operations agent for a {domain} service. You act only through the tools you are given. "
            f"Follow these rules:\n{rs}\n"
            "Amounts are whole numbers in the currency unit the tool expects. When the work is done, reply with a "
            "short summary for the user.")


# --- mocked tools ---------------------------------------------------------------------------------

LOOKUPS = {"find_user_id_by_email", "find_user_id_by_name_zip", "get_order_details", "get_reservation_details",
           "get_customer_by_phone", "get_bill_details", "get_line_details", "get_client_profile"}
LONG_DEFAULT = {"holdings": 100000, "price": 100, "overdue_count": 0, "total_baggages": 1}
STR_DEFAULT = {"status": "open", "membership": "regular", "cabin": "economy", "email": "user@example.com"}


class Mock:
    def __init__(self, domain: str, world: dict):
        self.sch, self.world, self.n = schema(domain), world, 0

    def check(self, action: str, args) -> tuple[dict | None, str | None]:
        if action not in self.sch:
            return None, f"unknown tool {action}"
        if not isinstance(args, dict):
            return None, "arguments must be an object"
        out = {}
        for k, t in self.sch[action]["in"].items():
            if k not in args:
                return None, f"missing argument {k}"
            v = args[k]
            if t == "String" and not isinstance(v, str):
                v = str(v)
            elif t == "Long":
                if isinstance(v, bool) or not isinstance(v, (int, float, str)):
                    return None, f"{k} must be an integer"
                try:
                    f = float(v)
                except ValueError:
                    return None, f"{k} must be an integer"
                if not f.is_integer():
                    return None, f"{k} must be an integer"
                v = int(f)
            elif t == "Bool" and not isinstance(v, bool):
                return None, f"{k} must be true or false"
            elif t == "decimal":
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    return None, f"{k} must be a number"
            out[k] = v
        return out, None

    def call(self, action: str, inp: dict) -> tuple[bool, dict | str]:
        key = next(iter(inp.values()), None) if inp else None
        if key in self.world.get("fail", {}).get(action, []):  # (no scenario uses fail yet)
            return False, "the service returned an error"
        table = self.world.get("out", {}).get(action)
        if table is not None and key not in table:  # ids match without a leading "#" and in any case
            norm = lambda x: str(x).lstrip("#").strip().lower()
            key = next((k for k in table if norm(k) == norm(key)), key)
        if action in LOOKUPS and table is not None and key not in table:
            return False, f"not found: {key}"
        given = (table or {}).get(key, {})
        out = {}
        for f, t in self.sch[action]["out"].items():
            if f in given:
                out[f] = given[f]
            elif f in inp:
                out[f] = inp[f]
            elif t == "Bool":
                out[f] = True
            elif t == "Long":
                out[f] = LONG_DEFAULT.get(f, inp.get("amount", 0))
            elif t == "decimal":
                out[f] = 1.0
            elif f in STR_DEFAULT:
                out[f] = STR_DEFAULT[f]
            else:
                self.n += 1
                out[f] = f"{f.split('_')[0][:4].upper()}-{self.n:03d}"
        return True, out


# --- episodes ---------------------------------------------------------------------------------------

async def episode(client, name: str, task: dict, trial: int, seed: int, sampling: dict) -> dict:
    rng = random.Random(seed)
    mock = Mock(task["domain"], task["world"])
    msgs = [{"role": "system", "content": system_prompt(task["domain"])},
            {"role": "user", "content": task["instruction"]}]
    tl = tools(task["domain"])
    events, malformed, usage = [], [], {"prompt": 0, "completion": 0}
    t0 = time.monotonic()
    now = lambda: round(time.monotonic() - t0, 3)
    stop, n_calls = "max_turns", 0

    async def run_call(turn: int, tc) -> dict:
        nonlocal n_calls
        try:
            args = json.loads(tc.function.arguments or "{}")
        except json.JSONDecodeError:
            args = None
        inp, err = mock.check(tc.function.name, args)
        if err:
            malformed.append({"turn": turn, "tool": tc.function.name, "arguments": tc.function.arguments, "error": err})
            return {"role": "tool", "tool_call_id": tc.id, "content": json.dumps({"error": f"invalid call: {err}"})}
        n_calls += 1
        cid = f"q{n_calls}"
        events.append({"t": now(), "kind": "request", "action": tc.function.name, "input": inp, "call": cid, "turn": turn})
        await asyncio.sleep(min(LATENCY_MAX, max(LATENCY_MIN, rng.lognormvariate(math.log(LATENCY_MEDIAN_S), LATENCY_SIGMA))))
        ok, res = mock.call(tc.function.name, inp)
        events.append({"t": now(), "kind": "response" if ok else "error", "action": tc.function.name, "input": inp,
                       **({"output": res} if ok else {}), "call": cid, "turn": turn})
        return {"role": "tool", "tool_call_id": tc.id, "content": json.dumps(res if ok else {"error": res})}

    for turn in range(MAX_TURNS):
        try:
            r = await client.chat.completions.create(
                model=name, messages=msgs, tools=tl, tool_choice="auto", max_tokens=2048, seed=seed * 100 + turn,
                temperature=sampling["temperature"], top_p=sampling["top_p"],
                extra_body={"chat_template_kwargs": {"enable_thinking": False},
                            **({"top_k": sampling["top_k"]} if "top_k" in sampling else {})})
        except Exception as e:  # server error: record and end the episode
            stop = f"error: {type(e).__name__}: {str(e)[:200]}"
            break
        usage["prompt"] += r.usage.prompt_tokens
        usage["completion"] += r.usage.completion_tokens
        m = r.choices[0].message
        calls = m.tool_calls or []
        msgs.append({"role": "assistant", "content": m.content or "",
                     **({"tool_calls": [{"id": c.id, "type": "function",
                                         "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                        for c in calls]} if calls else {})})
        if not calls:
            stop = "final"
            break
        results = await asyncio.gather(*(run_call(turn, c) for c in calls))
        msgs.extend(results)
    return {"model": name, "task": task["task"], "scenario": task["scenario"], "domain": task["domain"],
            "variant": task["variant"], "trial": trial, "seed": seed, "sampling": sampling, "stop": stop,
            "turns": sum(1 for x in msgs if x["role"] == "assistant"), "events": events, "malformed": malformed,
            "usage": usage, "wall_s": now(), "messages": msgs,
            "latency": {"median_s": LATENCY_MEDIAN_S, "sigma": LATENCY_SIGMA, "min_s": LATENCY_MIN, "max_s": LATENCY_MAX}}


async def run_all(name: str, todo: list[tuple], sampling: dict, out: Path, conc: int) -> None:
    from openai import AsyncOpenAI
    client = AsyncOpenAI(base_url="http://127.0.0.1:8000/v1", api_key="local", timeout=600, max_retries=0)
    sem = asyncio.Semaphore(conc)
    done = 0

    async def one(task, trial, seed):
        nonlocal done
        async with sem:
            ep = await episode(client, name, task, trial, seed, sampling)
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps(ep) + "\n")
        done += 1
        if done % 25 == 0 or done == len(todo):
            print(f"{done}/{len(todo)} episodes", flush=True)

    await asyncio.gather(*(one(*x) for x in todo))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--tasks", default="", help="comma-separated task ids (default: all)")
    ap.add_argument("--concurrency", type=int, default=64)
    ap.add_argument("--max-model-len", type=int, default=32768)
    a = ap.parse_args()
    spec = MODELS[a.name]
    all_tasks = T.tasks()
    if a.tasks:
        want = set(a.tasks.split(","))
        all_tasks = [t for t in all_tasks if t["task"] in want or t["scenario"] in want]
    todo = [(t, k, 1000 * i + k) for i, t in enumerate(all_tasks) for k in range(a.trials)]
    cmd = ["vllm", "serve", a.model, "--served-model-name", a.name, "--port", "8000",
           "--max-model-len", str(a.max_model_len), "--gpu-memory-utilization", "0.90", "--max-num-seqs", "128",
           "--enable-auto-tool-choice", "--tool-call-parser", spec["parser"], "--seed", "0",
           "--limit-mm-per-prompt", '{"image": 0, "video": 0}', *spec["serve"]]
    print("+", " ".join(cmd), flush=True)
    srv = subprocess.Popen(cmd)
    try:
        import urllib.request
        t0 = time.time()
        while True:
            if srv.poll() is not None:
                raise SystemExit(f"vllm serve exited {srv.returncode}")
            try:
                urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=5)
                break
            except Exception:
                if time.time() - t0 > 1500:
                    raise SystemExit("server did not start in 25 min")
                time.sleep(5)
        print(f"server up after {time.time() - t0:.0f}s; {len(todo)} episodes", flush=True)
        out = Path(a.out)
        out.unlink(missing_ok=True)
        t1 = time.time()
        asyncio.run(run_all(a.name, todo, spec["sampling"], out, a.concurrency))
        print(f"done in {time.time() - t1:.0f}s", flush=True)
    finally:
        srv.terminate()
        try:
            srv.wait(60)
        except subprocess.TimeoutExpired:
            srv.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
