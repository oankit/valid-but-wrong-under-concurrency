"""Render phase1/requirements.json to phase1/requirements.md for review."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
doc = json.loads((HERE / "requirements.json").read_text(encoding="utf-8"))
reqs = doc["requirements"]

out: list[str] = []
w = out.append
w("# Phase 1 requirements (DRAFT, not frozen)\n")
w(f"_{doc['status']}_\n")
w("Source of truth: `requirements.json`. Reference policies: `policies/Rxx.dw`. Sequential sanity "
  "bundles: `bundles/Rxx/` and source variants `bundles/Rxx-src`, `bundles/R17-alt` (see `sanity-cli.txt`).\n")
w("**What the sanity check shows, and what it does not.** Every bundle agrees with its oracle on the official "
  "v1.2.0 CLI. That shows the reference policy and the written reading agree *on those sequential traces*. It does "
  "not show that the reading matches the source author's intent, and it says nothing about overlap. The independent "
  "oracle review (Phase 2) and concurrent generation (Phase 4) remain necessary.\n")

w("## Reading values\n")
w("| Reading | Value | Meaning |\n|---|---|---|")
for k, vals in doc["reading_values"].items():
    if isinstance(vals, dict):
        for v, m in vals.items():
            w(f"| {k} | `{v}` | {m} |")
    else:
        w(f"| {k} | | {vals} |")
w("")
h = doc["assumptions"]["H-ERR"]
w(f"### Assumption H-ERR\n\n**Status:** {h['status']}\n")
w("**Contract:**\n" + "\n".join(f"- {c}" for c in h["contract"]) + "\n")
w("**Limits:**\n" + "\n".join(f"- {c}" for c in h["limits"]) + "\n")
w("**Phase 4 fault-injection tests:** " + ", ".join(h["phase4_tests"]) + ".\n")

fams: dict[str, int] = {}
for r in reqs:
    fams[r["family"]] = fams.get(r["family"], 0) + 1
w("## Coverage\n")
w("| Family | Count |\n|---|---|")
for f, n in fams.items():
    w(f"| {f} | {n} |")
w(f"| **total** | **{len(reqs)}** |\n")

groups: dict[str, list[str]] = {}
for r in reqs:
    groups.setdefault(r["rule_group"], []).append(r["id"])
shared = {g: ids for g, ids in groups.items() if len(ids) > 1}
w(f"Rule groups: {len(groups)} underlying rules for {len(reqs)} requirements. Requirements in one group are "
  "controlled variants of one rule, not independent samples; cluster by group in the analysis. "
  + ("Shared groups: " + "; ".join(f"{g} = {', '.join(ids)}" for g, ids in shared.items()) + "." if shared else "") + "\n")

if doc.get("provenance_note"):
    w(f"**Provenance.** {doc['provenance_note']}\n")
w("## Summary\n")
w("| ID | Provenance | Group | Family | Title | Counts | Sharing | Key | Window | Expressible | Variant |")
w("|---|---|---|---|---|---|---|---|---|---|---|")
for r in reqs:
    rd = r["readings"]
    var = r.get("source_variant", {}).get("id", "")
    w(f"| {r['id']} | {r.get('provenance', '')} | {r['rule_group']} | {r['family']} | {r['title']} | {rd['counts']} | {rd['sharing']} | {rd['key']} | {rd['window']} | {r['expressible']} | {var} |")
w("")

w("## Requirements\n")
for r in reqs:
    rd = r["readings"]
    s = r["source"]
    w(f"### {r['id']}. {r['title']}\n")
    w(f"> {r['rule']}\n")
    w(f"- **Family:** {r['family']}. **Domain:** {r['domain']}.")
    w(f"- **Source:** {s['name']}, \"{s['locator']}\". <{s['url']}>")
    w(f"- **Readings (proposed):** counts = `{rd['counts']}`; sharing = `{rd['sharing']}`; key = {rd['key']}; "
      f"window = {rd['window']}; boundary: {rd['boundary']}.")
    if r["alternatives"]:
        w("- **Other defensible readings:** " + "; ".join(r["alternatives"]))
    if r.get("source_variant"):
        sv = r["source_variant"]
        w(f"- **Source variant kept as its own case:** `{sv['id']}`: {sv['reading']} (`{sv['bundle']}`).")
    if r.get("assumption"):
        w(f"- **Assumption:** {r['assumption']}")
    w(f"- **Overlap:** {r['concurrency']}")
    w(f"- **Expressible in Dogwood:** {r['expressible']}.")
    for kf in r.get("known_faults", []):
        w(f"- **Known fault in the source:** {kf}")
    if r.get("note"):
        w(f"- **Note:** {r['note']}")
    w(f"- **Rule group:** {r['rule_group']}.")
    w("")

(HERE / "requirements.md").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
print(f"rendered {len(reqs)} requirements")

# --- tau-bench stratum ---------------------------------------------------------------
tdoc = json.loads((HERE / "requirements-tau.json").read_text(encoding="utf-8"))
treqs = tdoc["requirements"]
o: list[str] = []
w = o.append
w("# Phase 1b requirements: tau-bench stratum (DRAFT, not frozen)\n")
w(f"_{tdoc['status']}_\n")
w("Source of truth: `requirements-tau.json`. Policies: `policies/Txx.dw`. Bundles: `bundles/Txx/` "
  "(all agree with the oracle on the official v1.2.0 CLI; see `sanity-tau-cli.txt`). As with the core set, "
  "agreement on sequential traces shows consistency between policy and reading, not fidelity to the source's intent.\n")
w("## Sources\n")
for name, s in tdoc["sources"].items():
    if isinstance(s, dict):
        w(f"- **{name}** <{s['repo']}> at `{s['commit']}`: " + ", ".join(f"`{f}`" for f in s["files"]))
    else:
        w(f"- {name}: {s}")
w("\n## Provenance categories (results are reported separately by category)\n")
w("| Category | Meaning |\n|---|---|")
for k, v in tdoc["provenance_values"].items():
    w(f"| {k} | {v} |")
w("\n## Assumptions\n")
for k, v in tdoc["assumptions"].items():
    w(f"- **{k}.** {v}")
w("\n## Adapter fields (original vs synthetic)\n")
w("| Field | Kind | How it is produced |\n|---|---|---|")
for a in tdoc["adapters"]:
    w(f"| {a['field']} | {a['kind']} | {a['how']} |")
w("\n## Coverage\n")
base = [r for r in treqs if not r.get("variant_of")]
tp: dict[str, int] = {}
for r in treqs:
    tp[r["provenance"]] = tp.get(r["provenance"], 0) + 1
td: dict[str, int] = {}
for r in base:
    td[r["domain"]] = td.get(r["domain"], 0) + 1
w(f"{len(base)} base requirements ({', '.join(f'{d} {n}' for d, n in td.items())}) and "
  f"{len(treqs) - len(base)} variants. By provenance: " + ", ".join(f"{k} {n}" for k, n in tp.items()) + ".\n")
w("## Summary\n")
w("| ID | Provenance | Variant of | Domain | Family | Title | Counts | Sharing | Key | Window |")
w("|---|---|---|---|---|---|---|---|---|---|")
for r in treqs:
    rd = r["readings"]
    w(f"| {r['id']} | {r['provenance']} | {r.get('variant_of', '')} | {r['domain']} | {r['family']} | {r['title']} | {rd['counts']} | {rd['sharing']} | {rd['key']} | {rd['window']} |")
w("\n## Rules left out, and why\n")
w("| Rule | Why |\n|---|---|")
for e in tdoc["excluded"]:
    w(f"| {e['rule']} | {e['why']} |")
w("\n## Requirements\n")
for r in treqs:
    rd = r["readings"]
    w(f"### {r['id']}. {r['title']}\n")
    w(f"> {r['rule']}\n")
    w(f"- **Provenance:** {r['provenance']}" + (f" (variant of {r['variant_of']})" if r.get("variant_of") else "") + ".")
    w(f"- **Family:** {r['family']}. **Domain:** {r['domain']}. **Rule group:** {r['rule_group']}.")
    w(f"- **Source:** {r['source']['name']}, \"{r['source']['locator']}\".")
    w(f"- **Readings (proposed):** counts = `{rd['counts']}`; sharing = `{rd['sharing']}`; key = {rd['key']}; "
      f"window = {rd['window']}; boundary: {rd['boundary']}.")
    if r["alternatives"]:
        w("- **Other defensible readings:** " + "; ".join(r["alternatives"]))
    if r.get("event_schema"):
        w(f"- **Event schema:** `{r['event_schema']}`.")
    w(f"- **Overlap:** {r['concurrency']}")
    w(f"- **Expressible in Dogwood:** {r['expressible']}.")
    if r.get("note"):
        w(f"- **Note:** {r['note']}")
    w("")
(HERE / "requirements-tau.md").write_text("\n".join(o) + "\n", encoding="utf-8", newline="\n")
print(f"rendered {len(treqs)} tau requirements")
