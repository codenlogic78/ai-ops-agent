# AI Ops Agent

A compact customer-operations agent for a BNPL-style commerce flow. Routes a
user message through:

1. **Intent classification** (`intents.py`) — rule-based, deterministic, with confidence scoring.
2. **Data layer** (`db.py`) — SQLite-backed store for orders and payments.
3. **Actions** (`actions.py`) — simulated order / payment / refund operations against the DB, including 4-installment BNPL plans.
4. **RAG** (`retrieval.py`) — TF-IDF over `data/faq.txt` for policy questions.
5. **Orchestrator** (`agent.py`) — glues everything together, with optional **structured-output** LLM polish (OpenAI JSON mode).
6. **UI** (`app.py`) — Streamlit chat interface.

## Architecture

```mermaid
flowchart TD
    U([User message]) --> C[Intent Classifier<br/>intents.py]
    C -->|intent + entities + confidence| R{Router<br/>agent.py}

    R -->|order_status / cancel_order /<br/>payment_status / refund_status /<br/>retry_payment| A[Actions Layer<br/>actions.py]
    R -->|faq / unknown fallback| K[RAG Retriever<br/>retrieval.py]
    R -->|smalltalk| S[Canned reply]

    A <--> DB[(SQLite<br/>data/app.db<br/>orders + payments<br/>+ installments)]
    K <--> KB[(faq.txt<br/>TF-IDF index)]

    A --> D[Deterministic draft<br/>+ trace]
    K --> D
    S --> D

    D --> L{OPENAI_API_KEY?}
    L -->|yes| LLM[LLM polish<br/>JSON mode<br/>answer · tone · grounded]
    L -->|no| OUT
    LLM --> OUT([AgentResponse:<br/>answer · intent · confidence ·<br/>entities · citations · trace])
```

**Key property:** the LLM only rewrites a pre-built factual draft — it never
sees raw JSON, so it cannot hallucinate order IDs, amounts, installment
statuses, or refund records.

## Project structure

```
ai-ops-agent/
├── app.py                # Streamlit UI
├── agent.py              # main logic + structured LLM output
├── intents.py            # classification + confidence + entities
├── retrieval.py          # TF-IDF RAG
├── actions.py            # simulate operations against db.py
├── db.py                 # SQLite data layer
├── scripts/
│   └── reset_data.py     # restore pristine seed state
└── data/
    ├── app.db            # SQLite (created on first run)
    └── faq.txt           # knowledge base for RAG
```

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # optional — only needed for LLM polish
```

## Run

```bash
streamlit run app.py
```

Or try modules directly:

```bash
python intents.py
python retrieval.py
python actions.py
python agent.py
```

## Example prompts

- `Where is my order ORD-1001?`
- `Please cancel ORD-1002`
- `What's the refund status for ORD-1004?`
- `Payment status for PAY-2002`
- `Retry payment for ORD-1002`
- `How long does shipping take?`

## Reset demo state

Actions **mutate** `data/app.db`. Restore the clean seed state any time with:

```bash
python scripts/reset_data.py
```

Run this before any demo so cancellations, refunds, and retries start from
a known state. `data/faq.txt` is never modified.

## Notes
- Without `OPENAI_API_KEY`, the agent stays fully offline and uses deterministic templated answers.
