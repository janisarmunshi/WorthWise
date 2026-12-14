"""Seed data: the default "Personal" chart-of-accounts template applied to new households.

Each entry is ``(code, name, type, normal_balance, parent_code)``. Codes follow a simple numeric
convention (1xxx assets, 2xxx liabilities, 3xxx equity, 4xxx income, 5xxx expense).
"""

from __future__ import annotations

from app.models.enums import AccountType, NormalBalance

D = NormalBalance.debit
C = NormalBalance.credit

# The currency the daily rate feed quotes everything against (see app.services.rate_feed).
FEED_BASE = "USD"
# AMFI publishes mutual fund prices (NAVs) in this currency only
AMFI_CURRENCY = "INR"

# The equity account every opening entry is posted against; seeded system-locked.
OPENING_CODE = "3100"

# The seeded "Cash & Bank" heading: flagged ``is_cash``, so its whole subtree counts as cash.
CASH_CODE = "1100"

# The seeded "Credit Cards" heading: also flagged ``is_cash`` (a payment account), so auditors
# cannot post to a card; reports count only asset accounts as cash.
CARDS_CODE = "2100"
PAYMENT_CODES = frozenset({CASH_CODE, CARDS_CODE})

# (code, name, type, normal_balance, parent_code)
PERSONAL_COA_TEMPLATE: list[tuple[str, str, AccountType, NormalBalance, str | None]] = [
    # --- Assets (debit-normal) ---
    ("1000", "Assets", AccountType.asset, D, None),
    ("1100", "Cash & Bank", AccountType.asset, D, "1000"),
    ("1110", "Cash on Hand", AccountType.asset, D, "1100"),
    ("1120", "Bank Accounts", AccountType.asset, D, "1100"),
    ("1200", "Investments", AccountType.asset, D, "1000"),
    ("1300", "Receivables", AccountType.asset, D, "1000"),
    ("1400", "Fixed Assets", AccountType.asset, D, "1000"),
    # --- Liabilities (credit-normal) ---
    ("2000", "Liabilities", AccountType.liability, C, None),
    ("2100", "Credit Cards", AccountType.liability, C, "2000"),
    ("2200", "Loans", AccountType.liability, C, "2000"),
    ("2300", "Payables", AccountType.liability, C, "2000"),
    # --- Equity (credit-normal) ---
    ("3000", "Equity", AccountType.equity, C, None),
    ("3100", "Opening Balance", AccountType.equity, C, "3000"),
    ("3200", "Retained Earnings", AccountType.equity, C, "3000"),
    # --- Income (credit-normal) ---
    ("4000", "Income", AccountType.income, C, None),
    ("4100", "Salary", AccountType.income, C, "4000"),
    ("4200", "Business Income", AccountType.income, C, "4000"),
    ("4300", "Investment Income", AccountType.income, C, "4000"),
    ("4400", "Other Income", AccountType.income, C, "4000"),
    # --- Expense (debit-normal) ---
    ("5000", "Expenses", AccountType.expense, D, None),
    ("5100", "Housing", AccountType.expense, D, "5000"),
    ("5200", "Utilities", AccountType.expense, D, "5000"),
    ("5300", "Food & Groceries", AccountType.expense, D, "5000"),
    ("5400", "Transport", AccountType.expense, D, "5000"),
    ("5500", "Subscriptions", AccountType.expense, D, "5000"),
    ("5600", "Healthcare", AccountType.expense, D, "5000"),
    ("5700", "Loan Interest", AccountType.expense, D, "5000"),
    ("5900", "Miscellaneous", AccountType.expense, D, "5000"),
]

# Accounts a template adds on top of the Personal chart: ``(code, name, type, normal_balance,
# parent_code)``. Adding is by code and never changes an account that already exists. New groups
# are headings of their own, so nothing the Personal chart already posts to turns into a heading.
COA_ADDONS: dict[str, list[tuple[str, str, AccountType, NormalBalance, str | None]]] = {
    "family": [
        ("5800", "Family", AccountType.expense, D, "5000"),
        ("5810", "Education", AccountType.expense, D, "5800"),
        ("5820", "Childcare", AccountType.expense, D, "5800"),
        ("5830", "Household Help", AccountType.expense, D, "5800"),
        ("5840", "Gifts & Donations", AccountType.expense, D, "5800"),
        ("5850", "Insurance", AccountType.expense, D, "5800"),
        ("5860", "Entertainment & Dining", AccountType.expense, D, "5800"),
        ("5870", "Travel & Holidays", AccountType.expense, D, "5800"),
        ("4500", "Rental Income", AccountType.income, C, "4000"),
        ("1500", "Gold & Valuables", AccountType.asset, D, "1000"),
    ],
    "business": [
        ("5800", "Business Expenses", AccountType.expense, D, "5000"),
        ("5810", "Cost of Goods Sold", AccountType.expense, D, "5800"),
        ("5820", "Payroll & Wages", AccountType.expense, D, "5800"),
        ("5830", "Rent & Premises", AccountType.expense, D, "5800"),
        ("5840", "Marketing", AccountType.expense, D, "5800"),
        ("5850", "Professional Fees", AccountType.expense, D, "5800"),
        ("5860", "Office & Supplies", AccountType.expense, D, "5800"),
        ("5870", "Bank Charges", AccountType.expense, D, "5800"),
        ("5880", "Taxes & Licences", AccountType.expense, D, "5800"),
        ("4500", "Sales Revenue", AccountType.income, C, "4000"),
        ("4600", "Service Revenue", AccountType.income, C, "4000"),
        ("1500", "Inventory", AccountType.asset, D, "1000"),
        ("2400", "Tax Payable", AccountType.liability, C, "2000"),
    ],
}

# Active ISO 4217 currencies as ``code|decimals|name``. This list is the only place currency codes
# appear in the application. Migration 0009 carries an identical copy (a test keeps them equal).
_ISO_4217 = """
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

_SYMBOLS = {
    "AED": "د.إ", "EUR": "€", "GBP": "£", "INR": "₹", "JPY": "¥", "SGD": "S$", "USD": "$",
}


def _parse(block: str) -> list[tuple[str, str, str | None, int]]:
    return [
        (code, name, _SYMBOLS.get(code), int(decimals))
        for code, decimals, name in (ln.split("|", 2) for ln in block.strip().splitlines())
    ]


# (code, name, symbol, decimals)
CURRENCY_SEED: list[tuple[str, str, str | None, int]] = _parse(_ISO_4217)
