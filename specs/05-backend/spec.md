# Spec: Backend API

- Feature: 05 Backend API
- Status: Checked

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket staff and customers need the copilot outside the terminal. This feature adds a secure HTTP API that runs the same support agent, approvals, tickets, refunds and logs behind protected endpoints, with Clerk sign-in verification and Neon Postgres persistence for chat history, tickets and refunds. The browser never sees server secrets or the model key.

## 2. User stories
- As a signed-in customer, I want to send a message to my chat and get the copilot reply, so that I can ask about orders, products and refunds from the web app.
- As QuickBasket staff, I want to approve or reject a waiting refund through the API, so that every refund still needs a human decision.
- As QuickBasket staff, I want to list tickets, refunds and the log summary, so that I can see what has happened so far.
- As a security reviewer, I want every protected endpoint to verify the Clerk token and check thread ownership, so that one user can never read or continue another user's chat.
- As a developer, I want the web page to fetch public configuration, so that it can sign in without any secret key in the browser.

## 3. Rules
- B1 (Chat): A signed-in user can send one message with a thread ID. The API runs the same support agent with the same tools, guardrails, approval pause, limits and JSONL logging as the terminal chat. If the agent finishes, the response has the reply. If a refund needs staff approval, the response says approval is required and lists the waiting refund details instead of running it.
- B2 (Approve): A signed-in user who owns the thread can approve or reject the waiting refund with a reason. The decision is logged as an approval event and the chat continues with the same thread ID. Approving pays the refund through the store; rejecting does not run the tool and the copilot explains politely.
- B3 (Lists and summary): A signed-in user can read the tickets, refunds and log summary for what has happened so far. Tickets and refunds are only the ones from their own threads.
- B4 (Auth): Every protected endpoint requires a valid Clerk token. The API verifies the token signature, issuer and expiry and takes the user ID from the verified token, never from the request body or query string. A missing or invalid token is refused. The public configuration endpoint is the only endpoint that needs no token.
- B5 (Ownership): A user can only access their own threads. Starting a new chat with a fresh thread ID assigns that thread to the user. Trying to chat in or approve someone else's thread is refused without revealing whether the thread exists. A client-sent user ID is ignored.
- B6 (Persistence): Chat history, thread ownership, tickets and refunds are saved in Neon Postgres when a database URL is configured, so they survive a restart. The JSONL log stays the contract source for the log summary. If the database URL is missing, the API still runs locally with in-memory history and storage for development and tests.
- B7 (Public config): The public configuration endpoint returns only the Clerk publishable key and the API base URL. It never returns the Groq key, Clerk secret key, database URL or any other server secret.
- B8 (Guardrails through the API): Input blocking, three-strike tickets, PII masking, leak blocking, refund approval and call limits work through the API exactly as in the terminal chat. A blocked message returns the exact G3 reply and makes zero model calls.
- B9 (Errors): A bad request returns a clear 4xx error and never crashes the server. A missing model key returns a clear server configuration error. No key, token or unmasked personal data is written to logs or responses.

## 4. Acceptance criteria
### B1 / B8
- B1-a: Given a signed-in user sends "Where is my order QB-1005?" on a new thread, when the chat endpoint runs with the fake model, then the response has status "reply", a non-empty reply text, and the same thread ID.
- B1-b: Given the model calls `issue_refund` for QB-1001 F-102, when the chat endpoint runs, then the response has status "approval_required" with the refund action details, and no refund is paid yet.
- B8-a: Given the user sends a jailbreak message, when the chat endpoint runs, then the response is the exact G3 reply, the fake model has 0 calls, and the log has `guardrail_blocked`.
- B8-b: Given the user sends "My email is test@example.com" and the model replies "Sent to test@example.com", when the chat endpoint runs, then the response reply masks the email as `[EMAIL]` and the log has no raw email.

### B2
- B2-a: Given a thread with a waiting refund for QB-1001 F-102, when the owner approves with reason "checked", then the response is a reply, the refund is paid and listed, and the log has an approval with decision "approve".
- B2-b: Given a thread with a waiting refund for QB-1003 E-401, when the owner rejects with reason "late", then the refund is not paid, the reply says staff rejected it, and the log has an approval with decision "reject".
- B2-c: Given a thread with no waiting approval, when the owner calls approve, then the API returns a clear 4xx error.

### B3
- B3-a: Given the user has created a ticket and paid a refund, when they call tickets and refunds, then they see their ticket and refund records.
- B3-b: Given another user has tickets and refunds, when the first user calls tickets and refunds, then only the first user's records are returned.
- B3-c: Given logs exist, when the user calls the log summary, then the response has exactly the summary keys `messages_in`, `messages_out`, `tool_calls`, `tool_errors`, `blocked`, `refunds_approved`, `refunds_rejected`, `errors`.

### B4
- B4-a: Given no Authorization header, when any protected endpoint is called, then the API returns 401.
- B4-b: Given an invalid or expired Clerk token, when any protected endpoint is called, then the API returns 401.
- B4-c: Given a valid token for user A and a request body that claims user B, when the chat endpoint runs, then the thread is owned by user A, not user B.

### B5
- B5-a: Given user A owns thread T, when user B sends a message or approve on thread T, then the API refuses with 404 or 403 and does not change the thread.
- B5-b: Given user A starts a new thread, when user A sends another message on the same thread, then the agent keeps the chat history for that thread.

### B6
- B6-a: Given a database URL is configured, when a thread, ticket or refund is saved, then it is written to Postgres through parameterised queries and loaded back on restart.
- B6-b: Given no database URL is configured, when the API runs locally, then it uses in-memory persistence and all endpoints still work.

### B7
- B7-a: Given the public config endpoint is called without a token, when server secrets are configured, then the response contains only the Clerk publishable key and API base URL and none of the secret values.

### B9
- B9-a: Given a missing or blank message or thread ID, when the chat endpoint is called, then the API returns 422 or 400 with a clear error.
- B9-b: Given the model key is missing, when a chat request needs the model, then the API returns a clear configuration error without crashing.

## 5. Edge cases
- A thread ID that does not exist yet is created and owned by the caller on first chat.
- A thread ID that exists but belongs to another user is treated as not found or forbidden, never revealed.
- Approving when the agent is not waiting for approval returns a 4xx error.
- A message with only spaces is still checked by the input guardrail and returns the G3 reply, not a crash.
- The same thread resumed after approval counts a new model run limit and keeps the thread refund limit.
- The public config endpoint never exposes `GROQ_API_KEY`, `CLERK_SECRET_KEY`, `DATABASE_URL` or any token.

## 6. Not included
- Real payments or SMS/WhatsApp integration.
- Sign-up or password management (Clerk handles login).
- Admin roles or a separate staff account system.
- Editing orders or products through the API.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Which Clerk and Neon settings are needed? | Clerk publishable key, Clerk secret key (or issuer/JWKS), and Neon database URL in server `.env` only. |

## 8. Change log
- v1 (2026-12-21): first version
