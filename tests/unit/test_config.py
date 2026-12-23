import pytest

from app.config import Settings


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+psycopg"])
def test_database_url_always_uses_psycopg(scheme: str) -> None:
    url = Settings(database_url=f"{scheme}://user:p%40ss@host/db?sslmode=require").database_url

    assert url == "postgresql+psycopg://user:p%40ss@host/db?sslmode=require"
