# Tasks: Customer assistant and backend

- Plan: specs/05-customer-agent/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [ ] 1 (A1, A3): write `load_customers`, `check_login`, `CustomerContext` | Files: `copilot/customer_agent.py` | Done when: C-101/"4567" is True, wrong ID or digits is False, and the customer dict has `order_ids`.
- [ ] 2 (A4, A5, A7, T8): write the 8 tools and the A5 instructions | Files: `copilot/customer_agent.py` | Done when: the agent binds exactly the 8 names, another customer's order gives the same text as an unknown one, and `request_refund` pays ≤ Rs 1,000 and makes a `refund_review` ticket over Rs 1,000.
- [ ] 3 (A6, A9, G9, G13, G17): write the middleware, `build_customer_agent` and `chat_once` | Files: `copilot/customer_agent.py` | Done when: two chats do not share memory, sources/ticket come from tool results, the thread ID is `customer_id:chat_id`, and the model/tool limits are wired.
- [ ] 4 (A8-A12, T4, T9, G15, G16): write `create_app` and the five endpoints | Files: `copilot/api.py` | Done when: health, login, logout, chat and tickets work with fakes; wrong login gives the same 401; 5 wrong logins lock the ID; 21 messages in 10 minutes give 429; handover creates a ticket and the reply ends with the ticket line.
- [ ] 5 (manual): run `uv run uvicorn copilot.api:create_app --factory --reload` and try login + one chat in `/docs` | Files: none | Done when: endpoints answer as in the spec (needs real keys in `.env`).
- [ ] 6 (tests): write `tests/test_customer_agent.py` and `tests/test_api.py` (at the end, with the full test suite) | Files: `tests/test_customer_agent.py`, `tests/test_api.py` | Done when: `uv run pytest` is green offline.
- [ ] Last: run `uv run pytest`, set the spec status to Done | Done when: all tests are green
