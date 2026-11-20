"""Phase 0 harness conformance check.

Replays every official Dogwood example that ships a trace.log + expected.out
through an engine adapter and compares verdict lines exactly.

The expected.out files are Dogwood's own `dogwood replay` output, so this
checks the harness/adapter, not policy correctness.

Usage: python phase0/conformance.py [--engine dogwood-py] [--examples DIR]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXAMPLES = ROOT / "external" / "dogwood" / "dogwood-docs" / "examples"

VERDICT_RE = re.compile(r"^@(\d+) \(time point (\d+)\): (ALLOW|DENY|true|false)")
NORMALIZE = {"true": "ALLOW", "false": "DENY", "ALLOW": "ALLOW", "DENY": "DENY"}


def verdicts(text: str) -> list[tuple[str, str]]:
    """Extract (timestamp, verdict) pairs; ignore rule annotations.

    Time-point numbering is deliberately not compared: the v1.2.0 CLI numbers
    decisions only, while dogwood-py 0.0.12 numbers every event.
    """
    out = []
    for line in text.splitlines():
        m = VERDICT_RE.match(line.strip())
        if m:
            out.append((m.group(1), NORMALIZE[m.group(3)]))
    return out


def replay_dogwood_py(ex: Path) -> str:
    from dogwood import native

    policy = (ex / "policy.dw").read_text(encoding="utf-8")
    macros = ex / "macros.dw"
    if macros.exists():
        policy = macros.read_text(encoding="utf-8") + "\n" + policy
    schema = (ex / "schema.cedarschema").read_text(encoding="utf-8")
    event_schema = None
    for name in ("events.dwschema", "event.dwschema"):
        if (ex / name).exists():
            event_schema = (ex / name).read_text(encoding="utf-8")
    trace = (ex / "trace.log").read_text(encoding="utf-8")
    return native.replay(policy, schema, trace, event_schema)


def replay_cli(ex: Path) -> str:
    """Official CLI, pinned Docker image built by phase0/Dockerfile.dogwood."""
    import subprocess

    cmd = ["docker", "run", "--rm", "-v", f"{ex}:/work", "-w", "/work", "dogwood-cli:v1.2.0",
           "replay", "policy.dw", "--policy-schema", "schema.cedarschema", "--trace", "trace.log"]
    for flag, name in (("--macros", "macros.dw"), ("--providers", "providers.json"),
                       ("--event-schema", "events.dwschema"), ("--event-schema", "event.dwschema")):
        if (ex / name).exists():
            cmd += [flag, name]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0 and not verdicts(p.stdout):
        raise RuntimeError((p.stderr or p.stdout).strip())
    return p.stdout


ENGINES = {"dogwood-py": replay_dogwood_py, "cli": replay_cli}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="dogwood-py", choices=sorted(ENGINES))
    ap.add_argument("--examples", type=Path, default=DEFAULT_EXAMPLES)
    ap.add_argument("--json", type=Path, help="write per-example results here")
    args = ap.parse_args()

    run = ENGINES[args.engine]
    results = []
    for ex in sorted(p for p in args.examples.iterdir() if p.is_dir()):
        if not ((ex / "trace.log").exists() and (ex / "expected.out").exists()):
            continue
        rec = {"example": ex.name,
               "experimental": (ex / "requires-experimental-arithmetic").exists(),
               "providers": (ex / "providers.json").exists()}
        expected = verdicts((ex / "expected.out").read_text(encoding="utf-8"))
        try:
            got = verdicts(run(ex))
            rec["status"] = "PASS" if got == expected else "MISMATCH"
            if got != expected:
                rec["expected"], rec["got"] = expected, got
        except Exception as e:  # noqa: BLE001 - report every adapter failure
            rec["status"] = "ERROR"
            rec["error"] = f"{type(e).__name__}: {str(e).splitlines()[0][:200] if str(e) else ''}"
        results.append(rec)

    counts: dict[str, int] = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print(f"engine={args.engine} examples={len(results)} " +
          " ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    for r in results:
        if r["status"] != "PASS":
            tags = ",".join(t for t in ("experimental", "providers") if r[t])
            detail = r.get("error") or f"expected {r['expected']} got {r['got']}"
            print(f"  {r['status']:8} {r['example']} [{tags}] {detail}")
    if args.json:
        args.json.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return 0 if counts.get("PASS", 0) == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
