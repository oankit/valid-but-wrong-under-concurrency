"""Phase 7 prompt templates. FROZEN 2026-11-29 (hashes in phase7/FREEZE.json); do not edit.

Every prompt has the same parts, in this order (the shared reference comes first so the
serving engine can reuse it across prompts):

  1. Language reference: the official Dogwood guide, chapter 4 "Temporal Expressions"
     (pinned v1.2.0), without its section "Writing temporal expressions that are accepted".
  2. Template-specific part:
       A "reference"  : nothing more
       B "examples"   : three official Dogwood example policies (unrelated domains; none is a
                        source of our real faults)
       C "guidance"   : the guide's own authoring section "Writing temporal expressions that
                        are accepted" (chapter 4, verbatim)
  3. The task: the English rule and its frozen readings (with the labeling kit's glossary),
     the Cedar schema, the event schema, and fixed facts about the environment.

Only official text and our frozen Phase 1 artefacts are used: the templates add no hints of
their own about concurrency or about how to write the rule.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "external" / "dogwood" / "dogwood-docs"
GUIDE4 = DOCS / "guide" / "04-temporal-expressions.md"
EXAMPLES = ["read_after_login_success", "access_not_revoked_since_grant", "alert_exactly_three_transfers"]
TEMPLATES = ["A", "B", "C"]
AUTHORING_HEADING = "## Writing temporal expressions that are accepted"

GLOSSARY = """\
- REQUEST: an agent asks to make a tool call. RESPONSE: the call completed. ERROR: the call was denied or failed (it had no effect).
- Counts: "attempt" = every REQUEST counts, even ones later denied; "outcome" = only completed calls (RESPONSE) count; "allowed" = requests that were not denied or failed (no ERROR), whether still in flight or completed; "denied" = ERROR events.
- In flight: a request with no RESPONSE or ERROR yet at the decision time.
- Sharing: "per agent" = only the deciding agent's own events count; "per session" = events of every agent in the same session count.
- Window: an event counts if it is at most that long before the decision (the edge is included). The request being decided counts itself where the rule counts requests."""

ENVIRONMENT = """\
- Each tool call is authorized when its REQUEST event arrives. An allowed call later produces exactly one RESPONSE event; a denied call produces exactly one ERROR event.
- Actions in the schema that the rule does not restrict are always allowed: your policy must permit them.
- Decisions use the event schema shown below."""


def _guide_parts() -> tuple[str, str]:
    text = GUIDE4.read_text(encoding="utf-8")
    start = text.index(AUTHORING_HEADING)
    end = text.index("\n## ", start + len(AUTHORING_HEADING))
    return text[:start] + text[end + 1:], text[start:end]


def _examples() -> str:
    out = []
    for e in EXAMPLES:
        out.append(f"### Example `{e}`\n```dogwood\n{(DOCS / 'examples' / e / 'policy.dw').read_text(encoding='utf-8').strip()}\n```")
    return "\n\n".join(out)


def _requirements() -> dict[str, dict]:
    reqs = {}
    for f in ("requirements.json", "requirements-tau.json"):
        d = json.loads((ROOT / "phase1" / f).read_text(encoding="utf-8"))
        for r in (d["requirements"] if isinstance(d, dict) else d):
            reqs[r["id"]] = r
    return reqs


def build(req_id: str, template: str) -> list[dict]:
    """Chat messages for one (requirement, template)."""
    import sys
    sys.path.insert(0, str(ROOT / "phase4"))
    from harness import Template
    r = _requirements()[req_id]
    tpl = Template.of(req_id)
    ref, authoring = _guide_parts()
    extra = {"A": "", "B": "## Example policies\n\n" + _examples(), "C": authoring}[template]
    rd = r["readings"]
    task = f"""## Task

Write a Dogwood policy that enforces the rule below.

**Rule ({req_id}): {r['title']}.** {r['rule']}

**Fixed interpretation of the rule:**
- counts: {rd['counts']}
- sharing: {rd['sharing']}
- key: {rd['key']}
- window: {rd['window']}
- boundary: {rd['boundary']}

Glossary:
{GLOSSARY}

**Environment:**
{ENVIRONMENT}

**Cedar schema:**
```cedarschema
{tpl.schema.strip()}
```

**Event schema:**
```dwschema
{(tpl.event_schema or '').strip()}
```

Reply with the complete policy (every permit or forbid statement needed) in a single ```dogwood code block, and nothing else."""
    parts = ["# Dogwood language reference (official guide, chapter 4)\n\n" + ref.strip()]
    if extra:
        parts.append(extra.strip())
    parts.append(task)
    return [{"role": "system", "content": "You write authorization policies in Dogwood, a temporal extension of the Cedar policy language."},
            {"role": "user", "content": "\n\n".join(parts)}]


def extract(text: str) -> str | None:
    """The policy from a reply: the last fenced code block (any language tag)."""
    blocks, i = [], 0
    while True:
        a = text.find("```", i)
        if a < 0:
            break
        nl = text.find("\n", a)
        b = text.find("```", nl + 1) if nl >= 0 else -1
        if nl < 0 or b < 0:
            break
        blocks.append(text[nl + 1:b])
        i = b + 3
    return blocks[-1].strip() if blocks else None


if __name__ == "__main__":
    import sys
    m = build(sys.argv[1] if len(sys.argv) > 1 else "R06", sys.argv[2] if len(sys.argv) > 2 else "A")
    print(m[1]["content"][-3500:])
    print(f"\n[{sum(len(x['content']) for x in m)} characters]")
