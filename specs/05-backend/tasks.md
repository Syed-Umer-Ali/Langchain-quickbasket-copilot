# Tasks: Backend API

- Plan: specs/05-backend/plan.md

> Each task takes 30 minutes or less. Per the user's instruction for this bonus: code first, tests at the end after asking the user. Tick [x] only when the check passes.

- [x] 1 (B4, B7): backend settings and public config | Files: backend/__init__.py, backend/config.py | Done when: settings read from `.env` and `/api/config` returns only publishable key and API base URL
- [x] 2 (B4): Clerk JWT verification dependency | Files: backend/auth.py | Done when: missing/invalid token gives 401 and valid token returns `sub` as user ID
- [x] 3 (B3, B5, B6): repository and PersistentStore | Files: backend/repository.py, backend/persistence.py | Done when: in-memory and Neon repositories implement threads/tickets/refunds; PersistentStore mirrors tickets and refunds
- [x] 4 (B1, B8, B9): app factory, `/chat` and error handling | Files: backend/main.py | Done when: chat runs the agent with guardrails, returns reply or approval_required, and handles bad input/missing key cleanly
- [x] 5 (B2, B5): `/approve` and thread ownership | Files: backend/main.py | Done when: owner can approve/reject a pending refund, non-owner is refused, and decisions are logged
- [x] 6 (B3): `/tickets`, `/refunds`, `/logs/summary` | Files: backend/main.py | Done when: caller sees only own tickets/refunds and summary has exact keys
- [x] 7 (B6, frontend prep): Postgres checkpointer, static frontend mount, packages | Files: pyproject.toml, uv.lock, backend/main.py | Done when: app uses Postgres when `DATABASE_URL` is set, falls back to memory otherwise, and serves `frontend/` if present
- [ ] 8 (B1-B9): tests at the end (ask user first) | Files: tests/test_backend.py | Done when: backend tests pass with fake model/repository/auth and full `uv run pytest` is green
- [ ] Last: hand check with uvicorn, set spec status Done | Done when: app starts, `/api/config` and protected endpoints respond, tests green, PR merged
