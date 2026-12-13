"""Fill a demo organisation with sample data for screen recordings and walkthroughs.

The demo account is created by a person in authYantra like any other (its password stays with them).
Once it has opened WorthWise once, run this with that account's authYantra user id and organisation id:

    python scripts/seed_demo.py --sub <authYantra user id> --org <organisation id> [--email demo@...]

It goes through WorthWise's own API in-process, as that account, so every entry passes the same checks
as one typed in the app. Nothing here is real money; run it only against a demo organisation.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import uuid
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx  # noqa: E402

from app.api.deps import get_bearer, get_claims  # noqa: E402
from app.core.security import DEV_ROLE_PERMISSIONS, TokenClaims  # noqa: E402
from app.main import app  # noqa: E402

API = "/api/v1"
BASE = "USD"
# per one USD, roughly; demo only
RATES = {"GHS": "15.4", "AED": "3.67", "INR": "84.5"}


def _months_back(n: int) -> list[date]:
    first = date.today().replace(day=1)
    out = []
    for _ in range(n):
        out.append(first)
        first = (first - timedelta(days=1)).replace(day=1)
    return sorted(out)


async def seed(sub: str, org: uuid.UUID, email: str | None) -> None:
    claims = TokenClaims(
        subject=sub, email=email, email_verified=True, phone_number=None, name="Demo family",
        picture=None, raw={}, org_id=org, org_role="owner",
        permissions=frozenset(DEV_ROLE_PERMISSIONS["owner"]), product_admin=False,
    )
    app.dependency_overrides[get_claims] = lambda: claims
    app.dependency_overrides[get_bearer] = lambda: "seed"
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://seed") as c:

        async def call(method: str, path: str, body: dict | None = None, ok=(200, 201, 204)) -> dict:
            r = await c.request(method, API + path, json=body)
            if r.status_code not in ok:
                raise SystemExit(f"{method} {path} -> {r.status_code}: {r.text}")
            return r.json() if r.content else {}

        me = await call("GET", "/me")
        print("seeding as", me.get("email") or sub)
        await call("PUT", "/households/current/base-currency", {"base_currency": BASE}, ok=(200, 409, 400))

        existing = {p["name"]: p["id"] for p in await call("GET", "/projects")}
        if "Accra" in existing:
            raise SystemExit("this organisation already has the demo projects; nothing done")
        projects = {}
        for name, cur in (("Accra", "GHS"), ("Dubai", "AED"), ("Pune", "INR")):
            projects[name] = (await call("POST", "/projects", {"name": name, "base_currency": cur}))["id"]

        start = _months_back(3)[0]
        for quote, rate in RATES.items():
            await call("POST", "/exchange-rates", {"base_currency": BASE, "quote_currency": quote,
                                                    "rate": rate, "as_of_date": start.isoformat()})

        await call("POST", "/accounts/apply-template", {"template": "family"})
        codes = {a["code"]: a["id"] for a in await call("GET", "/accounts")}
        bank = {}
        for name, cur, project, opening in (
            ("Savings, Accra", "GHS", "Accra", "36000"),
            ("Salary account, Dubai", "AED", "Dubai", "9500"),
            ("Savings, Pune", "INR", "Pune", "380000"),
        ):
            acc = await call("POST", "/accounts", {
                "name": name, "parent_account_id": codes["1120"], "currency": cur,
                "opening_balance": opening, "opening_as_of": start.isoformat(),
                "opening_project_id": projects[project],
            })
            bank[project] = (acc["id"], cur)
        flat = await call("POST", "/accounts", {
            "name": "Flat, Pune", "parent_account_id": codes["1400"], "currency": "INR",
            "opening_balance": "6200000", "opening_as_of": start.isoformat(), "opening_project_id": projects["Pune"],
        })
        home_loan = await call("POST", "/accounts", {"name": "Home loan, Pune", "parent_account_id": codes["2200"], "currency": "INR"})

        async def entry(project: str, day: date, desc: str, debit: str, credit: str, amount: str) -> None:
            await call("POST", "/transactions", {
                "project_id": projects[project], "date": day.isoformat(), "currency": bank[project][1],
                "status": "posted", "description": desc,
                "lines": [{"account_id": debit, "direction": "debit", "amount": amount},
                          {"account_id": credit, "direction": "credit", "amount": amount}],
            })

        for m in _months_back(3):
            if m > date.today():
                continue
            d = lambda day: min(m.replace(day=day), date.today())  # noqa: E731
            await entry("Dubai", d(1), "Salary", bank["Dubai"][0], codes["4100"], "18500")
            await entry("Dubai", d(3), "Rent", codes["5100"], bank["Dubai"][0], "6500")
            await entry("Dubai", d(8), "Groceries", codes["5300"], bank["Dubai"][0], "1450")
            await entry("Dubai", d(12), "Metro and taxis", codes["5400"], bank["Dubai"][0], "420")
            await entry("Dubai", d(15), "Phone and internet", codes["5200"], bank["Dubai"][0], "380")
            await entry("Accra", d(5), "Groceries for parents", codes["5300"], bank["Accra"][0], "2400")
            await entry("Accra", d(10), "Electricity", codes["5200"], bank["Accra"][0], "650")
            await entry("Accra", d(18), "School fees", codes["5810"], bank["Accra"][0], "3100")
            await entry("Pune", d(6), "Society maintenance", codes["5100"], bank["Pune"][0], "4500")
            await entry("Pune", d(20), "Rental income", bank["Pune"][0], codes.get("4500", codes["4400"]), "28000")

        nxt = (date.today().replace(day=1) + timedelta(days=32)).replace(day=1)
        await call("POST", "/recurring", {
            "name": "Salary", "project_id": projects["Dubai"], "currency": "AED", "kind": "salary",
            "frequency": "monthly", "start_date": nxt.isoformat(),
            "lines": [{"account_id": bank["Dubai"][0], "direction": "debit", "amount": "18500"},
                      {"account_id": codes["4100"], "direction": "credit", "amount": "18500"}],
        })
        await call("POST", "/loans", {
            "name": "Home loan", "lender": "Bank", "project_id": projects["Pune"], "currency": "INR",
            "principal": "2350000", "annual_rate": "8.6", "tenure_months": 180, "first_due": nxt.isoformat(),
            "loan_account_id": home_loan["id"], "interest_account_id": codes["5700"], "pay_account_id": bank["Pune"][0],
        })
        period = date.today().strftime("%Y-%m")
        for project, name, limit in (("Dubai", "Monthly spending, Dubai", "9000"), ("Accra", "Family support, Accra", "6500")):
            await call("POST", "/budgets", {"project_id": projects[project], "name": name, "period": period, "limit_amount": limit})
        await call("POST", "/goals", {"name": "Emergency fund", "target_amount": "60000", "currency": "AED",
                                      "account_id": bank["Dubai"][0],
                                      "target_date": date(date.today().year + 1, 6, 30).isoformat()})
        print("done:", ", ".join(projects), "| flat", flat["id"][:8])
    app.dependency_overrides.clear()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sub", required=True, help="the demo account's authYantra user id")
    p.add_argument("--org", required=True, type=uuid.UUID, help="the demo organisation id")
    p.add_argument("--email", default=None)
    args = p.parse_args()
    asyncio.run(seed(args.sub, args.org, args.email))
