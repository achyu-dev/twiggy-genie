"""Settings, read from environment variables and an optional .env file."""

from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Everything about the service that can change between environments."""

    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    database_url: str = "postgresql://twiggy:twiggy@localhost:5432/twiggy"
    # Off only for local testing in Safari, which refuses secure cookies on http://localhost
    cookie_secure: bool = True
    # How many times faster than real life orders move on, so a delivery can be watched in minutes
    simulator_speed: float = Field(10, gt=0)
    web_dist: Path = PROJECT_ROOT / "frontend" / "dist"

    @field_validator("database_url")
    @classmethod
    def use_psycopg(cls, url: str) -> str:
        """Name the driver in the URL, so connection strings can be pasted exactly as Neon gives them."""
        scheme, separator, rest = url.partition("://")
        if scheme in {"postgres", "postgresql"}:
            scheme = "postgresql+psycopg"
        return f"{scheme}{separator}{rest}"
