import os
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent
_DEFAULT_DB = "/tmp/twiggy.db" if os.environ.get("VERCEL") else (ROOT_DIR / "twiggy.db").as_posix()


def _normalize_db_url(raw: str) -> str:
    if not raw:
        return raw
    if raw.startswith("postgres://"):
        raw = "postgresql+asyncpg://" + raw[len("postgres://") :]
    elif raw.startswith("postgresql://") and "+asyncpg" not in raw:
        raw = "postgresql+asyncpg://" + raw[len("postgresql://") :]
    if raw.startswith("postgresql+asyncpg://"):
        parts = urlsplit(raw)
        q = [(k, v) for k, v in parse_qsl(parts.query) if k not in {"channel_binding", "sslmode"}]
        if any(k == "sslmode" for k, _ in parse_qsl(parts.query)):
            q.append(("ssl", "require"))
        raw = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(q), parts.fragment))
    return raw


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    SECRET_KEY: str = "twiggy-genie-dev-secret-change-in-prod"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7

    DATABASE_URL: str = f"sqlite+aiosqlite:///{_DEFAULT_DB}"
    POSTGRES_URL: str = ""
    STORAGE_DATABASE_URL: str = ""
    STORAGE_POSTGRES_URL: str = ""
    ORDER_STAGE_SECONDS: int = 6
    CONFIRMATION_TTL_SECONDS: int = 300
    HIGH_VALUE_THRESHOLD_INR: int = 2000

    GEMINI_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    GROQ_API_KEY: str = ""
    LLM_PROVIDER: str = "auto"
    LLM_MODEL: str = ""


settings = Settings()
_pg = settings.POSTGRES_URL or settings.STORAGE_DATABASE_URL or settings.STORAGE_POSTGRES_URL
if _pg and settings.DATABASE_URL.startswith("sqlite"):
    settings.DATABASE_URL = _normalize_db_url(_pg)
else:
    settings.DATABASE_URL = _normalize_db_url(settings.DATABASE_URL)
