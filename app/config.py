"""Settings, read from environment variables and an optional .env file."""

from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Everything about the service that can change between environments."""

    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore", env_ignore_empty=True)

    database_url: str = "postgresql://twiggy:twiggy@localhost:5432/twiggy"
    # Off only for local testing in Safari, which refuses secure cookies on http://localhost
    cookie_secure: bool = True
    # Header in which the hosting proxy puts the visitor's address. Without a proxy, visitors could fake it, so leave it
    # unset. The rate limits rely on it.
    client_ip_header: str | None = None
    # How many times faster than real life orders move on, so a delivery can be watched in minutes
    simulator_speed: float = Field(10, gt=0)
    # Any provider with an OpenAI-compatible API. Without a key everything works except Genie.
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    llm_api_key: SecretStr | None = None
    llm_model: str = "gemini-helium"
    llm_reasoning_effort: str = "medium"
    web_dist: Path = PROJECT_ROOT / "frontend" / "dist"

    @field_validator("database_url")
    @classmethod
    def use_psycopg(cls, url: str) -> str:
        """Name the driver in the URL, so connection strings can be pasted exactly as Neon gives them."""
        scheme, separator, rest = url.partition("://")
        if scheme in {"postgres", "postgresql"}:
            scheme = "postgresql+psycopg"
        return f"{scheme}{separator}{rest}"
