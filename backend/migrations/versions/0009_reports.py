"""reports rebuild: cash flag, fiscal year, report currency, stored rate, ISO currency catalog

* ``account.is_cash`` (set on each household's seeded 1100 Cash & Bank)
* ``household.fiscal_year_start_month``; ``household.base_currency`` becomes nullable
* ``project.base_currency`` becomes NOT NULL (empty ones take the household's)
* ``transaction.project_rate``; ``household_member.report_currency``
* every active ISO 4217 currency in ``currency``

Data changes run as the non-superuser schema owner under FORCE ROW LEVEL SECURITY, so FORCE is
lifted on the tables touched and restored afterwards (as in 0004 and 0008).

Revision ID: 0009_reports
Revises: 0008_opening_entries
Create Date: 2026-11-29
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009_reports"
down_revision = "0008_opening_entries"
branch_labels = None
depends_on = None

TABLES = ("household", "project", "account")

ISO_4217 = """
AED|2|UAE Dirham
AFN|2|Afghani
ALL|2|Lek
AMD|2|Armenian Dram
AOA|2|Kwanza
ARS|2|Argentine Peso
AUD|2|Australian Dollar
AWG|2|Aruban Florin
AZN|2|Azerbaijan Manat
BAM|2|Convertible Mark
BBD|2|Barbados Dollar
BDT|2|Taka
BHD|3|Bahraini Dinar
BIF|0|Burundi Franc
BMD|2|Bermudian Dollar
BND|2|Brunei Dollar
BOB|2|Boliviano
BRL|2|Brazilian Real
BSD|2|Bahamian Dollar
BTN|2|Ngultrum
BWP|2|Pula
BYN|2|Belarusian Ruble
BZD|2|Belize Dollar
CAD|2|Canadian Dollar
CDF|2|Congolese Franc
CHF|2|Swiss Franc
CLP|0|Chilean Peso
CNY|2|Yuan Renminbi
COP|2|Colombian Peso
CRC|2|Costa Rican Colon
CUP|2|Cuban Peso
CVE|2|Cabo Verde Escudo
CZK|2|Czech Koruna
DJF|0|Djibouti Franc
DKK|2|Danish Krone
DOP|2|Dominican Peso
DZD|2|Algerian Dinar
EGP|2|Egyptian Pound
ERN|2|Nakfa
ETB|2|Ethiopian Birr
EUR|2|Euro
FJD|2|Fiji Dollar
FKP|2|Falkland Islands Pound
GBP|2|Pound Sterling
GEL|2|Lari
GHS|2|Ghana Cedi
GIP|2|Gibraltar Pound
GMD|2|Dalasi
GNF|0|Guinean Franc
GTQ|2|Quetzal
GYD|2|Guyana Dollar
HKD|2|Hong Kong Dollar
HNL|2|Lempira
HTG|2|Gourde
HUF|2|Forint
IDR|2|Rupiah
ILS|2|New Israeli Sheqel
INR|2|Indian Rupee
IQD|3|Iraqi Dinar
IRR|2|Iranian Rial
ISK|0|Iceland Krona
JMD|2|Jamaican Dollar
JOD|3|Jordanian Dinar
JPY|0|Japanese Yen
KES|2|Kenyan Shilling
KGS|2|Som
KHR|2|Riel
KMF|0|Comorian Franc
KPW|2|North Korean Won
KRW|0|Won
KWD|3|Kuwaiti Dinar
KYD|2|Cayman Islands Dollar
KZT|2|Tenge
LAK|2|Lao Kip
LBP|2|Lebanese Pound
LKR|2|Sri Lanka Rupee
LRD|2|Liberian Dollar
LSL|2|Loti
LYD|3|Libyan Dinar
MAD|2|Moroccan Dirham
MDL|2|Moldovan Leu
MGA|2|Malagasy Ariary
MKD|2|Denar
MMK|2|Kyat
MNT|2|Tugrik
MOP|2|Pataca
MRU|2|Ouguiya
MUR|2|Mauritius Rupee
MVR|2|Rufiyaa
MWK|2|Malawi Kwacha
MXN|2|Mexican Peso
MYR|2|Malaysian Ringgit
MZN|2|Mozambique Metical
NAD|2|Namibia Dollar
NGN|2|Naira
NIO|2|Cordoba Oro
NOK|2|Norwegian Krone
NPR|2|Nepalese Rupee
NZD|2|New Zealand Dollar
OMR|3|Rial Omani
PAB|2|Balboa
PEN|2|Sol
PGK|2|Kina
PHP|2|Philippine Peso
PKR|2|Pakistan Rupee
PLN|2|Zloty
PYG|0|Guarani
QAR|2|Qatari Rial
RON|2|Romanian Leu
RSD|2|Serbian Dinar
RUB|2|Russian Ruble
RWF|0|Rwanda Franc
SAR|2|Saudi Riyal
SBD|2|Solomon Islands Dollar
SCR|2|Seychelles Rupee
SDG|2|Sudanese Pound
SEK|2|Swedish Krona
SGD|2|Singapore Dollar
SHP|2|Saint Helena Pound
SLE|2|Leone
SOS|2|Somali Shilling
SRD|2|Surinam Dollar
SSP|2|South Sudanese Pound
STN|2|Dobra
SVC|2|El Salvador Colon
SYP|2|Syrian Pound
SZL|2|Lilangeni
THB|2|Baht
TJS|2|Somoni
TMT|2|Turkmenistan New Manat
TND|3|Tunisian Dinar
TOP|2|Pa'anga
TRY|2|Turkish Lira
TTD|2|Trinidad and Tobago Dollar
TWD|2|New Taiwan Dollar
TZS|2|Tanzanian Shilling
UAH|2|Hryvnia
UGX|0|Uganda Shilling
USD|2|US Dollar
UYU|2|Peso Uruguayo
UZS|2|Uzbekistan Sum
VED|2|Bolivar Soberano (digital)
VES|2|Bolivar Soberano
VND|0|Dong
VUV|0|Vatu
WST|2|Tala
XAF|0|CFA Franc BEAC
XCD|2|East Caribbean Dollar
XCG|2|Caribbean Guilder
XOF|0|CFA Franc BCEAO
XPF|0|CFP Franc
YER|2|Yemeni Rial
ZAR|2|Rand
ZMW|2|Zambian Kwacha
ZWG|2|Zimbabwe Gold
"""


def _lift_force(bind) -> list[str]:
    forced = []
    for table in TABLES:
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


def _columns(bind, table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(bind).get_columns(table)}


def _add_column(bind, table: str, column: sa.Column) -> None:
    if column.name not in _columns(bind, table):
        op.add_column(table, column)


def upgrade() -> None:
    bind = op.get_bind()
    _add_column(bind, "account", sa.Column("is_cash", sa.Boolean(), nullable=False, server_default=sa.false()))
    _add_column(bind, "household", sa.Column("fiscal_year_start_month", sa.SmallInteger(), nullable=True))
    _add_column(bind, "household_member", sa.Column("report_currency", sa.String(3), nullable=True))
    _add_column(bind, "transaction", sa.Column("project_rate", sa.Numeric(30, 16), nullable=True))
    op.execute("ALTER TABLE household DROP CONSTRAINT IF EXISTS ck_household_fiscal_month")
    op.execute(
        "ALTER TABLE household ADD CONSTRAINT ck_household_fiscal_month "
        "CHECK (fiscal_year_start_month BETWEEN 1 AND 12)"
    )
    op.execute('ALTER TABLE "transaction" DROP CONSTRAINT IF EXISTS ck_transaction_project_rate')
    op.execute('ALTER TABLE "transaction" ADD CONSTRAINT ck_transaction_project_rate CHECK (project_rate > 0)')

    insert = sa.text(
        "INSERT INTO currency (code, name, decimals) VALUES (:c, :n, :d) ON CONFLICT (code) DO NOTHING"
    )
    for line in ISO_4217.strip().splitlines():
        code, decimals, name = line.split("|", 2)
        bind.execute(insert, {"c": code, "n": name, "d": int(decimals)})

    forced = _lift_force(bind)
    op.execute(
        "UPDATE project p SET base_currency = h.base_currency FROM household h "
        "WHERE h.id = p.household_id AND p.base_currency IS NULL"
    )
    op.execute("UPDATE account SET is_cash = true WHERE code = '1100' AND type::text = 'asset'")
    _restore_force(forced)

    op.alter_column("project", "base_currency", existing_type=sa.String(3), nullable=False)
    op.alter_column("household", "base_currency", existing_type=sa.String(3), nullable=True)


def downgrade() -> None:
    bind = op.get_bind()
    forced = _lift_force(bind)
    op.execute(
        "UPDATE household h SET base_currency = ("
        "SELECT p.base_currency FROM project p WHERE p.household_id = h.id "
        "ORDER BY p.created_at, p.id LIMIT 1) WHERE h.base_currency IS NULL"
    )
    missing = bind.execute(sa.text("SELECT count(*) FROM household WHERE base_currency IS NULL")).scalar_one()
    _restore_force(forced)
    if missing:
        raise RuntimeError(
            f"{missing} organisation(s) have no currency and no project to take one from; "
            "set household.base_currency before downgrading"
        )
    op.alter_column("household", "base_currency", existing_type=sa.String(3), nullable=False)
    op.alter_column("project", "base_currency", existing_type=sa.String(3), nullable=True)
    op.execute('ALTER TABLE "transaction" DROP CONSTRAINT IF EXISTS ck_transaction_project_rate')
    op.execute("ALTER TABLE household DROP CONSTRAINT IF EXISTS ck_household_fiscal_month")
    op.drop_column("transaction", "project_rate")
    op.drop_column("household_member", "report_currency")
    op.drop_column("household", "fiscal_year_start_month")
    op.drop_column("account", "is_cash")
    # Catalog rows are left in place: they are reference data other rows may use.
