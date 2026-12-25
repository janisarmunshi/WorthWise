"""The product is called CountPanda: no visible WorthWise left in server messages and emails."""

import ast
from pathlib import Path

from app.services import backup

APP = Path(__file__).resolve().parents[1] / "app"


def _visible_strings(tree: ast.AST) -> list[str]:
    """String constants that can reach a person: everything except docstrings and bare string statements."""
    skip = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip]


def test_no_visible_worthwise_in_backend_strings():
    left = []
    for path in sorted(APP.rglob("*.py")):
        for s in _visible_strings(ast.parse(path.read_text(encoding="utf-8"))):
            if "WorthWise" in s:
                left.append(f"{path.relative_to(APP)}: {s[:60]!r}")
    assert left == []


def test_backup_format_unchanged():
    # old backup files must keep restoring after the rename
    assert backup.FORMAT == "worthwise-backup-2"
