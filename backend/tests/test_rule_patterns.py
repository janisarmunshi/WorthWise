"""Regex rule conditions are written by members and run on the server, so only safe shapes run."""

import time

import pytest
from pydantic import ValidationError

from app.models.enums import RuleStage
from app.schemas.rule import RuleCreate
from app.services.rule_visibility import mentions_hidden
from app.services.rules import ParsedRule, apply_rules, safe_pattern


class _Rule:
    def __init__(self, pattern):
        self.id = "r1"
        self.stage = RuleStage.default
        self.is_active = True
        self.conditions = [{"field": "payee_name", "op": "regex", "value": pattern}]
        self.actions = [{"field": "notes", "value": "hit"}]


@pytest.mark.parametrize("pattern", ["^uber", "amazon|amzn", r"^uber.*eats$", r"shop\s+\d{2,4}", "[a-z]+ ltd"])
def test_ordinary_payee_patterns_are_safe(pattern):
    assert safe_pattern(pattern) is not None


@pytest.mark.parametrize(
    "pattern",
    [
        "(a+)+$",           # repeat inside a repeat
        "(a|aa)*$",         # alternatives inside a repeat
        "(.*a){12}",        # repeat inside a bounded repeat
        r"(\w)\1",          # back-reference
        ".*.*.*x",          # more than two repeats
        "(",                # does not compile
        "a" * 201,          # too long
        12,                 # not text
    ],
)
def test_risky_or_broken_patterns_are_refused(pattern):
    assert safe_pattern(pattern) is None


def test_saving_a_risky_pattern_is_refused_with_a_plain_reason():
    with pytest.raises(ValidationError) as e:
        RuleCreate(conditions=[{"field": "payee_name", "op": "regex", "value": "(a+)+$"}],
                   actions=[{"field": "notes", "value": "x"}])
    assert "pattern" in str(e.value)


def test_saving_a_safe_pattern_is_accepted():
    RuleCreate(conditions=[{"field": "payee_name", "op": "regex", "value": "^uber"}],
               actions=[{"field": "notes", "value": "x"}])


def test_a_stored_risky_pattern_never_runs_on_import():
    start = time.perf_counter()
    out = apply_rules({"payee_name": "a" * 40 + "!"}, [_Rule("(a+)+$")])
    assert time.perf_counter() - start < 0.5
    assert out.get("notes") is None


def test_a_stored_broken_pattern_does_not_crash_an_import():
    assert apply_rules({"payee_name": "Uber"}, [_Rule("(")]).get("notes") is None


def test_a_safe_pattern_still_matches_on_import():
    assert apply_rules({"payee_name": "uber eats"}, [_Rule("^uber")])["notes"] == "hit"


def test_a_risky_stored_pattern_counts_as_mentioning_hidden_names_without_running():
    start = time.perf_counter()
    cond = [{"field": "payee_name", "op": "regex", "value": "(a+)+$"}]
    assert mentions_hidden(cond, [], set(), ["a" * 40 + "!"]) is True
    assert time.perf_counter() - start < 0.5


def test_parsed_rule_import_is_unchanged():
    assert ParsedRule.from_orm(_Rule("^uber")).conditions[0].op == "regex"
