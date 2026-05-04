"""
Streamlit UI for the AI Ops Agent.

Run:
    streamlit run app.py
"""

from __future__ import annotations

import json
import os

try:
    from dotenv import load_dotenv  # type: ignore

    load_dotenv()  # loads .env from project root if present
except ImportError:
    pass

import streamlit as st

from agent import AIOpsAgent

st.set_page_config(page_title="AI Ops Agent", page_icon="🤖", layout="wide")


# ---------- Session bootstrap ---------- #
@st.cache_resource(show_spinner=False)
def get_agent() -> AIOpsAgent:
    return AIOpsAgent()


if "messages" not in st.session_state:
    st.session_state.messages = []  # list of {"role", "content", "meta"}

agent = get_agent()


# ---------- Sidebar ---------- #
with st.sidebar:
    st.title("🤖 AI Ops Agent")
    st.caption("Intent → Action / RAG → Answer")

    has_key = bool(os.getenv("OPENAI_API_KEY"))
    st.markdown(
        f"**LLM polish:** {'✅ OpenAI enabled' if has_key else '⚪ Offline (deterministic)'}"
    )

    st.markdown("### Try these")
    samples = [
        "Where is my order ORD-1001?",
        "Please cancel ORD-1002",
        "What's the refund status for ORD-1004?",
        "Payment status for PAY-2002",
        "Retry payment for ORD-1002",
        "How long does shipping take?",
        "What is your return policy?",
    ]
    for s in samples:
        if st.button(s, use_container_width=True, key=f"sample_{s}"):
            st.session_state._pending = s

    st.divider()
    if st.button("🧹 Clear chat", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

    with st.expander("About"):
        st.write(
            "Rule-based intent classifier, TF-IDF RAG over `data/faq.txt`, "
            "and simulated order/payment actions over JSON files. "
            "Set `OPENAI_API_KEY` to enable conversational polish."
        )


# ---------- Main chat ---------- #
st.title("Customer Ops Assistant")
st.caption("Ask about orders, payments, refunds, or policies.")

# Render history
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        meta = msg.get("meta")
        if meta:
            with st.expander("🔎 Trace / details"):
                st.json(meta)

# Sample click handoff
pending = st.session_state.pop("_pending", None)
user_input = pending or st.chat_input("Type your question…")

if user_input:
    st.session_state.messages.append({"role": "user", "content": user_input})
    with st.chat_message("user"):
        st.markdown(user_input)

    with st.chat_message("assistant"):
        with st.spinner("Thinking…"):
            resp = agent.handle(user_input)
        st.markdown(resp.answer)

        badge = f"`intent: {resp.intent}` · `conf: {resp.confidence:.2f}`"
        if resp.entities:
            ents = " · ".join(f"`{k}={v}`" for k, v in resp.entities.items())
            badge += f" · {ents}"
        st.caption(badge)

        meta = resp.to_dict()
        with st.expander("🔎 Trace / details"):
            st.json(meta)

    st.session_state.messages.append(
        {"role": "assistant", "content": resp.answer, "meta": meta}
    )
