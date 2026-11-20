# F1. A "shared" spending cap is enforced per agent under the default schema

**Class:** wrong sharing key (`PIN`). **Needs overlap?** No. It needs two principals, not concurrency.
**Engine:** Dogwood v1.2.0. Reproduced on the official CLI (`dogwood-cli:v1.2.0`), on `dogwood-py` 0.0.12, and on the Local Engine 1.1.2 with real concurrent threads.
**Validator:** `dogwood validate` passes with no warnings.

## Rule

"No more than $5,000 in transfers per hour, *shared across all agents in the session*."
Pre-registered reading: attempts count (request events), sliding 1h window, a transfer that would take the total above 5,000 is refused.

## Policy

The natural form, the same shape as the sum cap in the Dogwood launch post:

```dogwood
@id("allow_transfer")
permit (principal, action == Bank::Action::"Transfer", resource);

@id("shared_hourly_cap")
forbid (principal, action == Bank::Action::"Transfer", resource)
when temporal {
    sum_within(a, 1h, Bank::Action::"Transfer"::request{ input.amount: a }) > 5000
};
```

## Trace and verdicts

Agents `alice` and `bob` are in one session (`s1`), and each sends a $3,000 transfer.

| Event schema | alice $3,000 | bob $3,000 | Total allowed | Oracle |
|---|---|---|---|---|
| Default (built-in) | ALLOW | **ALLOW** | **$6,000** | ALLOW, DENY |
| `pinned.dwschema` | ALLOW | **ALLOW** | **$6,000** | ALLOW, DENY |
| `session-pinned.dwschema` | ALLOW | DENY | $3,000 | agrees |
| `unpinned.dwschema` | ALLOW | DENY | $3,000 | agrees |

**Control:** one agent sending both transfers gets ALLOW, DENY under every schema, so the cap itself works.

**Local Engine, 200 runs with the two requests racing:** with the default schema, both are allowed in 200 of 200 runs, in both orders. With `unpinned`, exactly one is allowed in every run, and which one depends on the race (alice first 46 times, bob first 154 times).

## Why

The default event schema pins every event kind to `callerPrincipal` (guide ch. 3; `pinned.dwschema`). Each temporal leaf therefore sees only the requesting principal's history, and bob's sum does not include alice's transfer. Nothing in the policy text shows this. The author must know the schema to know who shares the cap.

## Significance

- The policy is valid, short, and written the way the official docs write caps.
- The fault appears as soon as two agents share a deployment, which AWS's own Local Engine post names as a supported setting ("several agents share the engine").
- In AgentCore, history is per (identity, session), and AWS says caps pooled across sessions cannot be enforced (NL-authoring post). So an author who expects a shared cap gets a per-agent cap with no error.

**Files:** `phase0/bundles/smoke1_shared_cap/`, `phase0/bundles/smoke1_shared_cap_core/` (macro-free form, same verdicts), `phase0/local-engine/`.
