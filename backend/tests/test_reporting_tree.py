"""Account tree: roll-up, depth, directly posted amounts, zero rows."""

import uuid
from dataclasses import dataclass
from decimal import Decimal

from app.services.reporting.tree import build_tree

D = Decimal


@dataclass
class Acc:
    code: str
    name: str
    parent_account_id: uuid.UUID | None = None
    is_active: bool = True
    id: uuid.UUID = None

    def __post_init__(self):
        self.id = self.id or uuid.uuid4()


def chart():
    top = Acc("1000", "Assets")
    cash = Acc("1100", "Cash", top.id)
    wallet = Acc("1110", "Wallet", cash.id)
    old = Acc("1200", "Old", top.id, is_active=False)
    return [top, cash, wallet, old]


def shown(rows):
    return [(r.depth, r.label, [str(v) for v in r.values]) for r in rows]


def test_rolls_up_and_shows_amounts_posted_directly_to_a_heading():
    a = chart()
    own = {a[1].id: [D("5")], a[2].id: [D("10")]}
    assert shown(build_tree(a, own, columns=1)) == [
        (1, "Assets", ["15"]),
        (2, "Cash", ["15"]),
        (3, "(posted directly to Cash)", ["5"]),
        (3, "Wallet", ["10"]),
    ]


def test_depth_collapses_deeper_levels():
    a = chart()
    rows = build_tree(a, {a[2].id: [D("10")]}, columns=1, depth=2)
    assert shown(rows) == [(1, "Assets", ["10"]), (2, "Cash", ["10"])]


def test_zero_rows_hidden_unless_asked_and_inactive_with_amount_always_shown():
    a = chart()
    assert build_tree(a, {}, columns=1) == []
    assert [r.label for r in build_tree(a, {}, columns=1, show_zero=True)] == ["Assets", "Cash", "Wallet"]
    assert [r.label for r in build_tree(a, {a[3].id: [D("1")]}, columns=1)] == ["Assets", "Old"]


def test_offsetting_children_keep_their_parent_visible():
    top = Acc("1000", "Top")
    x, y = Acc("1100", "X", top.id), Acc("1200", "Y", top.id)
    rows = build_tree([top, x, y], {x.id: [D("5")], y.id: [D("-5")]}, columns=1)
    assert [r.label for r in rows] == ["Top", "X", "Y"]


def test_name_order_for_people_who_see_no_codes():
    top = Acc("5000", "Expenses")
    z = Acc("5000-01", "Zoo", top.id)  # a suffix code sorts before 5100
    b = Acc("5100", "Bus", top.id)
    own = {z.id: [D("1")], b.id: [D("1")]}
    assert [r.label for r in build_tree([top, z, b], own, columns=1)] == ["Expenses", "Zoo", "Bus"]
    assert [r.label for r in build_tree([top, z, b], own, columns=1, by_name=True)] == ["Expenses", "Bus", "Zoo"]
