# Smoke test 2: settled-plus-current refund budget

**Policy and schema:** copied unchanged from the official Dogwood example
`dogwood-docs/examples/refund_budget_settled_plus_current` at v1.2.0 (EXPERIMENTAL,
needs `--features experimental-arithmetic`).

**English rule (from the example's own comment):** permit a Refund only when the amounts
already paid out in the window, plus the amount requested now, stay at or under 100.

**Question:** the official trace never has two refunds in flight at once. Does the idiom
under-count *other* allowed refunds that have not settled yet?

**Scenario:** one principal, two refund calls issued back to back (parallel tool calls),
r1 = 60 then r2 = 50, before either response arrives.
