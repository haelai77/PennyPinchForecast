from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parent.parent / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "PennyPinchForcast"
    truelayer_client_id: str = ""
    truelayer_client_secret: SecretStr = SecretStr("")
    truelayer_redirect_uri: str = "https://console.truelayer.com/redirect-page"
    # SQLAlchemy URL using the psycopg driver, e.g. postgresql+psycopg://user:pw@host:5432/db
    database_url: SecretStr = SecretStr("")


@lru_cache
def get_settings() -> Settings:
    return Settings()
