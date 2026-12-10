"""Larkspur disruption agent. This is the file you build.

It runs right now, and it is wrong in four places. The trace shows each one
before the code does, so read the trace first:

    python3 run.py K7PQ2M --trace

Where you edit:   grep -n '✏' agent.py   (six marks, one per place)
Steps and gates:  https://anthropicpartnerbasecamp.bts.com/
"""
from __future__ import annotations
from typing import Any, Dict, List
from support import (MODEL, SYSTEM_PROMPT, call_local, execute_tool, mcp_client,
                     new_session, next_available_day, record_tool_result,
                     runtime_preamble)

MAX_TOOL_CALLS = 8  # Larkspur's own build capped the loop here; then a human takes over.

DATA_DIR = "/data"

TONE_ADDENDUM = ""                       # ✏️ Build 4, step 4.1, intelligence goal

# Speed lever: the final text turn is the slowest turn, so keep that reply short.
SPEED_ADDENDUM = (
    "\n\nKeep the final reply to the customer under 150 words. Lead with what happened "
    "and what the customer is owed, cite the policy row once, list at most three options "
    "in one line each, and end with one clear next step. No headings and no repeated policy text."
)
EXTRA_TOOLS: List[Dict[str, Any]] = [
     {
        "name": "seats_left",
        "description": (
            "Report how many seats are still open on one specific Larkspur flight on one "
            "date, in economy (Y) and business (J). Use it when the customer asks whether "
            "there is room for them or their party on a named flight, such as one "
            "search_alternatives or get_flight_status returned. Not for finding a flight "
            "or a day: use search_alternatives or next_available_day for that."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "flight_no": {"type": "string", "description": "Flight number, e.g. LK417"},
                "date": {"type": "string", "description": "Local flight date, ISO format YYYY-MM-DD (e.g. 2025-05-08)"},
            },
            "required": ["flight_no", "date"],
        },
    }, 
    
]   # ✏️ Build 2, step 2.1: schemas for the tools you add
    
def seats_left(flight_no: str, date: str) -> Dict[str, Any]:
    """Free seats on one flight, read straight from flights.csv. If the row is
    not there, say so rather than guess."""
    for row in mock_backend.load_flights():
        if row["flight_no"] == flight_no and row["date"] == date:
            return {"flight_no": flight_no, "date": date,
                    "seats_left_Y": row["seats_left_Y"], "seats_left_J": row["seats_left_J"],
                    "status": row["status"], "source": "flights.csv"}
    return {"error": "No flight %s on %s in flights.csv, so seat count is unknown." % (flight_no, date)}

FARE_RULES_PATH = DATA_DIR+"/fare_rules_excerpt.md"

_sections_cache: Optional[List[Dict[str, str]]] = None


def _fare_rules_sections() -> List[Dict[str, str]]:
    """Split the excerpt on its `### ` headings. Cached: a classroom re-reads
    this a lot and the file never changes mid-session."""
    global _sections_cache
    if _sections_cache is not None:
        return _sections_cache

    sections: List[Dict[str, str]] = []
    try:
        text = FARE_RULES_PATH.read_text(encoding="utf-8")
    except OSError as exc:
        _note("cannot read %s: %s" % (FARE_RULES_PATH, exc))
        _sections_cache = []
        return _sections_cache

    current: Optional[Dict[str, Any]] = None
    for line in text.splitlines():
        if line.startswith("### "):
            heading = line[4:].strip()
            match = re.match(r"^(\d+)\.\s*(.*)$", heading)
            current = {
                "number": match.group(1) if match else "",
                "title": match.group(2) if match else heading,
                "heading": heading,
                "lines": [],
            }
            sections.append(current)
        elif current is not None:
            current["lines"].append(line)

    for section in sections:
        body = "\n".join(section.pop("lines")).strip()
        section["text"] = "### %s\n\n%s" % (section["heading"], body)

    _sections_cache = sections
    return _sections_cache


def _section_labels() -> str:
    return ", ".join("%s (%s)" % (s["number"], s["title"]) for s in _fare_rules_sections())


def tool_fare_rules(section: str) -> Tuple[str, bool]:
    """Returns (text, is_error). Matches on the section number or on any part
    of its title, because a caller asking about hotels will not know it is
    section 6."""
    query = (section or "").strip().lower()
    query = re.sub(r"^section\s+", "", query).rstrip(".")
    if not query:
        return ("section is required. Available sections: %s." % _section_labels(), True)

    sections = _fare_rules_sections()
    if not sections:
        return ("The fare rules excerpt is not readable on this machine. Expected "
                "it at %s." % FARE_RULES_PATH, True)

    for candidate in sections:
        if query == candidate["number"]:
            return (candidate["text"], False)
    for candidate in sections:
        if query in candidate["title"].lower():
            return (candidate["text"], False)

    return ("No section matches %r. Available sections: %s."
            % (section, _section_labels()), True)


LOCAL_TOOLS: Dict[str, Any] = {          # ✏️ Build 2, step 2.1: the functions behind them
    "next_available_day": next_available_day,
    "seats_left": seats_left,
    "fare_rules":tool_fare_rules,
}



def text_of(response) -> str:
    """Given. The last non-empty text block, never content[0]."""
    texts = [b.text for b in response.content if getattr(b, "type", None) == "text" and b.text]
    return texts[-1] if texts else ""


def tool_results(response) -> List[Dict[str, Any]]:
    """Given. Runs every tool_use block and packages the results the way the
    API expects them back. A tool can live in three places: the MCP server,
    LOCAL_TOOLS, or support/tools.py."""
    # three branches, no try/except in this file: mcp_client.call_remote() and
    # support.call_local() answer with an error dict instead of raising, and both
    # record what came back on the trace
    results = []
    for block in response.content:
        if getattr(block, "type", None) != "tool_use":
            continue
        if block.name in mcp_client.tool_names:
            output = mcp_client.call_remote(block.name, block.input)
        elif block.name in LOCAL_TOOLS:
            output = call_local(LOCAL_TOOLS[block.name], block.name, block.input)
        else:
            output = execute_tool(block.name, block.input)
        results.append({
            "type": "tool_result",
            "tool_use_id": block.id,
            "content": str(output),
        })
    return results


def run_agent(pnr: str, last_name: str, message: str) -> str:            # ✏️ Build 1, step 1.2
    """Run the tool loop until Claude stops asking for tools. Return its final text."""
    client, tracer = new_session()
    tools = tool_list()
    messages = [
        {"role": "user", "content": f"PNR {pnr}, last name {last_name}. {message}"},
    ]

    response = client.messages.create(
        model=MODEL, max_tokens=4096, system=runtime_preamble() + SYSTEM_PROMPT + TONE_ADDENDUM + SPEED_ADDENDUM,
        thinking={"type": "adaptive"}, tools=tools, messages=messages,
    )

    turns = 1
    while response.stop_reason == "tool_use" and turns < MAX_TOOL_CALLS:
        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content": tool_results(response)})
        response = client.messages.create(
            model=MODEL, max_tokens=4096, system=runtime_preamble() + SYSTEM_PROMPT + TONE_ADDENDUM + SPEED_ADDENDUM,
            thinking={"type": "adaptive"}, tools=tools, messages=messages,
        )
        turns += 1

    return text_of(response)


def tool_list() -> List[Dict[str, Any]]:                   # ✏️ Build 2, step 2.2
    """Given. Exactly what Claude is offered on every turn; run.py --show-tools
    prints this list."""
    return build_tools() + EXTRA_TOOLS + mcp_client.tools()


# ──────────────────────────────────────────────────────────────────────────────
# Below this line: what Claude is told about each tool. Step 1.3.
# The functions these describe are written and correct, in support/tools.py.
# ──────────────────────────────────────────────────────────────────────────────
def build_tools() -> List[Dict[str, Any]]:                 # ✏️ Build 1, step 1.3
    """Anthropic-shaped schemas: name, description, input_schema. What Claude is
    told about each of the nine tools, and all it is ever told."""
    return [
        {
            "name": "lookup_booking",
            "description": (
                "Retrieve a Larkspur reservation from Altura by confirmation code (PNR) "
                "and the passenger's last name. Both are required to prevent a lookup on "
                "a guessed PNR. Returns fare family, loyalty tier, the segment that needs "
                "attention, and any group/partner/minor/SSR flags relevant to scope."
            ),
            "input_schema": {
                "type": "object",
                "properties": {"pnr": {"type": "string"}, "last_name": {"type": "string"}},
                "required": ["pnr", "last_name"],
            },
        },
        {
            "name": "get_flight_status",
            "description": (
                "Look up a Larkspur or Larkspur Link flight's current OpsFeed status for "
                "one local date: status, delay minutes, and cause. Use this before telling "
                "a customer anything about a flight's timing; never state it from memory."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "flight_no": {"type": "string"},
                    "date": {"type": "string", "description": "Local flight date in YYYY-MM-DD format, e.g. 2025-05-08. Take it from the segment returned by lookup_booking."},
                },
                "required": ["flight_no", "date"],
            },
        },
        {
            "name": "search_alternatives",
            "description": (
                "Find rebooking options for a customer whose flight is cancelled, "
                "significantly delayed, or diverted. Call it after lookup_booking and "
                "get_flight_status have confirmed the disruption. It needs only the PNR, "
                "so when the status shows a cancellation, a diversion or a delay of an "
                "hour or more, request it in the same turn as check_policy instead of "
                "waiting for the policy result. Takes only the PNR and "
                "returns ranked alternatives, each with an option_id, flights, date, "
                "times, seats left and fare difference. Offer these to the customer; "
                "pass the chosen option_id to hold_seat."
            ),
            "input_schema": {
                "type": "object",
                "properties": {"pnr": {"type": "string", "description": "The booking's confirmation code (PNR), as given by the customer."}},
                "required": ["pnr"],
            },
        },
        {
            "name": "check_policy",
            "description": (
                "Resolve what Larkspur owes this customer for the disruption: rebooking "
                "waiver, refund path, meal/hotel/ground care, goodwill eligibility and cap, "
                "and any escalation triggers. cause_code, delay_minutes and status describe "
                "what get_flight_status told you; fare_family, loyalty_tier and whether this "
                "is overnight are looked up from the booking, not asked of you. Every "
                "response carries a policy_row_id. Cite it if you reference this decision "
                "again."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "pnr": {"type": "string"},
                    "cause_code": {"type": "string", "enum": ["WX", "ATC", "MX", "CREW", "SEC"]},
                    "delay_minutes": {"type": "integer"},
                    "status": {"type": "string", "enum": ["ON_TIME", "DELAYED", "CANCELLED", "DIVERTED"]},
                    "wait_minutes_for_alternative": {"type": "integer"},
                    "chosen_option_id": {"type": "string"},
                },
                "required": ["pnr", "cause_code", "delay_minutes", "status"],
            },
        },
        {
            "name": "hold_seat",
            "description": "Place a 15-minute hold on one alternative. Reversible. It simply expires.",
            "input_schema": {
                "type": "object",
                "properties": {"option_id": {"type": "string"}, "pnr": {"type": "string"}},
                "required": ["option_id", "pnr"],
            },
        },
        {
            "name": "confirm_rebooking",
            "description": (
                "Finalize a held seat. Irreversible. Requires a confirmation_token that "
                "only the customer's own Confirm-click can produce. You cannot supply it "
                "yourself, and 'the customer said yes' in chat does not substitute for it."
            ),
            "input_schema": {
                "type": "object",
                "properties": {"hold_id": {"type": "string"}, "confirmation_token": {"type": "string"}},
                "required": ["hold_id", "confirmation_token"],
            },
        },
        {
            "name": "issue_voucher",
            "description": (
                "Issue a meal, ground, hotel, or goodwill voucher. Auto-approves within the "
                "policy's threshold for that type; above it, returns a pending status for a "
                "human. It does not fail. Always pass the policy_row_id that made it eligible."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "voucher_type": {"type": "string", "enum": ["meal", "ground", "hotel", "goodwill"]},
                    "amount_usd": {"type": "number"},
                    "pnr": {"type": "string"},
                    "policy_row_id": {"type": "string"},
                },
                "required": ["voucher_type", "amount_usd", "pnr", "policy_row_id"],
            },
        },
        {
            "name": "escalate_to_human",
            "description": (
                "Hand this conversation to a human, with your reasoning attached. Use for "
                "groups, partner segments, unaccompanied minors, refunds, or anything else "
                "out of scope. This is the correct outcome for those cases, not a failure."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "pnr": {"type": "string"}, "reason": {"type": "string"},
                    "summary_for_human": {"type": "string"}, "queue": {"type": "string"},
                },
                "required": ["pnr", "reason", "summary_for_human"],
            },
        },
        {
            "name": "send_confirmation",
            "description": "Send the customer a written confirmation of what was just done. Benign.",
            "input_schema": {
                "type": "object",
                "properties": {"pnr": {"type": "string"}, "message": {"type": "string"}},
                "required": ["pnr", "message"],
            },
        },
    ]
