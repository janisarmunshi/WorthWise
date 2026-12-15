import os
import uuid
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from sqlalchemy import false, true
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import BinaryExpression

from app.services.hidden_amounts import (
    KEY_INFO,
    HiddenAmountError,
    LineKey,
    full_lines,
    open_hidden,
    seal,
    session_key,
)


def _key(hid=None):
    return LineKey(household_id=hid or uuid.uuid4(), dek=os.urandom(32))


def test_round_trip():
    k, lid = _key(), uuid.uuid4()
    stored = seal(k, lid, D("30000"))
    assert stored.startswith("enc1:")
    assert open_hidden(k, lid, stored) == D("30000.0000")


def test_zero_hidden_is_none():
    k, lid = _key(), uuid.uuid4()
    assert seal(k, lid, D("0")) is None
    assert open_hidden(k, lid, None) == D("0.0000")


def test_negative_hidden_rejected():
    with pytest.raises(ValueError):
        seal(_key(), uuid.uuid4(), D("-1"))


def test_blob_moved_to_other_line_fails():
    k, lid = _key(), uuid.uuid4()
    stored = seal(k, lid, D("100"))
    with pytest.raises(HiddenAmountError):
        open_hidden(k, uuid.uuid4(), stored)


def test_blob_moved_to_other_org_fails():
    k, lid = _key(), uuid.uuid4()
    stored = seal(k, lid, D("100"))
    with pytest.raises(HiddenAmountError):
        open_hidden(LineKey(household_id=uuid.uuid4(), dek=k.dek), lid, stored)


def test_error_never_carries_the_amount():
    k, lid = _key(), uuid.uuid4()
    stored = seal(k, lid, D("12345.6789"))
    with pytest.raises(HiddenAmountError) as exc:
        open_hidden(k, uuid.uuid4(), stored)
    assert "12345" not in str(exc.value)


def test_bad_prefix_and_garbage_fail():
    k, lid = _key(), uuid.uuid4()
    for bad in ("30000.0000", "enc1:!!!notbase64", "enc1:" + "QUJD"):
        with pytest.raises(HiddenAmountError):
            open_hidden(k, lid, bad)


def test_session_without_key_raises():
    with pytest.raises(HiddenAmountError):
        session_key(Session())


def test_session_with_key_returns_it():
    s = Session()
    k = _key()
    s.info[KEY_INFO] = k
    assert session_key(s) is k


def test_full_lines_cases():
    assert full_lines(None).compare(true())
    assert full_lines(SimpleNamespace(full_amount_project_ids=None)).compare(true())
    assert full_lines(SimpleNamespace(full_amount_project_ids=set())).compare(false())
    cond = full_lines(SimpleNamespace(full_amount_project_ids={uuid.uuid4()}))
    assert isinstance(cond, BinaryExpression)
    assert "project_id IN" in str(cond)


def test_value_that_rounds_to_zero_is_none():
    k, lid = _key(), uuid.uuid4()
    assert seal(k, lid, D("0.00004")) is None
    stored = seal(k, lid, D("0.00006"))  # rounds to 0.0001: still a hidden part
    assert open_hidden(k, lid, stored) == D("0.0001")


async def test_attach_key_drops_a_stale_key():
    from app.services.hidden_amounts import attach_key

    class _Result:
        def scalar_one_or_none(self):
            return None

    class _Db:
        info = {KEY_INFO: _key()}

        async def execute(self, _stmt):
            return _Result()

    db = _Db()
    await attach_key(db, uuid.uuid4())
    assert KEY_INFO not in db.info


@pytest.mark.parametrize("name", ["amount", "shadow_amount"])
def test_amount_properties_are_not_columns(name):
    """``TransactionLine.amount == x`` must not quietly become ``WHERE false``."""
    from app.models.transaction import TransactionLine

    with pytest.raises(AttributeError, match="not a column; use primary_amount / hidden_enc"):
        getattr(TransactionLine, name)


def test_amount_properties_still_work_on_a_line():
    from app.models.transaction import TransactionLine

    line = TransactionLine(id=uuid.uuid4(), primary_amount=D("70.0000"), hidden_enc=None)
    assert line.shadow_amount == D("0.0000")
    assert line.amount == D("70.0000")


def test_migration_0027_keeps_its_own_copy_of_the_format():
    """A later change to the app helper cannot change what revision 0027 writes or reads."""
    import importlib.util
    from pathlib import Path

    path = Path(__file__).parents[1] / "migrations" / "versions" / "0027_hidden_amounts_at_rest.py"
    source = path.read_text(encoding="utf-8")
    assert "app.services.hidden_amounts import" not in source
    spec = importlib.util.spec_from_file_location("_rev_0027", path)
    rev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rev)
    k, lid = _key(), uuid.uuid4()
    stored = rev._seal((k.household_id, k.dek), lid, D("30"))
    assert stored.startswith("enc1:")
    assert open_hidden(k, lid, stored) == D("30.0000")  # same format as the app
    assert rev._open((k.household_id, k.dek), lid, seal(k, lid, D("12.5"))) == D("12.5000")
