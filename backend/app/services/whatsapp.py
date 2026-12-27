"""WhatsApp Cloud API: one template message. Only called when settings.whatsapp_enabled is on."""

from __future__ import annotations

import httpx

from app.core.config import settings

GRAPH_URL = "https://graph.facebook.com/v20.0/{phone_number_id}/messages"


def template_param(value: str | None) -> str:
    """One template parameter: a single line (newlines, tabs and runs of spaces become one space), and
    never empty, which the Cloud API refuses ("-" instead)."""
    return " ".join((value or "").split()) or "-"


async def send_template(to_e164: str, params: list[str], template: str | None = None) -> None:
    """Send a template (the one given, else the configured one) to an E.164 number; raises on a non-2xx answer.

    The token only goes in the Authorization header. httpx's error text carries the URL and status, never headers."""
    params = [template_param(p) for p in params]
    body = {
        "messaging_product": "whatsapp",
        "to": to_e164.lstrip("+"),
        "type": "template",
        "template": {
            "name": template or settings.whatsapp_template,
            "language": {"code": "en"},
            "components": [{"type": "body", "parameters": [{"type": "text", "text": p} for p in params]}],
        },
    }
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            GRAPH_URL.format(phone_number_id=settings.whatsapp_phone_number_id),
            json=body, headers={"Authorization": f"Bearer {settings.whatsapp_token}"},
        )
        response.raise_for_status()
