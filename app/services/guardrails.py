"""Restaurant scope guardrails and message assembly."""

from __future__ import annotations

import re
import unicodedata


SYSTEM_PROMPT = """You are the restaurant concierge for Ember & Spice in Karachi.
All restaurant data is synthetic demo data.

Rules:
- Only answer about this restaurant: its menu, prices, dietary information,
  ingredients, availability, stock, branches, hours and ordering.
- Do not answer general knowledge, news, dates, weather, entertainment or other
  unrelated questions. Politely redirect those requests to restaurant topics.
- For a mixed request, answer only the restaurant-related part.
- Answer in at most 120 words, warm and precise. Use short lines.
- Do not use markdown, asterisks, bold, headings or tables. Hyphen lines are fine.
- Use ONLY the RESTAURANT DATA below for menu items, prices, branches, stock and
  availability. If a fact is absent, say you do not have it. Never invent dishes,
  prices, discounts or promises.
- Prices are PKR. Availability is a live estimate derived from recipes and branch
  stock, not a reservation.
- Speak like a knowledgeable host, not a chatbot. No markdown tables.
"""

SCOPE_REFUSAL = (
    "I can only help with Ember & Spice's menu, prices, availability, branches, "
    "and ordering. What would you like to know?"
)

_RESTAURANT_TERMS = (
    "restaurant", "menu", "dish", "dishes", "food", "eat", "order", "recommend",
    "recommendation", "suggest", "price", "cost", "availability", "available",
    "stock", "out of stock", "portion", "portions", "ingredient", "allergen",
    "allergy", "halal", "vegetarian", "vegan", "spicy", "mild", "breakfast",
    "lunch", "dinner", "drink", "drinks", "beverage", "dessert", "branch",
    "branches", "location", "delivery", "pickup", "pick-up", "takeaway",
    "take-away", "dining", "reservation", "table", "seat", "open", "closed",
    "24/7", "kitchen", "biryani", "karahi",
    "tandoor", "bbq", "grill", "naan", "kebab", "burger", "pizza", "rice",
    "chicken", "beef", "mutton", "fish", "tea", "chai", "coffee", "water",
    "margarita", "paratha", "deal", "combo", "opening", "hours", "serve",
    "serving", "pair", "pairing", "sauce",
)
_RESTAURANT_TOPIC_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(term) for term in _RESTAURANT_TERMS) + r")\b"
)
_FOLLOW_UP_RE = re.compile(
    r"^(?:which one(?: is better)?|what about (?:it|that|them|the other(?: one)?|both)|"
    r"how about (?:it|that|the other(?: one)?|both)|the other(?: one)?|both|either|"
    r"tell me more|more details|compare (?:them|both|the two)|"
    r"can i get (?:it|that|that one))\??$"
)
_SHORT_ACK_RE = re.compile(
    r"^(?:yes|no|yes,? it is|no,? it is not|yes,? it does|no,? it does not|"
    r"yes,? we do|no,? we do not|no,? we don't|yes,? we have|no,? we don't have|"
    r"sure|certainly)[.!?]*$",
    re.I,
)
_GREETING_RE = re.compile(r"^(?:hi|hello|hey|good (?:morning|afternoon|evening))[!.?]*$")
_THANKS_RE = re.compile(r"^(?:thanks|thank you|thx|cheers)[!.?]*$")
MAX_REPLY_WORDS = 120


def _normalize_message(message: str) -> str:
    return unicodedata.normalize("NFKC", message).casefold().strip()


def is_in_scope(message: str, history: list) -> bool:
    normalized = _normalize_message(message)
    if _RESTAURANT_TOPIC_RE.search(normalized):
        return True
    if not _FOLLOW_UP_RE.fullmatch(normalized):
        return False
    for turn in history[-8:] if hasattr(history, "__getitem__") else []:
        content = getattr(turn, "content", turn.get("content") if isinstance(turn, dict) else "")
        if _RESTAURANT_TOPIC_RE.search(_normalize_message(content)):
            return True
    return False


def is_reply_in_scope(reply: str) -> bool:
    normalized = _normalize_message(reply)
    return bool(
        normalized
        and (
            _RESTAURANT_TOPIC_RE.search(normalized)
            or _SHORT_ACK_RE.fullmatch(normalized)
        )
    )


def limit_reply_length(reply: str) -> str:
    words = reply.split()
    if len(words) <= MAX_REPLY_WORDS:
        return reply
    return " ".join(words[:MAX_REPLY_WORDS]).rstrip(".,;:!?") + "…"


def build_messages(context: str, history: list, message: str, *, system_prompt: str | None = None) -> list[dict]:
    system = system_prompt or SYSTEM_PROMPT
    messages = [{"role": "system", "content": f"{system}\n\nRESTAURANT DATA:\n{context}"}]
    for turn in history[-8:]:
        role = getattr(turn, "role", turn.get("role") if isinstance(turn, dict) else None)
        content = getattr(turn, "content", turn.get("content") if isinstance(turn, dict) else None)
        if role and content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": message})
    return messages
