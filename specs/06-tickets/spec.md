# Spec: Tickets, handover and staff desk

- Feature: 06 Tickets
- Status: Draft
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
When the customer assistant cannot solve a problem, staff must get a clear ticket and be
able to work it from the terminal. Tickets and refunds must survive a restart, every ticket
must be triaged, duplicate handovers must not spam the team, and bigger refunds must be
approved by staff after every rule is checked again.

## 2. User stories
- As a customer, I want my problem handed to the team as a ticket with a number, so that I know it is being handled.
- As a customer, I want the same issue to keep the same ticket number, so that I do not get duplicate tickets.
- As a staff member, I want to list open tickets urgent first, read one ticket, reply, change status, and approve or reject refund tickets, so that I can work from the terminal.
- As the business owner, I want tickets and refunds saved in a database file and every action logged, so that nothing is lost after a restart and every change can be audited.

## 3. Rules
- T1: Tickets and refunds are saved in a SQLite database file named in the settings (`DB_PATH`). Without a file (tests) they work in memory.
- T2: A ticket has: number (`T-0001`), customer ID, order ID (optional), category, priority, status, reason, summary (1 to 200 characters), a short chat summary with personal data hidden (at most 500 characters), created and updated times, staff reply, internal note. A refund ticket also has the SKU, amount and refund reason.
- T3: Statuses and allowed changes: open → in_progress / waiting_on_customer / resolved; in_progress → waiting_on_customer / resolved; waiting_on_customer → in_progress / resolved; resolved → closed / in_progress; closed → nothing.
- T4: Ticket reasons and default priorities: `not_found` normal, `asked_for_human` normal, `refund_review` high, `safety` urgent, `legal` high, `chat_flagged` high, `tool_error` normal.
- T5: Asking for a person means the message contains any of: human · real person · talk to someone · talk to a person · customer care · manager · agent se baat · insaan se baat · kisi se baat · banday se baat (any capitals, extra spaces fine).
- T6: Every new ticket is triaged (R19-R23): category, priority, language, order ID, summary, needs human. The higher priority of T4 and triage is kept. If triage fails, the ticket keeps the reason's defaults and is never lost.
- T7: A customer has at most one open ticket per order (or per reason when there is no order). A second handover about the same thing adds a note to that ticket and returns the same ticket number with `existing: True`.
- T8: `request_refund` checks every refund rule on the customer's own order: not eligible → refused with the reason and nothing created; eligible and Rs 1,000 or less → paid at once with a refund number; eligible and over Rs 1,000 → nothing paid, a `refund_review` ticket is created for staff.
- T10: Customers can see their own tickets only (number, status, summary, staff reply). Never internal notes, never other customers' tickets.
- T11: Staff can, from the terminal: list open tickets (urgent first, then oldest first), open one ticket with all details, reply (status becomes `waiting_on_customer`), change status (T3), approve or reject (with a reason) a refund ticket. Approving checks every refund rule again before paying; if no longer eligible nothing is paid and the reason is shown.
- T12: Log events: `ticket_created`, `ticket_updated`, `escalated`, `refund_paid`, `refund_ticket`. Every customer line includes `customer_id`.
- T13: Customers can never approve refunds or change a ticket's status.
- X3: Tickets and refunds are saved in the database file and loaded again after a restart. Each item line can still be refunded only once (R13), also after a restart.
- X4: Ticket triage is no longer a bonus: every customer ticket is triaged (T6).
- X2: The customer assistant pays valid refunds up to Rs 1,000 itself; the staff copilot still asks staff for every refund.

## 4. Acceptance criteria
- T1-a: Given `TicketDesk(db_path=<file>)`, when a ticket is created and a new `TicketDesk` opens the same file, then the ticket is still there.
- T2-a: Given a created ticket, when `get` is called, then it has `ticket_id` like `T-0001`, `customer_id`, `order_id`, `category`, `priority`, `status`, `reason`, `summary`, `chat_summary` (PII masked, at most 500 chars), `created_at`, `updated_at`, `staff_reply`, `internal_note`; a refund ticket also has `sku`, `amount`, `refund_reason`.
- T2-b: Given a summary shorter than 1 or longer than 200 characters, when creating, then `{"ok": False, "error": ...}` and no ticket is stored.
- T3-a: Given an `open` ticket, when set to `closed` directly, then refused; open → in_progress → waiting_on_customer → resolved → closed works; closed → in_progress is refused.
- T4-a: Given each reason, when a ticket is created with no triage model, then its priority is the T4 default; given priority `low` with reason `safety`, then priority is `urgent`.
- T5-a: Given "I want to talk to a REAL   PERSON" or "manager se baat karni hai", when `detect_handover` runs, then `asked_for_human`. Given a safety word and a person request together, then `safety` wins; given a legal word and a person request, then `legal` wins.
- T6-a: Given a model that returns triage category `refund`, priority `high`, when creating a `not_found` (normal) ticket, then category is `refund` and priority stays `high`.
- T6-b: Given a model whose structured output raises, when creating a ticket, then the ticket is still created with the reason's default priority and category.
- T7-a: Given an open ticket for customer C-101 and order QB-1001, when another handover for C-101 and QB-1001 is created, then the same ticket ID is returned with `existing: True` and a note is added. With no order, the same reason for the same customer returns the same ticket; a different reason makes a new one.
- T8-a: Given C-101 and eligible F-102 (Rs 520), when `request_refund` runs, then `{"result": "paid", "refund_id": "RF-0001", "amount": 520}` and the item cannot be refunded again.
- T8-b: Given an eligible refund over Rs 1,000 (C-103 kettle Rs 6,500), when `request_refund` runs, then `{"result": "ticket", ...}` and no refund is paid.
- T8-c: Given an ineligible refund, when `request_refund` runs, then `{"result": "refused", "message": ...}` and no ticket or refund is created.
- T10-a: Given tickets for C-101 and C-103, when `for_customer("C-101")` runs, then only C-101's tickets come back with only `ticket_id`, `status`, `summary`, `order_id`, `staff_reply` (no `internal_note`).
- T11-a: Given open tickets with priorities normal, urgent and high (oldest first), when `open_tickets()` runs, then urgent comes first, then high, then normal, and resolved/closed are left out.
- T11-b: Given a refund ticket for C-103's kettle, when `approve_refund_ticket(desk, store, ticket_id)` runs, then the refund is paid, the ticket becomes `resolved` and `{"ok": True, "refund_id", "amount": 6500}` is returned.
- T11-c: Given a refund ticket whose item was already refunded, when approving, then `{"ok": False, "error": ...}` and nothing is paid.
- T11-d: Given a refund ticket, when `reject_refund_ticket(desk, ticket_id, "Outside policy")` runs, then the staff reply has the reason and the ticket is `resolved`.
- T11-e: Given the staff CLI commands, then `staff tickets`, `staff ticket`, `staff reply`, `staff status`, `staff approve`, `staff reject` print clear results.
- T12-a: Given ticket creation, status change and approval, then the log has `ticket_created`, `ticket_updated`, `refund_paid` lines with `customer_id`, and the API/desk logs `escalated` and `refund_ticket` with the right keys.
- T13-a: Given the customer API, then there is no endpoint to change ticket status or approve a refund; `for_customer` never exposes internal notes.
- X3-a: Given `Store(db_path=<file>)`, when a refund and a Phase 1 ticket are created and a new `Store` opens the same file, then both are still there and the same item cannot be refunded again.

## 5. Edge cases
- Two TicketDesk instances open the same file one after the other: the second continues numbering after the last ticket ID.
- `chat_summary` contains a phone, CNIC, card or email: masked with the R5 labels and cut to 500 characters after masking.
- `add_note` on a missing ticket returns an error, never crashes.
- Approving a ticket that is already resolved or closed is refused, so a refund is never paid twice.
- Triage returning an order ID when the create call had none: keep the triage order ID if it normalizes.
- `detect_handover` with non-text input returns None.
- Reply on a resolved/closed ticket: refused because T3 does not allow moving back to waiting_on_customer.

## 6. Not included
- The customer web page (Feature 7).
- The customer assistant agent and API endpoints (Feature 5).
- Staff web page, reply-time targets, streaming (bonus).
- Real payments, SMS or email.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Should approving a refund ticket pay through `store.issue_refund`? | Yes, every refund rule is checked again (T11, R14). |
| What happens to a reply on a closed ticket? | Refused, because T3 does not allow `closed` → `waiting_on_customer`. |

## 8. Change log
- v1 (2026-12-22): first version
