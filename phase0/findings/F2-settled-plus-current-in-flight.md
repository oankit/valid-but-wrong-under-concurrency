# F2. Dogwood's own "settled plus current" budget overspends when two refunds are in flight

**Class:** in-flight under-counting (`REQ↔RESP`). **Needs overlap?** **Yes, concurrency-only.**
**Engine:** Dogwood v1.2.0 with `experimental-arithmetic`. Reproduced on the official CLI and on the Local Engine 1.1.2 with real concurrent threads. (`dogwood-py` 0.0.12 cannot parse it because it is built without the feature.)
**Validator:** `dogwood validate` passes. Its only warning is that arithmetic is experimental.

## Rule

From the example's own comment: permit a refund only when the amounts already paid out in the window, plus the amount requested now, stay at or under 100.
Safety invariant: the total of allowed refunds stays ≤ 100 on every prefix.

## Policy

This is the official example `dogwood-docs/examples/refund_budget_settled_plus_current` at v1.2.0, unchanged:

```dogwood
@id("refund_budget_settled_plus_current")
permit (principal, action == Drupe::Action::"Refund", resource)
when temporal {
    (sum a for (a: Long), (t: Timepoint). where (
        formerly within 24h (Drupe::Action::"Refund"::response{ output.amount: a } && tp(t))
    )) + context.input.amount <= 100
};
```

The example counts responses so that "a denied or failed refund does not consume budget". That is a correct and deliberate choice for *sequential* calls.

## Trace and verdicts

One principal sends two refunds back to back (parallel tool calls) before either one returns.

| Trace | r1 = 60 | r2 = 50 | r3 = 10 | Paid out | Oracle |
|---|---|---|---|---|---|
| Concurrent: r1, r2 sent, then both responses | ALLOW | **ALLOW** | DENY | **110 > 100** | ALLOW, **DENY**, DENY |
| Sequential control: r1 settles before r2 | ALLOW | DENY | ALLOW | 70 | agrees |

**Local Engine, 200 runs with the two requests racing:** both are allowed in 200 of 200 runs, in both orders.

## Why

When r2 is decided, r1 is allowed but has no response yet. The sum covers only settled `response` events, and `context.input.amount` adds only the current request. So an allowed refund that is still in flight is counted by neither term. Dogwood guide ch. 4 says it directly: authorization "does not make the whole invocation atomic".

## Significance

- This is a **first-party idiom**: Dogwood's documentation presents it as the accurate way to write a budget.
- It sits exactly between the two failure modes the docs already discuss. Counting requests makes denials consume budget (Dogwood issue #15, "by design"). Counting responses misses calls in flight (launch post). "Settled plus current" fixes the first and still has the second.
- Open question for Phase 1: can any Dogwood policy express "settled + in flight + current ≤ cap"? One candidate counts allowed requests that have no matching response by `requestId`. If none exists, that is an expressibility finding.

**Files:** `phase0/bundles/smoke2_settled_plus_current/`, `phase0/local-engine/`.
