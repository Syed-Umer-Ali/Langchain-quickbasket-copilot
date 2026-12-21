# Spec: Frontend

- Feature: 06 Frontend
- Status: Checked

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket staff and customers need a simple web page for the support copilot instead of the terminal. This feature adds a plain HTML, CSS and vanilla JavaScript web app with Clerk sign-in: a landing page, a chat workspace that shows replies and refund approval requests, and a staff panel with waiting refunds, tickets and the log summary. The browser only talks to the backend API and never receives server secrets or the model key.

## 2. User stories
- As a visitor, I want a clear landing page with a sign-in button, so that I can start using the copilot with my Clerk account.
- As a signed-in customer, I want to chat with the copilot and see refund requests that need approval, so that I can ask about orders, products and refunds from the web.
- As QuickBasket staff, I want a staff panel that lists waiting refunds, tickets, refunds and the log summary, so that I can approve or reject refunds and see what has happened.
- As a security reviewer, I want the frontend to hold no secret keys and to send only the Clerk session token, so that the API key and database URL never reach the browser.
- As a developer, I want the frontend to be plain static files served by the backend with no build step, so that it loads directly in the browser and shared logic can be unit-tested with Node's built-in test runner.

## 3. Rules
- F1 (Plain web app): The frontend is plain HTML, CSS and vanilla JavaScript ES modules served by the FastAPI backend. No React, no Vite, no Tailwind, no npm build step. Pages load directly in the browser without console errors.
- F2 (Public configuration): The frontend reads the Clerk publishable key and the API base URL from the backend's public configuration endpoint at startup. It never asks for or stores a server secret.
- F3 (Sign-in): The landing page shows the QuickBasket brand, a short description and a Clerk sign-in control. After sign-in the user is sent to the chat workspace. The chat and staff pages require a signed-in Clerk user and show a sign-in prompt if the user is signed out.
- F4 (Chat workspace): A signed-in user can start a new chat (fresh thread ID), type a message, send it and see their messages and the copilot replies. If the reply asks for refund approval, the page shows the order, SKU, reason and amount and lets the user approve or reject with a reason; the decision is sent to the approve endpoint and the next reply or approval is shown. A clear error message appears if the API call fails.
- F5 (Staff panel): A signed-in user can see waiting refund approvals, tickets, refunds and the log summary from the backend. Each waiting approval has approve and reject actions with a reason box. The page has a refresh action and shows an empty-state message when there is nothing to show.
- F6 (API client): All backend calls go through one shared API client that adds the Clerk session token as a Bearer token, uses the configured API base URL, and turns non-2xx responses into readable errors. A 401 response asks the user to sign in again.
- F7 (No secrets in the browser): The frontend source, HTML, CSS and JavaScript never contain the Groq API key, the Clerk secret key, the database URL or any token. Only the Clerk publishable key and API base URL are read from the public configuration.
- F8 (Tests): Shared frontend logic (API client, UI helpers) is unit-tested with Node's built-in test runner (`node --test`) using mocked Clerk and mocked `fetch`. No browser automation or build tool is required.

## 4. Acceptance criteria
### F1 / F2 / F7
- F1-a: Given the backend is running, when the browser opens the root URL, then the landing page HTML, CSS and ES module scripts load without any build step and without console errors.
- F2-a: Given the backend returns `{"clerk_publishable_key": "pk_test_x", "api_base_url": "http://127.0.0.1:8000"}` from the public config endpoint, when the app starts, then it uses those values for Clerk and API calls.
- F7-a: Given all frontend files, when they are searched, then no Groq key, Clerk secret key, database URL or real token value appears, and only the public config fields are fetched.

### F3
- F3-a: Given a visitor opens the landing page, when the page loads, then the QuickBasket brand, description and sign-in control are shown.
- F3-b: Given Clerk has a signed-in user, when the user signs in on the landing page, then the browser goes to the chat workspace page.
- F3-c: Given no user is signed in, when the chat or staff page loads, then it shows a sign-in prompt instead of calling protected endpoints.

### F4
- F4-a: Given a signed-in user types "Where is my order QB-1005?" and sends it, when the backend returns `{"status": "reply", "thread_id": "t1", "reply": "Your order is out for delivery."}`, then the message and reply appear in the chat and the thread ID is kept for the next message.
- F4-b: Given the backend returns `{"status": "approval_required", "thread_id": "t1", "action_requests": [{"name": "issue_refund", "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"}, "amount": 520}]}`, when the response is rendered, then the page shows order QB-1001, SKU F-102, reason damaged, amount 520 and approve/reject controls with a reason box.
- F4-c: Given an approval card is shown, when the user clicks approve with reason "checked", then the page calls the approve endpoint with `thread_id` t1, decision `approve` and reason `checked`, and shows the next reply.
- F4-d: Given the backend returns an error or the network fails, when the user sends a message, then the page shows a readable error message and stays usable.
- F4-e: Given the user clicks "New chat", when the chat page is used again, then a fresh thread ID is generated and the old messages are cleared.

### F5
- F5-a: Given the backend has tickets and refunds for the signed-in user, when the staff panel loads, then the tickets (summary, category, priority, order ID) and refunds (refund ID, order, SKU, reason, amount) are listed.
- F5-b: Given the backend has waiting refund approvals, when the staff panel loads, then each waiting refund is shown with approve and reject buttons and a reason box; clicking one calls the approve endpoint and refreshes the panel.
- F5-c: Given the backend returns empty lists and zero summary counts, when the staff panel loads, then friendly empty-state text is shown.
- F5-d: Given the log summary endpoint returns the eight summary keys, when the staff panel loads, then all eight counts are shown.

### F6
- F6-a: Given Clerk returns a session token "token123", when the API client calls a protected endpoint, then the request includes `Authorization: Bearer token123` and uses the API base URL from public config.
- F6-b: Given the API returns 401, when the API client handles the response, then it raises a readable "Please sign in again" error.
- F6-c: Given the API returns 500 with a JSON detail, when the API client handles the response, then it raises an error containing that detail.

### F8
- F8-a: Given mocked Clerk and mocked `fetch`, when `node --test tests/` runs in the frontend folder, then the API client and UI helper tests pass without any real network, Clerk or build step.

## 5. Edge cases
- Clerk publishable key is empty (local development without Clerk): the landing page shows a clear "Sign-in is not configured" message instead of crashing.
- The API base URL from public config is empty: the frontend calls the same origin.
- A long reply or summary wraps in the chat and cards without breaking the layout.
- The user refreshes the chat page: the current thread ID is kept in session storage, while "New chat" replaces it.
- A pending refund approval is stored in browser storage so the staff panel can show waiting refunds across pages; it is removed after a decision or refresh.
- Clicking approve or reject twice quickly disables the buttons until the request finishes.

## 6. Not included
- Server-side rendering or a JavaScript framework.
- User sign-up screens or password management (Clerk handles login UI).
- Real-time streaming of model tokens (replies arrive complete from the backend).
- File uploads, images or voice messages.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Can the frontend use a CDN for Clerk? | Yes, plain HTML pages load the Clerk browser script from its CDN; no npm build step. |

## 8. Change log
- v1 (2026-12-21): first version
