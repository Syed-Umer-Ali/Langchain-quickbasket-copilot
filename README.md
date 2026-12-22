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
- [x] Phase 2: customer assistant (RAG help search, login, chat, tickets, web chat)
- [x] Phase 2: guardrails and evals (E1-E3)
- [x] Phase 2: Vercel deployment setup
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

# Phase 2: customer assistant backend + web chat at http://127.0.0.1:8000/
uv run python -m copilot.cli rebuild-index
uv run uvicorn copilot.api:create_app --factory --reload

# Phase 2: staff ticket commands (uses DB_PATH)
uv run python -m copilot.cli staff tickets
uv run python -m copilot.cli staff ticket T-0001
uv run python -m copilot.cli staff reply T-0001 "Your rider is on the way"
uv run python -m copilot.cli staff status T-0001 resolved
uv run python -m copilot.cli staff approve T-0001
uv run python -m copilot.cli staff reject T-0001 "Outside policy"

# Phase 2: evals with the real model and embeddings (writes evals/results_phase2.md)
uv run python -m evals.run_phase2
```

Phase 2 settings in `.env` (server only, never commit): `GOOGLE_API_KEY`, `EMBEDDING_MODEL=gemini-embedding-001`, `EMBEDDING_DIM=768`, `QDRANT_URL` (empty = local folder), `QDRANT_API_KEY`, `QDRANT_PATH=qdrant_data`, `QDRANT_COLLECTION=quickbasket_help`, `MIN_SCORE=0.6`, `DB_PATH=db/quickbasket.db`, `LOG_PATH=logs/copilot.jsonl`, `FRONTEND_ORIGIN=http://localhost:3000` (comma-separated origins allowed), `MAX_MESSAGES_PER_10_MIN=20`. Customer login uses the customer ID and last 4 phone digits from `data/customers.json` (for example `C-101` / `4567`). The web chat is served by FastAPI at `/`, API docs are at `/docs`.

Phase 1 staff backend `.env` settings (server only): `CLERK_PUBLISHABLE_KEY`, `CLERK_ISSUER` (and optional `CLERK_JWKS_URL`, `CLERK_SECRET_KEY`), `DATABASE_URL` (Neon Postgres; if empty the backend uses in-memory history and storage for local development) and `API_BASE_URL=http://127.0.0.1:8000`. Pages: `/` (landing with Clerk sign-in), `/chat.html` (chat workspace with refund approvals), `/staff.html` (waiting approvals, tickets, refunds, log summary). API docs: `/docs`.

## Deploy on Vercel
- **Backend (and web chat)**: create a Vercel project with root directory `quickbasket-copilot`. `vercel.json` sends every request to `api/index.py`, which lazily builds the FastAPI app on the first request and serves the `web/` chat UI at `/`. `requirements.txt` is exported from `uv` runtime dependencies.
- Set these Vercel environment variables: `GROQ_API_KEY`, `MODEL`, `GOOGLE_API_KEY`, `EMBEDDING_MODEL`, `EMBEDDING_DIM`, `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_COLLECTION`, `MIN_SCORE`, `FRONTEND_ORIGIN` (your frontend URL, comma-separated if more than one), `MAX_MESSAGES_PER_10_MIN`. When `DB_PATH`, `LOG_PATH` or `QDRANT_PATH` are left empty, Vercel runs use writable `/tmp` paths automatically; you can also set `DB_PATH=/tmp/quickbasket.db` and `LOG_PATH=/tmp/copilot.jsonl` explicitly.
- Before the first deploy, build the help index into your Qdrant Cloud cluster from your machine (set `GOOGLE_API_KEY`, `QDRANT_URL`, `QDRANT_API_KEY` in `.env` and run `uv run python -m copilot.cli rebuild-index`).
- **Frontend**: it is served by the backend at `/` with no extra project. To host `web/` as a separate static Vercel project instead, set its root directory to `quickbasket-copilot/web` and put your backend URL in `web/config.js` (`API_BASE_URL`), then add that frontend origin to `FRONTEND_ORIGIN` on the backend. `web/` never contains secrets.
- `/tmp` on Vercel is ephemeral: tickets, refunds and JSONL logs can reset on a cold start. The demo data and Qdrant Cloud help index are unaffected. For permanent tickets/refunds, point the app at a hosted database later.

## How to run the tests
```powershell
uv run pytest

cd frontend
node --test
```
Backend, frontend and Phase 2 tests use fake models, fake embeddings, in-memory Qdrant, an in-memory SQLite ticket desk, an in-memory repository, overridden auth and mocked `fetch`; they never call Groq, Gemini, Qdrant Cloud, Clerk or Neon.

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
