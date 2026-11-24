"""Phase 3: generate policy mutants from the frozen Phase 1 reference policies.

One mutant per (operator, location). Operators (research-plan.md §7a, Martin & Xie's
XACML operators adapted to temporal policies, and the faults found in Phases 0-1):

  REQ_RESP     ::request <-> ::response in a predicate
  BOUND        < <-> <=, > <-> >=
  WIN_M1/P1    a `within` window one second shorter / longer
  DROP_KEY     remove one `field: context.input.x` binding from a predicate
  DROP_FILTER  remove one literal filter (e.g. output.approved: true)
  DROP_GUARD   `!X since within W Y` -> `formerly within W Y`
  DROP_ERR     remove a `&& !(formerly within W (A::error{ requestId: r }))` conjunct
  POLARITY     `when temporal` <-> `unless temporal`
  EFFECT       permit <-> forbid on a statement with a condition
  CLAUSE_T     delete a temporal clause (it becomes true)
  CLAUSE_F     replace a temporal clause by `when { false }`
  PIN          the same policy under another event schema (pinned/session-pinned/unpinned)

Mutants that the official engine refuses to lower (invalid) are dropped: the study is
about validator-passing policies. Output: phase3/mutants/<req>/<mutant>.dw and
phase3/mutants/index.json.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "phase4"))
from engine_client import Engine, EngineError  # noqa: E402

P1 = ROOT / "phase1"
OUT = ROOT / "phase3" / "mutants"
UNIT = {"s": 1, "m": 60, "h": 3600, "d": 86400}
SCHEMAS = ["pinned", "session-pinned", "unpinned"]


@dataclass
class Mutant:
    id: str
    req: str
    op: str
    where: str          # line:col of the change, or the new event schema for PIN
    before: str
    after: str
    event_schema: str
    file: str


def body_start(src: str) -> int:
    """Offset after the comment header (mutate only policy text)."""
    m = re.search(r"^(?!//).*\S", src, re.M)
    return m.start() if m else 0


def loc(src: str, i: int) -> str:
    line = src.count("\n", 0, i) + 1
    return f"{line}:{i - (src.rfind(chr(10), 0, i) + 1) + 1}"


def subs(src: str, pattern: str, repl) -> list[tuple[int, str, str, str]]:
    """Every single-site substitution of `pattern` in the policy body."""
    out, b = [], body_start(src)
    for m in re.finditer(pattern, src[b:]):
        s, e = b + m.start(), b + m.end()
        new = repl(m) if callable(repl) else m.expand(repl)
        if new != m.group(0):
            out.append((s, m.group(0), new, src[:s] + new + src[e:]))
    return out


def brace_block(src: str, open_at: int) -> int:
    """Index after the '}' matching the '{' at open_at."""
    depth = 0
    for i in range(open_at, len(src)):
        depth += {"{": 1, "}": -1}.get(src[i], 0)
        if depth == 0:
            return i + 1
    raise ValueError("unbalanced braces")


def mutants_of(src: str) -> list[tuple[str, int, str, str, str]]:
    out: list[tuple[str, int, str, str, str]] = []

    def add(op, sites):
        out.extend((op, s, before, after, text) for s, before, after, text in sites)

    add("REQ_RESP", subs(src, r"::(request|response)\b",
                         lambda m: "::response" if m.group(1) == "request" else "::request"))
    add("BOUND", subs(src, r"(?<![=!<>-])(<=|>=|<|>)(?![=>])",
                      lambda m: {"<=": "<", "<": "<=", ">=": ">", ">": ">="}[m.group(1)]))

    def win(delta):
        def f(m):
            sec = int(m.group(1)) * UNIT[m.group(2)] + delta
            return f"within {sec}s"
        return f
    add("WIN_M1", subs(src, r"within (\d+)([smhd])\b", win(-1)))
    add("WIN_P1", subs(src, r"within (\d+)([smhd])\b", win(+1)))

    # one binding inside a predicate's { ... }: `name: value` with its separating comma
    pair = r"(,\s*)?\b((?:input|output)\.\w+|requestId)\s*:\s*({val})(\s*,)?"
    for op, val in (("DROP_KEY", r"context\.input\.\w+"), ("DROP_FILTER", r'true|false|"[^"]*"')):
        def drop(m):
            lead, trail = m.group(1), m.group(4)
            return "," if lead and trail else ""
        add(op, subs(src, pair.format(val=val), drop))

    add("DROP_GUARD", subs(src, r"!\s*(\((?:[^()]|\([^()]*\))*\)|[A-Za-z]+::Action::\"\w+\"::\w+\{[^}]*\})\s*since within (\S+)",
                           r"formerly within \2"))
    add("DROP_ERR", subs(src, r"\s*&&\s*!\(formerly within \S+ \([A-Za-z]+::Action::\"\w+\"::error\{ requestId: \w+ \}\)\)", ""))
    add("POLARITY", subs(src, r"\b(when|unless)( temporal)", lambda m: ("unless" if m.group(1) == "when" else "when") + m.group(2)))

    # EFFECT and CLAUSE_* on statements that carry a condition
    b = body_start(src)
    for m in re.finditer(r"\b(permit|forbid)\s*\(", src[b:]):
        s = b + m.start()
        end = src.find(";", s)
        stmt = src[s:end]
        if "when" in stmt or "unless" in stmt:
            flip = "forbid" if m.group(1) == "permit" else "permit"
            out.append(("EFFECT", s, m.group(1), flip, src[:s] + flip + src[s + len(m.group(1)):]))
    for m in re.finditer(r"\b(when|unless) temporal\s*\{", src[b:]):
        s = b + m.start()
        e = brace_block(src, b + m.end() - 1)
        clause = src[s:e]
        out.append(("CLAUSE_T", s, clause, "", src[:s] + src[e:]))
        out.append(("CLAUSE_F", s, clause, "when { false }", src[:s] + "when { false }" + src[e:]))
    return out


def requirements() -> dict[str, str]:
    """id -> frozen event schema name, for every policy file."""
    out = {}
    for b in sorted((P1 / "bundles").iterdir()):
        run = json.loads((b / "run.json").read_text(encoding="utf-8-sig"))
        out[b.name] = next(iter(run["variants"]))
    return out


def main() -> int:
    reqs = requirements()
    OUT.mkdir(parents=True, exist_ok=True)
    index: list[Mutant] = []
    stats: dict[str, list[int]] = {}
    with Engine() as eng:
        def valid(policy: str, schema: str, es_name: str) -> bool:
            """Same check as `dogwood validate` (lower + type-check); lowering alone is too weak."""
            ok, _ = eng.validate(policy, schema, (P1 / "event-schemas" / f"{es_name}.dwschema").read_text(encoding="utf-8"))
            return ok

        for rid, es in reqs.items():
            src = (P1 / "policies" / f"{rid}.dw").read_text(encoding="utf-8")
            schema = (P1 / "bundles" / rid / "schema.cedarschema").read_text(encoding="utf-8")
            d = OUT / rid
            d.mkdir(parents=True, exist_ok=True)
            seen = {src}
            n = 0
            cands = [(op, s, bf, af, text, es) for op, s, bf, af, text in mutants_of(src)]
            base = es.replace("-30d", "")
            cands += [("PIN", 0, es, other, src, other) for other in SCHEMAS if other != base and not es.endswith("-30d")]
            for op, s, before, after, text, schema_name in cands:
                key = text + "|" + schema_name
                st = stats.setdefault(op, [0, 0])
                st[0] += 1
                if key in seen or not valid(text, schema, schema_name):
                    continue
                seen.add(key)
                st[1] += 1
                n += 1
                mid = f"{rid}__{op}_{n:02d}"
                (d / f"{mid}.dw").write_text(text, encoding="utf-8", newline="\n")
                index.append(Mutant(mid, rid, op, schema_name if op == "PIN" else loc(src, s),
                                    before.strip()[:200], after.strip()[:200], schema_name,
                                    f"phase3/mutants/{rid}/{mid}.dw"))
            print(f"{rid}: {n} valid mutants", flush=True)
    (OUT / "index.json").write_text(json.dumps([asdict(m) for m in index], indent=1), encoding="utf-8", newline="\n")
    print("\noperator: candidates -> valid")
    for op, (c, v) in sorted(stats.items()):
        print(f"  {op:12} {c:4} -> {v}")
    print(f"TOTAL valid mutants: {len(index)} over {len(reqs)} reference policies")
    return 0


if __name__ == "__main__":
    sys.exit(main())
