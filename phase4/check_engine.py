"""Check dw-serve against the official CLI: every frozen Phase 1 bundle and every
official Dogwood example must give the same verdicts line by line."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from engine_client import Engine

ROOT = Path(__file__).resolve().parents[1]
VERD = re.compile(r"^@(\d+) \(time point \d+\): (ALLOW|DENY)")


def run(eng: Engine, policy: str, schema: str, es: str | None, trace: Path) -> list[str]:
    eng.load(policy, schema, es)
    out = []
    for line in trace.read_text(encoding="utf-8-sig").splitlines():
        if line.strip():
            v = eng.event(line)
            if v is not None:
                out.append(v)
    return out


def main() -> int:
    bad = n = 0
    with Engine() as eng:
        for b in sorted((ROOT / "phase1" / "bundles").iterdir()):
            run_cfg = json.loads((b / "run.json").read_text(encoding="utf-8-sig"))
            es_path = (b / next(iter(run_cfg["variants"].values()))).resolve()
            got = run(eng, (b / "policy.dw").read_text(encoding="utf-8"), (b / "schema.cedarschema").read_text(encoding="utf-8"),
                      es_path.read_text(encoding="utf-8"), b / "trace.log")
            n += 1
            if got != run_cfg["oracle"]:
                bad += 1
                print(f"DIFF bundle {b.name}: {got} vs {run_cfg['oracle']}")
        ex_root = ROOT / "external" / "dogwood" / "dogwood-docs" / "examples"
        for ex in sorted(p for p in ex_root.iterdir() if (p / "expected.out").exists()):
            if (ex / "providers.json").exists() or (ex / "macros.dw").exists():
                continue  # dw-serve loads no providers or custom macros
            es = next((ex / f for f in ("events.dwschema", "event.dwschema") if (ex / f).exists()), None)
            want = [m.group(2) for l in (ex / "expected.out").read_text(encoding="utf-8").splitlines()
                    if (m := VERD.match(l.strip()))]
            got = run(eng, (ex / "policy.dw").read_text(encoding="utf-8"), (ex / "schema.cedarschema").read_text(encoding="utf-8"),
                      es.read_text(encoding="utf-8") if es else None, ex / "trace.log")
            n += 1
            if got != want:
                bad += 1
                print(f"DIFF example {ex.name}: {got} vs {want}")
    print(f"dw-serve vs reference verdicts: {n - bad} / {n} agree")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
