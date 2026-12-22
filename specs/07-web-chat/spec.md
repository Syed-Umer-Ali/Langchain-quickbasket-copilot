# Spec: Customer web chat

- Feature: 07 Web chat
- Status: Draft
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
Customers need a simple page where they can log in, chat with the QuickBasket customer
assistant, see the help sources, see their tickets, ask for a person, start a new chat and
log out. The page must be safe (no keys), fast, plain HTML/CSS/JS and work on a phone screen.
It must also deploy cleanly as a static site on Vercel and talk to the FastAPI backend.

## 2. User stories
- As a customer, I want to log in with my customer ID and last 4 phone digits, so that I can see only my own chat and orders.
- As a customer, I want to see the conversation and a "typing…" note while the assistant works, so that I know it is responding.
- As a customer, I want to see the sources under each answer, so that I can check the help page.
- As a customer, I want to see my ticket number and status in the chat and in a "My tickets" view, so that I know the team is handling it.
- As a customer, I want a "Talk to a person" button, a "New chat" button and a "Log out" button, so that I stay in control.
- As the business owner, I want no API keys in the page and only calls to our backend, so that the site is safe to publish.

## 3. Rules
- W1: A login screen asks for customer ID and the last 4 phone digits and shows a clear message when login fails (the same message for wrong ID and wrong digits).
- W2: A chat screen shows the conversation, a message box and a Send button. While the assistant works, the button is disabled and a "typing…" note shows.
- W3: Under each assistant answer, the sources returned by the backend are shown (when there are any).
- W4: When the backend returns a ticket for an answer, the chat shows its number and status.
- W5: A "My tickets" view lists the customer's tickets with status and staff reply.
- W6: A "Talk to a person" button sends a message asking for a person (the backend creates an `asked_for_human` ticket).
- W7: A "New chat" button starts a fresh chat (new chat ID, empty messages). A "Log out" button forgets the session and returns to the login screen.
- W8: The page has no API keys or secrets, only talks to our backend, and works on a phone-sized screen.
- A10: The page sends the session token as `Authorization: Bearer <token>`; a 401 sends the customer back to login.
- Deployment: the page is plain static files with no build step; the backend URL is a public setting (default same origin), so the frontend can be hosted on Vercel and the backend on Vercel too.

## 4. Acceptance criteria
- W1-a: Given the login screen, when the customer enters C-101 and wrong digits, then the backend's error message "Wrong customer ID or digits." is shown and the chat screen stays hidden.
- W1-b: Given C-101 and "4567", when login succeeds, then the chat screen shows with the customer's name and the token is kept in session storage (not local storage).
- W2-a: Given a message is typed and Send is clicked, when the request is in flight, then Send is disabled, the input is cleared, and a "typing…" note is visible.
- W2-b: Given the backend answers, when the reply arrives, then the user message and assistant reply are both visible and Send is enabled again.
- W3-a: Given the backend returns `sources: ["Refund policy › Fresh items"]`, when the reply is shown, then that source is displayed under the assistant answer.
- W4-a: Given the backend returns `ticket: {"ticket_id": "T-0001", "status": "open"}`, then the chat shows "T-0001" and "open".
- W5-a: Given the customer clicks "My tickets", when `/api/tickets` returns tickets, then each ticket's number, status, summary and staff reply are listed; an empty list shows a friendly message.
- W6-a: Given the customer clicks "Talk to a person", then the page sends a chat message asking for a person and shows the reply/ticket like any other message.
- W7-a: Given the customer clicks "New chat", then a new chat ID is used and the message list is empty.
- W7-b: Given the customer clicks "Log out", then the token is removed and the login screen is shown.
- W8-a: Given all files in `web/`, then none contains a key pattern (`AIza`, `sk-`, `qdrant` key, `GROQ_API_KEY`, `GOOGLE_API_KEY`) and the only network calls are to the configured backend base URL.
- W8-b: Given a 360px-wide screen, then the layout fits without horizontal scrolling (responsive CSS with max-width and flexible controls).

## 5. Edge cases
- Backend unreachable or network error: show a friendly "Could not reach the server" message and enable Send again.
- 429 rate limit or locked login: show the backend's message.
- Empty message or only spaces: Send does nothing (no request).
- Pressing Enter in the message box sends the message; Shift+Enter is not needed for a single-line input.
- Page reload: session token in sessionStorage keeps the customer logged in for the tab; chat messages may reset to a fresh chat.
- Long replies and sources wrap and never overflow the phone screen.
- Ticket in a reply with status other than open (e.g. waiting_on_customer) shows the exact status.
- Multiple clicks on Send while waiting are ignored.

## 6. Not included
- Streaming replies (bonus).
- Staff web page (bonus).
- Real sign-up, passwords or password reset.
- Next.js or any build step (plain HTML/CSS/JS only).
- Uploading help pages.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| How does the frontend find the backend when deployed separately? | Public `web/config.js` value `API_BASE_URL`; empty means same origin. No secrets. |
| Where is the token stored? | `sessionStorage`, so closing the tab forgets it and Log out removes it. |

## 8. Change log
- v1 (2026-12-22): first version
