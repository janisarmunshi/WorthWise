"""Private receipt storage: magic-byte validation, safe keys, and sanitised download names.

The storage key is ``<household_id>/<uuid4 hex><ext>`` under ``settings.attachment_dir``; the
client's file name is never part of a path. Files are only reachable via the authenticated
endpoint, which applies the transaction's project checks.
"""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path
from urllib.parse import quote

from fastapi import HTTPException, UploadFile, status

from app.core.config import settings
from app.models.transaction import Transaction

_CHUNK = 64 * 1024
_TYPES = (
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"%PDF-", "application/pdf", ".pdf"),
)


def detect_type(head: bytes) -> tuple[str, str] | None:
    for magic, ctype, ext in _TYPES:
        if head.startswith(magic):
            return ctype, ext
    return None


def sanitize_filename(name: str | None) -> str:
    """Basename only, control chars stripped, safe subset kept, at most 255 chars."""
    base = re.split(r"[\/]", name or "")[-1]
    base = "".join(c for c in base if c.isprintable())
    base = re.sub(r'[\x00-\x1f\x7f"<>:|?*;]', "", base).strip(" .")
    return (base[:255] or "receipt")


def content_disposition(name: str | None) -> str:
    safe = sanitize_filename(name)
    ascii_name = safe.encode("ascii", "ignore").decode().replace("\\", "").replace('"', "") or "receipt"
    header = f'inline; filename="{ascii_name}"'
    if ascii_name != safe:
        header += f"; filename*=UTF-8''{quote(safe, safe='')}"
    return header


def _root() -> Path:
    return Path(settings.attachment_dir).resolve()


def resolve(key: str) -> Path | None:
    """The file for a storage key, or None if absent or it would escape the storage root."""
    root = _root()
    path = (root / key).resolve()
    if root not in path.parents or not path.is_file():
        return None
    return path


async def store_upload(household_id: uuid.UUID, upload: UploadFile) -> tuple[str, str, int]:
    """Validate and persist the upload; returns ``(key, detected_content_type, size)``."""
    head = await upload.read(16)
    detected = detect_type(head)
    if detected is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="only JPEG, PNG or PDF files are accepted",
        )
    ctype, ext = detected
    key = f"{household_id}/{uuid.uuid4().hex}{ext}"
    directory = _root() / str(household_id)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    final = _root() / key
    tmp = directory / f".{uuid.uuid4().hex}.tmp"
    size = 0
    try:
        with open(tmp, "wb") as fh:
            chunk = head
            while chunk:
                size += len(chunk)
                if size > settings.attachment_max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail="attachment too large",
                    )
                fh.write(chunk)
                chunk = await upload.read(_CHUNK)
        os.replace(tmp, final)
    finally:
        if tmp.exists():
            tmp.unlink()
    return key, ctype, size


def copy_attachment_fields(src: Transaction, dst: Transaction) -> None:
    dst.attachment_url = src.attachment_url
    dst.attachment_name = src.attachment_name
    dst.attachment_type = src.attachment_type
