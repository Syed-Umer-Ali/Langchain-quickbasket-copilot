# Plan: Tickets, handover and staff desk

- Spec: specs/06-tickets/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
`copilot/tickets.py` holds plain-Python rules (`REASONS`, `STATUSES`, `MOVES`,
`detect_handover`) and a `TicketDesk` backed by SQLite (`:memory:` for tests, `DB_PATH` for
real runs). `create` validates, deduplicates open tickets (T7), runs optional triage (T6,
failures fall back to defaults), stores masked `chat_summary` and logs `ticket_created`.
`Store` gains an optional `db_path` that saves refunds and Phase 1 tickets in SQLite so they
survive a restart (X3). The CLI gets the `staff` subcommands. `api.py` switches its default
store/desk to the SQLite file.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/tickets.py` | new | constants, `detect_handover`, `TicketDesk`, `approve_refund_ticket`, `reject_refund_ticket` |
| `copilot/store.py` | changed | optional `db_path` SQLite persistence for refunds and Phase 1 tickets |
| `copilot/cli.py` | changed | `staff tickets/ticket/reply/status/approve/reject` |
| `copilot/api.py` | changed | default `Store(db_path=...)` and `TicketDesk(db_path=..., model=..., log_path=...)` |
| `tests/test_tickets.py` | new (end of project) | T1-T13, X2, X3 tests |

## 3. Data
SQLite tables:
```sql
tickets(ticket_id TEXT PRIMARY KEY, customer_id TEXT, order_id TEXT,
        category TEXT, priority TEXT, status TEXT, reason TEXT, summary TEXT,
        chat_summary TEXT, created_at TEXT, updated_at TEXT, staff_reply TEXT,
        internal_note TEXT, refund_sku TEXT, refund_amount INTEGER,
        refund_reason TEXT, language TEXT, needs_human INTEGER)
refunds(refund_id TEXT PRIMARY KEY, order_id TEXT, sku TEXT, reason TEXT, amount INTEGER)
phase1_tickets(ticket_id TEXT PRIMARY KEY, summary TEXT, category TEXT,
               priority TEXT, order_id TEXT)
```
`TicketDesk.get` returns the T2 fields plus `sku`, `amount`, `refund_reason`,
`refund_sku`, `refund_amount`, `language`, `needs_human`. `for_customer` returns only the
five T10 keys.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `detect_handover(text)` | message | `"safety"`, `"legal"`, `"asked_for_human"` or None, in that order | T4, T5 |
| `TicketDesk(db_path=":memory:", model=None, log_path=None)` | settings | desk object | T1 |
| `desk.create(customer_id, reason, summary, category="other", priority=None, order_id=None, chat_summary="", refund=None)` | fields | `{"ok": True, "ticket_id", "status", "existing"}` or `{"ok": False, "error"}` | T2, T4, T6, T7 |
| `desk.get(ticket_id)` | ID | dict or None | T2 |
| `desk.for_customer(customer_id)` | ID | list of 5-key dicts | T10 |
| `desk.open_tickets()` | - | open/in_progress/waiting tickets, urgent first, oldest first | T11 |
| `desk.set_status(ticket_id, status)` | ID, status | `{"ok": True}` or error | T3 |
| `desk.reply(ticket_id, text)` | ID, text | `{"ok": True}` or error; status becomes waiting_on_customer | T11 |
| `desk.add_note(ticket_id, text)` | ID, text | `{"ok": True}` or error | T7 |
| `approve_refund_ticket(desk, store, ticket_id)` | desk, store, ID | `{"ok": True, "refund_id", "amount"}` or error | T11 |
| `reject_refund_ticket(desk, ticket_id, reason)` | desk, ID, reason | `{"ok": True}` or error; reply + resolved | T11 |
| `Store(data_dir="data", today=None, db_path=None)` | settings | store with SQLite persistence when `db_path` is set | X3 |

Triage: `create` calls `triage_message(text, desk.model)` when a model is present; the
ticket keeps the higher of the reason priority, the given priority and the triage priority.
On any exception the ticket is created with the reason defaults. Existing open ticket (T7):
same customer and same order (or same reason when order is None), status not in
`resolved`/`closed`; adds an internal note, updates `updated_at`, logs `ticket_updated`,
returns the existing ticket with `existing: True`.

Staff CLI: `staff` subparser with nested subcommands; uses `DB_PATH` and `logs/copilot.jsonl`.
`approve` builds `Store(db_path=db_path())` and `TicketDesk(db_path=db_path(), log_path=...)`
and calls `approve_refund_ticket`; prints `refund_id` and `amount` or the error.

## 5. Screens
Terminal only:
- `uv run python -m copilot.cli staff tickets` prints open tickets with priority, status, ID, customer and summary.
- `staff ticket T-0001` prints every field.
- `staff reply/status/approve/reject` print the result.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_T1_ticket_survives_new_desk` | T1-a | `tests/test_tickets.py` |
| `test_T2_ticket_fields_and_masked_chat_summary` | T2-a | `tests/test_tickets.py` |
| `test_T2_summary_length_validation` | T2-b | `tests/test_tickets.py` |
| `test_T3_status_moves` | T3-a | `tests/test_tickets.py` |
| `test_T4_reason_priorities_and_higher_wins` | T4-a | `tests/test_tickets.py` |
| `test_T5_detect_handover_order_and_phrases` | T5-a | `tests/test_tickets.py` |
| `test_T6_triage_sets_category_and_keeps_higher_priority` | T6-a | `tests/test_tickets.py` |
| `test_T6_triage_failure_keeps_ticket` | T6-b | `tests/test_tickets.py` |
| `test_T7_duplicate_open_ticket_gets_note` | T7-a | `tests/test_tickets.py` |
| `test_T8_small_refund_paid_and_single_use` | T8-a | `tests/test_tickets.py` |
| `test_T8_over_1000_becomes_refund_ticket` | T8-b | `tests/test_tickets.py` |
| `test_T8_ineligible_refused` | T8-c | `tests/test_tickets.py` |
| `test_T10_for_customer_only_public_fields` | T10-a | `tests/test_tickets.py` |
| `test_T11_open_tickets_order` | T11-a | `tests/test_tickets.py` |
| `test_T11_approve_pays_and_resolves` | T11-b | `tests/test_tickets.py` |
| `test_T11_approve_refuses_when_already_refunded` | T11-c | `tests/test_tickets.py` |
| `test_T11_reject_replies_and_resolves` | T11-d | `tests/test_tickets.py` |
| `test_T11_cli_staff_commands` | T11-e | `tests/test_tickets.py` |
| `test_T12_ticket_logs` | T12-a | `tests/test_tickets.py` |
| `test_T13_no_customer_approval_endpoint` | T13-a | `tests/test_tickets.py` |
| `test_X3_store_persists_refunds_and_tickets` | X3-a | `tests/test_tickets.py` |

## 7. Risks
- SQLite connections with FastAPI threads: `check_same_thread=False` plus a lock.
- Triage with `FakeChatModel` needs `structured=[...]`; when no structured reply is scripted the exception is caught and defaults are used.
- PII masking before truncating `chat_summary` so a cut number never leaks.
- CLI tests use `tmp_path` for the DB and log file.
