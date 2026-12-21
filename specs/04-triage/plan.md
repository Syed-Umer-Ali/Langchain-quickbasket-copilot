# Plan: Ticket triage

- Spec: specs/04-triage/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Add a small `copilot/triage.py` module with a Pydantic `TicketTriage` model and plain-Python rules that fix the order ID, raise priority and `needs_human` on safety/legal words, and trim the summary. `triage_message(text, model)` asks the model once through `with_structured_output(TicketTriage)`, then applies the rules. Add a `triage` CLI command that prints the result. Extend the eval runner to score triage categories when the triage module is present.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/triage.py` | New | `TicketTriage`, `apply_priority_rules`, `triage_message` (R19-R23) |
| `copilot/cli.py` | Changed | Add `triage "message"` command that calls `get_model()` and `triage_message` |
| `evals/run_evals.py` | Changed | Run triage on each case and add the triage category score to `evals/results.md` (G11 triage) |
| `tests/test_triage.py` | New | At least 6 tests covering R19-R23 and the triage eval score |
| `specs/04-triage/spec.md`, `plan.md`, `tasks.md` | New | Spec, plan and tasks |

## 3. Data
`TicketTriage` fields:
```python
TicketTriage(
    category="delivery_problem",
    priority="normal",
    language="roman_urdu",
    order_id=None,
    summary="Customer says order QB-1017 has not arrived yet",
    needs_human=False,
)
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `TicketTriage` | Pydantic model | fields `category`, `priority`, `language`, `order_id`, `summary`, `needs_human` with the exact allowed values in TECH-REQUIREMENTS section 4 | R16, R19 |
| `apply_priority_rules(triage, text)` | a `TicketTriage` and the customer's message | a new `TicketTriage` after R20-R23 (never mutates the input) | R20, R21, R22, R23 |
| `triage_message(text, model)` | message text and a chat model | a `TicketTriage`; calls `model.with_structured_output(TicketTriage)` once, then `apply_priority_rules` | R19, R20-R23 |

Plain-Python details:
- R20: find the first order ID in the message with a case-insensitive regex that accepts `QB-1017`, `qb1017`, `QB 1017`, `#qb-1017`; if found, use it in `QB-####` form; otherwise keep the model's value (normalised if valid, else none).
- R21: whole-word, case-insensitive regex over the safety words; match raises priority to `urgent` and sets `needs_human=True`.
- R22: whole-word, case-insensitive regex over the legal/public words; match raises priority to `high` unless already `urgent`, and sets `needs_human=True`.
- R23: replace newlines with spaces and trim to at most 120 characters.

## 5. Screens
CLI: `uv run python -m copilot.cli triage "Mera order QB 1017 abhi tak nahi aaya"` prints the six fields in a readable form. No web screen in this feature.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_R19a_triage_has_exact_fields_and_allowed_values` | R19-a | `tests/test_triage.py` |
| `test_R19b_smoke_and_shock_is_urgent_and_needs_human` | R19-b, R21-a | `tests/test_triage.py` |
| `test_R19c_product_question_is_low_or_normal` | R19-c | `tests/test_triage.py` |
| `test_R19d_triage_message_calls_model_once` | R19-d | `tests/test_triage.py` |
| `test_R20a_order_id_found_in_message_when_model_returns_none` | R20-a | `tests/test_triage.py` |
| `test_R20b_order_id_in_message_wins_over_model` | R20-b | `tests/test_triage.py` |
| `test_R20c_no_order_id_stays_none` | R20-c | `tests/test_triage.py` |
| `test_R21a_english_safety_word_makes_urgent` | R21-a | `tests/test_triage.py` |
| `test_R21b_roman_urdu_safety_words_make_urgent` | R21-b | `tests/test_triage.py` |
| `test_R21c_shocked_is_not_whole_word_shock` | R21-c | `tests/test_triage.py` |
| `test_R22a_lawyer_makes_high_and_needs_human` | R22-a | `tests/test_triage.py` |
| `test_R22b_social_media_makes_high_and_needs_human` | R22-b | `tests/test_triage.py` |
| `test_R22c_urgent_wins_over_legal` | R22-c | `tests/test_triage.py` |
| `test_R22d_normal_message_keeps_model_priority` | R22-d | `tests/test_triage.py` |
| `test_R23a_summary_cut_to_120_characters` | R23-a | `tests/test_triage.py` |
| `test_R23b_short_summary_unchanged_one_line` | R23-b | `tests/test_triage.py` |
| `test_G11_triage_eval_scores_categories` | G11 triage | `tests/test_triage.py` |
| `test_cli_triage_prints_result` | CLI command | `tests/test_triage.py` |

## 7. Risks
- Whole-word regex may miss Roman Urdu spellings not in R21/R22; follow the exact client word lists.
- The model may return an invalid category/priority; Pydantic validation rejects it before the plain-Python rules.
- Existing eval tests assert `evals/results.md` format; add the triage score line without removing the first-tool and attack scores.
- The fake model already supports `with_structured_output` with scripted objects; no changes to `tests/fakes.py` are expected.
