"""Application settings, loaded from environment (prefix ``WW_``) or a local ``.env`` file."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="WW_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- App ---
    # safe unless told otherwise: a server with a missing setting runs as production
    env: str = "production"
    debug: bool = False
    api_prefix: str = "/api/v1"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    # --- Database ---
    database_url: str = "postgresql+asyncpg://worthwise:worthwise@localhost:5432/worthwise"
    database_url_sync: str = "postgresql+psycopg://worthwise:worthwise@localhost:5432/worthwise"
    db_echo: bool = False
    # Connection for the narrow system lookups that must see a household regardless of RLS
    # (household by auth_org_id, before the caller's membership exists). In production this is a
    # BYPASSRLS role; unset, it falls back to ``database_url`` (dev/tests).
    system_database_url: str | None = None

    # --- Recurring entries ---
    # The server makes due recurring entries on this timer (seconds); 0 turns the timer off.
    recurring_interval_seconds: int = 900

    # --- Exchange-rate feed ---
    # When on, the server fetches one day's rates a day from this address (every currency against the US
    # dollar; no data about you is sent). Rates you enter yourself always win over the feed.
    rate_feed_enabled: bool = False
    rate_feed_url: str = "https://open.er-api.com/v6/latest/USD"

    # --- Price feed for holdings ---
    # Once a day, prices for holdings set to fetch them automatically: mutual fund NAVs from AMFI's public
    # file and coin prices from CoinGecko. Only the codes are sent (all organisations' codes together),
    # never who holds what.
    price_feed_enabled: bool = True
    amfi_nav_url: str = "https://www.amfiindia.com/spages/NAVAll.txt"
    coingecko_url: str = "https://api.coingecko.com/api/v3/simple/price"

    # --- Redis ---
    redis_url: str = "redis://localhost:6379/0"

    # --- authYantra OIDC ---
    oidc_issuer: str = "https://auth.marketyantra.com"
    oidc_jwks_url: str = "https://auth.marketyantra.com/.well-known/jwks.json"
    oidc_audience: str = "client_aHGnlanlnPqoWo1exjQlXA"
    oidc_client_id: str = "client_aHGnlanlnPqoWo1exjQlXA"
    oidc_client_secret: str = ""
    oidc_redirect_uri: str = "https://countpanda.com/callback"
    # leeway (seconds) for exp/iat clock skew when verifying tokens
    oidc_leeway: int = 30

    authyantra_base_url: str = "https://auth.marketyantra.com"
    # authYantra's admin console (where org members and roles are managed) and CountPanda's own
    # SPA origin; together they build the Members page's "Manage in authYantra" link.
    authyantra_console_url: str = "https://auth.marketyantra.com"
    frontend_base_url: str = "https://countpanda.com"
    authyantra_webhook_secret: str = ""

    # Local-dev only: enables the ``dev:<sub>`` token shortcut (also requires a dev/test env).
    dev_auth_bypass: bool = False

    # --- Receipt attachments (private; served only via the authenticated endpoint) ---
    attachment_dir: str = "/opt/worthwise/data/attachments"
    attachment_max_bytes: int = 10 * 1024 * 1024

    # --- Outgoing mail (nominee notices). Unset host: nothing is sent, only logged. ---
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_use_ssl: bool = True
    # File holding the owner's address for "a background job failed" emails (the backup's alert-to).
    ops_alert_to_file: str = "/home/worker/backups/alert-to"
    # Most automatic reminder emails to borrowers one organization may send a day (UTC day).
    borrower_emails_per_day: int = 50

    # --- WhatsApp Cloud API (lending reminders). Off unless enabled; no token, nothing is sent. ---
    whatsapp_enabled: bool = False
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_template: str = ""
    # one approved Meta template per notification kind, e.g. {"todo_due": "todo_due_v1"} (WW_WHATSAPP_TEMPLATES, JSON)
    whatsapp_templates: dict[str, str] = {}

    # --- Encryption ---
    master_key: str = ""  # base64-encoded 32-byte KEK; required outside tests

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        if isinstance(v, str):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @property
    def is_production(self) -> bool:
        return self.env.lower() in {"production", "prod"}

    @property
    def dev_auth_enabled(self) -> bool:
        """Allow the ``dev:<subject>`` token shortcut (local dev/test only)."""
        return self.dev_auth_bypass and self.env.lower() in {
            "development",
            "dev",
            "test",
            "testing",
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
