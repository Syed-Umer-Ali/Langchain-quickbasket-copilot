# Tasks: Frontend

- Plan: specs/06-frontend/plan.md

> Each task takes 30 minutes or less. Per the user's instruction for this bonus: code first, tests at the end after asking the user. Tick [x] only when the check passes.

- [x] 1 (F1): frontend shell, shared CSS and landing page | Files: frontend/index.html, frontend/css/styles.css | Done when: landing page opens at `/` with brand, description and sign-in area and no build step
- [x] 2 (F2, F6): public config and shared API client | Files: frontend/js/config.js, frontend/js/api.js | Done when: config reads publishable key and API base URL; API client adds Bearer token and readable errors
- [x] 3 (F3): Clerk browser auth and sign-in flow | Files: frontend/js/auth.js, frontend/js/landing.js | Done when: sign-in mounts when configured, signed-in user goes to chat page, missing key shows a clear message
- [x] 4 (F4): chat workspace page | Files: frontend/chat.html, frontend/js/ui.js, frontend/js/chat.js | Done when: user can send messages, see replies, see approval cards with refund details, approve/reject with reason, start a new chat and see errors
- [x] 5 (F5): staff panel page | Files: frontend/staff.html, frontend/js/staff.js | Done when: waiting approvals, tickets, refunds and all eight summary counts load, approve/reject works, refresh works, empty states show
- [ ] 6 (F8): frontend tests at the end (ask user first) | Files: frontend/tests/api.test.js, frontend/tests/ui.test.js | Done when: `cd frontend && node --test tests/` passes with mocked Clerk and fetch
- [ ] Last: hand check in browser with uvicorn, set spec status Done | Done when: pages load without console errors, flows work, tests green, PR merged
