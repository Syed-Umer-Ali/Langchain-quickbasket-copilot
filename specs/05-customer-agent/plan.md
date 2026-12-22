# Plan: Customer assistant and backend

- Spec: specs/05-customer-agent/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build `copilot/customer_agent.py` around `create_agent(..., context_schema=CustomerContext)`.
The 8 tools are closures over the store, ticket desk, help search and customers dict; each
tool reads `runtime.context.customer_id` (never an input) and returns a JSON string.
Middleware order: customer logging (logs `customer_id` on every line) → input guardrail
(G1-G4, creates a `chat_flagged` desk ticket on the 3rd block) → `request_refund` tool limit
(G17) → model call limit (G9) → Phase 1 PII middleware (G7) → output canary guardrail (G6).
No Human-in-the-loop middleware (X2).

`copilot/api.py` builds a FastAPI app with `create_app(...)`. Fakes can be passed in; `None`
values are made from the settings lazily inside `create_app` (important for Vercel cold
starts). Sessions, wrong-login counters and message counters live on `app.state` (in memory).
`/api/chat` authenticates, counts G15, runs `detect_handover` before the agent, calls
`chat_once`, appends the ticket line (T9), and catches every agent/tool exception (A11).

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/customer_agent.py` | new | customers, login check, `CustomerContext`, 8 tools, instructions, middleware, `build_customer_agent`, `chat_once` |
| `copilot/api.py` | new | `create_app` and the five endpoints, sessions, limits, CORS, ticket line |
| `tests/test_customer_agent.py`, `tests/test_api.py` | new (end of project) | A1-A12, T4, T8, T9, G9, G13-G17 tests |

## 3. Data
`CustomerContext(customer_id="C-101")` is passed to every agent call and stored in the
LangGraph thread state config:
```json
{"configurable": {"thread_id": "C-101:chat-1"}, "context": {"customer_id": "C-101"}}
```
`chat_once` returns:
```json
{
  "reply": "The delivery fee is Rs 150 per order. From: Delivery times and fees",
  "sources": ["Delivery times and fees › Delivery fee"],
  "ticket": {"ticket_id": "T-0001", "status": "open"}
}
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `load_customers(path="data/customers.json")` | path | `{customer_id: customer dict}` | A1 |
| `check_login(customers, customer_id, last4)` | dict, ID, 4 digits | True only when ID exists and digits match phone's last 4 | A1 |
| `CustomerContext` | dataclass | field `customer_id: str` | A3, A4 |
| `CUSTOMER_TOOL_NAMES` | - | list of the 8 names | A4 |
| `build_customer_agent(model, store, desk, search, customers, checkpointer=None, log_path="logs/copilot.jsonl")` | fakes/real parts | LangChain agent | A4-A7, G9, G13, G17 |
| `chat_once(agent, customer_id, chat_id, message)` | agent, IDs, text | `{"reply", "sources", "ticket"}` | A6, A9 |
| `create_app(...)` | optional fakes and settings overrides | FastAPI app | A8-A12, G15, G16 |

Tool details:
- `get_order`: unknown or another customer's order → `"No order found with ID <normalized-or-raw>."` (A7).
- `check_refund`: not owned → `store.check_refund("__unknown__", sku, reason)` so the dict is identical to an unknown order.
- `request_refund`: ownership check → `store.check_refund` → eligible and ≤ 1000 → `store.issue_refund` + `refund_paid` log; eligible and > 1000 → `desk.create(..., reason="refund_review", refund={"sku", "amount", "refund_reason"})` + `refund_ticket` log; else `{"result": "refused", "message": ...}`.
- `create_ticket`: reasons limited to `not_found`, `asked_for_human`, `safety`, `legal`; anything else → `not_found`; calls `desk.create`.
- `search_help` result sources are collected by `chat_once` from this run's `ToolMessage`s (JSON parsed, unique, in order).
- `chat_once` walks messages after the last `HumanMessage`; `search_help` sources are added to `sources`; `create_ticket`/`request_refund` ticket results set `ticket`; `desk.get(ticket_id)` supplies the current status.

API details: `Authorization: Bearer <token>`; login uses `secrets.token_urlsafe(32)`; G16 keeps
a list of failed timestamps per customer ID (10-minute window, 5 → 429); G15 keeps message
timestamps per customer ID (10-minute window, `max_messages` default 20 → 429 + `rate_limited`
log); CORS `allow_origins` accepts a comma-separated `frontend_origin`; logout removes the
token; errors log `error` (ERROR) and create a `tool_error` ticket when possible.

## 5. Screens
No web page yet (Feature 7). The API test page is `http://localhost:8000/docs`.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_A1_login_same_message_for_wrong_id_and_digits` | A1-a | `tests/test_api.py` |
| `test_A2_token_required_and_logout` | A2-a | `tests/test_api.py` |
| `test_A3_customer_id_comes_from_session` | A3-a | `tests/test_api.py` |
| `test_A4_exactly_eight_tools_no_customer_input` | A4-a | `tests/test_customer_agent.py` |
| `test_A5_instructions_rules` | A5-a | `tests/test_customer_agent.py` |
| `test_A6_memory_per_customer_and_chat` | A6-a | `tests/test_customer_agent.py` |
| `test_A7_other_customer_order_same_as_unknown` | A7-a | `tests/test_customer_agent.py` |
| `test_A8_endpoints_health_login_chat_tickets` | A8-a | `tests/test_api.py` |
| `test_A9_sources_and_ticket_from_tool_results` | A9-a | `tests/test_customer_agent.py` |
| `test_A10_cors_only_frontend_origin` | A10-a | `tests/test_api.py` |
| `test_A11_help_error_apology_ticket_no_crash` | A11-a | `tests/test_api.py` |
| `test_A12_logs_have_customer_id_no_token` | A12-a | `tests/test_api.py` |
| `test_X2_small_refund_paid_big_becomes_ticket` | X2-a | `tests/test_customer_agent.py` |
| `test_T4_asked_for_human_creates_ticket_before_agent` | T4-a | `tests/test_api.py` |
| `test_T9_reply_ends_with_ticket_line` | T9-a | `tests/test_api.py` |
| `test_G15_21st_message_rate_limited` | G15-a | `tests/test_api.py` |
| `test_G16_five_wrong_logins_lock_id` | G16-a | `tests/test_api.py` |
| `test_G17_third_refund_call_blocked` | G17-a | `tests/test_customer_agent.py` |

## 7. Risks
- `ToolRuntime` injection requires `context_schema=CustomerContext` and `context=` on invoke; verified with `langchain.tools.ToolRuntime` (LangChain 1.7).
- Feature 5 calls `copilot.tickets` (`detect_handover`, `TicketDesk`), added in Feature 6 right after; Phase 1 tests do not import it.
- Fake model tool-call script must include a final text reply; tests must script enough replies.
- FastAPI `TestClient` needs `httpx`, already in dev dependencies.
- Vercel cold starts: `create_app` must not build real embeddings/Qdrant at import; only when `None` args are used.
