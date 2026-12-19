from mcp_context_auditor.token_estimation import (
    estimate_token_count_for_text,
    estimate_token_count_for_value,
    serialize_value_as_canonical_json,
)


def test_empty_text_costs_nothing():
    assert estimate_token_count_for_text("") == 0


def test_short_text_costs_at_least_one_token():
    assert estimate_token_count_for_text("hi") == 1


def test_text_cost_rounds_up_per_four_characters():
    assert estimate_token_count_for_text("abcd") == 1
    assert estimate_token_count_for_text("abcde") == 2
    assert estimate_token_count_for_text("a" * 40) == 10


def test_value_cost_uses_canonical_json_with_sorted_keys():
    assert serialize_value_as_canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'
    assert estimate_token_count_for_value({"a": 2}) == estimate_token_count_for_text('{"a":2}')
