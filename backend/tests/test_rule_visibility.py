"""Which rules mention a name or account hidden from the caller (pure)."""

from __future__ import annotations

import uuid

from app.services.rule_visibility import mentions_hidden

MED = uuid.uuid4()
NAMES = ["Dr Mehta"]


def cond(op, value):
    return [{"field": "payee_name", "op": op, "value": value}]


def check(conditions, actions=None, accounts=frozenset()):
    return mentions_hidden(conditions, actions or [], set(accounts), NAMES)


def test_equality_ignores_case():
    assert check(cond("is", "dr mehta"))
    assert check(cond("is_not", "DR MEHTA"))
    assert not check(cond("is", "Shoprite"))


def test_contains_either_way_round():
    assert check(cond("contains", "Mehta"))
    assert check(cond("contains", "dr mehta clinic"))
    assert check(cond("does_not_contain", "mehta"))
    assert not check(cond("contains", "Shop"))


def test_one_of_any_name():
    assert check(cond("one_of", ["Shoprite", "Dr Mehta"]))
    assert not check(cond("not_one_of", ["Shoprite"]))


def test_regex_searches_the_names():
    assert check(cond("regex", "^dr\\s+me"))
    assert not check(cond("regex", "^shop"))


def test_an_invalid_regex_mentions_nothing():
    assert not check(cond("regex", "("))


def test_a_hidden_category_in_an_action_or_condition():
    act = [{"field": "category_account_id", "value": str(MED)}]
    assert check(cond("is", "Shoprite"), act, {MED})
    assert check([{"field": "account_id", "op": "one_of", "value": [str(uuid.uuid4()), str(MED)]}], [], {MED})
    assert not check(cond("is", "Shoprite"), act, set())


def test_a_rename_to_a_hidden_name():
    assert check(cond("is", "Shoprite"), [{"field": "payee_name", "value": "Dr Mehta"}])


def test_other_fields_and_odd_values_mention_nothing():
    assert not check([{"field": "amount", "op": "is", "value": 10}, {"field": "notes", "op": "contains", "value": "Mehta"}])
    assert not check([{"field": "account_id", "op": "is", "value": "not-a-uuid"}], [], {MED})
    assert not check(cond("is", None))
