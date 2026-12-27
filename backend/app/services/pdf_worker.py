"""Reads one PDF statement in its own short-lived process, so a hostile file can never hold the API.

The server starts this with ``python -m app.services.pdf_worker``, writes one JSON line
(``{"password": ...}``) and then the file's bytes to its stdin, and reads one JSON answer from its
stdout. The process gets no environment secrets, a memory and CPU cap on Linux, and is killed
outright if it runs past the time limit.
"""
from __future__ import annotations

import json
import sys

MEMORY_LIMIT_BYTES = 1024 * 1024 * 1024
CPU_LIMIT_SECONDS = 30


def _limit() -> None:
    try:
        import resource
    except ImportError:  # Windows (development only)
        return
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT_BYTES, MEMORY_LIMIT_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_LIMIT_SECONDS, CPU_LIMIT_SECONDS))


def answer(raw: bytes) -> dict:
    from app.services.import_csv import ImportError_
    from app.services.import_pdf import TOO_LARGE, PasswordNeeded, line_to_json, read_statement

    header, _, content = raw.partition(b"\n")
    password = json.loads(header or b"{}").get("password")
    try:
        st = read_statement(content, password)
    except PasswordNeeded as exc:
        return {"password_needed": True, "wrong": exc.wrong}
    except ImportError_ as exc:
        return {"error": str(exc)}
    except MemoryError:
        return {"error": TOO_LARGE}
    return {
        "rows": [
            {"row_number": r.row_number, "date": r.date.isoformat(), "amount": str(r.amount),
             "payee_name": r.payee_name, "external_id": r.external_id}
            for r in st.rows
        ],
        "unread": st.unread,
        "other": [line_to_json(line) for line in st.other],
    }


def main() -> None:
    _limit()
    raw = sys.stdin.buffer.read()
    try:
        out = answer(raw)
    except Exception:  # noqa: BLE001 - never a traceback with statement text in it
        out = {"error": "this file could not be read as a PDF"}
    sys.stdout.write(json.dumps(out))
    sys.stdout.flush()


if __name__ == "__main__":
    main()
