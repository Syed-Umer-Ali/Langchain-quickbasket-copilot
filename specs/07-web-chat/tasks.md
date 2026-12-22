# Tasks: Customer web chat

- Plan: specs/07-web-chat/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (W8): create the page shell, styles and public config | Files: `web/index.html`, `web/styles.css`, `web/config.js` | Done when: the page opens at `/` with login and chat screens, responsive on a 360px screen, and contains no keys.
- [x] 2 (W1, W2, W7): write the API client with token storage and error parsing | Files: `web/api.js` | Done when: login/logout/chat/tickets calls use the backend URL, Bearer token from sessionStorage, and readable error messages.
- [x] 3 (W1-W7): write the UI logic: login, send with typing state, replies, sources, ticket badge, my tickets, talk to a person, new chat, logout | Files: `web/app.js` | Done when: all flows work against `create_app` with fakes and network errors show a friendly message.
- [x] 4 (W8): serve `web/` from FastAPI after the API routes | Files: `copilot/api.py` | Done when: `GET /` returns the page and `/api/*` still works.
- [ ] 5 (manual): start the backend and try login, chat, sources, ticket, my tickets, talk to a person, new chat, logout in the browser at desktop and phone width | Files: none | Done when: every flow matches W1-W8 (needs real keys for real answers).
- [ ] 6 (tests): write `tests/test_web.py` and `frontend/tests/web.test.js` (at the end, with the full test suite) | Files: `tests/test_web.py`, `frontend/tests/web.test.js` | Done when: `uv run pytest` and `cd frontend && node --test` are green offline.
- [ ] Last: run `uv run pytest` and `cd frontend && node --test`, set the spec status to Done | Done when: all tests are green
