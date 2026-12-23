"""Small environment-based configuration. No credentials are stored in source."""
from dataclasses import dataclass, field
import os
from dotenv import load_dotenv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", override=False)


def normalize_database_url(url: str) -> str:
    # Managed PostgreSQL providers may supply either of these URL schemes.
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///twiggy_v1.db"
    token_ttl_seconds: int = 86400
    eval_token_ttl_seconds: int = 86400
    # Organizer contract requires this endpoint to be enabled on evaluation deployment.
    eval_enabled: bool = True

    gemini_api_key: str = field(default="", repr=False)
    gemini_model: str = "gemini-3.5-flash-lite"

    @classmethod
    def from_env(cls):
        settings = cls(
            database_url=normalize_database_url(os.getenv("DATABASE_URL", "sqlite:///twiggy_v1.db")),
            token_ttl_seconds=int(os.getenv("TOKEN_TTL_SECONDS", "86400")),
            eval_token_ttl_seconds=int(os.getenv("EVAL_TOKEN_TTL_SECONDS", "86400")),
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip(),
            eval_enabled=os.getenv("EVAL_ENABLED", "true").lower() in {"true", "1", "yes"},
        )
        if min(settings.token_ttl_seconds, settings.eval_token_ttl_seconds) <= 0:
            raise ValueError("Token lifetimes must be positive")
        return settings
