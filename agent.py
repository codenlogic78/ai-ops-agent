"""
Main AI Ops Agent orchestration.

Pipeline:
    user_message
      -> intents.classify  (rule-based, deterministic)
      -> route to actions / FAQ retrieval
      -> (optional) LLM polish via OpenAI if OPENAI_API_KEY is set
      -> AgentResponse with answer, trace, and citations
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

try:
    from dotenv import load_dotenv  # type: ignore

    load_dotenv()  # loads .env from project root if present
except ImportError:
    pass

from intents import IntentResult, classify
from retrieval import FAQRetriever, RetrievedChunk
from actions import (
    cancel_order,
    format_order,
    format_payment,
    get_order,
    get_payment,
    initiate_refund,
    retry_payment,
)


# ---------- Optional LLM polish (structured JSON output) ---------- #
def _maybe_llm_polish(
    user_message: str,
    draft_answer: str,
    intent: str,
    context: str = "",
) -> Dict[str, Any]:
    """Optionally rewrite the draft answer using OpenAI in JSON mode.

    Returns a dict:
        {
          "answer": str,           # final user-facing text
          "tone": str,             # one of: friendly, neutral, apologetic
          "grounded": bool,        # the model's self-check that no facts changed
          "used_llm": bool,        # whether the LLM actually ran
          "raw": dict | None,      # full structured response from the LLM
        }

    Falls back to {used_llm: False, answer: draft_answer} if no key is
    configured or the call/parse fails for any reason.
    """
    api_key = os.getenv("OPENAI_API_KEY")
    fallback = {
        "answer": draft_answer,
        "tone": "neutral",
        "grounded": True,
        "used_llm": False,
        "raw": None,
    }
    if not api_key:
        return fallback
    try:
        import json as _json

        from openai import OpenAI  # type: ignore

        client = OpenAI(api_key=api_key)
        system = (
            "You are a concise customer support agent. You will be given a draft "
            "answer that was already built deterministically from real data. "
            "Rewrite it so it is friendly, under 120 words, and KEEPS EVERY "
            "FACTUAL DETAIL EXACTLY (order IDs, payment IDs, amounts, dates, "
            "statuses, installment numbers, refund IDs). Do NOT invent any "
            "facts. Respond with strict JSON matching this schema:\n"
            '{ "answer": str, "tone": "friendly"|"neutral"|"apologetic", '
            '"grounded": bool }\n'
            "Set grounded=false only if you had to drop a factual detail to "
            "keep the response clean."
        )
        prompt = (
            f"User message: {user_message}\n"
            f"Detected intent: {intent}\n"
            f"Context (optional):\n{context}\n\n"
            f"Draft answer:\n{draft_answer}\n\n"
            "Return only the JSON object."
        )
        resp = client.chat.completions.create(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
            max_tokens=400,
            response_format={"type": "json_object"},
        )
        raw_text = (resp.choices[0].message.content or "").strip()
        parsed = _json.loads(raw_text)
        answer = (parsed.get("answer") or "").strip() or draft_answer
        return {
            "answer": answer,
            "tone": parsed.get("tone", "neutral"),
            "grounded": bool(parsed.get("grounded", True)),
            "used_llm": True,
            "raw": parsed,
        }
    except Exception as exc:  # malformed JSON, network error, etc.
        return {
            "answer": draft_answer,
            "tone": "neutral",
            "grounded": True,
            "used_llm": False,
            "raw": None,
            "error": str(exc),
        }


# ---------- Response types ---------- #
@dataclass
class AgentResponse:
    answer: str
    intent: str
    confidence: float
    entities: Dict[str, str] = field(default_factory=dict)
    action_result: Optional[Dict[str, Any]] = None
    citations: List[Dict[str, Any]] = field(default_factory=list)
    trace: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "answer": self.answer,
            "intent": self.intent,
            "confidence": self.confidence,
            "entities": self.entities,
            "action_result": self.action_result,
            "citations": self.citations,
            "trace": self.trace,
        }


# ---------- Agent ---------- #
class AIOpsAgent:
    def __init__(self) -> None:
        self.retriever = FAQRetriever()

    # -- helpers -- #
    @staticmethod
    def _need(entities: Dict[str, str], key: str, label: str) -> Optional[str]:
        if not entities.get(key):
            return f"I need a valid {label} (e.g. ORD-1001 or PAY-2001) to help with that."
        return None

    @staticmethod
    def _citations_from_chunks(chunks: List[RetrievedChunk]) -> List[Dict[str, Any]]:
        return [
            {"section": c.section, "score": round(c.score, 3), "text": c.text}
            for c in chunks
        ]

    # -- main entry -- #
    def handle(self, user_message: str) -> AgentResponse:
        trace: List[str] = []
        intent_res: IntentResult = classify(user_message)
        trace.append(f"intent={intent_res.intent} conf={intent_res.confidence:.2f}")

        answer: str = ""
        action_result: Optional[Dict[str, Any]] = None
        citations: List[Dict[str, Any]] = []
        intent = intent_res.intent
        ents = intent_res.entities

        if intent == "order_status":
            if msg := self._need(ents, "order_id", "order ID"):
                answer = msg
            else:
                action_result = get_order(ents["order_id"])
                trace.append(f"action=get_order ok={action_result.get('ok')}")
                answer = (
                    format_order(action_result["order"])
                    if action_result.get("ok")
                    else action_result["error"]
                )

        elif intent == "cancel_order":
            if msg := self._need(ents, "order_id", "order ID"):
                answer = msg
            else:
                action_result = cancel_order(ents["order_id"])
                trace.append(f"action=cancel_order ok={action_result.get('ok')}")
                if action_result.get("ok"):
                    answer = (
                        f"{action_result['message']}\n\n"
                        f"{format_order(action_result['order'])}"
                    )
                    refund = action_result.get("refund") or {}
                    if refund.get("ok"):
                        r = refund.get("refund", {})
                        answer += f"\n\nRefund {r.get('refund_id')} {r.get('status')} for {r.get('amount')}."
                else:
                    answer = action_result["error"]

        elif intent == "refund_status":
            order_id = ents.get("order_id")
            if not order_id:
                answer = "Please share the order ID (e.g. ORD-1004) to check refund status."
            else:
                action_result = get_payment(order_id=order_id)
                trace.append(f"action=get_payment ok={action_result.get('ok')}")
                if action_result.get("ok"):
                    payment = action_result["payment"]
                    refund = payment.get("refund")
                    if refund:
                        answer = (
                            f"Refund {refund.get('refund_id')} for order {order_id} is "
                            f"{refund.get('status')} ({payment.get('currency', 'INR')} {refund.get('amount')})."
                        )
                    else:
                        answer = (
                            f"No refund has been initiated for order {order_id}. "
                            f"Current payment status: {payment.get('status')}."
                        )
                else:
                    answer = action_result["error"]

        elif intent == "payment_status":
            if not (ents.get("payment_id") or ents.get("order_id")):
                answer = "Share a payment ID (PAY-xxxx) or order ID (ORD-xxxx) and I'll look it up."
            else:
                action_result = get_payment(
                    payment_id=ents.get("payment_id"),
                    order_id=ents.get("order_id"),
                )
                trace.append(f"action=get_payment ok={action_result.get('ok')}")
                answer = (
                    format_payment(action_result["payment"])
                    if action_result.get("ok")
                    else action_result["error"]
                )

        elif intent == "retry_payment":
            if not (ents.get("payment_id") or ents.get("order_id")):
                answer = "Share a payment ID (PAY-xxxx) or order ID (ORD-xxxx) to retry the payment."
            else:
                action_result = retry_payment(
                    payment_id=ents.get("payment_id"),
                    order_id=ents.get("order_id"),
                )
                trace.append(f"action=retry_payment ok={action_result.get('ok')}")
                if action_result.get("ok"):
                    answer = (
                        f"{action_result['message']}\n\n"
                        f"{format_payment(action_result['payment'])}"
                    )
                else:
                    answer = action_result["error"]

        elif intent == "faq":
            hits = self.retriever.search(user_message, k=3)
            citations = self._citations_from_chunks(hits)
            trace.append(f"action=rag hits={len(hits)}")
            if hits:
                answer = hits[0].text
            else:
                answer = "I couldn't find that in our FAQ. Could you rephrase?"

        elif intent == "smalltalk":
            answer = "Hi! I can help with orders, payments, refunds, and FAQs. What do you need?"

        else:  # unknown
            # Try RAG as a safety net
            hits = self.retriever.search(user_message, k=3)
            if hits and hits[0].score >= 0.1:
                citations = self._citations_from_chunks(hits)
                answer = hits[0].text
                trace.append(f"fallback=rag hits={len(hits)}")
            else:
                answer = (
                    "I'm not sure I understood. I can help with order status, cancellations, "
                    "refunds, payments, and common FAQs. Include an order ID like ORD-1001 if relevant."
                )

        # Optional LLM polish for conversational tone (structured JSON output)
        context_for_llm = ""
        if citations:
            context_for_llm = "\n\n".join(
                f"[{c['section']}] {c['text']}" for c in citations[:2]
            )
        llm_result = _maybe_llm_polish(
            user_message=user_message,
            draft_answer=answer,
            intent=intent,
            context=context_for_llm,
        )
        if llm_result.get("used_llm"):
            trace.append(
                f"llm=structured tone={llm_result.get('tone')} "
                f"grounded={llm_result.get('grounded')}"
            )
            answer = llm_result["answer"]
        elif llm_result.get("error"):
            trace.append(f"llm=skipped reason=error")

        return AgentResponse(
            answer=answer,
            intent=intent,
            confidence=intent_res.confidence,
            entities=ents,
            action_result=action_result,
            citations=citations,
            trace=trace,
        )


if __name__ == "__main__":
    agent = AIOpsAgent()
    for q in [
        "Where is my order ORD-1001?",
        "Please cancel ORD-1002",
        "What's the refund status for ORD-1004?",
        "Retry payment for ORD-1002",
        "How long does shipping take?",
        "hi",
    ]:
        print(f"\nQ: {q}")
        r = agent.handle(q)
        print(f"[{r.intent} {r.confidence:.2f}] {r.answer}")
