# Phase 1b requirements: tau-bench stratum (DRAFT, not frozen)

_FROZEN (step 1, 2026-11-23): English rules, readings, alternatives, source variants and provenance. Reference policies are frozen separately (step 2). Any later change is an amendment logged in phase1/FREEZE.md._

Source of truth: `requirements-tau.json`. Policies: `policies/Txx.dw`. Bundles: `bundles/Txx/` (all agree with the oracle on the official v1.2.0 CLI; see `sanity-tau-cli.txt`). As with the core set, agreement on sequential traces shows consistency between policy and reading, not fidelity to the source's intent.

## Sources

- **tau2-bench** <https://github.com/sierra-research/tau2-bench> at `c06b07dd7c4d4ec61ba6ff9bcdf0b15dd7ef36d4`: `data/tau2/domains/airline/policy.md`, `data/tau2/domains/retail/policy.md`, `data/tau2/domains/telecom/main_policy.md`, `src/tau2/domains/telecom/tools.py`, `src/tau2/domains/telecom/user_tools.py`
- **tau-bench** <https://github.com/sierra-research/tau-bench> at `59a200c6d575d595120f1cb70fea53cef0632f6b`: `tau_bench/envs/airline/wiki.md`, `tau_bench/envs/retail/wiki.md`
- local_copies: external/tau-sources/ (git-ignored)

## Provenance categories (results are reported separately by category)

| Category | Meaning |
|---|---|
| source-faithful | states the published rule as written; faults found against it count as faults in the original policy |
| restricted projection | the history-observable part of a published rule under stated limiting assumptions; results hold only under those assumptions |
| synthetic extension | a deliberately strengthened or added rule for concurrency, confirmation or sharing experiments; never counted as a fault in the original policy |
| static control | a published rule with no history dependence; kept as a negative control for the temporal generators |

## Assumptions

- **H-CONF.** Customer chat-to-event adapter (synthetic, trusted). The customer's explicit confirmation and a customer-provided user id are recorded as events by the Customer principal through a channel the agent cannot write to: `confirm{action, target, details}` returning a unique `confirmation_id`, and `provide_user_id{user_id}`. `details` is a fingerprint of the action details the customer saw. Event order is the order of the chat turns. The agent's presentation of the details is NOT modeled, so no result claims that the full confirmation procedure was verified.
- **H-ERR.** As in requirements.json: provisional. Unique request ids; one correlated success, failure or denial event per request; a failed operation is removed from an `allowed` count only if it had no unaccounted side effect.
- **conversation.** A conversation is one session: the sessionId is the explicit conversation id, and history resets at a conversation boundary (session-pinned schema). The 24h window is a bounded-history approximation of one conversation, not a tau-bench deadline.
- **single-caller.** tau2 tells the agent to make one tool call at a time, so one tau agent never overlaps with itself. Native tau2 scenarios get overlap only from dual control (agent and customer in telecom). Shared-session multi-agent scenarios are a synthetic extension and are reported separately in Phase 4.
- **independent-verdicts.** Some tau2 tools enforce part of a rule themselves (send_payment_request refuses a second waiting request). Phase 4 tests the policy verdict on its own, independent of downstream tool protection.

## Adapter fields (original vs synthetic)

| Field | Kind | How it is produced |
|---|---|---|
| Retail/Air confirm, provide_user_id | synthetic event | chat turn recorded by a trusted UI (H-CONF) |
| details, confirmation_id on update tools | synthetic annotation | the harness attaches the fingerprint and id of the confirmation the agent is acting on |
| Air send_certificate.reservation_id | synthetic annotation | the reservation the complaint concerns, from the conversation; tau2's tool takes only user_id and amount |
| Tel get_bill_details / get_line_details | adapter split | tau2's get_details_by_id(id) output, routed by id type; customer_id copied from the original output |
| Tel check_overdue_bills{overdue_count, complete} | derived | computed from get_bills_for_customer over ALL bills (not the default 12-bill limit); complete = true only if every bill was read |
| Tel make_payment{customer_id, bill_id, payment_request_id} | derived from environment | tau2's make_payment() takes no argument; the adapter reads the one waiting payment request from the environment |
| Tel refuel_data.gb_amount | original | tau2's float gb_amount as a Cedar decimal |
| Tel refuel_data.mb | derived | round(gb_amount * 1024), for the integer sum in T17-ext only |

## Coverage

17 base requirements (retail 6, airline 5, telecom 6) and 8 variants. By provenance: source-faithful 11, synthetic extension 8, restricted projection 5, static control 1.

## Summary

| ID | Provenance | Variant of | Domain | Family | Title | Counts | Sharing | Key | Window |
|---|---|---|---|---|---|---|---|---|---|
| T01 | source-faithful |  | retail | prerequisite | Authenticate the user before acting | outcome | per session | none (a successful lookup returns a user_id; same-user binding is T02) | 24h (conversation approximation) |
| T02 | source-faithful |  | retail | distinct-cap | Help only the first authenticated user | outcome | per session | user_id: the first authenticated user vs the action's user (input, or order owner from a lookup) | 24h (conversation approximation) |
| T03 | source-faithful |  | retail | prerequisite | Confirmation before each order update | outcome | per session | action + order_id + details | 24h (conversation approximation) |
| T03-ext | synthetic extension | T03 | retail | single-use | Strengthened: one confirmation authorizes one update | allowed | per session | confirmation_id (bound to action + order_id + details) | 24h (conversation approximation) |
| T04 | source-faithful |  | retail | count-cap | Exchange and each modify tool at most once per order | allowed | per session | order_id, per tool (exchange, modify address, modify payment, modify items; separate counters) | 24h (conversation approximation) |
| T05 | source-faithful |  | retail | freshness | A completed items modification locks the order | outcome | per session | order_id | 24h (conversation approximation) |
| T05-ext | synthetic extension | T05 | retail | freshness | Preventive: an allowed items modification locks the order | allowed | per session | order_id | 24h (conversation approximation) |
| T06 | restricted projection |  | retail | prerequisite | A status check showed the right status | outcome | per session | order_id | 24h (conversation approximation) |
| T07 | source-faithful |  | airline | prerequisite | Confirmation before each booking-database update | outcome | per session | action + target (reservation_id; user_id for a booking) + details (the proposed booking's fingerprint for a booking) | 24h (conversation approximation) |
| T07-ext | synthetic extension | T07 | airline | single-use | Strengthened: one confirmation per update, cancellation included | allowed | per session | confirmation_id (bound to action + target + details) | 24h (conversation approximation) |
| T08 | source-faithful |  | airline | prerequisite | Obtain the user id from the user before booking | outcome | per session | user_id (the provided id = the booking's user) | 24h (conversation approximation) |
| T08-ext | synthetic extension | T08 | airline | prerequisite | Stronger: look up the user's profile before booking | outcome | per session | user_id | 24h (conversation approximation) |
| T09 | restricted projection |  | airline | freshness | Cancel only within 24 hours of booking, or for business class | outcome | per session | reservation_id (booking output and lookup input) | 24h for the booking clause |
| T10 | restricted projection |  | airline | prerequisite | Confirm the facts about that reservation before compensating | outcome | per session | reservation_id (synthetic annotation on the certificate) + user_id | 24h (conversation approximation) |
| T11 | restricted projection |  | airline | other-monotonic | Checked bags can be added but not removed | outcome | per session | reservation_id | 24h (conversation approximation) |
| T12 | source-faithful |  | telecom | prerequisite | Identify the customer before technical support | outcome | per session | customer_id | 24h (conversation approximation) |
| T12-ext | synthetic extension | T12 | telecom | prerequisite | Broadened: identify the customer before any account action | outcome | per session | customer_id | 24h (conversation approximation) |
| T13 | source-faithful |  | telecom | prerequisite | A lookup showed the bill overdue before a payment request | outcome | per session | bill_id + customer_id | 24h (conversation approximation) |
| T14 | source-faithful |  | telecom | count-cap | At most one bill awaiting payment | outcome | per session | customer_id + bill_id | 24h (conversation approximation) |
| T14-ext | synthetic extension | T14 | telecom | count-cap | Preventive: at most one bill awaiting or being requested | allowed | per session | customer_id + bill_id | 24h (conversation approximation) |
| T15 | source-faithful |  | telecom | prerequisite | The customer pays only a request the agent sent | outcome | per session (the agent's request must be visible to the customer principal) | payment_request_id + customer_id + bill_id (derived by the adapter from the environment) | 24h (conversation approximation) |
| T16 | restricted projection |  | telecom | freshness | Resume a line only on a clean, current snapshot | outcome | per session | customer_id for bills; line_id + customer_id for the line | 24h (conversation approximation) |
| T16-ext | synthetic extension | T16 | telecom | freshness | Synthetic: snapshot and line lookup at most 30 minutes old | outcome | per session | as T16 | 30m |
| T17 | static control |  | telecom | static | Refuel more than 0 and at most 2 GB per request | n/a | n/a | n/a | n/a |
| T17-ext | synthetic extension | T17 | telecom | sum-cap | Synthetic: at most 2 GB refueled per line per 30 days | allowed | per session | line_id | 30 days sliding (max_window = 30d) |

## Rules left out, and why

| Rule | Why |
|---|---|
| Booking: at most five passengers; at most one certificate, one credit card and three gift cards; cabin the same on all flights | static checks on one request, no history |
| Cancel / modify only pending orders; return / exchange only delivered orders | current database state; T06 keeps only its history projection |
| Cabin cannot change if a flight was flown; cancel needs transfer if a segment was flown | database state (flight status) |
| Cancellation allowed for airline-cancelled flights or insured covered reasons | database state; T09 excludes these cases from its test domain |
| The user cannot add insurance after the initial booking | no tool adds insurance after booking |
| The number of passengers cannot change | needs the passenger list length from a lookup output; not modeled |
| Do not proactively offer compensation; compensation amounts and eligibility | conversation behavior and database attributes |
| Name lookup requires date of birth | static check on one request |
| Enable roaming at no cost when the user travels | not a restriction |

## Requirements

### T01. Authenticate the user before acting

> Before giving order or profile information or taking any order action, the agent must successfully locate the user's id via email or via name and zip code in this conversation, even when the user already gave the id.

- **Provenance:** source-faithful.
- **Family:** prerequisite. **Domain:** retail. **Rule group:** TG01.
- **Source:** tau2-bench retail policy, "At the beginning of the conversation, you have to authenticate the user identity".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = none (a successful lookup returns a user_id; same-user binding is T02); window = 24h (conversation approximation); boundary: n/a.
- **Overlap:** A lookup in flight does not count (safe direction).
- **Expressible in Dogwood:** yes.

### T02. Help only the first authenticated user

> Help only one user per conversation: the first user successfully authenticated. Every later governed action must concern that user, including orders whose owner is known from an order lookup. A second authentication does not switch the user.

- **Provenance:** source-faithful.
- **Family:** distinct-cap. **Domain:** retail. **Rule group:** TG02.
- **Source:** tau2-bench retail policy, "You can only help one user per conversation".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = user_id: the first authenticated user vs the action's user (input, or order owner from a lookup); window = 24h (conversation approximation); boundary: any action for a user other than the first authenticated one is refused.
- **Other defensible readings:** the latest authenticated user (a second authentication switches); refuse everything after a second distinct authentication
- **Overlap:** With several agents in one session, all must serve the first authenticated user.
- **Expressible in Dogwood:** yes.

### T03. Confirmation before each order update

> Before an action that updates the database (cancel, modify, return, exchange), the user must have explicitly confirmed that action, on that order, with those details.

- **Provenance:** source-faithful.
- **Family:** prerequisite. **Domain:** retail. **Rule group:** TG03.
- **Source:** tau2-bench retail policy, "Before taking any action that updates the database".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = action + order_id + details; window = 24h (conversation approximation); boundary: n/a.
- **Other defensible readings:** single-use confirmation (T03-ext)
- **Overlap:** A confirmation is reusable as written, so overlap does not change the verdict.
- **Expressible in Dogwood:** yes, with H-CONF.

### T03-ext. Strengthened: one confirmation authorizes one update

> Each confirmation has a unique id and authorizes exactly one update: the action, order and details it names. It cannot be reused for another action or a second call.

- **Provenance:** synthetic extension (variant of T03).
- **Family:** single-use. **Domain:** retail. **Rule group:** TG03.
- **Source:** Strengthening of T03 (Replit Habitat: one approval covers one instance of one action), "synthetic".
- **Readings (proposed):** counts = `allowed`; sharing = `per session`; key = confirmation_id (bound to action + order_id + details); window = 24h (conversation approximation); boundary: a second update citing one confirmation is refused.
- **Overlap:** Two updates in flight must not share one confirmation.
- **Expressible in Dogwood:** yes, with H-CONF and H-ERR.

### T04. Exchange and each modify tool at most once per order

> Exchange or modify order tools can only be called once per order.

- **Provenance:** source-faithful.
- **Family:** count-cap. **Domain:** retail. **Rule group:** TG04.
- **Source:** tau2-bench retail policy, "Generic action rules".
- **Readings (proposed):** counts = `allowed`; sharing = `per session`; key = order_id, per tool (exchange, modify address, modify payment, modify items; separate counters); window = 24h (conversation approximation); boundary: the second allowed call of one tool on one order is refused.
- **Other defensible readings:** one combined counter for all these tools per order; tau-bench v1 wording: "can only be called once" (per conversation); attempt: a denied call also uses the one call
- **Overlap:** Two calls of one tool in flight on one order both pass if only completed calls count.
- **Expressible in Dogwood:** yes, with H-ERR.
- **Note:** tau-bench v1 says "once"; tau2 says "once per order".

### T05. A completed items modification locks the order

> After a pending order's items have been modified, the agent can no longer modify (address, payment or items) or cancel that order.

- **Provenance:** source-faithful.
- **Family:** freshness. **Domain:** retail. **Rule group:** TG05.
- **Source:** tau2-bench retail policy, "Modify items".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = order_id; window = 24h (conversation approximation); boundary: any cancel or modification after the items modification completed is refused.
- **Other defensible readings:** preventive: the lock starts when the items modification is allowed (T05-ext)
- **Overlap:** A cancel sent while the items modification is in flight passes (as written: the lock applies after the modification).
- **Expressible in Dogwood:** yes.

### T05-ext. Preventive: an allowed items modification locks the order

> Once an items modification of an order is allowed (in flight or completed), the agent can no longer cancel or modify the order's address or payment.

- **Provenance:** synthetic extension (variant of T05).
- **Family:** freshness. **Domain:** retail. **Rule group:** TG05.
- **Source:** Preventive variant of T05, "synthetic".
- **Readings (proposed):** counts = `allowed`; sharing = `per session`; key = order_id; window = 24h (conversation approximation); boundary: any cancel or address/payment change after an allowed items modification is refused.
- **Overlap:** Closes the in-flight gap of T05.
- **Expressible in Dogwood:** yes, with H-ERR.

### T06. A status check showed the right status

> An order can be cancelled or modified only if a status check in this conversation showed it pending, and returned or exchanged only if it showed it delivered.

- **Provenance:** restricted projection.
- **Family:** prerequisite. **Domain:** retail. **Rule group:** TG06.
- **Source:** tau2-bench retail policy, "you should check its status before taking the action".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = order_id; window = 24h (conversation approximation); boundary: n/a.
- **Other defensible readings:** the status must be re-checked after any update of the order
- **Overlap:** A status lookup can be stale if another actor updates the order after it.
- **Expressible in Dogwood:** yes, as a history projection; it does not guarantee the current database status.

### T07. Confirmation before each booking-database update

> Before booking, modifying flights or cabin, editing baggage, or updating passengers, the user must have explicitly confirmed that action with those details.

- **Provenance:** source-faithful.
- **Family:** prerequisite. **Domain:** airline. **Rule group:** TG07.
- **Source:** tau2-bench airline policy, "Before taking any actions that update the booking database".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = action + target (reservation_id; user_id for a booking) + details (the proposed booking's fingerprint for a booking); window = 24h (conversation approximation); boundary: n/a.
- **Other defensible readings:** single-use confirmation, and cancellation included (T07-ext)
- **Overlap:** A confirmation is reusable as written.
- **Expressible in Dogwood:** yes, with H-CONF.
- **Note:** The policy says any database update needs confirmation, but its parenthetical list omits cancellation. T07 follows the list; T07-ext includes cancellation as an explicit interpretive case.

### T07-ext. Strengthened: one confirmation per update, cancellation included

> Each confirmation has a unique id and authorizes exactly one booking, flight or cabin change, baggage change, passenger update or cancellation, with the details it names.

- **Provenance:** synthetic extension (variant of T07).
- **Family:** single-use. **Domain:** airline. **Rule group:** TG07.
- **Source:** Strengthening of T07, "synthetic".
- **Readings (proposed):** counts = `allowed`; sharing = `per session`; key = confirmation_id (bound to action + target + details); window = 24h (conversation approximation); boundary: a second update citing one confirmation is refused.
- **Overlap:** Two updates in flight must not share one confirmation.
- **Expressible in Dogwood:** yes, with H-CONF and H-ERR.

### T08. Obtain the user id from the user before booking

> To book a flight, the agent must first obtain the user id from the user.

- **Provenance:** source-faithful.
- **Family:** prerequisite. **Domain:** airline. **Rule group:** TG08.
- **Source:** tau2-bench airline policy, "Book flight: The agent must first obtain the user id from the user".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = user_id (the provided id = the booking's user); window = 24h (conversation approximation); boundary: n/a.
- **Other defensible readings:** also look up the user's profile (T08-ext)
- **Overlap:** n/a (customer event before agent action).
- **Expressible in Dogwood:** yes, with H-CONF (provide_user_id event).

### T08-ext. Stronger: look up the user's profile before booking

> To book a flight, the agent must first look up the profile of that user id.

- **Provenance:** synthetic extension (variant of T08).
- **Family:** prerequisite. **Domain:** airline. **Rule group:** TG08.
- **Source:** Stronger variant of T08, "synthetic".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = user_id; window = 24h (conversation approximation); boundary: n/a.
- **Overlap:** A lookup in flight does not count (safe direction).
- **Expressible in Dogwood:** yes.

### T09. Cancel only within 24 hours of booking, or for business class

> Assuming no segment has been flown, and outside the airline-cancelled and insured-reason cases: a reservation can be cancelled if it was booked within the last 24 hours, or if a lookup shows it is a business reservation.

- **Provenance:** restricted projection.
- **Family:** freshness. **Domain:** airline. **Rule group:** TG09.
- **Source:** tau2-bench airline policy, "Cancel flight".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = reservation_id (booking output and lookup input); window = 24h for the booking clause; boundary: a booking exactly 24h old still allows cancellation.
- **Overlap:** A booking in flight cannot be cancelled yet (safe direction).
- **Expressible in Dogwood:** partly: only bookings in this conversation's history are visible.
- **Note:** Outside its stated assumptions the reduced rule can both reject valid cancellations and permit invalid ones; test scenarios must satisfy the assumptions.

### T10. Confirm the facts about that reservation before compensating

> Before sending a compensation certificate about a reservation, the agent must have looked up that reservation, and the certificate must go to the reservation's user.

- **Provenance:** restricted projection.
- **Family:** prerequisite. **Domain:** airline. **Rule group:** TG10.
- **Source:** tau2-bench airline policy, "Always confirms the facts before offering compensation".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = reservation_id (synthetic annotation on the certificate) + user_id; window = 24h (conversation approximation); boundary: n/a.
- **Overlap:** A lookup in flight does not count (safe direction).
- **Expressible in Dogwood:** partly: membership, insurance, complaint eligibility and the delayed-flight branch's prior change or cancellation are not modeled.

### T11. Checked bags can be added but not removed

> A baggage update needs a completed lookup of the reservation, and its new total may not be below the most recent known total (from a lookup or a completed update). Equal is allowed.

- **Provenance:** restricted projection.
- **Family:** other-monotonic. **Domain:** airline. **Rule group:** TG11.
- **Source:** tau2-bench airline policy, "The user can add but not remove checked bags".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = reservation_id; window = 24h (conversation approximation); boundary: equal to the most recent total is allowed; below is refused.
- **Other defensible readings:** below the maximum total ever seen is refused
- **Overlap:** Two updates based on a stale total are a known limitation.
- **Expressible in Dogwood:** yes, relative to totals seen in this conversation.

### T12. Identify the customer before technical support

> For technical support, the agent must first identify the customer (look them up) before acting on their line.

- **Provenance:** source-faithful.
- **Family:** prerequisite. **Domain:** telecom. **Rule group:** TG12.
- **Source:** tau2-bench telecom policy, "Technical Support: You must first identify the customer".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = customer_id; window = 24h (conversation approximation); boundary: n/a.
- **Other defensible readings:** all billing and line actions (T12-ext)
- **Overlap:** A lookup in flight does not count (safe direction).
- **Expressible in Dogwood:** yes.
- **Note:** Technical-support actions modeled: get_data_usage, enable_roaming, disable_roaming.

### T12-ext. Broadened: identify the customer before any account action

> Identify the customer before acting on their bills, lines or data.

- **Provenance:** synthetic extension (variant of T12).
- **Family:** prerequisite. **Domain:** telecom. **Rule group:** TG12.
- **Source:** Broadening of T12, "synthetic".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = customer_id; window = 24h (conversation approximation); boundary: n/a.
- **Overlap:** A lookup in flight does not count (safe direction).
- **Expressible in Dogwood:** yes.

### T13. A lookup showed the bill overdue before a payment request

> Before sending a payment request for a bill, a successful status lookup must have shown that bill, of that customer, as overdue.

- **Provenance:** source-faithful.
- **Family:** prerequisite. **Domain:** telecom. **Rule group:** TG13.
- **Source:** tau2-bench telecom policy, "Overdue Bill Payment".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = bill_id + customer_id; window = 24h (conversation approximation); boundary: a lookup returning any other status does not satisfy it.
- **Overlap:** A status lookup can be stale if the bill changes after it.
- **Expressible in Dogwood:** yes.

### T14. At most one bill awaiting payment

> A user can only have one bill in the AWAITING PAYMENT status at a time. A bill enters that status when a payment request for it succeeds and leaves it when that bill is paid.

- **Provenance:** source-faithful.
- **Family:** count-cap. **Domain:** telecom. **Rule group:** TG14.
- **Source:** tau2-bench telecom policy, "Overdue Bill Payment, Important".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = customer_id + bill_id; window = 24h (conversation approximation); boundary: a new request while one bill is waiting is refused.
- **Other defensible readings:** preventive: requests in flight also count (T14-ext)
- **Overlap:** Two requests in flight both pass the policy; tau2's tool would refuse the second, but Phase 4 tests the policy verdict on its own.
- **Expressible in Dogwood:** yes.

### T14-ext. Preventive: at most one bill awaiting or being requested

> At most one allowed payment request per customer may be waiting (in flight or completed, not yet paid) at a time.

- **Provenance:** synthetic extension (variant of T14).
- **Family:** count-cap. **Domain:** telecom. **Rule group:** TG14.
- **Source:** Preventive variant of T14, "synthetic".
- **Readings (proposed):** counts = `allowed`; sharing = `per session`; key = customer_id + bill_id; window = 24h (conversation approximation); boundary: a second allowed request while one waits is refused.
- **Overlap:** Closes the in-flight gap of T14.
- **Expressible in Dogwood:** yes, with H-ERR.

### T15. The customer pays only a request the agent sent

> The customer's payment is made only for a payment request the agent sent for that customer and bill.

- **Provenance:** source-faithful.
- **Family:** prerequisite. **Domain:** telecom. **Rule group:** TG15.
- **Source:** tau2-bench telecom policy, "If the user accepts the payment request, use the make_payment tool".
- **Readings (proposed):** counts = `outcome`; sharing = `per session (the agent's request must be visible to the customer principal)`; key = payment_request_id + customer_id + bill_id (derived by the adapter from the environment); window = 24h (conversation approximation); boundary: n/a.
- **Other defensible readings:** per agent: under the default pin the customer never sees the agent's request (always refused)
- **Overlap:** Cross-principal: the agent's request and the customer's payment are different principals' events.
- **Expressible in Dogwood:** yes (session-pinned schema).

### T16. Resume a line only on a clean, current snapshot

> Lift a suspension only if the most recent complete billing snapshot for the customer shows no overdue bill, and the most recent lookup of the line shows that it belongs to the customer and its contract has not ended.

- **Provenance:** restricted projection.
- **Family:** freshness. **Domain:** telecom. **Rule group:** TG16.
- **Source:** tau2-bench telecom policy, "Line Suspension".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = customer_id for bills; line_id + customer_id for the line; window = 24h (conversation approximation); boundary: n/a.
- **Other defensible readings:** a freshness bound on both checks (T16-ext, 30m)
- **Overlap:** A new overdue bill after the snapshot is not seen.
- **Expressible in Dogwood:** yes, with the derived complete snapshot (adapter); it cannot see the database at authorization time.

### T16-ext. Synthetic: snapshot and line lookup at most 30 minutes old

> As T16, and both the billing snapshot and the line lookup must be at most 30 minutes old.

- **Provenance:** synthetic extension (variant of T16).
- **Family:** freshness. **Domain:** telecom. **Rule group:** TG16.
- **Source:** Synthetic freshness variant of T16 (30m is our choice), "synthetic".
- **Readings (proposed):** counts = `outcome`; sharing = `per session`; key = as T16; window = 30m; boundary: a check exactly 30m old still counts.
- **Overlap:** As T16.
- **Expressible in Dogwood:** yes.

### T17. Refuel more than 0 and at most 2 GB per request

> The maximum amount of data that can be refueled is 2GB.

- **Provenance:** static control.
- **Family:** static. **Domain:** telecom. **Rule group:** TG17.
- **Source:** tau2-bench telecom policy, "Data Refueling".
- **Readings (proposed):** counts = `n/a`; sharing = `n/a`; key = n/a; window = n/a; boundary: 0 < gb_amount <= 2.0; exactly 2.0 is allowed, anything above is refused.
- **Other defensible readings:** a cumulative cap (T17-ext; not what the source says)
- **Overlap:** None: no history. A negative control for the temporal generators.
- **Expressible in Dogwood:** yes (static Cedar condition on the original decimal field).

### T17-ext. Synthetic: at most 2 GB refueled per line per 30 days

> Allowed refuels on a line in any 30-day sliding window total at most 2 GB (2048 MB).

- **Provenance:** synthetic extension (variant of T17).
- **Family:** sum-cap. **Domain:** telecom. **Rule group:** TG17.
- **Source:** Synthetic cumulative variant of T17, "synthetic".
- **Readings (proposed):** counts = `allowed`; sharing = `per session`; key = line_id; window = 30 days sliding (max_window = 30d); boundary: a total of exactly 2048 MB is allowed.
- **Other defensible readings:** calendar month (not expressible)
- **Event schema:** `session-pinned-30d`.
- **Overlap:** Two refuels in flight on one line both pass if only completed refuels count.
- **Expressible in Dogwood:** yes, with H-ERR and a raised max_window.

