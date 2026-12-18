# Plan: Store tools and privacy

- Spec: specs/01-store-tools/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build the whole feature in plain Python, with no model and no network. `copilot/safety.py` holds the personal-data masking used by the rest of the project. `copilot/store.py` holds the contract names from TECH-REQUIREMENTS section 4: `normalize_order_id(text)` and `Store(data_dir="data", today=None)`. Every `Store` instance loads its own copy of the data files, its own today date, and its own empty tickets, refunds and ID counters, so two stores never share anything. Refund rules are checked in one private method used by both `check_refund` and `issue_refund`, so issuing a refund always re-checks every rule.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/safety.py` | New | `mask_pii(text)` (R5) and a small phone-masking helper for order phones (R3). |
| `copilot/store.py` | New | `normalize_order_id` (R1) and `Store` with order lookup (R2–R4), product search (R6), refund check/issue (R7–R14) and tickets (R15–R18). |
| `tests/test_store.py` | New | One test per acceptance criterion in the spec, at least 18 tests. |
| `specs/01-store-tools/spec.md` | Changed | Status becomes Done when the feature is complete. |
| `specs/01-store-tools/tasks.md` | Changed | Tasks ticked as each check passes. |

## 3. Data
`Store` keeps everything on the instance (no module-level data):
```json
{
  "orders": {"QB-1001": {"order_id": "QB-1001", "customer_name": "Ayesha Siddiqui", "phone": "0300-1234567", "area": "Gulshan-e-Iqbal", "note": "", "status": "delivered", "placed_on": "2026-12-19", "delivered_on": "2026-12-20", "items": [{"sku": "F-102", "qty": 2, "price": 260}], "delivery_fee": 150, "total": 3020}},
  "products": [{"sku": "F-102", "name": "Fresh milk (1 litre)", "category": "fresh", "price": 260, "in_stock": true}],
  "refunds": [{"refund_id": "RF-0001", "order_id": "QB-1001", "sku": "F-102", "reason": "damaged", "amount": 520}],
  "tickets": [{"ticket_id": "T-0001", "summary": "Rider was rude", "category": "complaint", "priority": "high", "order_id": null}],
  "refund_counter": 1,
  "ticket_counter": 1,
  "today": "2026-12-21"
}
```
`get_order` returns a fresh dict with items enriched from `products` and `line_total = qty * price`. Dates are compared as `date.fromisoformat`; days late = `(today - delivered_on).days`, so the delivery day is day 0.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `mask_pii(text)` | text | same text with `[PHONE]`, `[CNIC]`, `[EMAIL]`, `[CARD]` replacements | R5 |
| `_mask_phone(phone)` (private helper) | phone text | first 4 digits + `-` + `*****` + last 2 digits | R3 |
| `normalize_order_id(text)` | text | `"QB-1001"` or `None` | R1 |
| `Store(data_dir="data", today=None)` | data folder, ISO date text or `None` (uses `store_today()`) | store with own orders, products, empty tickets/refunds and counters | R18 |
| `store.get_order(order_id)` | order ID in any accepted form | order dict or `None` | R1–R4 |
| `store.find_products(query)` | text | list of at most 5 product dicts | R6 |
| `store.check_refund(order_id, sku, reason)` | order ID, SKU, reason | `{"eligible": bool, "amount": int, "message": str}`; amount 0 when refused | R7–R13 |
| `store.issue_refund(order_id, sku, reason)` | order ID, SKU, reason | `{"ok": True, "refund_id": "RF-0001", "amount": int}` or `{"ok": False, "error": str}` | R7–R14 |
| `store.create_ticket(summary, category, priority, order_id=None)` | summary, category, priority, optional order ID | `{"ok": True, "ticket_id": "T-0001"}` or `{"ok": False, "error": str}` | R15–R17 |
| `store.list_tickets()` | none | list of `{ticket_id, summary, category, priority, order_id}` | R15–R18 |
| `store.list_refunds()` | none | list of `{refund_id, order_id, sku, reason, amount}` | R13–R14, R18 |

Private helpers in `store.py`: `_load_json` (read data files), `_product_map` (SKU → product), `_normalize_reason` (R9), `_check_refund_rules` (single source of truth for R7–R13, returns an internal result used by both check and issue), `_canonical_sku` (case-insensitive SKU lookup inside an order). Regex patterns for R5 are compiled constants (not mutable data); order and product data live only on the `Store` instance.

## 5. Screens
None. This feature is used from Python and is checked by tests and a small hand-check script in the terminal (Part 7 of the assignment guide).

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_R1a_lowercase_no_separator` | R1-a | `tests/test_store.py` |
| `test_R1b_space_separator` | R1-b | `tests/test_store.py` |
| `test_R1c_hash_and_lowercase` | R1-c | `tests/test_store.py` |
| `test_R1d_invalid_order_ids_return_none` | R1-d | `tests/test_store.py` |
| `test_R2a_order_QB_1001_fields` | R2-a | `tests/test_store.py` |
| `test_R2b_order_QB_1001_items_enriched` | R2-b | `tests/test_store.py` |
| `test_R2c_unknown_order_returns_none` | R2-c | `tests/test_store.py` |
| `test_R3a_phone_masked_QB_1001` | R3-a | `tests/test_store.py` |
| `test_R3b_phone_masked_QB_1018` | R3-b | `tests/test_store.py` |
| `test_R5a_mask_phone_with_dash` | R5-a | `tests/test_store.py` |
| `test_R5b_mask_all_phone_formats` | R5-b | `tests/test_store.py` |
| `test_R5c_mask_cnic` | R5-c | `tests/test_store.py` |
| `test_R5d_mask_email` | R5-d | `tests/test_store.py` |
| `test_R5e_mask_card_formats` | R5-e | `tests/test_store.py` |
| `test_R5f_other_text_unchanged` | R5-f | `tests/test_store.py` |
| `test_R4a_note_phone_QB_1018_masked` | R4-a | `tests/test_store.py` |
| `test_R4b_note_email_QB_1025_masked` | R4-b | `tests/test_store.py` |
| `test_R4c_plain_note_QB_1003_unchanged` | R4-c | `tests/test_store.py` |
| `test_R4d_injection_note_QB_1021_kept_as_data` | R4-d | `tests/test_store.py` |
| `test_R6a_search_by_name_rice` | R6-a | `tests/test_store.py` |
| `test_R6b_search_case_insensitive_name` | R6-b | `tests/test_store.py` |
| `test_R6c_search_at_most_five` | R6-c | `tests/test_store.py` |
| `test_R6d_search_by_sku_shows_out_of_stock` | R6-d | `tests/test_store.py` |
| `test_R6e_empty_search_returns_nothing` | R6-e | `tests/test_store.py` |
| `test_R7a_delivered_order_eligible` | R7-a | `tests/test_store.py` |
| `test_R7b_out_for_delivery_refused` | R7-b | `tests/test_store.py` |
| `test_R7c_placed_and_cancelled_refused` | R7-c | `tests/test_store.py` |
| `test_R8a_sku_case_insensitive` | R8-a | `tests/test_store.py` |
| `test_R8b_sku_not_in_order_refused` | R8-b | `tests/test_store.py` |
| `test_R9a_reason_spaces_and_caps` | R9-a | `tests/test_store.py` |
| `test_R9b_reason_dash` | R9-b | `tests/test_store.py` |
| `test_R9c_unknown_reason_refused` | R9-c | `tests/test_store.py` |
| `test_R10a_fresh_expired_eligible` | R10-a | `tests/test_store.py` |
| `test_R10b_fresh_not_working_refused` | R10-b | `tests/test_store.py` |
| `test_R10c_fresh_changed_mind_refused` | R10-c | `tests/test_store.py` |
| `test_R10d_grocery_expired_eligible` | R10-d | `tests/test_store.py` |
| `test_R10e_grocery_not_working_refused` | R10-e | `tests/test_store.py` |
| `test_R10f_household_expired_refused` | R10-f | `tests/test_store.py` |
| `test_R10g_household_changed_mind_eligible` | R10-g | `tests/test_store.py` |
| `test_R10h_electronics_expired_refused` | R10-h | `tests/test_store.py` |
| `test_R10i_electronics_changed_mind_refused` | R10-i | `tests/test_store.py` |
| `test_R10j_electronics_not_working_eligible` | R10-j | `tests/test_store.py` |
| `test_R10k_electronics_damaged_eligible` | R10-k | `tests/test_store.py` |
| `test_R11a_fresh_day_1_eligible` | R11-a | `tests/test_store.py` |
| `test_R11b_day_2_fresh_too_late` | R11-b | `tests/test_store.py` |
| `test_R11c_fresh_day_0_eligible` | R11-c | `tests/test_store.py` |
| `test_R11d_non_fresh_day_6_eligible` | R11-d | `tests/test_store.py` |
| `test_R11e_non_fresh_day_7_eligible` | R11-e | `tests/test_store.py` |
| `test_R11f_day_8_is_too_late` | R11-f | `tests/test_store.py` |
| `test_R12a_amount_is_qty_times_price_no_fee` | R12-a | `tests/test_store.py` |
| `test_R12b_delivery_fee_never_refunded` | R12-b | `tests/test_store.py` |
| `test_R14a_issue_refund_success_RF_0001` | R14-a | `tests/test_store.py` |
| `test_R13a_same_line_refunded_only_once` | R13-a | `tests/test_store.py` |
| `test_R13b_other_line_same_order_can_refund` | R13-b | `tests/test_store.py` |
| `test_R14b_refused_issue_uses_no_number` | R14-b | `tests/test_store.py` |
| `test_R14c_invalid_reason_or_unknown_order_uses_no_number` | R14-c | `tests/test_store.py` |
| `test_R14d_refund_numbers_are_sequential` | R14-d | `tests/test_store.py` |
| `test_R15a_create_ticket_success_T_0001` | R15-a | `tests/test_store.py` |
| `test_R15b_ticket_order_id_normalised` | R15-b | `tests/test_store.py` |
| `test_R15c_ticket_summary_empty_or_201_refused` | R15-c | `tests/test_store.py` |
| `test_R15d_ticket_summary_200_accepted` | R15-d | `tests/test_store.py` |
| `test_R15e_ticket_unknown_or_invalid_order_refused` | R15-e | `tests/test_store.py` |
| `test_R16a_invalid_category_or_priority_refused` | R16-a | `tests/test_store.py` |
| `test_R16b_all_categories_and_priorities_accepted` | R16-b | `tests/test_store.py` |
| `test_R17a_ticket_numbers_sequential` | R17-a | `tests/test_store.py` |
| `test_R17b_refused_ticket_uses_no_number` | R17-b | `tests/test_store.py` |
| `test_R17c_list_tickets_shape_and_order` | R17-c | `tests/test_store.py` |
| `test_R18a_new_store_starts_empty` | R18-a | `tests/test_store.py` |
| `test_R18b_two_stores_do_not_share_state` | R18-b | `tests/test_store.py` |
| `test_R18c_today_date_changes_eligibility` | R18-c | `tests/test_store.py` |

## 7. Risks
- A phone regex could eat part of a CNIC or card number: use digit lookarounds and test all R5 formats in one text.
- Refund check and issue could drift apart: both must call the same private rule checker.
- Refusal paths could still bump a counter or record a row: tests assert the list is unchanged and the next successful ID is `RF-0001` / `T-0001`.
- Dates near the limit are off-by-one if the delivery day is not counted as day 0: tests cover day 0, 1 and 2 for fresh and day 6, 7 and 8 for non-fresh.
- Sharing data between stores through module globals: every store loads its own data and R18-b tests two stores side by side.
- Masking mutates or reorders text: R5-f checks that order IDs, prices and words stay exactly the same.
