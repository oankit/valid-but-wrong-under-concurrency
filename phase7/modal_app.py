"""Phase 7 generation on Modal (one cloud GPU), for when DeepGPU3 has no free GPUs.

Runs the same phase7/generate.py with the same vLLM version, prompts and engine binary.
Scoring (score.py) stays on DeepGPU3 (CPU only).

  python -m modal run phase7/modal_app.py::download --model qwen3.5-27b-gptq-int4
  python -m modal run phase7/modal_app.py::gen --model qwen3.5-27b-gptq-int4 \
      --reqs R06,R12,R15,T01,T03 --out phase7/gen/pilot3-qwen3.5-27b-modal.jsonl [--extra "--cuda-graphs"]

Models: phase7/models.json pins the Hugging Face repo, the revision and every file's hash
(LFS sha256 or git blob sha1), copied from the DeepGPU3 downloads. `download` checks every file
against it, so both machines use the same bytes.
Engine: the dw-serve binary (sha256 below) is read from DW_SERVE_LOCAL (a local copy of
/home/oankit/ece750/bin/dw-serve) and checked before it is added to the image.
"""
from __future__ import annotations

import hashlib
import json
import os
import shlex
from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parents[1]
MODELS = json.loads((ROOT / "phase7" / "models.json").read_text(encoding="utf-8")) if modal.is_local() else {}
DW_SHA256 = "11662349e60ca400670d3307a1f6e48ddd10b72f25603b95baa13d3c10035d39"
GEN_TIMEOUT = 2 * 3600  # hard cap per call (cost guard)

app = modal.App("ece750-phase7")
vol = modal.Volume.from_name("ece750-models", create_if_missing=True)

dl_image = modal.Image.debian_slim(python_version="3.12").uv_pip_install("huggingface_hub==2.4.0")

_PY = ["**/__pycache__/**", "**/*.pyc"]
gen_image = modal.Image.debian_slim(python_version="3.12").uv_pip_install("vllm==0.34.0", "transformers==5.22.2")
if modal.is_local():
    dw = Path(os.environ.get("DW_SERVE_LOCAL", ""))
    if not dw.is_file() or hashlib.sha256(dw.read_bytes()).hexdigest() != DW_SHA256:
        raise SystemExit(f"set DW_SERVE_LOCAL to a dw-serve binary with sha256 {DW_SHA256}")
else:
    dw = None
if dw is not None:
    gen_image = gen_image.add_local_file(dw, "/opt/dw-serve")
gen_image = (gen_image
             .add_local_dir(ROOT / "phase1", "/proj/phase1", ignore=_PY)
             .add_local_dir(ROOT / "phase2", "/proj/phase2", ignore=_PY + ["_mp/**", "_diff/**", "labeling/**"])
             .add_local_dir(ROOT / "phase4", "/proj/phase4", ignore=_PY + ["engine/**"])
             .add_local_dir(ROOT / "phase7", "/proj/phase7", ignore=_PY + ["gen/**", "review/**"])
             .add_local_dir(ROOT / "phase8", "/proj/phase8", ignore=_PY + ["episodes/**", "results/**", "test/**"])
             .add_local_dir(ROOT / "external" / "dogwood" / "dogwood-docs", "/proj/external/dogwood/dogwood-docs"))


def _git_blob_sha1(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


@app.function(image=dl_image, volumes={"/models": vol}, cpu=4, memory=8192, timeout=3600)
def download_model(name: str, m: dict) -> list[str]:
    from huggingface_hub import snapshot_download
    d = Path("/models") / name
    snapshot_download(m["repo"], revision=m["revision"], local_dir=str(d), allow_patterns=list(m["files"]))
    report = []
    for f, want in sorted(m["files"].items()):
        h = hashlib.sha256() if len(want) == 64 else None
        if h is not None:
            with open(d / f, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 24), b""):
                    h.update(chunk)
            got = h.hexdigest()
        else:
            got = _git_blob_sha1((d / f).read_bytes())
        report.append(f"{'OK ' if got == want else 'BAD'} {f}")
    vol.commit()
    return report


def _generate(model: str, args: list[str]) -> dict:
    import shutil
    import subprocess
    shutil.copy("/opt/dw-serve", "/tmp/dw-serve")
    os.chmod("/tmp/dw-serve", 0o755)
    # FlashInfer JIT-compiles its sampler at start-up, and the image has no matching CUDA compiler;
    # use vLLM's PyTorch sampler instead (same sampling settings).
    env = dict(os.environ, DW_SERVE_BIN="/tmp/dw-serve", HF_HUB_OFFLINE="1", PYTHONUNBUFFERED="1",
               VLLM_USE_FLASHINFER_SAMPLER="0")
    cmd = ["python", "/proj/phase7/generate.py", "--model", f"/models/{model}", "--name", model,
           "--tp", "1", "--max-num-seqs", "256", "--out", "/tmp/out.jsonl", *args]
    print("+", shlex.join(cmd), flush=True)
    rc = subprocess.call(cmd, cwd="/proj", env=env)
    out = Path("/tmp/out.jsonl")
    return {"rc": rc, "jsonl": out.read_text(encoding="utf-8") if out.exists() else ""}


# One function per GPU type (this Modal client has no per-call GPU option); models.json says
# which GPU and which extra generate.py arguments each model uses.
@app.function(image=gen_image, gpu="H100", volumes={"/models": vol}, timeout=GEN_TIMEOUT, max_containers=1)
def generate(model: str, args: list[str]) -> dict:
    return _generate(model, args)


@app.function(image=gen_image, gpu="H200", volumes={"/models": vol}, timeout=GEN_TIMEOUT, max_containers=1)
def generate_h200(model: str, args: list[str]) -> dict:
    return _generate(model, args)


def _agents(model: str, args: list[str]) -> dict:
    import subprocess
    env = dict(os.environ, HF_HUB_OFFLINE="1", PYTHONUNBUFFERED="1", VLLM_USE_FLASHINFER_SAMPLER="0")
    cmd = ["python", "/proj/phase8/agent.py", "--model", f"/models/{model}", "--name", model,
           "--out", "/tmp/episodes.jsonl", *args]
    print("+", shlex.join(cmd), flush=True)
    rc = subprocess.call(cmd, cwd="/proj", env=env)
    out = Path("/tmp/episodes.jsonl")
    return {"rc": rc, "jsonl": out.read_text(encoding="utf-8") if out.exists() else ""}


# Phase 8 agents (phase8/agent.py): same image, models and GPUs as Phase 7 generation.
@app.function(image=gen_image, gpu="H100", volumes={"/models": vol}, timeout=GEN_TIMEOUT, max_containers=1)
def agents(model: str, args: list[str]) -> dict:
    return _agents(model, args)


@app.function(image=gen_image, gpu="H200", volumes={"/models": vol}, timeout=GEN_TIMEOUT, max_containers=1)
def agents_h200(model: str, args: list[str]) -> dict:
    return _agents(model, args)


@app.local_entrypoint()
def agent(model: str, out: str, trials: int = 3, tasks: str = "", extra: str = ""):
    m = MODELS[model]
    args = ["--trials", str(trials), *(["--tasks", tasks] if tasks else []), *shlex.split(extra)]
    fn = {"H100": agents, "H200": agents_h200}[m.get("gpu", "H100")]
    print(f"{model} on {m.get('gpu', 'H100')}: {shlex.join(args)}")
    r = fn.remote(model, args)
    if r["jsonl"]:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(r["jsonl"], encoding="utf-8", newline="\n")
        print(f"wrote {out} ({len(r['jsonl'].splitlines())} episodes)")
    if r["rc"] != 0:
        raise SystemExit(f"agent.py exited {r['rc']}")


@app.local_entrypoint()
def download(model: str):
    for line in download_model.remote(model, MODELS[model]):
        print(line)


@app.local_entrypoint()
def gen(model: str, reqs: str, out: str, templates: str = "A,B,C", samples: int = 5, seed0: int = 0,
        extra: str = ""):
    m = MODELS[model]
    args = ["--reqs", reqs, "--templates", templates, "--samples", str(samples), "--seed0", str(seed0),
            *m.get("args", []), *shlex.split(extra)]
    fn = {"H100": generate, "H200": generate_h200}[m.get("gpu", "H100")]
    print(f"{model} on {m.get('gpu', 'H100')}: {shlex.join(args)}")
    r = fn.remote(model, args)
    if r["jsonl"]:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(r["jsonl"], encoding="utf-8")
        print(f"wrote {out} ({len(r['jsonl'].splitlines())} rows)")
    if r["rc"] != 0:
        raise SystemExit(f"generate.py exited {r['rc']}")
