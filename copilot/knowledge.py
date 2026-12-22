"""Help center knowledge base: load pages, split, index in Qdrant and search (K1-K8)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

DEFAULT_COLLECTION = "quickbasket_help"
DEFAULT_FOLDER = "data/help"
DEFAULT_MAX_CHARS = 800
DEFAULT_OVERLAP = 100
DEFAULT_MIN_SCORE = 0.6
MAX_RESULTS = 3

_HEADING_RE = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)


def _page_title(text: str, fallback: str) -> str:
    """Return the first `# ` heading of a page, or the fallback file stem."""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# ") and not stripped.startswith("## "):
            return stripped[2:].strip() or fallback
    return fallback


def load_help_pages(folder: str | Path = DEFAULT_FOLDER) -> list[Document]:
    """Load one LangChain Document per Markdown file, sorted by file name (K1)."""
    base = Path(folder)
    pages: list[Document] = []
    for path in sorted(base.glob("*.md"), key=lambda item: item.name):
        text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        title = _page_title(text, path.stem)
        pages.append(
            Document(
                page_content=text,
                metadata={"file": path.name, "title": title},
            )
        )
    return pages


def _sections(text: str, title: str) -> list[tuple[str, str]]:
    """Split a page into (heading, body) pairs at `## ` headings (K2)."""
    matches = list(_HEADING_RE.finditer(text))
    sections: list[tuple[str, str]] = []

    prefix_end = matches[0].start() if matches else len(text)
    prefix_lines = [
        line
        for line in text[:prefix_end].splitlines()
        if not line.strip().startswith("# ")
    ]
    prefix = "\n".join(prefix_lines).strip()
    if prefix:
        sections.append((title, prefix))

    for index, match in enumerate(matches):
        heading = match.group(1).strip()
        body_start = match.end()
        body_end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[body_start:body_end].strip()
        sections.append((heading, body))

    return sections


def split_pages(
    pages: list[Document], max_chars: int = DEFAULT_MAX_CHARS
) -> list[Document]:
    """Split pages at `## ` headings and by size with a small overlap (K2)."""
    if max_chars <= 0:
        raise ValueError("max_chars must be greater than 0.")
    overlap = min(DEFAULT_OVERLAP, max_chars // 4)
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_chars,
        chunk_overlap=overlap,
        length_function=len,
    )

    chunks: list[Document] = []
    for page in pages:
        title = str(page.metadata.get("title", ""))
        file_name = str(page.metadata.get("file", ""))
        for heading, body in _sections(page.page_content, title):
            text = f"{heading}\n\n{body}".strip() if body else heading
            pieces = [text] if len(text) <= max_chars else splitter.split_text(text)
            for piece in pieces:
                if not piece.strip():
                    continue
                chunks.append(
                    Document(
                        page_content=piece,
                        metadata={
                            "file": file_name,
                            "title": title,
                            "heading": heading,
                            "source": f"{title} › {heading}",
                        },
                    )
                )
    return chunks


def build_index(
    client: Any,
    embeddings: Any,
    collection: str = DEFAULT_COLLECTION,
    folder: str | Path = DEFAULT_FOLDER,
) -> dict[str, int]:
    """Delete and recreate the collection, then store every chunk (K3-K5)."""
    from qdrant_client.models import Distance, PointStruct, VectorParams

    pages = load_help_pages(folder)
    chunks = split_pages(pages)
    texts = [chunk.page_content for chunk in chunks]
    vectors = embeddings.embed_documents(texts) if texts else []
    vector_size = len(vectors[0]) if vectors else len(embeddings.embed_query("dim"))

    if client.collection_exists(collection):
        client.delete_collection(collection_name=collection)
    client.create_collection(
        collection_name=collection,
        vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
    )

    if chunks:
        points = [
            PointStruct(
                id=index,
                vector=vectors[index - 1],
                payload={
                    "text": chunk.page_content,
                    "source": chunk.metadata["source"],
                    "file": chunk.metadata["file"],
                    "title": chunk.metadata["title"],
                    "heading": chunk.metadata["heading"],
                },
            )
            for index, chunk in enumerate(chunks, start=1)
        ]
        client.upsert(collection_name=collection, points=points, wait=True)

    return {"pages": len(pages), "chunks": len(chunks)}


class HelpSearch:
    """Search the help center and return the best 3 chunks or not found (K6-K8)."""

    def __init__(
        self,
        client: Any,
        embeddings: Any,
        collection: str = DEFAULT_COLLECTION,
        min_score: float = DEFAULT_MIN_SCORE,
    ) -> None:
        self.client = client
        self.embeddings = embeddings
        self.collection = collection
        self.min_score = float(min_score)

    def search(self, query: str) -> dict[str, Any]:
        """Search the help center for one question (K6, K7, K8)."""
        if not isinstance(query, str) or not query.strip():
            return {"found": False, "results": [], "error": None}

        try:
            vector = self.embeddings.embed_query(query)
            response = self.client.query_points(
                collection_name=self.collection,
                query=vector,
                limit=MAX_RESULTS,
                with_payload=True,
            )
            points = list(getattr(response, "points", response) or [])
        except Exception as exc:  # noqa: BLE001 - K8: clear error, never crash
            return {
                "found": False,
                "results": [],
                "error": f"Help center search failed: {type(exc).__name__}: {exc}",
            }

        results: list[dict[str, Any]] = []
        for point in points:
            payload = getattr(point, "payload", None) or {}
            results.append(
                {
                    "text": str(payload.get("text", "")),
                    "source": str(payload.get("source", "")),
                    "file": str(payload.get("file", "")),
                    "score": float(getattr(point, "score", 0.0) or 0.0),
                }
            )
        results.sort(key=lambda item: item["score"], reverse=True)
        results = results[:MAX_RESULTS]

        if not results or results[0]["score"] < self.min_score:
            return {"found": False, "results": [], "error": None}
        return {"found": True, "results": results, "error": None}
