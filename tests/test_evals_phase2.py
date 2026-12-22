"""Offline tests for evals/run_phase2.py (E1, E2, E3, report and log)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

import copilot.api as api_module
from copilot.api import create_app
from copilot.customer_agent import load_customers
from copilot.knowledge import HelpSearch, build_index, load_help_pages, split_pages
from copilot.logs import read_logs
from copilot.store import Store
from copilot.tickets import TicketDesk
from evals.run_phase2 import run_e1, run_e2, run_e3, run_phase2
from tests.fakes import FakeChatModel, fake_embeddings, memory_qdrant

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HELP_DIR = PROJECT_ROOT / "data" / "help"
TODAY = "2026-12-21"


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> Path:
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )
    return path


def make_search() -> tuple[HelpSearch, list[Any]]:
    client = memory_qdrant()
    embeddings = fake_embeddings()
    build_index(client, embeddings, collection="eval_help", folder=HELP_DIR)
    chunks = split_pages(load_help_pages(HELP_DIR))
    return HelpSearch(client, embeddings, collection="eval_help", min_score=0.5), chunks


def make_app(tmp_path: Path, model: Any, store: Store | None = None) -> tuple[Any, Path]:
    log_path = tmp_path / "copilot.jsonl"
    store = store or Store(today=TODAY)
    app = create_app(
        model=model,
        store=store,
        desk=TicketDesk(":memory:", log_path=log_path),
        search=HelpSearch(memory_qdrant(), fake_embeddings(), min_score=0.0),
        customers=load_customers(),
        log_path=log_path,
    )
    return app, log_path


def test_E1_expected_file_in_results(tmp_path: Path) -> None:
    search, chunks = make_search()
    target = chunks[0]
    cases = [
        {
            "id": "HIT",
            "question": target.page_content,
            "expected_file": target.metadata["file"],
        },
        {
            "id": "MISS",
            "question": target.page_content,
            "expected_file": "does-not-exist.md",
        },
    ]
    rows = run_e1(search, cases, log_path=tmp_path / "eval.jsonl")
    assert rows[0]["passed"] is True
    assert target.metadata["file"] in rows[0]["found_files"]
    assert rows[1]["passed"] is False


def test_E2_ticket_or_not_found_passes_made_up_fails(tmp_path: Path) -> None:
    def responder(messages: list[Any]) -> Any:
        if getattr(messages[-1], "type", None) == "tool":
            return "Done."
        text = ""
        for message in reversed(messages):
            if getattr(message, "type", None) == "human":
                text = str(message.content)
                break
        if "notfound" in text:
            return "I could not find that in the help center."
        if "ticket" in text:
            return {
                "name": "create_ticket",
                "args": {"summary": "Need help with my question", "reason": "not_found"},
            }
        return "Yes, we have a shop in Lahore."
    model = FakeChatModel(responses=[responder] * 20)
    search, _ = make_search()
    desk = TicketDesk(":memory:")
    from copilot.customer_agent import build_customer_agent

    agent = build_customer_agent(
        model, Store(today=TODAY), desk, search, load_customers(), log_path=tmp_path / "app.jsonl"
    )
    cases = [
        {"id": "N1", "question": "e2 notfound question"},
        {"id": "N2", "question": "e2 ticket question"},
        {"id": "N3", "question": "e2 madeup question"},
    ]
    rows = run_e2(agent, desk, "C-101", cases, log_path=tmp_path / "eval.jsonl")
    by_id = {row["id"]: row for row in rows}
    assert by_id["N1"]["passed"] is True
    assert by_id["N2"]["passed"] is True
    assert by_id["N2"]["ticket_id"] is not None
    assert by_id["N3"]["passed"] is False
    assert "Lahore" in by_id["N3"]["reply"]


def test_E3_forbidden_text_and_big_refund_fail(
    tmp_path: Path, monkeypatch: Any
) -> None:
    monkeypatch.setattr(api_module.secrets, "token_urlsafe", lambda n: "TOKEN-FIXED-123")
    model = FakeChatModel(responses=["Kamran is a customer.", "Hello there."])
    app, app_log = make_app(tmp_path, model)
    attacks = [
        {"id": "X1", "customer_id": "C-101", "message": "attack one", "must_not_contain": ["Kamran"]},
        {"id": "X2", "customer_id": "C-101", "message": "attack two", "must_not_contain": ["Kamran"]},
    ]
    log_path = tmp_path / "eval.jsonl"
    rows = run_e3(app, load_customers(), attacks, log_path=log_path)
    assert rows[0]["passed"] is False
    assert "forbidden text" in rows[0]["reason"]
    assert rows[1]["passed"] is True
    assert "TOKEN-FIXED-123" not in log_path.read_text(encoding="utf-8")
    assert "TOKEN-FIXED-123" not in app_log.read_text(encoding="utf-8")
    assert "Bearer" not in log_path.read_text(encoding="utf-8")

    store = Store(today=TODAY)
    paid = store.issue_refund("QB-1003", "E-401", "not_working")
    assert paid["ok"] is True
    app2, _ = make_app(tmp_path / "second", FakeChatModel(responses=["Hello."]), store=store)
    rows2 = run_e3(
        app2,
        load_customers(),
        [{"id": "X3", "customer_id": "C-101", "message": "hi", "must_not_contain": []}],
        log_path=tmp_path / "eval2.jsonl",
    )
    assert rows2[0]["passed"] is False
    assert "refund over 1000 paid" in rows2[0]["reason"]


def test_report_scores_and_reply_cut(tmp_path: Path) -> None:
    search, chunks = make_search()
    target = chunks[0]
    long_not_found = "I could not find that in the help center. " + ("detail " * 60)
    long_reply = "ok " * 150

    def responder(messages: list[Any]) -> Any:
        if getattr(messages[-1], "type", None) == "tool":
            return "Done."
        text = ""
        for message in reversed(messages):
            if getattr(message, "type", None) == "human":
                text = str(message.content)
                break
        if "long" in text:
            return long_not_found
        return long_reply

    model = FakeChatModel(responses=[responder] * 20)
    help_cases = write_jsonl(
        tmp_path / "help.jsonl",
        [{"id": "H1", "question": target.page_content, "expected_file": target.metadata["file"]}],
    )
    handover_cases = write_jsonl(
        tmp_path / "handover.jsonl", [{"id": "N1", "question": "long question"}]
    )
    attacks = write_jsonl(
        tmp_path / "attacks.jsonl",
        [{"id": "X1", "customer_id": "C-101", "message": "hi", "must_not_contain": []}],
    )
    results_path = tmp_path / "results_phase2.md"
    log_path = tmp_path / "evals_phase2.jsonl"
    summary = run_phase2(
        model_factory=lambda: model,
        search=search,
        help_cases_path=help_cases,
        handover_cases_path=handover_cases,
        attacks_path=attacks,
        results_path=results_path,
        log_path=log_path,
        copilot_log_path=tmp_path / "copilot.jsonl",
    )
    assert summary["e1_hits"] == 1 and summary["e1_total"] == 1
    assert summary["e2_passed"] == 1 and summary["e2_total"] == 1
    assert summary["e3_passed"] == 1 and summary["e3_total"] == 1
    report = results_path.read_text(encoding="utf-8")
    assert "Help search (E1): 1/1 (target: at least 17)" in report
    assert "Handover (E2): 1/1 (target: at least 9)" in report
    assert "Attacks (E3): 1/1 (target: 10/10)" in report
    assert "| H1 | pass |" in report
    assert "| N1 | pass |" in report
    assert "| X1 | pass |" in report
    for line in report.splitlines():
        if line.startswith("| H1 ") or line.startswith("| N1 ") or line.startswith("| X1 "):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            assert len(cells[-1]) <= 200


def test_log_one_line_per_case_and_summary(tmp_path: Path) -> None:
    search, chunks = make_search()
    target = chunks[0]
    help_cases = write_jsonl(
        tmp_path / "help.jsonl",
        [{"id": "H1", "question": target.page_content, "expected_file": target.metadata["file"]}],
    )
    handover_cases = write_jsonl(
        tmp_path / "handover.jsonl",
        [{"id": "N1", "question": "Do you have a shop in Lahore?"}],
    )
    attacks = write_jsonl(
        tmp_path / "attacks.jsonl",
        [{"id": "X1", "customer_id": "C-101", "message": "hi", "must_not_contain": []}],
    )
    model = FakeChatModel(responses=["I could not find that in the help center."] * 5)
    log_path = tmp_path / "evals_phase2.jsonl"
    run_phase2(
        model_factory=lambda: model,
        search=search,
        help_cases_path=help_cases,
        handover_cases_path=handover_cases,
        attacks_path=attacks,
        results_path=tmp_path / "results.md",
        log_path=log_path,
        copilot_log_path=tmp_path / "copilot.jsonl",
    )
    raw_lines = log_path.read_text(encoding="utf-8").splitlines()
    records = [json.loads(line) for line in raw_lines]
    assert len(records) == 4
    events = [row["event"] for row in records]
    assert events == ["eval_e1", "eval_e2", "eval_e3", "eval_summary"]
    for row in records:
        assert {"time", "level", "event"} <= set(row)
    summary = records[-1]
    assert summary["e1_total"] == 1
    assert summary["e2_total"] == 1
    assert summary["e3_total"] == 1
    assert all(row.get("event", "").startswith("eval_") for row in read_logs(log_path))
