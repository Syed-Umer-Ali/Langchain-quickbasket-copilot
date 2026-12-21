# Plan: Frontend

- Spec: specs/06-frontend/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build `frontend/` as plain static HTML, CSS and ES module JavaScript, already served by FastAPI's `StaticFiles` mount at `/`. Each page loads `/api/config`, signs in with the Clerk browser SDK loaded from a CDN, and talks to the backend through one shared `api.js` module. Shared logic (API client, HTML escaping and UI helpers) is pure ES modules so Node's built-in test runner can test it with mocked Clerk and `fetch`. No build step, no npm dependencies.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `frontend/index.html` | New | Landing page: brand, short description, sign-in area |
| `frontend/chat.html` | New | Chat workspace page with message list, input form, new chat and sign out |
| `frontend/staff.html` | New | Staff panel: waiting approvals, tickets, refunds, log summary, refresh |
| `frontend/css/styles.css` | New | Shared responsive plain CSS (no framework) |
| `frontend/js/config.js` | New | Fetch `/api/config` and return `clerkPublishableKey` and `apiBaseUrl` |
| `frontend/js/api.js` | New | `ApiError`, `createApiClient` with `config`, `chat`, `approve`, `tickets`, `refunds`, `logsSummary` |
| `frontend/js/auth.js` | New | Load Clerk browser SDK from CDN, `initClerk(publishableKey)`, sign-in helpers |
| `frontend/js/ui.js` | New | `escapeHtml`, chat/approval/ticket/refund/summary render helpers, browser storage helpers |
| `frontend/js/landing.js` | New | Landing page controller: config, Clerk init, mount sign-in, redirect if signed in |
| `frontend/js/chat.js` | New | Chat page controller: thread ID, send message, approval card approve/reject, new chat, errors |
| `frontend/js/staff.js` | New | Staff panel controller: load waiting approvals, tickets, refunds, summary; approve/reject; refresh |
| `frontend/tests/api.test.js` | New (at the end, ask user first) | Node tests for API client with mocked Clerk token and fetch |
| `frontend/tests/ui.test.js` | New (at the end, ask user first) | Node tests for escaping, rendering and storage helpers |
| `specs/06-frontend/spec.md`, `plan.md`, `tasks.md` | New | Spec, plan and tasks |

## 3. Data
Browser storage keys:
- `sessionStorage["qb_thread_id"]`: current chat thread ID, for example `"3f2a9c..."`; a new random ID is made when missing or when "New chat" is clicked.
- `localStorage["qb_pending_approvals"]`: JSON list of waiting refund approvals shown on the staff panel:
```json
[{"thread_id": "t1", "name": "issue_refund", "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"}, "amount": 520}]
```
Public config response used by the frontend:
```json
{"clerk_publishable_key": "pk_test_...", "api_base_url": "http://127.0.0.1:8000"}
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `getPublicConfig(fetchImpl)` | optional fetch | `{clerkPublishableKey, apiBaseUrl}` from `/api/config` | F2 |
| `createApiClient({getToken, baseUrl, fetchImpl})` | token getter and base URL | object with API methods | F6 |
| `client.chat(threadId, message)` | thread ID and message | parsed JSON reply/approval response | F4, F6 |
| `client.approve(threadId, decision, reason)` | thread ID, `approve`/`reject`, reason | parsed JSON reply/approval response | F4, F5, F6 |
| `client.tickets()`, `client.refunds()`, `client.logsSummary()` | none | parsed JSON lists or summary | F5, F6 |
| `ApiError` | message and status | `Error` subclass with `status` | F6 |
| `loadClerkScript()`, `initClerk(publishableKey)` | publishable key | loaded `window.Clerk` instance | F3, F7 |
| `escapeHtml(text)` | any text | safe HTML text | F1, F4 |
| `renderApprovalCard(approval)` | approval item | HTML for order, SKU, reason, amount and approve/reject controls | F4 |
| `renderTickets(tickets)`, `renderRefunds(refunds)`, `renderSummary(summary)` | API data | HTML cards or rows with empty states | F5 |
| `savePendingApproval(approval)`, `takePendingApprovals()`, `removePendingApproval(threadId)` | approval / none | browser storage helpers | F4, F5 |
| `newThreadId()` | none | random thread ID string | F4 |

Behaviour details:
- API client adds `Authorization: Bearer <token>` only when a token is returned; 401 becomes `ApiError("Please sign in again", 401)`; non-2xx uses JSON `detail` when present.
- Base URL empty means same origin: paths start with `/`.
- Chat page appends the user's message immediately, disables the send button while waiting, and renders either the reply bubble or an approval card. Approve/reject buttons disable during the request and then show the next reply.
- Approval cards are saved in `localStorage` so the staff panel can list waiting refunds; they are removed after a decision.
- Staff panel loads tickets, refunds, summary and waiting approvals in parallel; each section has an empty state; errors show a readable banner.
- Landing page: empty Clerk publishable key shows "Sign-in is not configured" instead of loading Clerk; when configured, Clerk sign-in is mounted and a signed-in user is sent to `/chat.html`.

## 5. Screens
- **Landing (`/`)**: QuickBasket header, tagline, feature bullets, Clerk sign-in card.
- **Chat (`/chat.html`)**: header with user email and sign out, scrollable message list, approval cards with approve/reject and reason input, message form, "New chat" button, link to staff panel.
- **Staff (`/staff.html`)**: header with links, refresh button, waiting approvals section, tickets section, refunds section, log summary grid with the eight counts.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_config_reads_public_fields` | F2-a | `frontend/tests/api.test.js` |
| `test_client_adds_bearer_token_and_base_url` | F6-a | `frontend/tests/api.test.js` |
| `test_client_401_asks_sign_in_again` | F6-b | `frontend/tests/api.test.js` |
| `test_client_500_uses_detail` | F6-c | `frontend/tests/api.test.js` |
| `test_chat_and_approve_call_right_endpoints` | F4-a, F4-c, F6-a | `frontend/tests/api.test.js` |
| `test_tickets_refunds_summary_endpoints` | F5-a, F5-d | `frontend/tests/api.test.js` |
| `test_escape_html_blocks_tags` | F1, F4 | `frontend/tests/ui.test.js` |
| `test_render_approval_card_shows_refund_details` | F4-b | `frontend/tests/ui.test.js` |
| `test_render_tickets_refunds_summary_empty_states` | F5-a, F5-c, F5-d | `frontend/tests/ui.test.js` |
| `test_pending_approval_storage_helpers` | F4-b, F5-b | `frontend/tests/ui.test.js` |
| `test_new_thread_id_is_unique` | F4-e | `frontend/tests/ui.test.js` |

## 7. Risks
- Clerk CDN or keys missing in local dev: page must show a clear message and not throw console errors.
- FastAPI's static mount at `/` is added after API routes; adding new API routes later must stay above the mount.
- `localStorage` may be unavailable in some browsers; helpers should catch storage errors and still work in memory.
- The backend's `/approve` only works for a thread with a pending interrupt; the staff panel removes stale approvals when the API returns 400.
