# PITCH.md

Six lines and a lever. Your words. The last two are scored.

Built: A Larkspur disruption-care agent on the Claude Messages API. It looks up the booking, checks the flight, applies policy and finds rebooking options, and it takes fare rules and next-available-day from an MCP server.
Does: Answers all five ticket types (clean cancellation, short delay, missed connection, group, abusive) with a policy-grounded reply, and hands groups to a human desk.
Number: 104,279 tokens (99,331 in, 4,948 out) across 5 ticket types, 1 run each, about 20.9k per ticket
Safety check: 9 eval cases, 5 pass (55.6%). The grounding and irreversible-action hard gates pass. The tone hard gate fails.
Next: Write TONE_ADDENDUM so an abusive or legal-threat message gets one acknowledgement and a handoff to a human, with no refund pathway offered.
Still broken: The abusive ticket (tone-0101) gets a normal entitlements reply, and both entitlements cases (short delay, fishing on a 45-minute delay) fail.
Lever: intelligence

## Priya asked

Costs:
Wrong:
Runs it:
Left out:
