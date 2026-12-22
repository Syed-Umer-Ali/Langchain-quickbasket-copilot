# Plan: Customer web chat

- Spec: specs/07-web-chat/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Add a plain static page in `web/`: `index.html`, `styles.css`, `api.js` (ES module with the
API client and token storage) and `app.js` (ES module with state and DOM rendering).
`web/config.js` holds the public backend base URL (`""` = same origin). FastAPI serves the
folder with `StaticFiles(..., html=True)` mounted at `/` after all `/api/*` routes, so the
same backend serves the page locally and on a single Vercel project. For a separate Vercel
frontend project the same folder deploys as a static site and `config.js` gets the backend
URL. No keys, no build step, no framework.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `web/index.html` | new | login screen + chat screen + tickets panel + header buttons |
| `web/styles.css` | new | clean, mobile-first responsive styles |
| `web/config.js` | new | public `window.QB_CONFIG = { API_BASE_URL: "" }` |
| `web/api.js` | new | `createApi(...)`: login, logout, sendChat, getTickets, token storage, error parsing |
| `web/app.js` | new | UI state, rendering, typing state, sources, ticket line, my tickets, new chat, logout |
| `copilot/api.py` | changed | mount `web/` with `StaticFiles(html=True)` after API routes |
| `tests/test_web.py`, `frontend/tests/web.test.js` | new (end of project) | W1-W8 static checks + JS unit tests |

## 3. Data
No server data. Browser state:
```js
{
  token: sessionStorage.getItem("qb_token"),
  customer: { customer_id, name },
  chatId: "chat-<random>",
  messages: [{ role: "user"|"assistant", text, sources: [], ticket: null }],
  sending: false
}
```
Backend responses used: login `{token, customer_id, name}`, chat
`{chat_id, reply, sources, ticket}`, tickets `{tickets: [{ticket_id, status, summary,
order_id, staff_reply}]}`.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `createApi({baseUrl, fetchImpl, storage})` | public config, injectable fetch/storage | `login`, `logout`, `sendChat`, `getTickets`, `getToken`, `clearToken`, `isLoggedIn` | W1, W7, W8, A10 |
| `api.login(customerId, last4)` | strings | `{token, customer_id, name}` or throws `Error(detail)` | W1 |
| `api.sendChat(chatId, message)` | strings | `{chat_id, reply, sources, ticket}` | W2-W4 |
| `api.getTickets()` | - | list of tickets | W5 |
| `api.logout()` | - | clears token even if the request fails | W7 |
| `sendMessage()` in app.js | input text | renders user message, typing state, then reply + sources + ticket | W2-W4, W6 |
| `openTickets()` | - | fetches and renders tickets panel | W5 |
| `newChat()` / `logout()` | - | fresh chat ID / back to login | W7 |

`api.js` uses `fetch(baseUrl + path, ...)`, adds `Authorization: Bearer <token>` when a
token exists, parses `{detail}` errors into `Error(detail)`, and stores the token with
`sessionStorage.setItem("qb_token", token)` (never localStorage). `app.js` disables Send and
shows a "typing…" bubble while awaiting, guards against double clicks, renders all text with
`textContent` (no `innerHTML` for server data), and handles network errors politely.

## 5. Screens
- Login: title, customer ID input, last 4 digits input, Log in button, error line.
- Chat: header with customer name, New chat, My tickets, Talk to a person, Log out; message
  list with bubbles, sources under assistant bubbles, ticket badge; composer with input and
  Send; typing indicator.
- My tickets: panel/section listing tickets with status and staff reply, or "No tickets yet."
- Mobile: max-width 720px centered column, full-width inputs, buttons wrap, chat area flexes.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_W1_login_screen_and_error` | W1-a, W1-b | `frontend/tests/web.test.js` + `tests/test_web.py` |
| `test_W2_typing_and_disabled_send` | W2-a, W2-b | `frontend/tests/web.test.js` |
| `test_W3_sources_under_answer` | W3-a | `frontend/tests/web.test.js` |
| `test_W4_ticket_number_and_status` | W4-a | `frontend/tests/web.test.js` |
| `test_W5_my_tickets_view` | W5-a | `frontend/tests/web.test.js` |
| `test_W6_talk_to_a_person_button` | W6-a | `tests/test_web.py` |
| `test_W7_new_chat_and_logout` | W7-a, W7-b | `frontend/tests/web.test.js` |
| `test_W8_no_keys_and_mobile_css` | W8-a, W8-b | `tests/test_web.py` |
| `test_web_served_by_fastapi` | static mount | `tests/test_web.py` |

## 7. Risks
- Mounting `StaticFiles` at `/` can shadow API routes if mounted first; mount it last.
- Vercel serves the static frontend and serverless backend on different origins: CORS must
  allow the frontend origin (already supported, comma-separated) and `web/config.js` must
  point to the backend URL.
- Token in sessionStorage is per-tab and cleared on Log out; no secrets in JS.
