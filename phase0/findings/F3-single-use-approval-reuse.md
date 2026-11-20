# F3. AWS's "one approval per trade" policy lets one approval cover two trades in flight

**Class:** approval reuse (`DROP_GUARD` family). **Needs overlap?** **Yes, concurrency-only.**
**Engine:** Dogwood v1.2.0. Reproduced on the official CLI, on `dogwood-py` 0.0.12, and on the Local Engine 1.1.2 with real concurrent threads.
**Validator:** `dogwood validate` passes with no warnings.

## Rule

From the AWS ML Blog post "Securing AI agents with temporal policies in Amazon Bedrock AgentCore" (6 Aug 2026), Policy 5: "Any trade exceeding $25,000 requires the advisor's explicit approval. Each approval is consumed by a single trade. A second large trade requires a fresh approval."
Safety invariant: the number of allowed large trades stays ≤ the number of approvals on every prefix.

## Policy

This is the post's Policy 5 with the AgentCore-only `eventResource: resource` binding removed. The temporal logic is unchanged:

```dogwood
permit (principal, action == Fin::Action::"execute_trade", resource)
when {
    context.input.cost < 25000 || temporal {
        !(Fin::Action::"execute_trade"::response{})
        since within 24h
        (Fin::Action::"approve_trade"::response{ input.status: "approved" })
    }
};
```

## Trace and verdicts

There is one advisor and one approval, then two $30,000 trades.

| Trace | Trade A | Trade B | Trade C | Large trades on one approval | Oracle |
|---|---|---|---|---|---|
| Concurrent: B sent while A is in flight | ALLOW | **ALLOW** | DENY | **2** | ALLOW, **DENY**, DENY |
| Sequential control: A settles before B | ALLOW | DENY | DENY | 1 | agrees |

**Local Engine, 200 runs with the two trade requests racing:** both are allowed in 200 of 200 runs, in both orders.

## Why

The approval counts as consumed only when an `execute_trade::response` appears after it. Trade A's response does not exist yet when trade B is decided. So the "not yet consumed" guard is still true for B. The post's own guidance says to wait for each response before the next request. The policy does not enforce that, and the post presents the policy as the enforcement.

## Significance

- This is a **first-party published policy**, offered by AWS as the way to make approvals single-use.
- AgentCore allows "no more than one concurrent authorization request per session". That serializes the *decisions*, but the gap between trade A's decision and trade A's response remains. This fault lives in that gap.
- Practitioner guidance asks for exactly this property: Replit's Agent Habitat says "each approval covers one instance of one action" and binds an approval to one action and idempotency key.
- A third-party write-up describes this case in prose only. This bundle is an independent, replayable reproduction.

**Files:** `phase0/bundles/smoke3_single_use_approval/`, `phase0/local-engine/`.
