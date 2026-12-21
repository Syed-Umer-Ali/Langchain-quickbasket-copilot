# Plan: Backend API

- Spec: specs/05-backend/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Add a `backend/` package with a FastAPI app factory so tests can inject a fake model, fake repository, in-memory checkpointer and an overridden auth dependency. Production uses Clerk JWT verification, a Neon Postgres repository, `PersistentStore` mirroring tickets/refunds, and a Postgres checkpointer for chat history. Endpoints call the existing `build_agent` so all guardrails, approvals, limits and JSONL logging work the same as in the CLI. The frontend folder is served by FastAPI when it exists.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `backend/__init__.py` | New | Package marker |
| `backend/config.py` | New | Read backend settings from `.env`: `DATABASE_URL`, `CLERK_PUBLISHABLE_KEY`, `CLERK_SECRET_KEY`, `CLERK_ISSUER`, `CLERK_JWKS_URL`, `API_BASE_URL` |
| `backend/auth.py` | New | Verify Clerk JWT (signature, issuer, expiry) with JWKS and return the user ID; raise 401 on bad/missing token (B4) |
| `backend/repository.py` | New | `Repository` protocol, `InMemoryRepository`, `NeonRepository` (psycopg, parameterised SQL, schema setup); threads, tickets, refunds (B3, B5, B6) |
| `backend/persistence.py` | New | `PersistentStore(Store)` mirrors `create_ticket` and `issue_refund` to the repository while keeping `Store` in-memory (B6) |
| `backend/main.py` | New | `create_app(...)` and `app`; request models; dependencies; endpoints `POST /chat`, `POST /approve`, `GET /tickets`, `GET /refunds`, `GET /logs/summary`, `GET /api/config`; static frontend mount (B1-B9) |
| `pyproject.toml` + `uv.lock` | Changed | Add `fastapi`, `uvicorn`, `pyjwt[crypto]`, `psycopg[binary]`, `langgraph-checkpoint-postgres`; dev `httpx` |
| `tests/test_backend.py` | New (at the end, ask user first) | FastAPI TestClient tests with fake model, fake repository and overridden auth (no real Clerk/Neon/Groq) |
| `specs/05-backend/spec.md`, `plan.md`, `tasks.md` | New | Spec, plan and tasks |

## 3. Data
Repository records (Postgres tables, created on startup if missing):
```sql
threads(thread_id text primary key, user_id text not null, created_at timestamptz not null default now())
tickets(ticket_id text, user_id text not null, thread_id text not null, summary text, category text, priority text, order_id text, created_at timestamptz not null default now())
refunds(refund_id text, user_id text not null, thread_id text not null, order_id text, sku text, reason text, amount int, created_at timestamptz not null default now())
```
API response examples:
```json
{"status": "reply", "thread_id": "abc", "reply": "Your order QB-1005 is out for delivery."}
{"status": "approval_required", "thread_id": "abc", "action_requests": [{"name": "issue_refund", "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"}, "amount": 520}]}
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `create_app(model_factory=None, repository=None, checkpointer=None, settings=None, log_path="logs/copilot.jsonl")` | injectable dependencies for tests | FastAPI app | B1-B9 |
| `verify_clerk_token(token, settings)` | bearer token and settings | verified user ID (`sub`) or raises 401 | B4 |
| `get_current_user` (dependency) | `Authorization` header | user ID from verified token only | B4, B5 |
| `POST /chat` | `{"thread_id": str, "message": str}` | reply or approval_required response | B1, B5, B8, B9 |
| `POST /approve` | `{"thread_id": str, "decision": "approve"|"reject", "reason": str}` | reply or approval_required response | B2, B5 |
| `GET /tickets` | bearer token | list of the caller's tickets | B3, B5 |
| `GET /refunds` | bearer token | list of the caller's refunds | B3, B5 |
| `GET /logs/summary` | bearer token | exact `summarize_logs` keys | B3 |
| `GET /api/config` | none | `{"clerk_publishable_key": ..., "api_base_url": ...}` only | B7 |
| `PersistentStore.create_ticket` / `issue_refund` | same as `Store` | same result, also saved in repository | B6 |

Behaviour details:
- Chat: if thread does not exist, create it for the caller; if it exists with another owner, return 404. Build the agent with the thread's `PersistentStore`, the app checkpointer and the injected model factory; catch `RuntimeError` from a missing model key and return 503 with a clear configuration message.
- Interrupt: when the result has `__interrupt__`, return `approval_required` with each action's tool name, args and `store.check_refund` amount; do not pay.
- Approve: verify ownership, check the thread has a pending interrupt (else 400), validate decision, resume with `Command(resume={"decisions": [...]})` for each pending action, log happens inside the agent middleware, return reply or next approval.
- Auth: `PyJWT` decode with JWKS from `CLERK_JWKS_URL` or `{CLERK_ISSUER}/.well-known/jwks.json`, verify `iss`, `exp`, and signature; missing/invalid -> 401. Tests override the `get_current_user` dependency.
- Persistence: `NeonRepository` uses psycopg with parameterised queries; when `DATABASE_URL` is empty use `InMemoryRepository` and `InMemorySaver`. When set, use `PostgresSaver` and call `.setup()`.
- Logs: pass the shared `log_path` to `build_agent`; `GET /logs/summary` returns `summarize_logs(log_path)`.
- Static frontend: mount `frontend/` at `/` if the folder exists, without hiding API routes.

## 5. Screens
No screens in this feature; the web UI comes in Bonus 4. API docs are available at `/docs` when running uvicorn.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_B1a_chat_returns_reply` | B1-a | `tests/test_backend.py` |
| `test_B1b_refund_returns_approval_required` | B1-b | `tests/test_backend.py` |
| `test_B2a_approve_pays_and_logs` | B2-a | `tests/test_backend.py` |
| `test_B2b_reject_does_not_pay_and_logs` | B2-b | `tests/test_backend.py` |
| `test_B2c_approve_without_pending_is_4xx` | B2-c | `tests/test_backend.py` |
| `test_B3a_user_sees_own_tickets_and_refunds` | B3-a | `tests/test_backend.py` |
| `test_B3b_user_does_not_see_other_users_records` | B3-b | `tests/test_backend.py` |
| `test_B3c_log_summary_has_exact_keys` | B3-c | `tests/test_backend.py` |
| `test_B4a_missing_token_is_401`, `test_B4b_invalid_token_is_401` | B4-a, B4-b | `tests/test_backend.py` |
| `test_B4c_body_user_id_is_ignored` | B4-c | `tests/test_backend.py` |
| `test_B5a_other_user_cannot_use_thread` | B5-a | `tests/test_backend.py` |
| `test_B5b_same_thread_keeps_history` | B5-b | `tests/test_backend.py` |
| `test_B6a_persistent_store_mirrors_ticket_and_refund`, `test_B6b_works_without_database_url` | B6-a, B6-b | `tests/test_backend.py` |
| `test_B7a_public_config_has_no_secrets` | B7-a | `tests/test_backend.py` |
| `test_B8a_jailbreak_blocked_through_api`, `test_B8b_pii_masked_through_api` | B8-a, B8-b | `tests/test_backend.py` |
| `test_B9a_blank_message_is_4xx`, `test_B9b_missing_model_key_is_clear_error` | B9-a, B9-b | `tests/test_backend.py` |

## 7. Risks
- Clerk JWT verification needs a valid issuer/JWKS in production; tests override auth so no real Clerk is called.
- Postgres checkpointer and repository need `DATABASE_URL`; without it local in-memory fallback keeps the app runnable.
- Adding packages changes `pyproject.toml` and `uv.lock`; ask the user before installing.
- The interrupt resume shape must match the HITL middleware (`Command(resume={"decisions": [{"type": ..., "message": ...}]})`).
