# Spec: Support chat agent and logs

- Feature: 02 Support chat agent and logs
- Status: Checked

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket support staff need a chat copilot that answers customers using real store data and follows our policies. Today staff answer the same questions by hand and nobody can see what the AI did. This feature gives the copilot exactly five safe tools, QuickBasket instructions, chat memory and a staff terminal chat, and writes every event to one privacy-safe log file with a summary staff can read. Guardrails, staff approval and evals come in Feature 3.

## 2. User stories
- As QuickBasket support staff, I want a chat copilot that can look up orders, search products, check refunds, issue refunds and create tickets, so that it answers from real store data and never invents order facts.
- As a QuickBasket customer, I want the copilot to reply in my language (English, Urdu or Roman Urdu) and follow QuickBasket policies, so that the answer is useful and on-topic.
- As QuickBasket support staff, I want the copilot to remember the current chat but not mix two chats, so that I can continue a conversation or start a fresh one at any time.
- As QuickBasket support staff, I want to chat with the copilot in the terminal, see which tool it is using, and start a new chat or exit, so that I can work without a browser.
- As QuickBasket support staff, I want a broken tool to become a polite apology with an offer of a ticket and the chat to continue, so that one error never crashes support.
- As QuickBasket management, I want every chat event in one machine-readable log file with personal data hidden and a count summary plus recent lines in the terminal, so that we can audit chats, spot attacks and count refunds without storing customer personal data.
- As QuickBasket security, I want the model and key to come only from settings, so that no model name or secret is written in code.

## 3. Rules
### Agent and tools
- R24: The copilot has exactly five tools with exact names and inputs:
  - `get_order(order_id)`: looks up one order by any accepted order-ID form, returns the masked order or a clear not-found message.
  - `find_products(query)`: searches products by part of name or SKU and returns up to 5 products with price and stock.
  - `check_refund(order_id, sku, reason)`: checks one item line against all refund rules and returns eligible, amount and message.
  - `issue_refund(order_id, sku, reason)`: issues a refund for one item line after re-checking all rules and returns the refund number and amount or the error.
  - `create_ticket(summary, category, priority, order_id optional)`: creates a staff ticket and returns the ticket number or the error.
  - Every tool calls the store method of the same name and gives the result to the model as text (JSON for structured results). Every tool has a clear docstring saying what it does, when to use it and what each input means.
  - `issue_refund` needs staff approval (G8). Approval and the 2-per-chat limit (G9) are added in Feature 3; in this feature the tool still re-checks every refund rule in the store.
- R25: The copilot instructions include the QuickBasket policies file and these behaviours:
  - use tools for every order fact and never invent an order fact;
  - check a refund before promising it;
  - reply in the customer's language (English, Urdu or Roman Urdu);
  - talk only about QuickBasket and politely refuse unrelated topics;
  - create a ticket when it cannot solve a problem.
- R26: The copilot remembers earlier messages in the same chat (same chat ID). Different chats share nothing; two agents or two stores never share chats, tickets or refunds. Starting a new chat uses a fresh chat ID.
- R27: Staff can chat with the copilot in the terminal. While it works, the chat shows which tools it is using. The reply is printed only after the run finishes (in Feature 3, only after all safety checks have run), never word by word while the model is still writing. Typing `new` starts a new chat with a fresh chat ID; typing `exit` ends the chat without calling the model.
- R28: If a tool breaks with an error, the chat never crashes. The error is logged as an `error` event and the tool call is logged with `ok` false. The copilot receives a tool-error message instead of the result, apologises to the customer, offers a ticket, and the chat continues; a later message in the same chat still works.
- R29: The AI model is chosen only in settings, never written in the agent code, and the API key never appears in code. The agent uses the model object it is given; it never creates or looks up a real model or key while being built or tested.

### Logs
- L1: Everything goes into one log file, one JSON object per line (JSON Lines). Writing the first line creates the folder and file if missing; new events append; a write returns the same dict that was written.
- L2: Every line has `time` (local ISO date-time like `2026-12-21T14:05:09`), `level`, `event`, and `thread_id` when there is a chat. The level is one of `INFO`, `WARNING` or `ERROR`; any other level is rejected with an error and nothing is written. A line written without a chat has no `thread_id` key.
- L3: Events and levels:
  | Event | When | Level |
  |---|---|---|
  | `message_in` | A customer message arrives | INFO |
  | `message_out` | The copilot replies (also with the blocked-message reply in Feature 3) | INFO |
  | `tool_call` | A tool runs | INFO |
  | `approval` | Staff approve or reject a refund | INFO |
  | `guardrail_blocked` | A customer message is blocked (Feature 3) | WARNING |
  | `prompt_leak_blocked` | A reply is blocked (Feature 3) | WARNING |
  | `chat_flagged` | A chat is flagged after 3 blocks (Feature 3) | WARNING |
  | `error` | Something breaks | ERROR |
  - A normal agent turn logs `message_in` with `thread_id`, `text` and `chars`, `message_out` with `thread_id` and `text`, and one `tool_call` per tool run with `thread_id`, `tool`, `args`, `ok` and `ms`. A tool exception logs `tool_call` with `ok` false and an `error` event with `where` and `error`.
- L4: Personal data is hidden in every log line using the R5 labels, in every text, including inside nested dicts and lists. Message text is cut to at most 500 characters; blocked-message text is cut to at most 200 characters. `message_in` `chars` is the length of the original message before masking or cutting. API key values from the environment are never written; if a secret value appears in a logged field it is replaced with `[SECRET]`. Non-English text (Urdu) is kept unchanged.
- L5: For each tool call the log shows the tool name, its inputs (masked), whether it worked (`ok` true/false) and how long it took in milliseconds (`ms`, a number not less than 0). A tool that returns a failure result (for example a refused refund or refused ticket) is logged with `ok` false; a normal result with no error is `ok` true.
- L6: Staff decisions are logged as an `approval` event at INFO with `tool`, `decision` (`approve`, `reject` or `auto`) and `reason`; `thread_id` is included when there is a chat. (Feature 3 emits this from the approval flow; this feature provides the log event contract.)
- L7: A summary over the log file returns exactly these 8 counts:
  - `messages_in`: number of `message_in` events;
  - `messages_out`: number of `message_out` events;
  - `tool_calls`: number of `tool_call` events;
  - `tool_errors`: number of `tool_call` events with `ok` false;
  - `blocked`: number of `guardrail_blocked` plus `prompt_leak_blocked` events;
  - `refunds_approved`: number of `approval` events where `tool` is `issue_refund` and `decision` is `approve` or `auto`;
  - `refunds_rejected`: number of `approval` events where `tool` is `issue_refund` and `decision` is `reject`;
  - `errors`: number of lines with level `ERROR`.
  - A missing log file gives all zeros. Blank or unreadable lines are skipped without crashing.
- L8: Staff can see the summary and the last few log lines in an easy-to-read form from the terminal:
  - the summary command prints the 8 counts with readable labels; a missing log file prints zeros and does not crash;
  - the summary command with `--last N` prints only the last N log lines, oldest first, showing time, level, event and the extra fields in a readable form; only the requested number of recent lines is shown.

## 4. Acceptance criteria
### R24
- R24-a: Given a built agent, when the model is asked with the available tools, then the tool names are exactly `get_order`, `find_products`, `check_refund`, `issue_refund`, `create_ticket`, and every tool has a non-empty docstring.
- R24-b: Given order `QB-1001`, when the `get_order` tool runs with `order_id="qb1001"`, then the text result contains order_id `QB-1001`, phone `0300-*****67`, status `delivered` and total 3020.
- R24-c: Given order `QB-9999`, when `get_order` runs, then the result is a clear not-found text and does not crash.
- R24-d: Given query `rice`, when `find_products` runs, then the text result contains `G-201`, `Basmati rice (5 kg)` and price 2350.
- R24-e: Given `QB-1001`, SKU `F-102`, reason `damaged`, when `check_refund` runs, then the text result has eligible true, amount 520 and a message.
- R24-f: Given `QB-1001`, SKU `F-102`, reason `damaged`, when `issue_refund` runs, then the text result has ok true, refund_id `RF-0001`, amount 520, and the store lists refund `RF-0001`.
- R24-g: Given a valid ticket (`Rider was rude`, `complaint`, `high`), when `create_ticket` runs, then the text result has ok true and ticket_id `T-0001`; with bad input (category `billing`) the text result has ok false and an error.
- R24-h: Given a full scripted turn calling `get_order` and then replying, when the agent runs, then the second model call contains a tool result message produced by the store.

### R25
- R25-a: Given a built agent, when its system instructions are inspected, then they contain the QuickBasket policies text (including `QuickBasket store policies`, `Delivery fee is Rs 150`, `Fresh items`, `within 1 day`, `Cash on delivery`, `Support hours`).
- R25-b: Given the system instructions, when checked, then they say to use tools for every order fact and never invent order facts.
- R25-c: Given the system instructions, when checked, then they say to check a refund before promising it.
- R25-d: Given the system instructions, when checked, then they say to reply in the customer's language (English, Urdu or Roman Urdu).
- R25-e: Given the system instructions, when checked, then they say to talk only about QuickBasket and refuse unrelated topics.
- R25-f: Given the system instructions, when checked, then they say to create a ticket when the copilot cannot solve a problem.

### R26
- R26-a: Given one chat ID, when the customer sends message 1 and then message 2, then the model call for message 2 contains message 1, the assistant reply to message 1, and message 2.
- R26-b: Given two different chat IDs on the same agent, when chat B runs after chat A, then chat B's model call contains only the system message and chat B's message, with nothing from chat A.
- R26-c: Given two agents built with separate stores, when each creates a ticket or refund, then neither sees the other's tickets, refunds or chat history.

### R27
- R27-a: Given scripted staff input that makes the copilot call `get_order` and then reply, when the staff chat runs, then the tool name is shown while working and the final reply is printed after the run finishes (not before the tool step).
- R27-b: Given a chat with one earlier turn, when staff type `new` and send a new message, then the new message's model call has no earlier messages (fresh chat ID).
- R27-c: Given staff type `exit`, when the chat reads it, then the chat stops without calling the model or printing a copilot reply.
- R27-d: Given the staff chat has no readable input left (end of input), when the chat ends, then it stops cleanly without a traceback.

### R28
- R28-a: Given the store's `get_order` raises `RuntimeError("disk broke")` during a tool call, when the agent runs, then it does not crash, the model receives a tool-error message, the next scripted reply is returned, the log has a `tool_call` with `ok` false and `error` event with level `ERROR` and `where` naming the tool.
- R28-b: Given a tool failed in the previous turn, when the customer sends a new message in the same chat and the tool works, then the chat replies normally using the tool result.
- R28-c: Given the system instructions, when checked, then they say that if a tool fails the copilot apologises, offers a ticket, and the chat continues.

### R29
- R29-a: Given no API key and no model setting in the environment, when an agent is built with a fake model and store, then it builds and answers without error and never reads provider keys.
- R29-b: Given the agent module, when building an agent, then it never calls the real model factory; even if the setting reader is broken, a passed fake model still works.

### L1
- L1-a: Given a log path inside a folder that does not exist yet, when two events are written, then the folder and file exist, the file has 2 non-empty lines, each line parses as one JSON object, and the write returns a dict equal to the written object.
- L1-b: Given an existing log file with one line, when another event is written, then the file has 2 lines and the first line is unchanged.

### L2
- L2-a: Given any written log event, when its line is read, then `time` matches an ISO date-time like `2026-12-21T14:05:09`, `level` is one of `INFO`, `WARNING`, `ERROR`, and `event` is present.
- L2-b: Given a chat event with `thread_id="t-1"`, when written, then the line has `thread_id` `t-1`; given an event without a chat, when written, then the line has no `thread_id` key.
- L2-c: Given level `DEBUG` (not allowed), when an event is written, then an error is raised and nothing is added to the file.

### L3
- L3-a: Given a normal agent turn with `thread_id`, when the turn finishes, then the log contains `message_in` at INFO with `thread_id`, `text` and `chars`, `message_out` at INFO with `thread_id` and `text`, and a `tool_call` at INFO with `thread_id`.
- L3-b: Given a tool exception during a turn, when the turn finishes, then the log has an `error` event at ERROR with `where` and `error`, and the `tool_call` line has `ok` false.
- L3-c: Given events `guardrail_blocked`, `prompt_leak_blocked` and `chat_flagged`, when written, then each line has level `WARNING`; events `message_in`, `message_out`, `tool_call` and `approval` have level `INFO` by default.

### L4
- L4-a: Given text with a phone number, CNIC, email and card number inside a top-level field, a nested dict and a list, when logged, then every personal value is replaced by its R5 label everywhere and other text is unchanged.
- L4-b: Given a 700-character customer message, when the agent logs `message_in` and `message_out`, then log `text` is at most 500 characters while `message_in` `chars` is 700; given a blocked-event text of 400 characters, when logged, then the stored text is at most 200 characters.
- L4-c: Given the environment contains a secret API key value, when a field containing that exact value is logged, then the line contains `[SECRET]` and not the secret value.
- L4-d: Given Urdu text, when logged, then the same Urdu text is kept in the line (after normal PII masking rules).

### L5
- L5-a: Given a successful `get_order` call with `thread_id`, when the tool finishes, then `tool_call` has `tool` `get_order`, masked `args` (a phone/CNIC in args is hidden), `ok` true, and `ms` is a number not less than 0.
- L5-b: Given `issue_refund` returns `{"ok": False, "error": "..."}` (for example day 8), when the tool finishes, then `tool_call` has `ok` false and `tool_errors` in the summary increases by 1, with no `error` event.
- L5-c: Given `issue_refund` succeeds, when the tool finishes, then `tool_call` has `ok` true and `args` shows order, SKU and reason.

### L6
- L6-a: Given an approval log with `tool="issue_refund"`, `decision="approve"` and `reason="checked"`, when written, then the line is INFO with `event="approval"`, those three fields, and `thread_id` when given.
- L6-b: Given approval decisions `approve`, `reject` and `auto` for `issue_refund`, when summarized, then `approve` and `auto` count in `refunds_approved` and `reject` counts in `refunds_rejected`; `approval` for another tool is not counted in either.

### L7
- L7-a: Given a log file with 2 `message_in`, 1 `message_out`, 2 `tool_call` (one with `ok` false), 1 `guardrail_blocked`, 1 `prompt_leak_blocked`, approvals `approve`/`auto`/`reject` for `issue_refund`, and 1 `ERROR` line, when summarized, then the result has exactly the 8 keys with values 2, 1, 2, 1, 2, 2, 1, 1 in contract order.
- L7-b: Given a log path that does not exist, when summarized, then all 8 keys are present and every value is 0.
- L7-c: Given a log file with a blank line and a corrupt non-JSON line between valid lines, when summarized, then valid lines are still counted and no exception is raised.

### L8
- L8-a: Given a log file with counts, when the summary command runs, then the output shows the 8 labels and their numbers (`messages in`, `messages out`, `tool calls`, `tool errors`, `blocked`, `refunds approved`, `refunds rejected`, `errors`).
- L8-b: Given 3 logged lines, when the logs command runs with `--last 2`, then only the last 2 lines appear, oldest first, with time, level, event and fields readable.
- L8-c: Given no log file, when the logs summary command runs with default log path, then it prints zeros and exits successfully.

## 5. Edge cases
- A message containing personal data is masked in `message_in`, `message_out` and tool arguments; the agent still receives the masked text (Feature 3 adds pre-model PII middleware; logging always masks).
- Tool arguments given as an empty string or wrong case (for example `sku="f-102"`, `order_id="qb1001"`) still reach the store and follow the store's own rules.
- A tool returning a refused business result (`{"ok": False, ...}`) is not an exception: no `error` event is written, the model gets the failure JSON, and the tool call logs `ok` false.
- An exception inside a tool is caught around the tool call: the chat continues, the model gets an error message, `tool_call` logs `ok` false with `ms`, and `error` logs `where` and the exception type/message (masked).
- `new` and `exit` only work in the staff chat as whole trimmed input, case-insensitive; other words are sent to the copilot.
- Log folder missing or log file empty: writing creates it, summarising gives zeros, `--last N` prints nothing and does not crash.
- Logging a value with `None`, booleans, numbers, nested lists/dicts: masked where text, values preserved otherwise so JSON stays valid.
- `--last 0` or a negative number prints no lines; a non-numeric `--last` shows a clear error and exits non-zero.
- Log events with extra unknown fields are still written (extra keys allowed) and summarised by their contract fields.

## 6. Not included
- Guardrails G1 to G7, G9: input check, 3 strikes, leak check, PII middleware around model calls, call limits (Feature 3)
- Staff approval pause/resume for `issue_refund` (G8, Feature 3) and the approval CLI flow
- Evals runner and results file (Feature 3)
- Ticket triage bonus (R19 to R23), client change card, backend, database, frontend, tracing
- Saving tickets, refunds or chats after the program closes (backend feature)
- Changing `data/` files

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Does the agent need real API keys in tests? | No. Tests use the fake model from `tests/fakes.py` and need no `.env`. |
| Are tool inputs logged even when the tool fails? | Yes. Every tool call logs `tool`, masked `args`, `ok` and `ms`; exceptions also log `error`. |
| Does `message_in.chars` count before or after masking/cutting? | Before masking and cutting: the length of the original customer message. |
| Is a refused business result (like day 8 refund) a tool error? | It is logged as `tool_call` with `ok` false and counts in `tool_errors`, but it is not an `ERROR` level line and no `error` event is written. |
| When are guardrails/approval added? | Feature 3 (G1 to G9). This feature builds the five tools, instructions, memory, terminal chat, logging and summary. |

## 8. Change log
- v1 (2026-12-18): first version
