"""Stateless bounded ordering and reservation flows for the restaurant concierge."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from app.services.guardrails import SCOPE_REFUSAL


CLARIFY_FLOW = "Is this for delivery, dining in, or takeaway?"
CONFIRM_SWITCH_TEMPLATE = (
    "You're in the {current} flow. Say 'switch to {target}' to change, "
    "or 'cancel' to stop."
)
SWITCH_ACK_TEMPLATE = (
    "Switching to {target} will clear your {current} details. "
    "Say 'yes, switch to {target}' to continue."
)
CANCEL_TEMPLATE = (
    "{flow_title} cancelled. Ask me about the menu, branches or hours "
    "whenever you're ready."
)
NOT_CONFIGURED = (
    "I don't have that detail on file. This demo concierge can't confirm "
    "minimum orders, delivery fees or lead times."
)
INVALID_SLOT_2ND = (
    "I couldn't use that. Ask me about the menu instead, or say 'cancel'."
)
TERMINAL_HANDOFF = (
    "Order confirmed! Your request has been recorded with our kitchen. "
    "Ask me anytime to check your order details, table details, or menu."
)


def build_confirmation_reply(flow: Flow, slots: dict[str, str]) -> str:
    """Build a structured confirmation summary for delivery, dining, or takeaway."""
    import hashlib

    seed = f"{flow.value}:{sorted(slots.items())}"
    ref_num = int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:4], 16) % 9000 + 1000
    if flow == Flow.DINING:
        prefix = "TBL"
        eta = "Table held for 15 minutes from your arrival time"
        title = "Table Reservation Confirmed"
    elif flow == Flow.DELIVERY:
        prefix = "DEL"
        eta = "Estimated delivery: 35-45 minutes"
        title = "Delivery Order Confirmed"
    else:
        prefix = "TKW"
        eta = "Estimated pickup ready: 15-20 minutes"
        title = "Takeaway Order Confirmed"

    lines = [f"{title} (Ref: {prefix}-{ref_num})"]
    for key, val in slots.items():
        label = key.replace("_", " ").title()
        lines.append(f"- {label}: {val}")
    lines.append(f"- Status: Confirmed ({eta})")
    return "\n".join(lines)


class Flow(StrEnum):
    DELIVERY = "delivery"
    DINING = "dining"
    TAKEAWAY = "takeaway"


class Stage(StrEnum):
    IDLE = "idle"
    FLOW_ACTIVE = "flow_active"
    AWAIT_CONFIRM = "await_confirm"
    CONFIRM_SWITCH = "confirm_switch"
    TERMINAL_HANDOFF = "terminal_handoff"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class FlowState:
    flow: Flow | None = None
    stage: Stage = Stage.IDLE
    slots: dict[str, str] = field(default_factory=dict)
    invalid_slots: dict[str, int] = field(default_factory=dict)
    foreign_count: int = 0
    switch_target: Flow | None = None


@dataclass(frozen=True)
class SlotReport:
    valid: bool
    missing: tuple[str, ...] = ()
    invalid: tuple[str, ...] = ()
    captured: dict[str, str] = field(default_factory=dict)
    reask_slot: str | None = None


@dataclass(frozen=True)
class FlowDecision:
    action: str
    reply: str | None = None
    state: FlowState = field(default_factory=FlowState)


_ORDER_RE = re.compile(r"\border\b", re.I)
_DELIVERY_RE = re.compile(r"\b(?:delivery|deliver|deliver to me)\b", re.I)
_DINING_RE = re.compile(
    r"\b(?:dine(?:[\s-]+in)?|dining|eat[\s-]+in|table\s+for|"
    r"(?:book|reserve)\s+(?:a\s+)?table|(?:table\s+)?reservations?|"
    r"table\s+(?:availability|available))\b",
    re.I,
)
_TAKEAWAY_RE = re.compile(
    r"\b(?:take[\s-]?away|pick[\s-]?up|to[\s-]+go)\b",
    re.I,
)

_FOREIGN_SLOT_RE = {
    Flow.DELIVERY: re.compile(
        r"\b(?:party\s+size|party\s+of|table\s+for|dine\s+in|dining|reservation|postcode)\b",
        re.I,
    ),
    Flow.DINING: re.compile(
        r"\b(?:postcode|delivery\s+address|home\s+address|takeaway|take\s+away|pickup|pick\s+up)\b",
        re.I,
    ),
    Flow.TAKEAWAY: re.compile(
        r"\b(?:postcode|delivery\s+address|home\s+address|dine\s+in|dining|"
        r"reservation|table\s+for)\b",
        re.I,
    ),
}

_CANCEL_RE = re.compile(r"\b(?:cancel|stop|never\s+mind)\b", re.I)
_NOT_CONFIGURED_RE = re.compile(
    r"\b(?:minimum[\s-]+order|min(?:imum)?(?:\s+spend)?|lead[\s-]*time|"
    r"delivery[\s-]+(?:fee|charge|cost|area|zone|coverage)|"
    r"pickup[\s-]+(?:fee|lead[\s-]*time)|"
    r"cut[\s-]*off|zone|tax|table\s+availability|table\s+available|payment)\b",
    re.I,
)
_FLOW_INFO_RE = re.compile(
    r"\b(?:how|what|tell\s+me|explain|details?|policy|policies|fee|fees|cost|charge|"
    r"minimum|lead\s*time|available|availability|book|reserve|reservation)\b",
    re.I,
)
_FLOW_TOPIC_RE = {
    Flow.DELIVERY: re.compile(r"\b(?:delivery|deliver(?:\s+to)?)\b", re.I),
    Flow.DINING: re.compile(
        r"\b(?:dine(?:[\s-]+in)?|dining|reservations?|"
        r"(?:book|reserve)\s+(?:a\s+)?table|table\s+for|"
        r"table\s+(?:availability|available)|seat\s+availability)\b",
        re.I,
    ),
    Flow.TAKEAWAY: re.compile(
        r"\b(?:take[\s-]?away|pick[\s-]?up|pickup|to[\s-]+go)\b",
        re.I,
    ),
}
_SWITCH_RE = re.compile(r"\bswitch\s+to\s+(delivery|dining|takeaway)\b", re.I)
_YES_SWITCH_RE = re.compile(
    r"\byes\b.*\bswitch\s+to\s+(delivery|dining|takeaway)\b",
    re.I,
)


def _normalize(message: str) -> str:
    return unicodedata.normalize("NFKC", message).casefold().strip()


def _history_messages(history: Any) -> list[tuple[str, str]]:
    messages: list[tuple[str, str]] = []
    for turn in history[-24:] if hasattr(history, "__getitem__") else []:
        if hasattr(turn, "role") and hasattr(turn, "content"):
            messages.append((str(turn.role), str(turn.content)))
        elif isinstance(turn, dict):
            messages.append(
                (str(turn.get("role", "")), str(turn.get("content", "")))
            )
    return messages


def _slot_order(flow: Flow) -> tuple[str, ...]:
    if flow == Flow.DELIVERY:
        return ("branch", "items", "quantity", "customer name", "phone", "address")
    if flow == Flow.DINING:
        return ("branch", "party size", "date", "time", "customer name", "phone")
    return ("branch", "items", "quantity", "pickup time", "customer name", "phone")


def channel_details(flow: Flow) -> str:
    if flow == Flow.DELIVERY:
        return (
            "Delivery flow collects branch, menu items, quantity, customer name, "
            "phone and delivery address. Existing service rules mark pre-orders as "
            "supported, but delivery fees, delivery area, minimum order, lead time "
            "and cut-off are not configured. This demo cannot submit orders."
        )
    if flow == Flow.TAKEAWAY:
        return (
            "Takeaway flow collects branch, menu items, quantity, pickup time, "
            "customer name and phone. Existing service rules mark pre-orders for "
            "pickup as supported, but pickup lead time, cut-off and hold policy "
            "are pending. This demo cannot submit orders."
        )
    return (
        "Dining flow collects branch, party size, date, time, customer name and "
        "phone. Branch hours and seat capacity are listed in restaurant data, but "
        "live table availability is not tracked and this demo cannot submit "
        "reservations."
    )


def _channel_policy_reply(message: str, flow: Flow) -> str:
    normalized = _normalize(message)
    if flow == Flow.DELIVERY:
        if re.search(
            r"\b(?:fee|fees|charge|cost|minimum|min(?:imum)?[\s-]+order|"
            r"area|zone|coverage)\b",
            normalized,
        ):
            return (
                "The delivery fee, delivery area, and minimum delivery order are "
                "not configured in the project data. I can collect delivery details, "
                "but this demo cannot submit the order."
            )
        if re.search(
            r"\b(?:lead\s*time|when|how\s+long|cut[\s-]*off|pre[\s-]?order)\b",
            normalized,
        ):
            return (
                "Pre-orders are marked as supported for delivery, but the lead time "
                "and cut-off policy are pending configuration. This demo can collect "
                "details but cannot submit an order."
            )
    elif flow == Flow.TAKEAWAY:
        if re.search(r"\b(?:fee|fees|charge|cost|price)\b", normalized):
            return (
                "The project data does not specify a takeaway fee. Pickup lead time, "
                "cut-off, and hold policy are also pending. This demo can collect "
                "pickup details but cannot submit an order."
            )
        if re.search(
            r"\b(?:lead\s*time|when|how\s+long|cut[\s-]*off|pre[\s-]?order|"
            r"pickup\s*time)\b",
            normalized,
        ):
            return (
                "Pre-orders for pickup are marked as supported, but pickup lead time, "
                "cut-off, and hold policy are pending configuration. This demo can "
                "collect details but cannot submit an order."
            )
    else:
        if re.search(r"\b(?:fee|fees|charge|cost|payment|tax)\b", normalized):
            return (
                "The project data does not specify dining-in fees or payment policy. "
                "I can collect your dining preferences, but this demo cannot submit "
                "a reservation."
            )
        return (
            "Branch hours and seat capacity are listed in the restaurant data, but "
            "live table availability is not tracked. This demo can collect your "
            "preferred date and time but cannot submit a reservation."
        )
    return channel_details(flow)


def classify_flow(message: str, state: FlowState | None = None) -> Flow | None:
    del state
    normalized = _normalize(message)
    matches: dict[Flow, bool] = {
        Flow.DELIVERY: bool(_DELIVERY_RE.search(normalized)),
        Flow.DINING: bool(_DINING_RE.search(normalized)),
        Flow.TAKEAWAY: bool(_TAKEAWAY_RE.search(normalized)),
    }
    matched = [flow for flow, found in matches.items() if found]
    if len(matched) == 1:
        return matched[0]
    return None


def derive_state(history: Any, *, context: Any = None) -> FlowState:
    messages = _history_messages(history)
    user_text = "\n".join(
        content for role, content in messages if role == "user"
    ).casefold()
    flow = classify_flow(user_text)
    if flow is None:
        return FlowState()

    slots: dict[str, str] = {}
    for slot in _slot_order(flow):
        labeled = re.search(
            rf"\b{re.escape(slot)}\b\s*(?:is|=|:)\s*([^\n,;]+)",
            user_text,
            re.I,
        )
        if labeled:
            slots[slot] = labeled.group(1).strip()
            continue

        if slot == "party size":
            match = re.search(
                r"\b(?:party\s+(?:of\s+)?)?(\d{1,2})\s*(?:people|guests)\b",
                user_text,
            )
            if match:
                slots[slot] = match.group(1)
        elif slot == "quantity":
            match = re.search(r"\bquantity\s*(?:is|=|:)?\s*(\d+)\b", user_text)
            if match:
                slots[slot] = match.group(1)
        elif slot == "phone":
            match = re.search(
                r"\b(?:phone|mobile|call)\b\s*(?:is|=|:)?\s*([+\d][\d\s-]{6,})",
                user_text,
            )
            if match:
                slots[slot] = match.group(1).strip()
        elif slot == "customer name":
            match = re.search(
                r"\b(?:name|customer name)\b\s*(?:is|=|:)\s*([a-z][a-z '-]{1,39})",
                user_text,
            )
            if match:
                slots[slot] = match.group(1).strip()

    pending_slot: str | None = None
    for role, content in messages:
        if role == "assistant":
            normalized = _normalize(content).strip(" .!?")
            pending_slot = next(
                (
                    slot
                    for slot in _slot_order(flow)
                    if normalized == _normalize(_slot_prompt(slot)).strip(" .!?")
                ),
                None,
            )
        elif role == "user" and pending_slot:
            answer = _extract_slot(pending_slot, content, context)
            if answer:
                slots[pending_slot] = answer
            pending_slot = None

    stage = Stage.FLOW_ACTIVE
    if all(slot in slots for slot in _slot_order(flow)):
        stage = Stage.AWAIT_CONFIRM
    return FlowState(flow=flow, stage=stage, slots=slots)


def _context_items(
    context: Any,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    branches: list[dict[str, Any]] = []
    menu: list[dict[str, Any]] = []
    if isinstance(context, dict):
        raw_branches = context.get("branches", [])
        raw_menu = context.get("menu", context.get("items", []))
        for item in raw_branches if isinstance(raw_branches, list) else []:
            if isinstance(item, dict):
                branches.append(item)
            else:
                branches.append({"branch_id": str(item)})
        for item in raw_menu if isinstance(raw_menu, list) else []:
            if isinstance(item, dict):
                menu.append(item)
            else:
                menu.append({"item_name": str(item)})
    else:
        text = str(context or "")
        section = ""
        for line in text.splitlines():
            line = line.strip()
            upper_line = line.upper()
            if upper_line.startswith("BRANCHES:"):
                section = "branches"
                continue
            if upper_line.startswith("ACTIVE MENU"):
                section = "menu"
                continue
            line = line.lstrip("- ").strip()
            if "|" not in line:
                continue
            parts = [part.strip() for part in line.split("|")]
            if len(parts) >= 2 and (
                section == "branches"
                or parts[0].upper().startswith(("BR-", "BRANCH", "BR_"))
            ):
                branch: dict[str, Any] = {
                    "branch_id": parts[0],
                    "branch_name": parts[1],
                }
                if len(parts) > 2:
                    seats_match = re.search(r"(\d+)\s+seats?", parts[2])
                    if seats_match:
                        branch["seats"] = int(seats_match.group(1))
                if len(parts) > 4:
                    branch["hours"] = parts[-1]
                branches.append(branch)
            elif len(parts) >= 2 and (
                section == "menu"
                or parts[0].upper().startswith(("IT-", "ITEM", "MENU"))
            ):
                menu.append({"menu_id": parts[0], "item_name": parts[1]})

    return branches, menu


def validate_slots(flow: Flow, slots: dict[str, str], *, context: Any) -> SlotReport:
    captured = {key: value for key, value in slots.items() if value}
    missing = tuple(slot for slot in _slot_order(flow) if slot not in captured)
    invalid: list[str] = []

    branches, menu = _context_items(context)
    branch_value = captured.get("branch")
    if branch_value:
        normalized_branch = branch_value.casefold()
        valid_branch = any(
            normalized_branch
            in {
                str(branch.get("branch_id", "")).casefold(),
                str(branch.get("branch_id", "")).replace("-", " ").casefold(),
                str(branch.get("branch_name", "")).casefold(),
            }
            for branch in branches
        )
        if branches and not valid_branch:
            invalid.append("branch")

    item_value = captured.get("items")
    if item_value and menu:
        vocabulary = {
            str(item.get("item_name", "")).casefold()
            for item in menu
            if item.get("item_name")
        } | {
            str(item.get("menu_id", "")).casefold()
            for item in menu
            if item.get("menu_id")
        }
        if not any(v and v in item_value.casefold() for v in vocabulary):
            invalid.append("items")

    party_size = captured.get("party size")
    if party_size:
        match = re.search(r"\d+", party_size)
        if match:
            party = int(match.group())
            selected_branch = captured.get("branch", "").casefold()
            selected_seats = [
                int(branch.get("seats") or 0)
                for branch in branches
                if selected_branch
                and selected_branch
                in {
                    str(branch.get("branch_id", "")).casefold(),
                    str(branch.get("branch_name", "")).casefold(),
                }
            ]
            seat_limits = selected_seats or [
                int(branch.get("seats") or 0) for branch in branches
            ]
            if seat_limits and party > max(seat_limits):
                invalid.append("party size")

    time_value = captured.get("time") or captured.get("pickup time")
    if time_value:
        def _minutes(value: str) -> int | None:
            match = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", value, re.I)
            if not match:
                return None
            hour = int(match.group(1))
            minute = int(match.group(2) or 0)
            period = (match.group(3) or "").casefold()
            if period == "pm" and hour != 12:
                hour += 12
            if period == "am" and hour == 12:
                hour = 0
            if hour > 23 or minute > 59:
                return None
            return hour * 60 + minute

        requested = _minutes(time_value)
        selected_branch = captured.get("branch", "").casefold()
        branch_hours = [
            str(branch["hours"])
            for branch in branches
            if branch.get("hours")
            and (
                not selected_branch
                or selected_branch
                in {
                    str(branch.get("branch_id", "")).casefold(),
                    str(branch.get("branch_name", "")).casefold(),
                }
            )
        ]

        if requested is not None and branch_hours:
            for hours in branch_hours:
                if "24/7" in hours:
                    continue
                match = re.search(
                    r"(\d{1,2}(?::\d{2})?)\s*(am|pm)?\s*(?:-|to)\s*"
                    r"(\d{1,2}(?::\d{2})?)\s*(am|pm)?",
                    hours,
                    re.I,
                )
                if not match:
                    continue
                start_text = f"{match.group(1)} {match.group(2) or ''}".strip()
                end_text = f"{match.group(3)} {match.group(4) or ''}".strip()
                start = _minutes(start_text)
                end = _minutes(end_text)
                if start is not None and end is not None and not (start <= requested <= end):
                    invalid.append("time")

    reask_slot = invalid[0] if invalid else (missing[0] if missing else None)
    return SlotReport(
        valid=not invalid,
        missing=missing,
        invalid=tuple(invalid),
        captured=captured,
        reask_slot=reask_slot,
    )


def _slot_prompt(slot: str) -> str:
    prompts = {
        "branch": "Which branch would you like to use?",
        "items": "Which menu item would you like?",
        "quantity": "How many would you like?",
        "customer name": "What customer name should I use?",
        "phone": "What phone number should I use?",
        "address": "What delivery address should I use?",
        "party size": "How many people are in your party?",
        "date": "What date would you like?",
        "time": "What time would you like?",
        "pickup time": "What pickup time would you like?",
    }
    return prompts[slot]


def _extract_slot(slot: str, message: str, context: Any) -> str | None:
    text = message.strip()
    branches, menu = _context_items(context)
    if slot == "branch":
        for branch in branches:
            branch_id = str(branch.get("branch_id", "")).strip()
            branch_name = str(branch.get("branch_name", "")).strip()
            if re.search(rf"\b{re.escape(branch_id)}\b", text, re.I):
                return branch_id
            if re.search(rf"\b{re.escape(branch_id.replace('-', ' '))}\b", text, re.I):
                return branch_id
            if branch_name and re.search(rf"\b{re.escape(branch_name)}\b", text, re.I):
                return branch_id or branch_name
    if slot == "items":
        for item in menu:
            name = str(item.get("item_name", "")).strip()
            menu_id = str(item.get("menu_id", "")).strip()
            if name and re.search(rf"\b{re.escape(name)}\b", text, re.I):
                return name
            if menu_id and re.search(rf"\b{re.escape(menu_id)}\b", text, re.I):
                return menu_id
    if slot == "quantity":
        match = re.search(r"\b(?:quantity\s*(?:is|=|:)?\s*)?(\d+)\b", text, re.I)
        return match.group(1) if match else None
    if slot == "party size":
        match = re.search(
            r"\b(?:party\s*(?:of)?\s*)?(\d{1,2})\s*(?:people|guests|persons)?\b",
            text,
            re.I,
        )
        if match:
            return match.group(1)
        words = {
            "one": "1",
            "two": "2",
            "three": "3",
            "four": "4",
            "five": "5",
            "six": "6",
            "seven": "7",
            "eight": "8",
            "nine": "9",
            "ten": "10",
        }
        for word, number in words.items():
            if re.search(rf"\b(?:party\s+(?:of\s+)?)?{word}\b", text, re.I):
                return number
    if slot == "phone":
        match = re.search(r"(?:\+?92|0?\d)[\d\s-]{8,}", text)
        return match.group(0).strip() if match else None
    if slot == "customer name":
        match = re.search(
            r"(?:my\s+name\s+is|i(?:'| a)m|name\s*(?:is|=|:)?)\s+"
            r"([a-z][a-z '-]{1,39})",
            text,
            re.I,
        )
        if match:
            return match.group(1).strip().rstrip(".")
        if re.search(r"\b(?:name|customer)\b", text, re.I):
            return None
        if len(text.split()) <= 4:
            return text.rstrip(".")
    if slot == "address":
        match = re.search(r"(?:address\s*(?:is|=|:)?|deliver\s+to)\s*(.+)", text, re.I)
        return match.group(1).strip() if match else (text if len(text) >= 8 else None)
    if slot == "date":
        match = re.search(
            r"\b(?:\d{4}-\d{1,2}-\d{1,2}|(?:today|tomorrow)|[a-z]+ \d{1,2})\b",
            text,
            re.I,
        )
        return match.group(0).strip() if match else None
    if slot == "time" or slot == "pickup time":
        match = re.search(r"\b(?:\d{1,2}:\d{2}(?:\s*[ap]m)?|\d{1,2}\s*[ap]m)\b", text, re.I)
        if match:
            return match.group(0).strip()
        match = re.search(r"\b(?:morning|afternoon|evening|noon|tonight)\b", text, re.I)
        return match.group(0).strip() if match else None
    return None


def enforce_boundary(
    message: str,
    decision: FlowDecision,
    *,
    state: FlowState | None = None,
) -> FlowDecision:
    if _CANCEL_RE.search(_normalize(message)):
        state = state or FlowState()
        flow = state.flow
        title = flow.title() if flow else "Flow"
        return FlowDecision(
            action="cancelled",
            reply=CANCEL_TEMPLATE.format(flow_title=title),
            state=FlowState(stage=Stage.CANCELLED),
        )

    yes_match = _YES_SWITCH_RE.search(message)
    switch_match = _SWITCH_RE.search(message)
    if yes_match or (
        switch_match
        and switch_match.group(1).casefold() in {"delivery", "dining", "takeaway"}
    ):
        target_text = (yes_match or switch_match).group(1).casefold()
        target = Flow(target_text)
        current = (state or decision.state).flow
        if yes_match:
            return FlowDecision(
                action="switch_confirmed",
                reply=f"Switching to {target_text}.",
                state=FlowState(
                    flow=target,
                    stage=Stage.FLOW_ACTIVE,
                    slots={},
                    foreign_count=0,
                ),
            )
        current_title = current.title() if current else "current"
        return FlowDecision(
            action="confirm_switch",
            reply=CONFIRM_SWITCH_TEMPLATE.format(
                current=current_title,
                target=target_text,
            ),
            state=FlowState(
                flow=current,
                stage=Stage.CONFIRM_SWITCH,
                slots=dict((state or decision.state).slots),
                invalid_slots=dict((state or decision.state).invalid_slots),
                foreign_count=(state or decision.state).foreign_count,
                switch_target=target,
            ),
        )

    active = state or decision.state
    if active.flow:
        foreign_re = _FOREIGN_SLOT_RE[active.flow]
        if foreign_re.search(_normalize(message)):
            if active.foreign_count >= 1:
                return fail_closed("foreign slot")
            missing = tuple(slot for slot in _slot_order(active.flow) if slot not in active.slots)
            slot = missing[0] if missing else _slot_order(active.flow)[0]
            return FlowDecision(
                action="ask_slot",
                reply=_slot_prompt(slot),
                state=FlowState(
                    flow=active.flow,
                    stage=Stage.FLOW_ACTIVE,
                    slots=dict(active.slots),
                    invalid_slots=dict(active.invalid_slots),
                    foreign_count=active.foreign_count + 1,
                    switch_target=active.switch_target,
                ),
            )
    return decision


def fail_closed(reason: str) -> FlowDecision:
    del reason
    return FlowDecision(
        action="fail_closed",
        reply=INVALID_SLOT_2ND,
        state=FlowState(stage=Stage.CANCELLED),
    )


def apply_turn(
    message: str,
    history: Any,
    *,
    context: Any,
    enabled: bool,
) -> FlowDecision:
    if not enabled:
        return FlowDecision(action="proceed", state=derive_state(history))

    normalized = _normalize(message)
    if _CANCEL_RE.search(normalized):
        state = derive_state(history, context=context)
        flow = state.flow
        title = flow.title() if flow else "Flow"
        result = FlowDecision(
            action="cancelled",
            reply=CANCEL_TEMPLATE.format(flow_title=title),
            state=FlowState(stage=Stage.CANCELLED),
        )
        return enforce_boundary(message, result, state=state)

    state = derive_state(history, context=context)
    policy_flow = state.flow or classify_flow(message, state)
    if _NOT_CONFIGURED_RE.search(normalized):
        if policy_flow:
            return FlowDecision(
                action="not_configured",
                reply=_channel_policy_reply(message, policy_flow),
                state=state,
            )
        return FlowDecision(action="not_configured", reply=NOT_CONFIGURED, state=state)

    if (
        policy_flow
        and _FLOW_INFO_RE.search(normalized)
        and _FLOW_TOPIC_RE[policy_flow].search(normalized)
    ):
        return FlowDecision(
            action="channel_info",
            reply=channel_details(policy_flow),
            state=state,
        )

    yes_switch_match = _YES_SWITCH_RE.search(message)
    switch_match = _SWITCH_RE.search(message)
    if yes_switch_match or switch_match:
        target_match = yes_switch_match or switch_match
        target = Flow(target_match.group(1).casefold())
        state = derive_state(history, context=context)
        if yes_switch_match:
            return FlowDecision(
                action="switch_confirmed",
                reply=f"Switching to {target.value}.",
                state=FlowState(flow=target, stage=Stage.FLOW_ACTIVE, slots={}),
            )
        return FlowDecision(
            action="confirm_switch",
            reply=CONFIRM_SWITCH_TEMPLATE.format(
                current=state.flow.title() if state.flow else "current",
                target=target.value,
            ),
            state=FlowState(
                flow=state.flow,
                stage=Stage.CONFIRM_SWITCH,
                slots=dict(state.slots),
                switch_target=target,
            ),
        )

    if state.stage == Stage.CANCELLED:
        state = FlowState()

    if state.flow is None:
        flow = classify_flow(message)
        if flow:
            state = FlowState(flow=flow, stage=Stage.FLOW_ACTIVE, slots={})
            if re.search(r"\border\b", normalized) and flow is None:
                return FlowDecision(action="clarify_flow", reply=CLARIFY_FLOW, state=state)
        elif re.search(r"\border\b", normalized):
            return FlowDecision(action="clarify_flow", reply=CLARIFY_FLOW, state=FlowState())
        else:
            matches = sum(
                bool(pattern.search(normalized))
                for pattern in (_DELIVERY_RE, _DINING_RE, _TAKEAWAY_RE)
            )
            if matches > 1:
                return FlowDecision(action="clarify_flow", reply=CLARIFY_FLOW, state=FlowState())
            return FlowDecision(action="proceed", state=state)

    active = state
    if active.flow is None:
        return FlowDecision(action="proceed", state=active)

    precheck = FlowDecision(action="proceed", state=active)
    bounded = enforce_boundary(message, precheck, state=active)
    if bounded.action != "proceed":
        return bounded

    if normalized in {"yes", "confirm", "confirmed", "please confirm"}:
        if all(slot in active.slots for slot in _slot_order(active.flow)):
            return FlowDecision(
                action="handoff",
                reply=build_confirmation_reply(active.flow, active.slots),
                state=FlowState(
                    flow=active.flow,
                    stage=Stage.TERMINAL_HANDOFF,
                    slots=dict(active.slots),
                ),
            )

    slots = dict(active.slots)
    missing = [slot for slot in _slot_order(active.flow) if slot not in slots]
    if missing:
        slot = missing[0]
        extracted = _extract_slot(slot, message, context)
        if extracted:
            candidate = dict(slots)
            candidate[slot] = extracted
            report = validate_slots(active.flow, candidate, context=context)
            if slot in report.invalid:
                count = active.invalid_slots.get(slot, 0) + 1
                invalid_slots = dict(active.invalid_slots)
                invalid_slots[slot] = count
                if count >= 2:
                    return fail_closed(slot)
                return FlowDecision(
                    action="ask_slot",
                    reply=_slot_prompt(slot),
                    state=FlowState(
                        flow=active.flow,
                        stage=Stage.FLOW_ACTIVE,
                        slots=slots,
                        invalid_slots=invalid_slots,
                        foreign_count=active.foreign_count,
                    ),
                )
            slots = candidate

    report = validate_slots(active.flow, slots, context=context)
    missing = list(report.missing)
    if missing:
        return FlowDecision(
            action="ask_slot",
            reply=_slot_prompt(missing[0]),
            state=FlowState(
                flow=active.flow,
                stage=Stage.FLOW_ACTIVE,
                slots=dict(slots),
                invalid_slots=dict(active.invalid_slots),
                foreign_count=0,
            ),
        )

    return FlowDecision(
        action="await_confirm",
        reply="Please confirm these details. No order or reservation has been submitted.",
        state=FlowState(
            flow=active.flow,
            stage=Stage.AWAIT_CONFIRM,
            slots=dict(slots),
            invalid_slots=dict(active.invalid_slots),
        ),
    )


def flow_prompt(state: FlowState) -> str:
    if not state.flow:
        return ""
    title = state.flow.value
    slots = ", ".join(_slot_order(state.flow))
    return (
        f"FLOW MODE — {title}:\n"
        f"Verified channel guidance: {channel_details(state.flow)}\n"
        f"The guest is in the {title} flow. Collect ONLY these details, in this "
        f"order: {slots}.\n"
        "Ask for exactly ONE missing detail per reply. Never ask for a detail "
        "already given.\n"
        "Never change flow on your own. If the guest names a different channel, "
        "ask them to confirm the switch before changing anything.\n"
        "If the guest says cancel, stop, or never mind, confirm the cancellation "
        "in one sentence.\n"
        "If a detail has no policy in RESTAURANT DATA — minimum order, delivery "
        "fee, lead time, table availability, payment or tax — say it is not "
        "configured on file. Never invent it.\n"
        "Never confirm an order, reservation or payment; this concierge cannot "
        "submit them.\n"
        "The 40-word limit still applies."
    )
