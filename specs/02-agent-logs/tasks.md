# Tasks: Support chat agent and logs

- Plan: specs/02-agent-logs/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (L1 to L7): logs module | Files: copilot/logs.py, tests/test_logs.py (L1 to L7 tests) | Done when: all L1 to L7 tests pass, folder creation/masking/truncation/summary verified
- [x] 2 (R24, R25, R26): agent tools, instructions, memory | Files: copilot/agent.py, tests/test_agent.py (R24 to R26 tests) | Done when: 5 exact tools, policies prompt, thread memory tests pass
- [x] 3 (R28, L3, L5): tool logging, error resilience | Files: copilot/agent.py | Done when: tool_call/error logs and R28 tests pass
- [x] 4 (R29): settings independence | Files: copilot/agent.py, tests/test_agent.py | Done when: R29 tests pass with no keys or .env
- [x] 5 (R27, L8): terminal chat and logs commands | Files: copilot/cli.py, tests/test_agent.py, tests/test_logs.py | Done when: CLI chat/logs tests pass
- [x] 6: hand checks (`uv run python -m copilot.cli logs`, `logs --last 5`, fake-agent chat via tests) | Done when: output matches plan examples
- [x] Last: run `uv run pytest`, set the spec status to Done | Done when: all tests are green
