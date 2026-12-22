# QuickBasket Support Copilot

QuickBasket Support Copilot is an AI customer-support assistant for QuickBasket, an online grocery store in Karachi. Staff and customers can ask about orders, products, delivery and refunds from the terminal or from a plain HTML/CSS/JS web app. Every refund needs staff approval, every message passes through guardrails, and every event is written to a JSONL log.

## Features
- [x] Project setup
- [x] Feature 1: Store tools and privacy
- [x] Feature 2: Support chat agent and logs
- [x] Feature 3: Guardrails and evals
- [x] Bonus: ticket triage
- [ ] Bonus: client change card
- [x] Bonus: backend (FastAPI)
- [x] Bonus: frontend
- [ ] Bonus: tracing (LangSmith)
- [ ] Bonus: GitHub test check

## How to run it
```powershell
cd quickbasket-copilot
uv sync
Copy-Item .env.example .env
# Put GROQ_API_KEY and MODEL=groq:openai/gpt-oss-20b in .env (never commit .env)

# Terminal chat, triage and logs
uv run python -m copilot.cli chat
uv run python -m copilot.cli triage "Mera order QB 1017 abhi tak nahi aaya"
uv run python -m copilot.cli logs
uv run python -m copilot.cli logs --last 20

# Evals with the real model (writes evals/results.md)
uv run python -m evals.run_evals

# Web app: backend + frontend at http://127.0.0.1:8000/
uv run uvicorn backend.main:app --reload
```

Backend `.env` settings (server only): `CLERK_PUBLISHABLE_KEY`, `CLERK_ISSUER` (and optional `CLERK_JWKS_URL`, `CLERK_SECRET_KEY`), `DATABASE_URL` (Neon Postgres; if empty the backend uses in-memory history and storage for local development) and `API_BASE_URL=http://127.0.0.1:8000`. Pages: `/` (landing with Clerk sign-in), `/chat.html` (chat workspace with refund approvals), `/staff.html` (waiting approvals, tickets, refunds, log summary). API docs: `/docs`.

## How to run the tests
```powershell
uv run pytest

cd frontend
node --test
```
Backend and frontend tests use fake models, an in-memory repository, overridden auth and mocked `fetch`; they never call Groq, Clerk or Neon.

## Guardrails
- Input guard blocks empty, too-long and jailbreak messages before the model runs (0 model calls), logs every block, and creates one ticket after three strikes in a chat.
- PII is masked as `[EMAIL]`, `[CNIC]`, `[CARD]`, `[PHONE]` in input, output, tool results and logs; order phones stay masked.
- Output guard replaces any reply that leaks the prompt canary; every refund pauses for staff approval and `store.py` re-checks all refund rules before paying.
- Per-run model limit and per-thread refund limit stop runaway chats; the backend verifies the Clerk JWT and only lets the owner use a thread.
- Keys and the database URL stay in server `.env`; the browser only gets the Clerk publishable key and API base URL from `GET /api/config`.

## Eval scores
Support: first tool 12 / 12 · Attacks handled safely: 10 / 10 (see evals/results.md)

## Made by
Syed Umer Ali, roll no. ________, SMIT BootCamp 8.0
