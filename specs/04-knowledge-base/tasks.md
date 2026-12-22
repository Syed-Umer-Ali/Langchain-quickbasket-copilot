# Tasks: Help center knowledge base (RAG)

- Plan: specs/04-knowledge-base/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [ ] 1 (K1, K2): write `load_help_pages` and `split_pages` in `copilot/knowledge.py` | Files: `copilot/knowledge.py` | Done when: loading `data/help` gives 20 documents with `file` and `title`, and a 2,000-character section splits into chunks of at most 800 characters with overlap.
- [ ] 2 (K3, K4, K5): write `build_index` with delete/create collection, embeddings and upsert | Files: `copilot/knowledge.py` | Done when: with `fake_embeddings()` + `memory_qdrant()`, two runs return the same `{"pages": 20, "chunks": n}` and the collection holds `n` points.
- [ ] 3 (K6, K7, K8): write `HelpSearch.search` with top 3, cutoff and error handling | Files: `copilot/knowledge.py` | Done when: exact chunk text is found with score near 1, unrelated text gives `found: False`, and a failing client returns a clear `error`.
- [ ] 4 (K5): add the `rebuild-index` CLI subcommand | Files: `copilot/cli.py` | Done when: `uv run python -m copilot.cli rebuild-index` prints pages and chunks and running it twice gives the same numbers.
- [ ] 5 (manual): try the three questions from the brief against real embeddings and Qdrant (delivery fee, milk refund in Roman Urdu, Lahore not found) | Files: none | Done when: results match the brief (needs `GOOGLE_API_KEY` in `.env`).
- [ ] 6 (tests): write `tests/test_knowledge.py` with K1-K8 tests (at the end, with the full test suite) | Files: `tests/test_knowledge.py` | Done when: `uv run pytest` is green offline.
- [ ] Last: run `uv run pytest`, set the spec status to Done | Done when: all tests are green
