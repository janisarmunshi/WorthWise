"""PDF statements are read in a separate process that is killed at the time limit and gets no secrets."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from app.services import import_pdf
from app.services.import_csv import ImportError_
from tests.fixtures.make_statements import LOCKED_PASSWORD
from tests.integration.helpers import API, book, make_org

FIX = Path(__file__).parent.parent / "fixtures"


async def test_the_separate_reader_gives_the_same_answer():
    st = await import_pdf.read_statement_isolated((FIX / "statement.pdf").read_bytes())
    assert len(st.rows) == 7 and len(st.unread) == 1
    with pytest.raises(import_pdf.PasswordNeeded):
        await import_pdf.read_statement_isolated((FIX / "statement_locked.pdf").read_bytes())
    opened = await import_pdf.read_statement_isolated((FIX / "statement_locked.pdf").read_bytes(), LOCKED_PASSWORD)
    assert len(opened.rows) == 7


async def test_a_reader_past_the_time_limit_is_killed_and_gets_no_secrets(monkeypatch):
    started: list = []
    real = asyncio.create_subprocess_exec

    async def spy(*args, **kwargs):
        started.append(kwargs)
        proc = await real(*args, **kwargs)
        started.append(proc)
        return proc

    monkeypatch.setenv("WW_MASTER_KEY", "must-not-reach-the-reader")
    monkeypatch.setattr(import_pdf.asyncio, "create_subprocess_exec", spy)
    monkeypatch.setattr(import_pdf, "TIME_LIMIT_SECONDS", 0.01)
    with pytest.raises(ImportError_, match="took too long"):
        await import_pdf.read_statement_isolated((FIX / "statement.pdf").read_bytes())
    kwargs, proc = started
    assert "WW_MASTER_KEY" not in kwargs["env"]
    assert proc.returncode is not None  # killed, not left running


async def test_the_import_preview_reads_through_the_separate_process(env, monkeypatch):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    await client.patch(f"{API}/accounts/{b['card']}", json={"details": {"kind": "card"}}, headers=own)

    def in_the_api_process(*_a, **_k):
        raise AssertionError("read inside the API process")

    monkeypatch.setattr(import_pdf, "read_statement", in_the_api_process)
    form = {"project_id": b["project"], "source_account_id": b["card"], "currency": "USD"}
    files = {"file": ("statement.pdf", (FIX / "statement.pdf").read_bytes(), "application/pdf")}
    r = await client.post(f"{API}/transactions/import/preview", data=form, files=files, headers=own)
    assert r.status_code == 200, r.text


async def test_the_separate_reader_gives_the_same_other_lines():
    content = (FIX / "statement.pdf").read_bytes()
    here = import_pdf.read_statement(content)
    there = await import_pdf.read_statement_isolated(content)
    assert there.other == here.other and there.other
