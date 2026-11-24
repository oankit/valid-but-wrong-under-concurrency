"""Phase 0: replay hand-written bundles and compare engine verdicts to the oracle.

Each bundle directory under phase0/bundles holds policy.dw, schema.cedarschema,
one or more trace*.log files, and run.json:

    {
      "oracle": [...],                      # verdicts for trace.log, per decision
      "controls": {"trace_seq.log": [...]}, # optional extra traces + oracles
      "variants": {"label": "path/to/event.dwschema" | null}
    }

The oracle is written from the English rule (see each bundle's README), never
from engine output.

Engines:
  cli        official `dogwood` CLI, v1.2.0 Docker image (dogwood-cli:v1.2.0)
  dogwood-py third-party PyO3 binding (dogwood-py 0.0.12), no experimental arithmetic
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

PHASE0 = Path(__file__).resolve().parent
BUNDLES = PHASE0 / "bundles"
ROOT = PHASE0  # mount root for the CLI container; set by --root
IMAGE = "dogwood-cli:v1.2.0"
VERDICT_RE = re.compile(r"^@(\d+) \(time point (\d+)\): (ALLOW|DENY|true|false)")
NORM = {"true": "ALLOW", "false": "DENY", "ALLOW": "ALLOW", "DENY": "DENY"}


def parse(text: str) -> list[tuple[int, str]]:
    out = []
    for line in text.splitlines():
        m = VERDICT_RE.match(line.strip())
        if m:
            out.append((int(m.group(1)), NORM[m.group(3)]))
    return out


def run_cli(bundle: Path, trace: str, event_schema: str | None) -> str:
    rel = bundle.relative_to(ROOT).as_posix()
    cmd = ["docker", "run", "--rm", "-v", f"{ROOT}:/work", "-w", f"/work/{rel}", IMAGE,
           "replay", "policy.dw", "--policy-schema", "schema.cedarschema", "--trace", trace]
    if event_schema:
        cmd += ["--event-schema", event_schema]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0 and not parse(p.stdout):
        raise RuntimeError((p.stderr or p.stdout).strip()[:1500])
    return p.stdout


def run_py(bundle: Path, trace: str, event_schema: str | None) -> str:
    from dogwood import native
    es = (bundle / event_schema).read_text(encoding="utf-8") if event_schema else None
    return native.replay((bundle / "policy.dw").read_text(encoding="utf-8"),
                         (bundle / "schema.cedarschema").read_text(encoding="utf-8"),
                         (bundle / trace).read_text(encoding="utf-8"), es)


ENGINES = {"cli": run_cli, "dogwood-py": run_py}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="cli", choices=sorted(ENGINES))
    ap.add_argument("--root", type=Path, default=PHASE0,
                    help="directory holding bundles/ (default: phase0)")
    ap.add_argument("bundles", nargs="*", help="bundle names (default: all)")
    args = ap.parse_args()
    global ROOT, BUNDLES
    ROOT = args.root.resolve()
    BUNDLES = ROOT / "bundles"
    run = ENGINES[args.engine]
    names = args.bundles or sorted(p.name for p in BUNDLES.iterdir() if (p / "run.json").exists())
    bad = 0
    for name in names:
        b = BUNDLES / name
        cfg = json.loads((b / "run.json").read_text(encoding="utf-8-sig"))
        cases = {"trace.log": cfg["oracle"], **cfg.get("controls", {})}
        for trace, oracle in cases.items():
            for label, es in cfg.get("variants", {"default (built-in)": None}).items():
                head = f"{name} | {trace} | {label}"
                try:
                    got = parse(run(b, trace, es))
                except Exception as e:  # noqa: BLE001
                    print(f"ERROR    {head}\n         {e}")
                    bad += 1
                    continue
                verdicts = [v for _, v in got]
                ok = verdicts == oracle
                bad += 0 if ok else 1
                marks = " ".join(
                    f"@{t}:{v}" + ("" if i < len(oracle) and v == oracle[i] else "(!)")
                    for i, (t, v) in enumerate(got))
                print(f"{'AGREE' if ok else 'DISAGREE':8} {head}\n         engine: {marks}\n         oracle: {' '.join(oracle)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
