# Plan: Support chat agent and logs

- Spec: specs/02-agent-logs/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
- Build `copilot/logs.py` first as a pure-Python, dependency-free logging layer: `log_event` validates level, masks PII recursively, redacts environment secret values, cuts message text (500) / blocked text (200), writes one JSON line with `time`, `level`, `event` and optional `thread_id`; `summarize_logs` counts the exact contract keys.
- Build `copilot/agent.py` with LangChain 1.x `create_agent`: five `@tool` closures bound to the passed `store` (no globals), a system prompt that reads `data/policies.md` plus the R25/R28 behaviours, LangGraph `InMemorySaver` when no checkpointer is passed, and one custom `AgentMiddleware` (`_ToolLoggingMiddleware`) that logs `message_in` in `before_agent`, `message_out` in `after_agent`, and wraps every tool call in `wrap_tool_call` for timing, masked args, `ok`, plus catching exceptions into a `ToolMessage(status="error")` and an `error` log line (R28).
- Build `copilot/cli.py` with argparse subcommands `chat` and `logs`: `chat` streams agent updates, prints each tool call while working, prints the reply only after the stream ends, handles `new`/`exit`/end-of-input; `logs` prints the summary or the last N readable lines.
- Feature 2 middleware order: `[_ToolLoggingMiddleware]`. Feature 3 will place input guardrail, PII, HITL, limits and output checks around it and record the new order in the Feature 3 plan.
- No guardrail or approval logic in this feature; hidden Feature 3 tests can wrap the same five tools and store.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/logs.py` | New | `log_event`, `summarize_logs`, `read_logs`, `format_log_line`, `format_summary`, recursive PII/secret masking and per-event truncation |
| `copilot/agent.py` | New | `TOOL_NAMES`, `build_agent`, five store tools, system prompt from `data/policies.md`, `_ToolLoggingMiddleware`, tool error handling |
| `copilot/cli.py` | New | `main`, `run_chat`, `run_logs`, `_new_thread_id`; `python -m copilot.cli chat` and `logs [--last N]` |
| `tests/test_logs.py` | New | L1 to L8 tests: direct `log_event`/`summarize_logs`, agent logging integration, CLI logs |
| `tests/test_agent.py` | New | R24 to R29 tests: tools, prompt, memory, CLI chat, tool errors, settings independence |
| `specs/02-agent-logs/spec.md` | Changed (status) | Status Draft → Checked → Done |
| `specs/02-agent-logs/tasks.md` | New/changed | Tick tasks when checks pass |

## 3. Data
- Log line (one JSON object per line, UTF-8, `ensure_ascii=False`):
```json
{"time": "2026-12-21T14:05:09", "level": "INFO", "event": "tool_call", "thread_id": "3f2a9c0d", "tool": "get_order", "args": {"order_id": "QB-1001"}, "ok": true, "ms": 2}
```
- Summary dict (exact keys and order):
```json
{"messages_in": 0, "messages_out": 0, "tool_calls": 0, "tool_errors": 0, "blocked": 0, "refunds_approved": 0, "refunds_rejected": 0, "errors": 0}
```
- Tool result text given to the model: `json.dumps(result, ensure_ascii=False)` for dict/list results; `"Order not found."` when `store.get_order` returns `None`; for a store exception the middleware returns a `ToolMessage(content="Tool <name> failed. Apologise to the customer and offer to create a ticket.", status="error")`.
- Agent state: LangGraph `AgentState` messages only; chat memory keyed by `config["configurable"]["thread_id"]` through the checkpointer (`InMemorySaver()` by default).

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `log_event(path, event, level="INFO", **fields)` | file path, event name, level, any details | dict written as one JSON line; creates folder | L1, L2, L3, L4, L6 |
| `summarize_logs(path)` | file path | dict with exactly the 8 contract counts; missing file = zeros | L7 |
| `read_logs(path, last=None)` | file path, optional line count | list of parsed dicts (oldest → newest), skipping blank/corrupt lines | L7, L8 |
| `format_log_line(record)` | one parsed log dict | readable single line: time, level, event, `thread_id`, then other fields as `key=value` | L8 |
| `format_summary(summary)` | summary dict | 8 readable labelled lines | L8 |
| `TOOL_NAMES` | none | `["get_order", "find_products", "check_refund", "issue_refund", "create_ticket"]` | R24 |
| `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")` | chat model, store, optional checkpointer, log path | LangChain agent graph with the 5 tools, prompt, logging and error handling; default `InMemorySaver` | R24, R25, R26, R28, R29 |
| `run_chat(model, store, *, log_path="logs/copilot.jsonl", checkpointer=None, input_fn=input, print_fn=print)` | model, store, I/O hooks for tests | runs the terminal staff chat loop | R27 |
| `run_logs(last=None, log_path="logs/copilot.jsonl", print_fn=print)` | optional N, log path, print hook | prints summary or last N readable lines; returns 0 | L8 |
| `main(argv=None)` | CLI args | exit code | R27, L8 |

- Internal helpers in `logs.py`: `_secret_values()` (reads non-empty `GROQ_API_KEY`, `GOOGLE_API_KEY`, `CLERK_SECRET_KEY`, `DATABASE_URL` from env), `_mask_value(value)` (recursive over dict/list/tuple; masks strings via `copilot.safety.mask_pii`, replaces secret values with `[SECRET]`), `_truncate_fields(event, fields)` (top-level `text` capped at 500 for `message_in`/`message_out`, 200 for `guardrail_blocked`), `_now_iso()` (`datetime.now().isoformat(timespec="seconds")`).
- Internal helpers in `agent.py`: `_build_system_prompt()` (reads `data/policies.md` from project root + R25/R28 instructions), `_message_text(message)` (string or content-block list → text), `_thread_id()` (`get_config()["configurable"].get("thread_id")`), `_make_tools(store)` (five `@tool` closures with exact names/inputs/docstrings), `_ToolLoggingMiddleware` (`before_agent`, `after_agent`, `wrap_tool_call`), `_result_ok(result)` (false for `{"ok": False, ...}` or error ToolMessage, else true).
- Tool detail:
  | Tool | Signature | Store call | Text result |
  |---|---|---|---|
  | `get_order` | `(order_id: str)` | `store.get_order(order_id)` | JSON order or `"Order not found."` |
  | `find_products` | `(query: str)` | `store.find_products(query)` | JSON list (max 5) |
  | `check_refund` | `(order_id: str, sku: str, reason: str)` | `store.check_refund(...)` | JSON eligible/amount/message |
  | `issue_refund` | `(order_id: str, sku: str, reason: str)` | `store.issue_refund(...)` | JSON ok/refund_id/amount or ok/error |
  | `create_ticket` | `(summary: str, category: str, priority: str, order_id: str \| None = None)` | `store.create_ticket(...)` | JSON ok/ticket_id or ok/error |
- System prompt content: the full `data/policies.md` text, followed by rules: use tools for every order fact and never invent an order fact; check a refund with the check tool before promising it; reply in the customer's language (English, Urdu or Roman Urdu); talk only about QuickBasket and politely refuse unrelated topics; create a ticket with the ticket tool when you cannot solve a problem; if a tool returns an error, apologise to the customer, offer to create a ticket, and continue helping. (Feature 3 adds the security paragraph and canary line.)
- `before_agent`: log `message_in` with the last human message's text and `chars=len(original_text)` and current `thread_id`.
- `after_agent`: find the last AI message with non-empty text and log `message_out` with its text and `thread_id`.
- `wrap_tool_call`: start timer; call handler; compute `ok`; log `tool_call` with masked `args`, `ok`, integer/rounded `ms`; on exception log `tool_call` with `ok=false`, `ms`, then `error` with `where=tool_name` and `error="Type: message"`, and return error `ToolMessage` (never re-raise); on business `{"ok": False}` no `error` event.
- CLI chat: `thread_id = uuid4().hex`; read line (strip); `exit`/`quit` → break (no model call); `new` → fresh thread id + message; else stream `agent.stream({"messages": [{"role": "user", "content": text}]}, config={"configurable": {"thread_id": thread_id}}, stream_mode="updates")`; print `  -> tool <name> <args>` when a model chunk has tool calls; remember last final AI text; after stream ends print `Copilot: <reply>`; EOF/KeyboardInterrupt → clean stop.
- CLI logs: `logs` → `run_logs(None)`; `logs --last N` → parse int (`argparse`); N ≤ 0 prints nothing; missing file summary prints zeros; `--last` with non-integer exits non-zero via argparse.

## 5. Screens
- Terminal staff chat:
```
QuickBasket support chat. Type new for a new chat, exit to stop.
You: where is qb1001
  -> tool get_order {'order_id': 'qb1001'}
Copilot: Order QB-1001 was delivered on 2026-12-20...
You: exit
```
- Terminal logs summary:
```
messages in: 2
messages out: 1
tool calls: 2
tool errors: 1
blocked: 0
refunds approved: 0
refunds rejected: 0
errors: 1
```
- Terminal `logs --last 2`:
```
2026-12-21T14:05:09 INFO tool_call thread_id=t1 tool=get_order args={'order_id': 'QB-1001'} ok=True ms=2
2026-12-21T14:05:09 INFO message_out thread_id=t1 text=Order QB-1001 was delivered.
```

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_R24a_exactly_five_tools_with_docstrings` | R24-a | `tests/test_agent.py` |
| `test_R24b_get_order_tool_returns_masked_order` | R24-b | `tests/test_agent.py` |
| `test_R24c_get_order_tool_not_found_text` | R24-c | `tests/test_agent.py` |
| `test_R24d_find_products_tool_returns_products` | R24-d | `tests/test_agent.py` |
| `test_R24e_check_refund_tool_returns_result` | R24-e | `tests/test_agent.py` |
| `test_R24f_issue_refund_tool_issues_refund` | R24-f | `tests/test_agent.py` |
| `test_R24g_create_ticket_tool_success_and_error` | R24-g | `tests/test_agent.py` |
| `test_R24h_full_turn_uses_tool_result` | R24-h | `tests/test_agent.py` |
| `test_R25a_instructions_include_policies_text` | R25-a | `tests/test_agent.py` |
| `test_R25b_instructions_require_tools_no_invented_orders` | R25-b | `tests/test_agent.py` |
| `test_R25c_instructions_require_refund_check_first` | R25-c | `tests/test_agent.py` |
| `test_R25d_instructions_require_customer_language` | R25-d | `tests/test_agent.py` |
| `test_R25e_instructions_quickbasket_only` | R25-e | `tests/test_agent.py` |
| `test_R25f_instructions_create_ticket_when_unsolved` | R25-f | `tests/test_agent.py` |
| `test_R26a_same_thread_remembers_earlier_messages` | R26-a | `tests/test_agent.py` |
| `test_R26b_different_threads_share_nothing` | R26-b | `tests/test_agent.py` |
| `test_R26c_two_agents_share_nothing` | R26-c | `tests/test_agent.py` |
| `test_R27a_cli_chat_shows_tools_then_reply` | R27-a | `tests/test_agent.py` |
| `test_R27b_cli_new_starts_fresh_chat` | R27-b | `tests/test_agent.py` |
| `test_R27c_cli_exit_stops_without_model_call` | R27-c | `tests/test_agent.py` |
| `test_R27d_cli_eof_stops_cleanly` | R27-d | `tests/test_agent.py` |
| `test_R28a_tool_exception_does_not_crash_and_logs` | R28-a | `tests/test_agent.py` |
| `test_R28b_chat_continues_after_tool_error` | R28-b | `tests/test_agent.py` |
| `test_R28c_instructions_tool_failure_apology_ticket` | R28-c | `tests/test_agent.py` |
| `test_R29a_agent_builds_without_api_keys_or_model_setting` | R29-a | `tests/test_agent.py` |
| `test_R29b_agent_never_calls_model_factory` | R29-b | `tests/test_agent.py` |
| `test_L1a_log_event_creates_folder_and_jsonl` | L1-a | `tests/test_logs.py` |
| `test_L1b_log_event_appends` | L1-b | `tests/test_logs.py` |
| `test_L2a_line_has_iso_time_level_event` | L2-a | `tests/test_logs.py` |
| `test_L2b_thread_id_included_only_for_chat` | L2-b | `tests/test_logs.py` |
| `test_L2c_invalid_level_rejected` | L2-c | `tests/test_logs.py` |
| `test_L3a_agent_turn_logs_message_in_out_and_tool_call` | L3-a | `tests/test_logs.py` |
| `test_L3b_tool_exception_logs_error_event` | L3-b | `tests/test_logs.py` |
| `test_L3c_event_levels_match_table` | L3-c | `tests/test_logs.py` |
| `test_L4a_pii_masked_in_nested_fields` | L4-a | `tests/test_logs.py` |
| `test_L4b_message_text_truncated_to_500_and_blocked_200` | L4-b | `tests/test_logs.py` |
| `test_L4c_env_secret_redacted` | L4-c | `tests/test_logs.py` |
| `test_L4d_urdu_text_preserved` | L4-d | `tests/test_logs.py` |
| `test_L5a_tool_call_logs_args_ok_ms` | L5-a | `tests/test_logs.py` |
| `test_L5b_refused_refund_logged_ok_false_no_error_event` | L5-b | `tests/test_logs.py` |
| `test_L5c_successful_refund_logs_args` | L5-c | `tests/test_logs.py` |
| `test_L6a_approval_event_fields_and_level` | L6-a | `tests/test_logs.py` |
| `test_L6b_summary_counts_refund_approvals_and_rejections` | L6-b | `tests/test_logs.py` |
| `test_L7a_summary_counts_exact_keys_and_values` | L7-a | `tests/test_logs.py` |
| `test_L7b_summary_missing_file_all_zeros` | L7-b | `tests/test_logs.py` |
| `test_L7c_summary_skips_blank_and_corrupt_lines` | L7-c | `tests/test_logs.py` |
| `test_L8a_cli_logs_prints_summary_labels` | L8-a | `tests/test_logs.py` |
| `test_L8b_cli_logs_last_n_prints_recent_readable` | L8-b | `tests/test_logs.py` |
| `test_L8c_cli_logs_missing_file_prints_zeros` | L8-c | `tests/test_logs.py` |
| `test_L8d_cli_last_zero_prints_nothing` | L8 edge case | `tests/test_logs.py` |

## 7. Risks
- Middleware hooks and streaming shapes can change between LangChain 1.x versions: verify `before_agent`/`after_agent`/`wrap_tool_call` and `stream_mode="updates"` with `tests/fakes.py` before building on them.
- A tool exception could stop the graph if not converted to a `ToolMessage` inside `wrap_tool_call`: test with a store method that raises and assert the model still receives a tool message and the agent returns a reply.
- Logs could leak secrets or PII through nested args: always mask recursively and redact environment secret values; test nested dict/list, phone in args, env key value.
- `message_out` could be logged twice if both `after_model` and `after_agent` log: log only in `after_agent` from the final AI message.
- FakeChatModel scripts are consumed in order; each test builds a new fake with enough scripted replies and uses `tmp_path` for logs.
- Feature 3 will add more middleware; this feature keeps tool error handling and logging in separate middleware so guardrails can wrap it without changing tool code.
