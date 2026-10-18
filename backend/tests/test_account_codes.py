from app.services.account_codes import next_child_code, next_top_level_code


def test_child_codes_follow_place_value():
    assert next_child_code("5000", {"5000", "5100", "5200"}) == "5300"
    assert next_child_code("5100", {"5100"}) == "5110"
    assert next_child_code("5100", {"5100", "5110"}) == "5120"
    assert next_child_code("5110", {"5110"}) == "5111"


def test_child_suffix_fallback():
    assert next_child_code("5111", {"5111"}) == "5111-01"
    full = {"5000"} | {f"5{i}00" for i in range(1, 10)}
    assert next_child_code("5000", full) == "5000-01"
    assert next_child_code("CASH", {"CASH", "CASH-01"}) == "CASH-02"


def test_top_level_codes():
    assert next_top_level_code("5", {"5000"}) == "5100"
    used = {"5000"} | {f"5{i}00" for i in range(1, 10)}
    assert next_top_level_code("5", used) == "5000-01"
