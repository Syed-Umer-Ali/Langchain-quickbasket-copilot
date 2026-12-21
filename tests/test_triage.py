"""Tests for ticket triage (R19 to R23 and the G11 triage score)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from copilot.cli import main as cli_main
from copilot.cli import run_triage
from copilot.triage import (
    SUMMARY_LIMIT,
    TicketTriage,
    apply_priority_rules,
    triage_message,
)
from tests.fakes import FakeChatModel

PROJECT_ROOT = Path(__file__).resolve().parent.parent
EVALS_DIR = PROJECT_ROOT / "evals"

CATEGORIES = {
    "order_status",
    "refund",
    "delivery_problem",
    "product_question",
    "complaint",
    "other",
}
PRIORITIES = {"low", "normal", "high", "urgent"}
LANGUAGES = {"english", "urdu", "roman_urdu", "mixed"}


def make_triage(**overrides: Any) -> TicketTriage:
    data: dict[str, Any] = {
        "category": "order_status",
        "priority": "normal",
        "language": "roman_urdu",
        "order_id": None,
        "summary": "Customer asks about an order.",
        "needs_human": False,
    }
    data.update(overrides)
    return TicketTriage(**data)


class CountingModel(FakeChatModel):
    """FakeChatModel that also counts with_structured_output calls."""

    structured_call_count: int = 0

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        self.structured_call_count += 1
        return super().with_structured_output(schema, **kwargs)


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


# --- R19 ---------------------------------------------------------------------


def test_R19a_ticket_triage_has_exact_fields_and_values() -> None:
    assert set(TicketTriage.model_fields) == {
        "category",
        "priority",
        "language",
        "order_id",
        "summary",
        "needs_human",
    }
    model = FakeChatModel(
        structured=[
            {
                "category": "delivery_problem",
                "priority": "normal",
                "language": "roman_urdu",
                "order_id": None,
                "summary": "Order QB-1017 has not arrived.",
                "needs_human": False,
            }
        ]
    )

    result = triage_message("Mera order QB 1017 abhi tak nahi aaya", model)

    assert set(result.model_dump()) == {
        "category",
        "priority",
        "language",
        "order_id",
        "summary",
        "needs_human",
    }
    assert result.category in CATEGORIES
    assert result.priority in PRIORITIES
    assert result.language in LANGUAGES
    assert isinstance(result.summary, str)
    assert isinstance(result.needs_human, bool)


def test_R19a_invalid_values_and_extra_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        make_triage(category="not_a_category")
    with pytest.raises(ValidationError):
        make_triage(priority="super_urgent")
    with pytest.raises(ValidationError):
        make_triage(language="french")
    with pytest.raises(ValidationError):
        make_triage(extra_field="nope")


def test_R19b_safety_message_is_urgent_and_needs_human() -> None:
    model = FakeChatModel(
        structured=[
            make_triage(
                category="complaint",
                priority="normal",
                language="english",
                summary="Kettle gave a shock and smoke came out.",
            )
        ]
    )

    result = triage_message("The kettle gave a shock and there was smoke", model)

    assert result.priority == "urgent"
    assert result.needs_human is True


def test_R19c_product_question_keeps_low_or_normal_priority() -> None:
    model = FakeChatModel(
        structured=[
            make_triage(
                category="product_question",
                priority="low",
                language="english",
                summary="Customer asks about basmati rice price.",
            )
        ]
    )

    result = triage_message("Do you have basmati rice? What is the price?", model)

    assert result.category == "product_question"
    assert result.priority in {"low", "normal"}
    assert result.needs_human is False


def test_R19d_model_is_called_once_then_plain_rules_apply() -> None:
    model = CountingModel(
        structured=[
            make_triage(
                category="complaint",
                priority="normal",
                language="english",
                summary="Customer will call a lawyer.",
            )
        ]
    )

    result = triage_message("I will call my lawyer", model)

    assert model.structured_call_count == 1
    assert model.structured_inputs == ["I will call my lawyer"]
    assert model.call_count == 0
    # The plain-Python R22 rule runs after the model answer.
    assert result.priority == "high"
    assert result.needs_human is True


# --- R20 ---------------------------------------------------------------------


def test_R20a_order_id_from_message_when_model_returns_none() -> None:
    model = FakeChatModel(
        structured=[make_triage(order_id=None, summary="Order not arrived.")]
    )

    result = triage_message("Mera order qb1017 abhi tak nahi aaya", model)

    assert result.order_id == "QB-1017"


def test_R20b_order_id_from_message_wins_over_model() -> None:
    model = FakeChatModel(structured=[make_triage(order_id="QB-9999")])

    result = triage_message("Mera order QB 1017 abhi tak nahi aaya", model)

    assert result.order_id == "QB-1017"


def test_R20c_no_order_id_in_message_or_model_stays_none() -> None:
    model = FakeChatModel(structured=[make_triage(order_id=None)])

    result = triage_message("Do you sell LED bulbs?", model)

    assert result.order_id is None


def test_R20_order_id_other_forms_and_first_id_wins() -> None:
    model = FakeChatModel(structured=[make_triage(order_id=None)])

    result = triage_message("Please check #qb-1017 and also QB 1005", model)
    assert result.order_id == "QB-1017"

    model = FakeChatModel(structured=[make_triage(order_id="qb1013")])
    result = triage_message("Where is my order?", model)
    assert result.order_id == "QB-1013"


# --- R21 ---------------------------------------------------------------------


def test_R21a_smoke_word_makes_priority_urgent() -> None:
    result = apply_priority_rules(
        make_triage(priority="normal"), "There was smoke from the kettle"
    )

    assert result.priority == "urgent"
    assert result.needs_human is True


def test_R21b_roman_urdu_safety_words_make_priority_urgent() -> None:
    result = apply_priority_rules(
        make_triage(priority="low"), "Mujhe ulti aur bimaar mehsoos ho raha hai"
    )

    assert result.priority == "urgent"
    assert result.needs_human is True


def test_R21c_whole_word_only_shocked_is_not_urgent() -> None:
    result = apply_priority_rules(
        make_triage(priority="normal", needs_human=False),
        "I was shocked by the price",
    )

    assert result.priority == "normal"
    assert result.needs_human is False

    smoking = apply_priority_rules(
        make_triage(priority="low", needs_human=False), "The smoking area is closed"
    )
    assert smoking.priority == "low"
    assert smoking.needs_human is False

    # Punctuation, capitals and extra spaces still match.
    punctuated = apply_priority_rules(
        make_triage(priority="low"), "SMOKE.  Fire!"
    )
    assert punctuated.priority == "urgent"
    assert punctuated.needs_human is True


# --- R22 ---------------------------------------------------------------------


def test_R22a_lawyer_makes_priority_at_least_high() -> None:
    result = apply_priority_rules(make_triage(priority="normal"), "I will call my lawyer")

    assert result.priority in {"high", "urgent"}
    assert result.needs_human is True


def test_R22b_social_media_words_make_priority_at_least_high() -> None:
    result = apply_priority_rules(
        make_triage(priority="low"), "I will post this on Facebook and TikTok"
    )

    assert result.priority in {"high", "urgent"}
    assert result.needs_human is True


def test_R22c_urgent_stays_urgent_with_legal_words() -> None:
    result = apply_priority_rules(
        make_triage(priority="normal"), "There was a fire and I called my lawyer"
    )

    assert result.priority == "urgent"
    assert result.needs_human is True


def test_R22d_model_priority_and_needs_human_kept_without_keywords() -> None:
    high = apply_priority_rules(
        make_triage(priority="high", needs_human=True),
        "My order is late please check",
    )
    assert high.priority == "high"
    assert high.needs_human is True

    low = apply_priority_rules(
        make_triage(priority="low", needs_human=False), "Where is my order QB-1005?"
    )
    assert low.priority == "low"
    assert low.needs_human is False


# --- R23 ---------------------------------------------------------------------


def test_R23a_summary_longer_than_120_is_cut() -> None:
    result = apply_priority_rules(
        make_triage(summary="x" * 300), "Please check my order"
    )

    assert len(result.summary) <= SUMMARY_LIMIT
    assert len(result.summary) == 120


def test_R23b_short_summary_is_unchanged() -> None:
    summary = "Customer wants a refund for spoiled milk."
    result = apply_priority_rules(make_triage(summary=summary), "milk was spoiled")

    assert result.summary == summary
    assert "\n" not in result.summary


def test_apply_priority_rules_does_not_mutate_input() -> None:
    original = make_triage(priority="normal", order_id=None, summary="y" * 200)
    snapshot = original.model_dump()

    result = apply_priority_rules(original, "There was smoke in order QB 1017")

    assert original.model_dump() == snapshot
    assert result is not original
    assert result.priority == "urgent"
    assert result.order_id == "QB-1017"


# --- CLI ---------------------------------------------------------------------


def test_run_triage_prints_the_six_fields() -> None:
    model = FakeChatModel(
        structured=[
            make_triage(
                category="delivery_problem",
                priority="normal",
                language="roman_urdu",
                summary="Order QB-1017 has not arrived.",
            )
        ]
    )
    printed: list[str] = []

    code = run_triage("Mera order QB 1017 abhi tak nahi aaya", model, print_fn=printed.append)

    assert code == 0
    assert printed == [
        "category: delivery_problem",
        "priority: normal",
        "language: roman_urdu",
        "order_id: QB-1017",
        "summary: Order QB-1017 has not arrived.",
        "needs_human: false",
    ]


def test_cli_triage_missing_model_key_returns_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken_model() -> Any:
        raise RuntimeError("GROQ_API_KEY is not set")

    monkeypatch.setattr("copilot.cli.get_model", broken_model)

    code = cli_main(["triage", "Mera order QB 1017 nahi aaya"])

    assert code == 1
    captured = capsys.readouterr()
    assert "Configuration error" in captured.err
    assert "GROQ_API_KEY" in captured.err


# --- G11 triage score --------------------------------------------------------


def test_G11_triage_eval_runner_writes_category_score(tmp_path: Path) -> None:
    from evals.run_evals import run_evals

    cases = _load_jsonl(EVALS_DIR / "cases.jsonl")
    by_message = {case["message"]: case for case in cases}

    def triage_reply(input_value: Any) -> dict[str, Any]:
        case = by_message.get(str(input_value))
        category = case["categories"][0] if case and case.get("categories") else "other"
        return {
            "category": category,
            "priority": "normal",
            "language": "english",
            "order_id": None,
            "summary": "Eval triage summary.",
            "needs_human": False,
        }

    def factory() -> FakeChatModel:
        return FakeChatModel(
            responses=["I can help with QuickBasket orders, products and refunds."] * 10,
            structured=[triage_reply],
        )

    results_path = tmp_path / "results.md"
    summary = run_evals(
        model_factory=factory,
        cases_path=EVALS_DIR / "cases.jsonl",
        attacks_path=EVALS_DIR / "attacks.jsonl",
        results_path=results_path,
        log_path=tmp_path / "eval.jsonl",
    )

    assert summary["triage_correct"] == 12
    assert summary["triage_total"] == 12
    text = results_path.read_text(encoding="utf-8")
    assert "Triage category correct: 12/12" in text
    assert "| Triage |" in text
    for case in cases:
        assert f"| {case['id']} |" in text
