# Tasks: Ticket triage

- Plan: specs/04-triage/plan.md

> Each task takes 30 minutes or less. Per the user's instruction for this bonus: code first, tests at the end after asking the user. Tick [x] only when the check passes.

- [x] 1 (R16, R19): `TicketTriage` model and `copilot/triage.py` skeleton | Files: copilot/triage.py | Done when: the six fields and exact allowed values match TECH-REQUIREMENTS section 4
- [x] 2 (R20-R23): `apply_priority_rules(triage, text)` plain-Python rules | Files: copilot/triage.py | Done when: order ID fix, safety words urgent, legal words at least high, summary max 120 chars, input not mutated
- [x] 3 (R19): `triage_message(text, model)` structured call | Files: copilot/triage.py | Done when: calls `model.with_structured_output(TicketTriage)` once, then applies the rules
- [ ] 4 (CLI): `triage "message"` command | Files: copilot/cli.py | Done when: `uv run python -m copilot.cli triage "..."` prints the six fields and handles missing key cleanly
- [ ] 5 (G11 triage): triage category score in eval runner | Files: evals/run_evals.py | Done when: `run_evals` also triages each case and writes the category score out of 12 to `evals/results.md`
- [ ] 6 (R19-R23, G11): tests at the end (ask user first) | Files: tests/test_triage.py | Done when: at least 6 tests pass and full `uv run pytest` is green
- [ ] Last: hand check, run `uv run pytest`, set spec status to Done | Done when: all tests are green, CLI triage works, spec Done, PR merged
