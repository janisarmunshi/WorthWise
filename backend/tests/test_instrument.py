from decimal import Decimal

from app.schemas.budget import BudgetCreate
from app.schemas.instrument import InstrumentCreate
from app.schemas.vault import VaultCreate


def test_vault_create_accepts_secret_name_and_kind_fields():
    payload = VaultCreate(
        project_id=None,
        name="Web hosting",
        kind="credential",
        value="password-example",
        details={"provider": "DigitalOcean", "url": "https://example.com"},
        notes="Host access secret",
    )

    assert payload.name == "Web hosting"
    assert payload.kind == "credential"
    assert payload.value == "password-example"
    assert payload.details["provider"] == "DigitalOcean"
    assert payload.notes == "Host access secret"


def test_budget_create_accepts_project_and_month_fields():
    payload = BudgetCreate(
        project_id=None,
        name="Ops Monthly",
        kind="project",
        currency="INR",
        period="2026-09",
        limit_amount=Decimal("15000.00"),
        notes="Monthly operations budget",
    )

    assert payload.name == "Ops Monthly"
    assert payload.kind == "project"
    assert payload.currency == "INR"
    assert payload.period == "2026-09"
    assert payload.limit_amount == Decimal("15000.00")


def test_instrument_create_accepts_name_provider_and_kind_fields():
    payload = InstrumentCreate(
        project_id=None,
        name="Demo VPS",
        kind="vps",
        provider="DigitalOcean",
        status="active",
        currency="INR",
        amount=Decimal("1499.00"),
        start_date="2026-01-01",
        end_date=None,
        details={"host": "worthwise-demo", "size": "2 vCPU"},
    )

    assert payload.name == "Demo VPS"
    assert payload.kind == "vps"
    assert payload.provider == "DigitalOcean"
    assert payload.details["host"] == "worthwise-demo"
    assert payload.amount == Decimal("1499.00")
