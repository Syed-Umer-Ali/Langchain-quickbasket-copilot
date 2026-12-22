# Plan: Help center knowledge base (RAG)

- Spec: specs/04-knowledge-base/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Load the Markdown pages as LangChain `Document`s, split them at `## ` headings and by size
with `RecursiveCharacterTextSplitter` (from `langchain-text-splitters`), embed the chunks and
store them as points in Qdrant using the `qdrant-client` models directly (`VectorParams`,
`PointStruct`). `HelpSearch` embeds the query, asks Qdrant for the top 3 nearest points and
applies the `min_score` cutoff. Every Qdrant call is wrapped so failures come back as a clear
`error` string. The CLI `rebuild-index` command calls `build_index` with the real settings.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/knowledge.py` | new | `load_help_pages`, `split_pages`, `build_index`, `HelpSearch` |
| `copilot/cli.py` | changed | add the `rebuild-index` subcommand |
| `tests/test_knowledge.py` | new (end of project) | K1 to K8 tests with fake embeddings and `memory_qdrant()` |

## 3. Data
One Qdrant point per chunk:
```json
{
  "id": 1,
  "vector": [0.01, 0.02, "..."],
  "payload": {
    "text": "Delivery fee\n\nThe delivery fee is Rs 150 per order...",
    "source": "Delivery times and fees › Delivery fee",
    "file": "03-delivery-times-and-fees.md",
    "title": "Delivery times and fees",
    "heading": "Delivery fee"
  }
}
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `load_help_pages(folder="data/help")` | folder path | list of `Document` sorted by file name, metadata `file`, `title` | K1 |
| `split_pages(pages, max_chars=800)` | list of `Document` | list of chunk `Document`s with metadata `file`, `title`, `heading`, `source` | K2 |
| `build_index(client, embeddings, collection="quickbasket_help", folder="data/help")` | Qdrant client, embeddings | `{"pages": int, "chunks": int}`; deletes/creates collection, upserts all chunks | K3, K4, K5 |
| `HelpSearch(client, embeddings, collection="quickbasket_help", min_score=0.6)` | Qdrant client, embeddings | object with `search(query)` | K6, K7, K8 |
| `HelpSearch.search(query)` | text | `{"found": bool, "results": [{"text", "source", "file", "score"}], "error": str or None}` | K6, K7, K8 |

Splitter details: sections are found by lines starting with `## `. Text before the first
`## ` is kept under the page title. Each section becomes `heading\n\nbody`; if longer than
`max_chars`, `RecursiveCharacterTextSplitter(chunk_size=max_chars, chunk_overlap=100)` splits
it. `build_index` reads the vector size from one embedding (never hard-coded), deletes the
collection if `client.collection_exists(collection)`, creates it with cosine distance and
upserts points with integer ids `1..n`. `search` returns early for blank queries, uses
`client.query_points(..., limit=3)`, and catches every exception as K8.

## 5. Screens
No screens. Terminal check: `uv run python -m copilot.cli rebuild-index` prints
`pages: 20` and `chunks: <n>`.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_K1_load_help_pages` | K1 | `tests/test_knowledge.py` |
| `test_K2_split_at_headings_and_source` | K2-a | `tests/test_knowledge.py` |
| `test_K2_long_section_split_with_overlap` | K2-b | `tests/test_knowledge.py` |
| `test_K5_build_index_twice_same_counts` | K5-a | `tests/test_knowledge.py` |
| `test_K6_search_returns_top_3_best_first` | K6-a | `tests/test_knowledge.py` |
| `test_K7_low_score_is_not_found` | K7-a | `tests/test_knowledge.py` |
| `test_K8_qdrant_error_is_clear_not_crash` | K8-a | `tests/test_knowledge.py` |
| `test_K6_cli_rebuild_index_prints_counts` | K6-b | `tests/test_knowledge.py` |

## 7. Risks
- Fake embeddings give near-1 scores only for the exact same text; tests for K6 search the exact text of a known chunk and for K7 use an unrelated question with a high cutoff.
- Local Qdrant locks its folder while open; CLI and tests close the client in `finally`, and tests use `memory_qdrant()`.
- Qdrant client API differences (`search` vs `query_points`): pin to `query_points` (qdrant-client 1.15).
