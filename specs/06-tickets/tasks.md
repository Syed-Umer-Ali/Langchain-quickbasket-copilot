# Tasks: Tickets, handover and staff desk

- Plan: specs/06-tickets/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (T4, T5): write `REASONS`, `STATUSES`, `MOVES` and `detect_handover` | Files: `copilot/tickets.py` | Done when: safety wins over legal and asked_for_human, and all T5 phrases match with extra spaces and any case.
- [x] 2 (T1, T2, T3, T6, T7): write `TicketDesk` create/get/for_customer/open_tickets/set_status/reply/add_note with SQLite and triage | Files: `copilot/tickets.py` | Done when: tickets survive a new desk on the same file, duplicate open tickets reuse the ID with a note, and triage failure still creates the ticket.
- [x] 3 (T11): write `approve_refund_ticket` and `reject_refund_ticket` | Files: `copilot/tickets.py` | Done when: approve re-runs `store.issue_refund`, resolves the ticket, and refuses when ineligible or already resolved.
- [x] 4 (X3): add optional `db_path` SQLite persistence to `Store` | Files: `copilot/store.py` | Done when: refunds and Phase 1 tickets are loaded by a new `Store` on the same file, and the same item cannot be refunded twice after a restart.
- [x] 5 (T11): add the `staff` CLI commands | Files: `copilot/cli.py` | Done when: `staff tickets`, `ticket`, `reply`, `status`, `approve`, `reject` run against `DB_PATH` and print clear results.
- [x] 6 (X3, T12): wire `create_app` defaults to the SQLite store and desk | Files: `copilot/api.py` | Done when: the backend uses `DB_PATH` and logs through the desk.
- [ ] 7 (manual): try C-101 milk Rs 520 auto-paid, C-103 kettle Rs 6,500 ticket, approve, duplicate "real person", shock ticket, and restart persistence | Files: none | Done when: all six behave as in the brief (needs real keys).
- [x] 8 (tests): write `tests/test_tickets.py` (at the end, with the full test suite) | Files: `tests/test_tickets.py` | Done when: `uv run pytest` is green offline.
- [x] Last: run `uv run pytest`, set the spec status to Done | Done when: all tests are green
