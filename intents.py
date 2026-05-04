"""
Intent classification for the AI Ops Agent.

Uses a lightweight rule-based classifier (keywords + regex) so the agent
works offline. If an LLM is available, `agent.py` can still overrule or
refine the intent, but this module is deterministic and fast.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

# -------- Supported intents -------- #
INTENTS = [
    "order_status",
    "cancel_order",
    "refund_status",
    "payment_status",
    "retry_payment",
    "faq",
    "smalltalk",
    "unknown",
]

# -------- Keyword signals per intent -------- #
_KEYWORDS: Dict[str, List[str]] = {
    "order_status": [
        "order status", "where is my order", "track", "tracking",
        "shipped", "delivery", "delivered", "eta", "when will",
    ],
    "cancel_order": ["cancel", "stop the order", "don't ship", "do not ship"],
    "refund_status": ["refund", "money back", "reimburse"],
    "payment_status": [
        "payment status", "did my payment", "paid", "debited",
        "transaction", "charge", "charged",
    ],
    "retry_payment": ["retry payment", "pay again", "repay", "complete payment"],
    "faq": [
        "policy", "how do i", "how to", "return", "shipping take",
        "password", "accept", "secure", "carrier",
    ],
    "smalltalk": ["hello", "hi", "hey", "thanks", "thank you", "good morning", "good evening"],
}

# -------- Entity extraction patterns -------- #
_ORDER_RE = re.compile(r"\bORD[-_ ]?\d{3,6}\b", re.IGNORECASE)
_PAYMENT_RE = re.compile(r"\bPAY[-_ ]?\d{3,6}\b", re.IGNORECASE)
_EMAIL_RE = re.compile(r"[\w.\-+]+@[\w.\-]+\.[a-zA-Z]{2,}")


@dataclass
class IntentResult:
    intent: str
    confidence: float
    entities: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "intent": self.intent,
            "confidence": round(self.confidence, 3),
            "entities": self.entities,
        }


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def extract_entities(text: str) -> Dict[str, str]:
    ents: Dict[str, str] = {}
    if m := _ORDER_RE.search(text):
        ents["order_id"] = m.group(0).upper().replace(" ", "-").replace("_", "-")
    if m := _PAYMENT_RE.search(text):
        ents["payment_id"] = m.group(0).upper().replace(" ", "-").replace("_", "-")
    if m := _EMAIL_RE.search(text):
        ents["email"] = m.group(0)
    return ents


def classify(text: str) -> IntentResult:
    """Classify `text` into one of INTENTS using keyword scoring."""
    if not text or not text.strip():
        return IntentResult(intent="unknown", confidence=0.0)

    norm = _normalize(text)
    entities = extract_entities(text)

    scores: Dict[str, int] = {k: 0 for k in INTENTS}
    for intent, kws in _KEYWORDS.items():
        for kw in kws:
            if kw in norm:
                scores[intent] += 2 if len(kw.split()) > 1 else 1

    # Action verbs must dominate over generic entity presence
    action_intents = ("cancel_order", "retry_payment", "refund_status")
    has_action_verb = any(scores[i] > 0 for i in action_intents)

    # Entity-based boosts (only when no explicit action verb was detected)
    if not has_action_verb:
        if "order_id" in entities:
            scores["order_status"] += 2
        if "payment_id" in entities:
            scores["payment_status"] += 2
    if "refund" in norm and "status" in norm:
        scores["refund_status"] += 2

    best_intent = max(scores, key=scores.get)
    best_score = scores[best_intent]

    if best_score == 0:
        # No keyword hits: fall back to entity-driven guess
        if "order_id" in entities:
            return IntentResult("order_status", 0.4, entities)
        if "payment_id" in entities:
            return IntentResult("payment_status", 0.4, entities)
        return IntentResult("unknown", 0.2, entities)

    # Confidence = score / (score + 2) bounded to [0.3, 0.95]
    confidence = max(0.3, min(0.95, best_score / (best_score + 2)))
    return IntentResult(best_intent, confidence, entities)


if __name__ == "__main__":
    samples = [
        "Where is my order ORD-1001?",
        "Please cancel ORD-1002",
        "Has the refund for ORD-1004 been processed?",
        "Payment PAY-2002 is still pending, can I retry?",
        "What is your return policy?",
        "hello there",
    ]
    for s in samples:
        print(s, "->", classify(s).to_dict())
