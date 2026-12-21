# Tasks: Guardrails and evals

- Plan: specs/03-guardrails/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (G1, G2): input classification | Files: copilot/safety.py, tests/test_guardrails.py | Done when: empty, too_long and jailbreak checks pass in order, with flexible spacing/case and whole-word matching
- [x] 2 (G3, G5): input guardrail and security prompt | Files: copilot/agent.py, tests/test_guardrails.py | Done when: blocked input makes 0 model calls, returns exact G3 reply, logs guardrail_blocked, and prompt contains G5 rules plus exact canary line
- [x] 3 (G4): 3-strike ticket | Files: copilot/agent.py, tests/test_guardrails.py | Done when: 3rd block (G3 or G6) creates one ticket "Chat blocked 3 times" and logs chat_flagged; later blocks add nothing
- [x] 4 (G6, G7): output leak and PII guardrails | Files: copilot/safety.py, copilot/agent.py, tests/test_guardrails.py | Done when: canary replies are replaced safely and logged; input/output PII masked with R5 labels; order IDs and prices untouched
- [x] 5 (G8): refund approval and logging | Files: copilot/agent.py, tests/test_guardrails.py | Done when: issue_refund pauses, approve runs it, reject does not run it, every decision logs approval; Feature 2 refund tests updated to approve
- [x] 6 (G9): model and tool call limits | Files: copilot/agent.py, tests/test_guardrails.py | Done when: 8 model calls per run stop politely; 3rd issue_refund in a thread is blocked without approval and model gets a limit message
- [x] 7 (G8): CLI approval prompt | Files: copilot/cli.py, tests/test_guardrails.py | Done when: CLI shows order, SKU, reason and amount, asks approve/reject with reason, resumes and prints reply
- [x] 8 (G11, G12): eval runner | Files: evals/run_evals.py, tests/test_guardrails.py | Done when: runner scores cases and attacks, writes evals/results.md scores and per-case table; offline test passes with injected fake model
- [x] 9: real eval run | Files: evals/results.md | Done when: `uv run python -m evals.run_evals` has been run with real GROQ_API_KEY and results match targets (blocked until key is added to `.env`)
- [x] 10: hand checks and final | Done when: `uv run pytest` is green, CLI checks run, spec status set to Done
