# Spec: Help center knowledge base (RAG)

- Feature: 04 Knowledge base
- Status: Draft
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
Customers ask policy questions ("How much is delivery?", "Can I return milk after 2 days?").
The answers live in the 20 help center pages, so the customer assistant needs a searchable
knowledge base that finds the right page sections and refuses to guess when nothing matches.
Customers and the customer assistant use it; staff keep using `data/policies.md`.

## 2. User stories
- As a customer, I want answers from the official help pages, so that I can trust what the assistant says.
- As the customer assistant, I want the 3 best matching help sections with their source names, so that I can answer and cite the page.
- As the customer assistant, I want a clear "not found" when nothing matches, so that I never make up a policy.
- As the business owner, I want to rebuild the index from the help pages at any time, so that updated pages are searchable without duplicates.

## 3. Rules
- K1: The Markdown pages in `data/help/` are the only source for help answers. Each page has a title (`# `) and sections (`## `).
- K2: Pages are split into chunks at their `## ` headings. A section longer than 800 characters is split again into chunks of at most 800 characters with a small overlap. Every chunk remembers its page file, page title, section heading and a readable source ("Title › Heading").
- K3: Every chunk is turned into an embedding with the embedding model named in the settings. Searches use the same model. (No `task_type` is set on Gemini embeddings.)
- K4: Chunks and embeddings live in the Qdrant collection named in the settings. With `QDRANT_URL` set the cloud cluster is used; with it empty a local folder (`QDRANT_PATH`) is used.
- K5: A rebuild command deletes the collection if it exists, creates it again with the embedding size and stores every chunk. It prints the number of pages and chunks. Running it twice gives the same numbers (no duplicates).
- K6: A search returns at most the 3 best chunks, best first, each with its text, its source and its score.
- K7: When even the best chunk scores below the cutoff in the settings (`MIN_SCORE`), the search returns "not found" (`found: False`) and no results.
- K8: If the help center cannot be reached (Qdrant error), the search returns `found: False` with a clear `error` message and never crashes.
- P1-P7 (setup already merged in the change request): `get_embeddings()`, `get_vector_client()`, `python -m copilot.config rag`, `fake_embeddings()` and `memory_qdrant()`.

## 4. Acceptance criteria
- K1-a: Given the 20 pages in `data/help/`, when they are loaded, then there is one document per `.md` file with metadata `file` (e.g. `07-refund-policy.md`) and `title` (e.g. `Refund policy`).
- K2-a: Given a page with several `## ` headings, when it is split, then each chunk belongs to exactly one heading and its source is `"Title › Heading"`.
- K2-b: Given a section of 2,000 characters, when it is split with `max_chars=800`, then every chunk is at most 800 characters and neighbouring chunks share a small overlap.
- K3-a: Given fake embeddings, when a chunk is indexed and the same text is searched, then the score is near 1.
- K4-a: Given `QDRANT_URL` empty, when the vector client is made, then it uses the local folder from `QDRANT_PATH`; given a URL, it uses the cloud client.
- K5-a: Given a fresh in-memory Qdrant, when `build_index` runs twice, then both runs return the same `{"pages": 20, "chunks": n}` and the collection has `n` points (no duplicates).
- K6-a: Given an indexed help center, when "How much is delivery?" is searched, then at most 3 results come back best first and the top result's file is `03-delivery-times-and-fees.md`.
- K7-a: Given a question unrelated to any chunk (e.g. "Do you have a shop in Lahore?"), when it is searched, then `found` is False and `results` is empty.
- K8-a: Given a Qdrant client whose search raises an error, when it is searched, then `found` is False, `results` is empty and `error` is a clear non-empty string; no exception escapes.
- K6-b: The CLI command `rebuild-index` rebuilds the index and prints the pages and chunks counts.

## 5. Edge cases
- A page with text before the first `## ` heading: it is kept under the page title as heading (or skipped if empty), never lost silently.
- A section with trailing spaces or Windows line endings is split the same way.
- An empty or whitespace-only query returns "not found" without calling Qdrant.
- Qdrant returns fewer than 3 points: return what exists.
- Rebuilding when the collection does not exist yet must not fail.
- A stale collection with a different vector size is deleted and recreated on rebuild.

## 6. Not included
- Answering questions with the chat model (Feature 5 does that).
- Uploading or editing help pages from the website.
- Keyword/hybrid search (bonus only).
- Indexing `data/policies.md` (that stays for the staff copilot, X5).

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| What score cutoff should we start with? | `MIN_SCORE=0.6`, tune with E1 evals. |

## 8. Change log
- v1 (2026-12-22): first version
