"""Global search: reading a typed query into words and one rough amount."""

from decimal import Decimal

from app.services.search_query import amount_bounds, parse_query


def test_words_and_amount():
    q = parse_query("Kofi 500")
    assert q.words == ["kofi"] and q.amount == Decimal("500")


def test_currency_sign_and_commas_are_amounts():
    assert parse_query("₵1,200").amount == Decimal("1200")
    assert parse_query("$50 rent").amount == Decimal("50")
    assert parse_query("1,200.50").amount == Decimal("1200.50")
    assert parse_query("GHS300").amount == Decimal("300")


def test_european_decimal_is_a_word_not_an_amount():
    q = parse_query("1.200,50")
    assert q.amount is None and q.words == ["1.200,50"]


def test_second_number_becomes_a_word():
    q = parse_query("500 Kofi 2024")
    assert q.amount == Decimal("500") and q.words == ["kofi", "2024"]


def test_too_short_is_empty():
    assert parse_query("a").is_empty and parse_query("   ").is_empty
    assert not parse_query("ab").is_empty and not parse_query("5").is_empty


def test_one_letter_words_are_dropped_but_do_not_empty_a_real_query():
    q = parse_query("a kofi")
    assert q.words == ["kofi"]


def test_query_is_cut_at_200_characters():
    q = parse_query("x" * 300)
    assert q.words == ["x" * 200]


def test_bounds_are_ten_percent():
    assert amount_bounds(Decimal("500")) == (Decimal("450.0"), Decimal("550.0"))


def test_the_typed_number_is_kept_as_typed_for_account_codes():
    assert parse_query("1510").amount_text == "1510"
    assert parse_query("kofi").amount_text is None


def test_a_reference_number_is_a_word_not_an_amount():
    q = parse_query("INV1234")
    assert q.amount is None
    assert q.words == ["inv1234"]
    assert parse_query("ref500 kofi").amount is None


def test_a_currency_code_prefix_still_makes_an_amount():
    assert parse_query("usd50").amount == Decimal("50")
    assert parse_query("GHS1,200").amount == Decimal("1200")
