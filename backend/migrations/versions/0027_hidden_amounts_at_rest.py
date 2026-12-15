"""a line's hidden part is encrypted at rest

* ``transaction_line.hidden_enc`` Text, nullable: ``enc1:`` + the hidden (shadow) part encrypted
  with the household's data key, bound to the household and the line id (the format of
  ``app.services.hidden_amounts``, copied below so this revision never changes). NULL means
  nothing hidden.
* Every household without a data key gets one (wrapped with ``WW_MASTER_KEY``, as
  ``services/provisioning.py`` does for new ones).
* Every line with ``shadow_amount > 0`` is sealed, then every converted line is read back and
  compared; any mismatch stops the migration (the message names the line id only).
* ``amount`` and ``shadow_amount`` are dropped with their check constraints. The new checks are
  ``primary_amount >= 0`` and "a line without a split has no hidden part".

The master key is checked before anything changes: it must work, and it must open every data key
already stored (a different key would wrap new data keys that the real one cannot open).
Production runs migrations as the non-superuser schema owner under FORCE ROW LEVEL SECURITY, so
FORCE is lifted on the tables read and written here for the data changes and restored afterwards,
as 0008 does. The migration runs in one transaction, so a refusal leaves FORCE as it was.

The downgrade decrypts each hidden part back into ``amount`` / ``shadow_amount`` and restores the
old constraints. Generated data keys stay.

Revision ID: 0027_hidden_amounts_at_rest
Revises: 0026_lending_stopped_email
Create Date: 2026-12-15
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import sqlalchemy as sa
from alembic import op

from app.core.config import settings
from app.core.crypto import decrypt_field, encrypt_field, generate_dek, unwrap_dek, wrap_dek

revision = "0027_hidden_amounts_at_rest"
down_revision = "0026_lending_stopped_email"
branch_labels = None
depends_on = None

TABLES = ("household", "transaction", "transaction_line")
LINE = "transaction_line"
CK_SUM = "ck_transaction_line_split_sums_to_amount"
CK_NON_NEGATIVE = "ck_transaction_line_amounts_non_negative"
CK_HIDDEN = "ck_transaction_line_hidden_only_when_split"
QUANT = Decimal("0.0001")

# The stored format, frozen here so a later change to ``app.services.hidden_amounts`` cannot change
# what this revision writes or reads: "enc1:" + AES-GCM of the 4-decimal amount, bound to
# "line:{household_id}:{line_id}".
PREFIX = "enc1:"


def _aad(household_id: uuid.UUID, line_id: uuid.UUID) -> str:
    return f"line:{household_id}:{line_id}"


def _seal(key: tuple[uuid.UUID, bytes], line_id: uuid.UUID, hidden: Decimal) -> str:
    household_id, dek = key
    return PREFIX + encrypt_field(dek, str(hidden.quantize(QUANT)), aad=_aad(household_id, line_id))


def _open(key: tuple[uuid.UUID, bytes], line_id: uuid.UUID, stored: str) -> Decimal:
    household_id, dek = key
    if not stored.startswith(PREFIX):
        raise RuntimeError(f"hidden amount of line {line_id} is not in the expected format")
    try:
        text = decrypt_field(dek, stored[len(PREFIX):], aad=_aad(household_id, line_id))
        return Decimal(text).quantize(QUANT)
    except Exception:
        raise RuntimeError(f"hidden amount of line {line_id} could not be read") from None


def _require_master_key() -> None:
    """Raise before any change when WW_MASTER_KEY is missing or unusable."""
    if not settings.master_key:
        raise RuntimeError(
            "WW_MASTER_KEY is not set: it is needed to encrypt hidden amounts; nothing was changed"
        )
    probe = generate_dek()
    if unwrap_dek(wrap_dek(probe)) != probe:  # also rejects a key of the wrong length
        raise RuntimeError("WW_MASTER_KEY does not work; nothing was changed")


def _require_stored_keys_open(bind) -> None:
    """Raise when WW_MASTER_KEY cannot open a data key already stored. Runs after FORCE is lifted
    on ``household`` (so every row is seen) and before any other change; the migration runs in one
    transaction, so lifting FORCE is rolled back with it."""
    stored = (
        bind.execute(sa.text("SELECT wrapped_dek FROM household WHERE wrapped_dek IS NOT NULL"))
        .scalars()
        .all()
    )
    for wrapped in stored:
        try:
            unwrap_dek(wrapped)
        except Exception:
            raise RuntimeError(
                "WW_MASTER_KEY does not match the stored keys; nothing was changed"
            ) from None


def _lift_force(bind, tables=TABLES) -> list[str]:
    """``NO FORCE`` on each table that has FORCE ROW LEVEL SECURITY; returns those tables."""
    forced = []
    for table in tables:
        is_forced = bind.execute(
            sa.text("SELECT relforcerowsecurity FROM pg_class WHERE oid = to_regclass(:t)"),
            {"t": f'public."{table}"'},
        ).scalar()
        if is_forced:
            forced.append(table)
            op.execute(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY')
    return forced


def _restore_force(forced: list[str]) -> None:
    for table in forced:
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')


class _Keys:
    """Each household's line key, unwrapped once."""

    def __init__(self, bind) -> None:
        self._bind = bind
        self._keys: dict[uuid.UUID, tuple[uuid.UUID, bytes]] = {}

    def __call__(self, household_id: uuid.UUID) -> tuple[uuid.UUID, bytes]:
        if household_id not in self._keys:
            wrapped = self._bind.execute(
                sa.text("SELECT wrapped_dek FROM household WHERE id = :h"), {"h": household_id}
            ).scalar_one()
            if wrapped is None:
                raise RuntimeError(f"household {household_id} has no data key")
            self._keys[household_id] = (household_id, unwrap_dek(wrapped))
        return self._keys[household_id]


def upgrade() -> None:
    _require_master_key()
    bind = op.get_bind()
    forced = _lift_force(bind)
    _require_stored_keys_open(bind)

    op.add_column(LINE, sa.Column("hidden_enc", sa.Text(), nullable=True))

    missing = (
        bind.execute(sa.text("SELECT id FROM household WHERE wrapped_dek IS NULL")).scalars().all()
    )
    for household_id in missing:
        bind.execute(
            sa.text("UPDATE household SET wrapped_dek = :w WHERE id = :h"),
            {"w": wrap_dek(generate_dek()), "h": household_id},
        )

    keys = _Keys(bind)
    split = bind.execute(
        sa.text(
            "SELECT l.id, t.household_id, l.shadow_amount, l.split_mode::text "
            'FROM transaction_line l JOIN "transaction" t ON t.id = l.transaction_id '
            "WHERE l.shadow_amount > 0"
        )
    ).all()
    for line_id, household_id, shadow, mode in split:
        if mode == "none":
            raise RuntimeError(f"line {line_id} has a hidden part but no split; fix it first")
        bind.execute(
            sa.text("UPDATE transaction_line SET hidden_enc = :e WHERE id = :i"),
            {"e": _seal(keys(household_id), line_id, Decimal(shadow)), "i": line_id},
        )

    # Every line reads back to what it held, before anything is dropped.
    check = bind.execute(
        sa.text(
            "SELECT l.id, t.household_id, l.shadow_amount, l.hidden_enc FROM transaction_line l "
            'JOIN "transaction" t ON t.id = l.transaction_id '
            "WHERE l.shadow_amount > 0 OR l.hidden_enc IS NOT NULL"
        )
    ).all()
    for line_id, household_id, shadow, stored in check:
        want = Decimal(shadow).quantize(QUANT)
        if stored is None or _open(keys(household_id), line_id, stored) != want:
            raise RuntimeError(f"line {line_id} did not convert; nothing was changed")

    op.drop_constraint(op.f(CK_SUM), LINE, type_="check")
    op.drop_constraint(op.f(CK_NON_NEGATIVE), LINE, type_="check")
    op.drop_column(LINE, "amount")
    op.drop_column(LINE, "shadow_amount")
    op.create_check_constraint(op.f(CK_NON_NEGATIVE), LINE, "primary_amount >= 0")
    op.create_check_constraint(op.f(CK_HIDDEN), LINE, "split_mode <> 'none' OR hidden_enc IS NULL")

    _restore_force(forced)


def downgrade() -> None:
    _require_master_key()
    bind = op.get_bind()
    forced = _lift_force(bind)
    _require_stored_keys_open(bind)

    op.add_column(LINE, sa.Column("amount", sa.Numeric(20, 4), nullable=True))
    op.add_column(LINE, sa.Column("shadow_amount", sa.Numeric(20, 4), nullable=True))
    bind.execute(
        sa.text(
            "UPDATE transaction_line SET amount = primary_amount, shadow_amount = 0 "
            "WHERE hidden_enc IS NULL"
        )
    )
    keys = _Keys(bind)
    sealed = bind.execute(
        sa.text(
            "SELECT l.id, t.household_id, l.hidden_enc FROM transaction_line l "
            'JOIN "transaction" t ON t.id = l.transaction_id WHERE l.hidden_enc IS NOT NULL'
        )
    ).all()
    for line_id, household_id, stored in sealed:
        hidden = _open(keys(household_id), line_id, stored)
        bind.execute(
            sa.text(
                "UPDATE transaction_line SET shadow_amount = :s, amount = primary_amount + :s "
                "WHERE id = :i"
            ),
            {"s": hidden, "i": line_id},
        )
    op.alter_column(LINE, "amount", nullable=False)
    op.alter_column(LINE, "shadow_amount", nullable=False)

    op.drop_constraint(op.f(CK_HIDDEN), LINE, type_="check")
    op.drop_constraint(op.f(CK_NON_NEGATIVE), LINE, type_="check")
    op.create_check_constraint(
        op.f(CK_NON_NEGATIVE), LINE, "amount >= 0 AND primary_amount >= 0 AND shadow_amount >= 0"
    )
    op.create_check_constraint(op.f(CK_SUM), LINE, "primary_amount + shadow_amount = amount")
    op.drop_column(LINE, "hidden_enc")

    _restore_force(forced)
