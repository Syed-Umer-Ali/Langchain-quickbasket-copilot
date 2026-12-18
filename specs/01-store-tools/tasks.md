# Tasks: Store tools and privacy

- Plan: specs/01-store-tools/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [ ] 1 (R1–R18): Write `tests/test_store.py` with one test for every acceptance criterion in the spec, using the fake-free plain store (no model, no network). | Files: `tests/test_store.py` | Done when: `uv run pytest tests/test_store.py` runs and the new tests fail because the store code does not exist yet.
- [ ] 2 (R1–R6): Implement `mask_pii` and the phone-masking helper in `copilot/safety.py`, plus `normalize_order_id`, data loading, `Store.__init__`, `get_order` and `find_products` in `copilot/store.py`. | Files: `copilot/safety.py`, `copilot/store.py` | Done when: tests for R1, R2, R3, R4, R5 and R6 pass and the store's data lives only on the instance.
- [ ] 3 (R7–R12): Implement `check_refund` with the single private rule checker: delivered status, SKU in order (case-insensitive), reason normalisation, category matrix, delivery-day time limit and qty × price amount. | Files: `copilot/store.py` | Done when: tests for R7, R8, R9, R10, R11 and R12 pass, including day 0/1/2 and day 6/7/8 cases.
- [ ] 4 (R13–R14): Implement `issue_refund` and `list_refunds` using the same rule checker, with per-store `RF-0001` numbering that is only used on success and one refund per item line. | Files: `copilot/store.py` | Done when: tests for R13 and R14 pass, including refused attempts not using a number.
- [ ] 5 (R15–R17): Implement `create_ticket` and `list_tickets` with summary length 1–200, category and priority validation, optional normalised existing order ID, and per-store `T-0001` numbering that is only used on success. | Files: `copilot/store.py` | Done when: tests for R15, R16 and R17 pass.
- [ ] 6 (R18): Verify every store has its own orders copy, today date, tickets, refunds and counters; adjust any shared state found. | Files: `copilot/store.py` | Done when: tests for R18 pass and the full `uv run pytest` is green.
- [ ] 7 (Try by hand): Run the 6 hand-check calls from Part 7 (Feature 1) and compare each result with the expected value. | Files: none | Done when: all 6 results match the guide.
- [ ] Last: Run `uv run pytest`, set the spec status to Done, update plan/tasks if anything changed, and commit. | Done when: all tests are green and spec, plan, tasks and code agree.
