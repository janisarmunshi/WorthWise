"""Automatic account codes following the chart's place-value pattern.

``5000`` -> children ``5100``..``5900``; ``5100`` -> ``5110``..``5190``; ``5110`` -> ``5111``..
When the pattern is exhausted (or the parent is not purely numeric) fall back to ``<parent>-NN``.
``used`` must contain every household code, inactive accounts included.
"""

from __future__ import annotations

from app.models.enums import AccountType, NormalBalance

SERIES_BY_TYPE: dict[AccountType, str] = {
    AccountType.asset: "1",
    AccountType.liability: "2",
    AccountType.equity: "3",
    AccountType.income: "4",
    AccountType.expense: "5",
}

DEFAULT_NORMAL_BALANCE: dict[AccountType, NormalBalance] = {
    AccountType.asset: NormalBalance.debit,
    AccountType.expense: NormalBalance.debit,
    AccountType.liability: NormalBalance.credit,
    AccountType.equity: NormalBalance.credit,
    AccountType.income: NormalBalance.credit,
}


def _suffix_code(base: str, used: set[str]) -> str:
    for n in range(1, 100):
        candidate = f"{base}-{n:02d}"
        if candidate not in used:
            return candidate
    raise ValueError(f"no free suffix code under {base}")


def next_child_code(parent_code: str, used: set[str]) -> str:
    if parent_code.isdigit() and int(parent_code) > 0:
        zeros = len(parent_code) - len(parent_code.rstrip("0"))
        if zeros > 0:
            step = 10 ** (zeros - 1)
            base = int(parent_code)
            for n in range(1, 10):
                candidate = str(base + step * n).zfill(len(parent_code))
                if candidate not in used:
                    return candidate
    return _suffix_code(parent_code, used)


def next_top_level_code(series: str, used: set[str]) -> str:
    for n in range(1, 10):
        candidate = f"{series}{n}00"
        if candidate not in used:
            return candidate
    return _suffix_code(f"{series}000", used)
