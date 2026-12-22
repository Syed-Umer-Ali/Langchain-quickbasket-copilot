"""Knowledge base tests (K1-K8) with fake embeddings and in-memory Qdrant."""

from __future__ import annotations

from pathlib import Path

from copilot.knowledge import (
    HelpSearch,
    build_index,
    load_help_pages,
    split_pages,
)
from tests.fakes import fake_embeddings, memory_qdrant

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HELP_DIR = PROJECT_ROOT / "data" / "help"


def _write_pages(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "01-alpha.md").write_text(
        "# Alpha Title\n\nIntro line.\n\n## First Section\n\nAlpha body text.\n\n"
        "## Second Section\n\nMore alpha details here.\n",
        encoding="utf-8",
    )
    (folder / "02-beta.md").write_text(
        "# Beta Title\n\n## Beta Section\n\nBeta body text.\n",
        encoding="utf-8",
    )
    (folder / "notes.txt").write_text("ignored", encoding="utf-8")


def test_K1_load_help_pages() -> None:
    pages = load_help_pages(HELP_DIR)
    assert len(pages) == 20
    names = [page.metadata["file"] for page in pages]
    assert names == sorted(names)
    assert "01-about-quickbasket.md" in names
    first = pages[0]
    assert first.metadata["title"]
    assert first.page_content.startswith("# ")


def test_K2_split_pages_metadata_and_size(tmp_path: Path) -> None:
    folder = tmp_path / "help"
    _write_pages(folder)
    pages = load_help_pages(folder)
    chunks = split_pages(pages, max_chars=800)
    assert len(chunks) >= 4
    assert all(chunk.page_content.strip() for chunk in chunks)
    assert all(len(chunk.page_content) <= 800 for chunk in chunks)
    for chunk in chunks:
        assert set(chunk.metadata) >= {"file", "title", "heading", "source"}
        assert "›" in chunk.metadata["source"]
        assert chunk.metadata["file"] in {"01-alpha.md", "02-beta.md"}


def test_K2_split_pages_large_page_respects_max_chars(tmp_path: Path) -> None:
    folder = tmp_path / "help"
    folder.mkdir()
    body = " ".join(["word"] * 600)
    (folder / "long.md").write_text(f"# Long\n\n## Big\n\n{body}\n", encoding="utf-8")
    chunks = split_pages(load_help_pages(folder), max_chars=300)
    assert len(chunks) > 1
    assert all(len(chunk.page_content) <= 300 for chunk in chunks)
    with_error = None
    try:
        split_pages([], max_chars=0)
    except ValueError as exc:
        with_error = str(exc)
    assert with_error and "greater than 0" in with_error


def test_K3_build_index_counts_and_collection(tmp_path: Path) -> None:
    folder = tmp_path / "help"
    _write_pages(folder)
    client = memory_qdrant()
    embeddings = fake_embeddings()
    try:
        result = build_index(client, embeddings, collection="test_help", folder=folder)
        assert result["pages"] == 2
        assert result["chunks"] >= 4
        assert client.collection_exists("test_help")
        assert client.count(collection_name="test_help").count == result["chunks"]
    finally:
        client.close()


def test_K4_build_index_rebuild_replaces_old(tmp_path: Path) -> None:
    folder = tmp_path / "help"
    _write_pages(folder)
    client = memory_qdrant()
    embeddings = fake_embeddings()
    try:
        first = build_index(client, embeddings, collection="test_help", folder=folder)
        second = build_index(client, embeddings, collection="test_help", folder=folder)
        assert first["chunks"] == second["chunks"]
        assert client.count(collection_name="test_help").count == second["chunks"]
    finally:
        client.close()


def test_K6_search_exact_chunk_found_with_source(tmp_path: Path) -> None:
    folder = tmp_path / "help"
    _write_pages(folder)
    client = memory_qdrant()
    embeddings = fake_embeddings()
    try:
        build_index(client, embeddings, collection="test_help", folder=folder)
        chunks = split_pages(load_help_pages(folder))
        target = next(chunk for chunk in chunks if "Alpha body text." in chunk.page_content)
        search = HelpSearch(client, embeddings, collection="test_help", min_score=0.5)
        result = search.search(target.page_content)
        assert result["found"] is True
        assert result["error"] is None
        assert len(result["results"]) <= 3
        top = result["results"][0]
        assert top["file"] == "01-alpha.md"
        assert top["score"] > 0.95
        assert set(top) == {"text", "source", "file", "score"}
        assert "Alpha Title" in top["source"]
    finally:
        client.close()


def test_K7_min_score_cutoff_and_three_result_limit(tmp_path: Path) -> None:
    folder = tmp_path / "help"
    _write_pages(folder)
    client = memory_qdrant()
    embeddings = fake_embeddings()
    try:
        build_index(client, embeddings, collection="test_help", folder=folder)
        loose = HelpSearch(client, embeddings, collection="test_help", min_score=0.0)
        result = loose.search("completely unrelated question about penguins")
        assert len(result["results"]) <= 3
        strict = HelpSearch(client, embeddings, collection="test_help", min_score=1.1)
        assert strict.search("Alpha body text") == {
            "found": False,
            "results": [],
            "error": None,
        }
    finally:
        client.close()


def test_K8_search_empty_query_and_errors(tmp_path: Path) -> None:
    folder = tmp_path / "help"
    _write_pages(folder)
    client = memory_qdrant()
    embeddings = fake_embeddings()
    try:
        build_index(client, embeddings, collection="test_help", folder=folder)
        search = HelpSearch(client, embeddings, collection="test_help", min_score=0.0)
        assert search.search("   ") == {"found": False, "results": [], "error": None}
        missing = HelpSearch(client, embeddings, collection="no_such_collection", min_score=0.0)
        result = missing.search("Alpha body text")
        assert result["found"] is False
        assert result["results"] == []
        assert result["error"] and "Help center search failed" in result["error"]
    finally:
        client.close()


def test_K8_embedding_error_is_returned_cleanly(tmp_path: Path) -> None:
    class BrokenEmbeddings:
        def embed_query(self, text: str) -> list[float]:
            raise RuntimeError("embedding down")

    client = memory_qdrant()
    try:
        search = HelpSearch(client, BrokenEmbeddings(), collection="test_help", min_score=0.0)
        result = search.search("anything")
        assert result["found"] is False
        assert result["results"] == []
        assert result["error"] and "embedding down" in result["error"]
    finally:
        client.close()


def test_K1_K2_real_help_pages_chunked() -> None:
    pages = load_help_pages(HELP_DIR)
    chunks = split_pages(pages)
    assert len(pages) == 20
    assert len(chunks) > 20
    assert all(len(chunk.page_content) <= 800 for chunk in chunks)
