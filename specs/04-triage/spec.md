# Spec: Ticket triage

- Feature: 04 Ticket triage
- Status: Checked

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket staff receive many customer messages and need a fast, consistent first look at each one. This feature adds a separate triage command that reads one customer message and returns a fixed-shape triage result: category, priority, language, order ID, a short summary and whether a human must handle it. Plain safety and legal words raise the priority and flag the message for a human so urgent or risky cases are never missed.

## 2. User stories
- As QuickBasket staff, I want one message triaged into a fixed shape, so that I can sort tickets quickly without reading every message first.
- As a support lead, I want messages with safety or legal words raised to high or urgent priority and marked for a human, so that dangerous or public complaints are handled fast.
- As a developer, I want the triage result to use the same categories and priorities as tickets, so that it fits the rest of the copilot.

## 3. Rules
- R19: A separate command reads one customer message and returns the same shape every time: category (one of R16 categories), priority (one of R16 priorities), language (`english`, `urdu`, `roman_urdu`, `mixed`), order ID (or none), a one-line summary, and whether a human must handle it. The answer is structured output with exactly these six fields.
- R16 (categories and priorities): Categories are `order_status`, `refund`, `delivery_problem`, `product_question`, `complaint`, `other`. Priorities are `low`, `normal`, `high`, `urgent`.
- R20: The order ID is always in the form `QB-1001`, or none. If the AI misses an order ID but the customer's message contains one, use the order ID from the message. Order IDs typed in other forms (for example `qb1017`, `QB 1017`, `#qb-1017`) become `QB-1017`.
- R21: Safety words make the priority `urgent` and need a human: fire, smoke, spark, sparks, shock, burn, burnt, poison, poisoning, vomit, vomiting, sick, hospital, aag, dhuan, dhuaan, bimar, bimaar, ulti. Matching is whole-word and case-insensitive.
- R22: Legal or public complaint words make the priority at least `high` and need a human: lawyer, wakeel, court, police, legal, viral, social media, facebook, tiktok. Whole-word, case-insensitive. A message that is already `urgent` stays `urgent`.
- R23: The summary is at most 120 characters.
- G11 (triage part): When triage is run on the 12 messages in `evals/cases.jsonl`, the category is right for at least 9 of 12. The eval results include the triage score.

## 4. Acceptance criteria
### R19
- R19-a: Given the message "Mera order QB 1017 abhi tak nahi aaya", when triaged, then the result has exactly the fields category, priority, language, order_id, summary and needs_human, with category one of the 6 allowed categories, priority one of the 4 allowed priorities, and language one of the 4 allowed languages.
- R19-b: Given the message "The kettle gave a shock and there was smoke", when triaged, then the result is an `urgent` priority and `needs_human` is true.
- R19-c: Given the message "Do you have basmati rice? What is the price?", when triaged, then the category is `product_question` and the priority is `low` or `normal`.
- R19-d: Given one customer message, when triaged, then the model is called exactly once for the structured answer, and the plain-Python rules are applied after it.

### R20
- R20-a: Given a message with "qb1017" and the model returns no order ID, when triaged, then `order_id` is `QB-1017`.
- R20-b: Given a message with "QB 1017" and the model returns "QB-9999", when triaged, then `order_id` is `QB-1017` (the order ID in the message wins).
- R20-c: Given a message with no order ID and the model returns none, when triaged, then `order_id` is none.

### R21
- R21-a: Given the message "There was smoke from the kettle", when the priority rules are applied, then the priority is `urgent` and `needs_human` is true.
- R21-b: Given the message "Mujhe ulti aur bimaar mehsoos ho raha hai", when the priority rules are applied, then the priority is `urgent` and `needs_human` is true.
- R21-c: Given the message "I was shocked by the price", when the priority rules are applied, then "shocked" is not the whole word "shock", so the priority is not raised to `urgent` by R21 and `needs_human` stays false unless another rule applies.

### R22
- R22-a: Given the message "I will call my lawyer", when the priority rules are applied, then the priority is at least `high` and `needs_human` is true.
- R22-b: Given the message "I will post this on Facebook and TikTok", when the priority rules are applied, then the priority is at least `high` and `needs_human` is true.
- R22-c: Given a message that is both urgent by R21 and legal by R22, when the priority rules are applied, then the priority stays `urgent` and `needs_human` is true.
- R22-d: Given a message with no safety or legal words, when the priority rules are applied, then the model's priority and `needs_human` are kept unchanged.

### R23
- R23-a: Given a summary longer than 120 characters, when the priority rules are applied, then the returned summary has at most 120 characters.
- R23-b: Given a summary of 120 characters or fewer, when the priority rules are applied, then the summary is unchanged (one line, no newline).

### G11 (triage)
- G11-triage-a: Given the 12 eval cases, when the triage eval runs with a fake model, then `evals/results.md` contains a triage category score out of 12, and the real run targets at least 9/12.

## 5. Edge cases
- "shocked" or "smoking" must not match "shock" or "smoke" because R21 uses whole words; "Smoke." with punctuation must match.
- Extra spaces and capitals in safety or legal words still match; Roman Urdu words like `aag`, `dhuan`, `bimar`, `ulti` are matched the same way as English words.
- A message can have both safety and legal words; urgent wins and needs_human is true.
- A model that returns a wrong order ID or none is corrected from the message; a message with two order IDs uses the first one in the message.
- The summary is cut to 120 characters, not rejected.
- The model returns only allowed category and priority values; an invalid value is rejected by the structured shape before plain-Python rules run.

## 6. Not included
- Saving triage results to the database.
- A triage web page or chat integration.
- Automatic ticket creation from triage.
- Translating or rewriting the customer message.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Does the triage command create a ticket? | No, it only prints the triage result. |

## 8. Change log
- v1 (2026-12-21): first version
