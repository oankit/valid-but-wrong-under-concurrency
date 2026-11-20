# Smoke test 1: shared cap across agents

**English rule (pre-registered reading):** No more than $5,000 in transfers per hour,
*shared across all agents in the session*. Attempts count (request events), sliding
1h window, boundary: a transfer that would take the total above 5,000 is refused.

**Policy:** written the natural way, the same shape as the Dogwood launch post's sum cap
(`sum_within` over `Transfer::request`).

**Scenario:** two agents (`alice`, `bob`), one session `s1`, each sends a $3,000 transfer.
The rule intends the second one to be refused (3,000 + 3,000 > 5,000).

**Run under:** default pinned schema (`callerPrincipal`), `session-pinned`, `unpinned`.
