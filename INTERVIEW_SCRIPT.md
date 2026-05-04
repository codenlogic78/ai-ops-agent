# Interview Walkthrough — AI Ops Agent (Four)

A self-contained script for the live demo. Aim for ~90 seconds spoken,
3–4 minutes total with the interactive demo.

---

## Pre-demo checklist (60 seconds before the call)

```bash
python scripts/reset_data.py     # clean state
streamlit run app.py             # opens at http://localhost:8501
```

- Have `data/orders.json` and `data/payments.json` open in a side tab so
  you can show live state changes.
- (Optional) Set `OPENAI_API_KEY` in `.env` for LLM-polished answers.

---

## 90-second opening pitch (read aloud)

> "I built an AI operations agent that automates customer-support workflows
> for a BNPL-style commerce flow — installment payment plans, order
> cancellations, refunds, and policy questions.
>
> A user message goes through four layers. The **intent classifier**
> detects what they want — order status, payment retry, refund, FAQ —
> extracts entities like order or payment IDs, and returns a confidence
> score. The **router** dispatches to either a real **action** like
> `cancel_order` or `retry_payment` against a **SQLite data layer**, or
> to a **TF-IDF retriever** over the help-center corpus. The result
> becomes a deterministic factual draft. Finally, an **LLM with
> structured JSON outputs** rewrites the draft for tone, returning
> `{answer, tone, grounded}` — and crucially the LLM only sees the
> pre-built draft, never the raw database, so it can't hallucinate a
> refund amount or invent an installment status.
>
> Every response carries the **intent**, **confidence**, **entities**,
> **citations**, and a full **trace** of decisions, so the system is
> auditable — which matters in payments.
>
> It's a 2-day prototype, so SQLite stands in for what would be Postgres
> or your real ledger, and the keyword classifier would be an embedding
> router in production. The architecture is modular — each component
> can be swapped or scaled independently."

---

## Live demo flow (do these in order)

### 1. Order status — "Where is my order ORD-1001?"

- Show natural answer with tracking, ETA.
- Open trace expander → point out `intent=order_status`, `confidence`,
  `action=get_order ok=True`.

> "Notice the trace — every decision the agent made is logged. In
> production this is your audit trail."

### 2. BNPL payment lookup — "Payment status for PAY-2002"

- Show the 4-installment breakdown: 0/4 captured, first installment pending.
- This is the moment to drop:

> "This is exactly the BNPL data shape — first installment failed,
> next three scheduled."

### 3. Failed-installment retry — "Retry payment for ORD-1002"

- Open `data/payments.json` in your side tab **before** clicking.
- Click the prompt. Switch to the JSON tab. **Refresh.**
- Installment #1 just flipped from `pending` → `captured` with a fresh
  `RETRY-XXXXXX` txn ref.

> "That's a real state change. The action layer is wrapping the JSON
> stores like a real API would wrap your ledger."

### 4. Cancellation cascade — "Please cancel ORD-1003" (use 1003 since 1002 is now captured)

Actually do this from a **fresh reset**: `python scripts/reset_data.py`,
then ask "Please cancel ORD-1002".

- Order flips to cancelled in `orders.json`.
- Refund auto-initiated in `payments.json`.
- Two files, one user message.

> "Multi-step transactional workflow — that's what a support engineer
> would do manually."

### 5. RAG path — "How long does shipping take?"

- Show citations in trace expander, with section + score.

> "For policy questions, retrieval over the help-center corpus.
> Citations come back with the answer so it's grounded."

### 6. (If time) Confidence + fallback — "what's up"

- Show low confidence triggers a graceful "I can help with…" message.

---

## Anticipated questions — short answers

**Q: How would you scale this for real BNPL volume?**
> Replace JSON stores with Postgres + an event log; replace TF-IDF with
> embeddings in pgvector or Pinecone over the actual help center; put the
> action layer behind an API gateway with auth, idempotency keys, and
> audit logging on every mutation.

**Q: How do you prevent hallucination on payment data?**
> Architecture, not prompting. The LLM physically only receives a
> pre-formatted draft string — never the raw JSON. The draft is built
> deterministically from the action result. If the LLM goes off-script,
> the underlying numbers are still correct in the trace.

**Q: How do you handle PII / PCI?**
> Three layers: don't log card numbers or full amounts in the trace,
> only IDs and statuses; route the LLM call through a PII-scrubbing
> middleware before the API request; mutations write to an append-only
> audit log keyed by user.

**Q: How do you evaluate it?**
> Intent accuracy on a labeled set; action success-rate by intent;
> groundedness — comparing LLM output tokens against retrieved context
> for drift; and containment rate — % of conversations resolved without
> human handoff.

**Q: Why not LangChain / a framework?**
> Wanted explicit control over the trust boundary between LLM output
> and factual data. For payments, opaque tool-calling loops are harder
> to audit. The routing in `agent.py` is already a simple state machine,
> easy to migrate to LangGraph if needed.

**Q: What would you build next?**
> Three things, in order: human-handoff on low confidence (critical for
> payment disputes); structured LLM outputs so the LLM can *call*
> `retry_payment` instead of just polishing text; multi-turn memory so
> "cancel it" refers back to the last order discussed.

**Q: What's the biggest weakness?**
> The keyword intent classifier won't generalize to long-tail phrasing.
> Next step is an embedding-based router with confidence thresholding.
> The interface stays the same, so it's a contained change.

---

## If something breaks live

- **Streamlit hangs**: Ctrl+C, `python scripts/reset_data.py`, restart.
- **LLM fails / no key**: it's intentional — say *"I'm running offline
  for the demo, the LLM polish is optional"*. Fully expected behavior.
- **Wrong intent for a query**: lean into it — *"that's the limitation
  of the keyword classifier; embedding router is the next iteration."*

---

## Closing line

> "Two days of work, but I tried to make every shortcut a *deliberate*
> shortcut — something with an obvious production replacement. Happy to
> walk through any layer in more depth."
