"""Aggregate v1 router."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    accounts,
    budgets,
    category_budgets,
    fx,
    households,
    imports,
    instruments,
    me,
    members,
    payees,
    projects,
    reports,
    rules,
    templates,
    transactions,
    vaults,
)

api_router = APIRouter()
api_router.include_router(me.router)
api_router.include_router(members.router)
api_router.include_router(households.router)
api_router.include_router(projects.router)
api_router.include_router(accounts.router)
api_router.include_router(instruments.router)
api_router.include_router(budgets.router)
api_router.include_router(category_budgets.router)
api_router.include_router(vaults.router)
api_router.include_router(transactions.router)
api_router.include_router(imports.router)
api_router.include_router(payees.router)
api_router.include_router(rules.router)
api_router.include_router(templates.router)
api_router.include_router(reports.router)
api_router.include_router(fx.router)
