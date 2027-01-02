"""Aggregate v1 router."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    accounts,
    admin_layouts,
    admin_stats,
    borrower,
    debt_reminders,
    nominees,
    activity,
    export,
    budgets,
    plans,
    fx,
    goals,
    holdings,
    lendings,
    households,
    imports,
    inbox,
    statement_layouts,
    instruments,
    loans,
    me,
    members,
    payees,
    projects,
    reconciliation,
    recurring,
    reports,
    rules,
    search,
    templates,
    todos,
    transactions,
    vaults,
    zakat,
)

api_router = APIRouter()
api_router.include_router(me.router)
api_router.include_router(inbox.router)
api_router.include_router(members.router)
api_router.include_router(households.router)
api_router.include_router(projects.router)
api_router.include_router(accounts.router)
api_router.include_router(instruments.router)
api_router.include_router(budgets.router)
api_router.include_router(plans.router)
api_router.include_router(vaults.router)
api_router.include_router(transactions.router)
api_router.include_router(imports.router)
api_router.include_router(statement_layouts.router)
api_router.include_router(payees.router)
api_router.include_router(rules.router)
api_router.include_router(templates.router)
api_router.include_router(recurring.router)
api_router.include_router(search.router)
api_router.include_router(loans.router)
api_router.include_router(holdings.router)
api_router.include_router(lendings.router)
api_router.include_router(goals.router)
api_router.include_router(activity.router)
api_router.include_router(export.router)
api_router.include_router(reconciliation.router)
api_router.include_router(reports.router)
api_router.include_router(fx.router)
api_router.include_router(admin_stats.router)
api_router.include_router(admin_layouts.router)
api_router.include_router(nominees.router)
api_router.include_router(borrower.router)
api_router.include_router(todos.router)
api_router.include_router(debt_reminders.router)
api_router.include_router(debt_reminders.accounts_router)
api_router.include_router(zakat.router)
