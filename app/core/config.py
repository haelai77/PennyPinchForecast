"""Typed application settings, read from environment variables and the repo-root .env file."""

import re
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App settings, read from the environment and the repo's .env file."""

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",  # repo root
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "PennyPinchForcast"
    truelayer_client_id: str = ""
    truelayer_client_secret: SecretStr = SecretStr("")
    # Where browsers reach this API: banks send me back to it after I approve a connection, so its
    # callback must be a redirect URI in the TrueLayer Console. Local: http://localhost:8000.
    api_url: str = "https://api.leo-j-lai.dev"
    # SQLAlchemy URL using the psycopg driver, e.g. postgresql+psycopg://user:pw@host:5432/db
    database_url: SecretStr = SecretStr("")
    # Fernet key used to encrypt bank tokens before they are stored.
    token_encryption_key: SecretStr = SecretStr("")
    # Trading 212 API key and secret (read-only permissions). Empty: Trading 212 isn't synced.
    trading212_api_key: str = ""
    trading212_api_secret: SecretStr = SecretStr("")
    trading212_base_url: str = "https://live.trading212.com"
    # Chronos-2 ONNX model (scripts/download_chronos.py). Missing file: rules forecast only.
    chronos_model_path: Path = Path(__file__).resolve().parents[2] / "models" / "chronos-2.onnx"
    # Sync in the background (app/services/schedule.py). Only for the live server: two copies of
    # the app syncing would double the bank requests.
    auto_sync: bool = False
    # Cloudflare Access: the team domain (e.g. pennypinch.cloudflareaccess.com, no https://) and
    # the application's AUD tag. Both empty: no check (local development). See app/core/access.py.
    cf_access_team_domain: str = ""
    cf_access_aud: str = ""
    # The PIN that shows real amounts on the PennyPinch page (POST /api/reveal). Empty: never.
    reveal_pin: SecretStr = SecretStr("")
    # The AI chat (POST /api/chat). Needs a key from aistudio.google.com/api-keys and the read-only
    # login from scripts/create_analyst.py; without either the chat says it's off. The models are
    # tried in order, best first: the first three allow 20 free requests a day each, the lite ones
    # 500, and Gemma 14,400, but it's slow.
    gemini_api_key: SecretStr = SecretStr("")
    gemini_models: list[str] = [
        "gemini-4-hydrogen",
        "gemini-3.8-flash",
        "gemini-3.6-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemma-4-31b-it",
    ]
    analyst_database_url: SecretStr = SecretStr("")
    # The chat for visitors (POST /api/public/chat), which can't reach the bank data. How many
    # requests all of them together may make in a day. 0: off. In the UK and EU, Google's terms only
    # allow opening it to other people on a paid key.
    visitor_requests_a_day: int = 0
    # The frontend's origins: they may read the API from the browser (CORS), and GET /api/login may
    # send the browser back to them (no open redirect). JSON list in .env.
    frontend_origins: list[str] = ["http://localhost:5173", "https://leo-j-lai.dev"]

    @property
    def truelayer_redirect_uri(self) -> str:
        """The callback in app/routers/connections.py, as TrueLayer must be given it."""
        return f"{self.api_url}/api/connections/truelayer/callback"

    @field_validator("reveal_pin")
    @classmethod
    def _pin_is_4_to_8_digits(cls, pin: SecretStr) -> SecretStr:
        """Fail at start-up on a PIN no one could type (POST /reveal only takes 4–8 digits)."""
        if pin.get_secret_value() and not re.fullmatch(r"\d{4,8}", pin.get_secret_value()):
            raise ValueError("REVEAL_PIN must be 4 to 8 digits")
        return pin


@lru_cache
def get_settings() -> Settings:
    """Load settings once; also usable as a FastAPI dependency."""
    return Settings()
