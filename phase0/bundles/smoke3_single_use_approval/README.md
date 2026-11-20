# Smoke test 3: single-use approval with a trade in flight

**Source:** AWS ML Blog, "Securing AI agents with temporal policies in Amazon Bedrock
AgentCore" (6 Aug 2026), Policy 5. The `eventResource: resource` binding is AgentCore-only and
is dropped; the temporal logic is unchanged.

**English rule (from the post):** "Each approval is consumed by a single trade. A second
large trade requires a fresh approval."

**Scenario:** one advisor, one approval, then two $30,000 trades sent back to back
(parallel tool calls) before the first one's response arrives. Anchor's aws1 finding 6
describes this in prose; this bundle turns it into a replayable trace.
