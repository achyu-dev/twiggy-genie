"""A real, freshly migrated database for the tests that ask for one. Each test's changes are rolled back."""

import os
from collections.abc import Callable, Iterator

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, create_engine, make_url, text
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.config import PROJECT_ROOT, Settings
from app.main import create_app


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "postgresql://twiggy:twiggy@localhost:5432/twiggy_test")
    url = Settings(database_url=url).database_url
    name = make_url(url).database or ""
    if not name.endswith("_test"):
        pytest.exit(f"These tests erase their database, so its name must end in _test, not {name!r}.", returncode=1)
    return url


@pytest.fixture(scope="session")
def alembic_config(database_url: str) -> Config:
    config = Config(toml_file=PROJECT_ROOT / "pyproject.toml")
    config.attributes["database_url"] = database_url
    return config


@pytest.fixture(scope="session")
def engine(database_url: str, alembic_config: Config) -> Iterator[Engine]:
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    command.upgrade(alembic_config, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def connection(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as connection:
        # Begun here, so that sessions join this transaction instead of committing their own
        transaction = connection.begin()
        yield connection
        transaction.rollback()


@pytest.fixture
def session(connection: Connection) -> Iterator[Session]:
    # The session commits to savepoints, inside the outer transaction that is rolled back
    with Session(connection, join_transaction_mode="create_savepoint") as session:
        yield session


@pytest.fixture
def new_client(connection: Connection) -> Callable[[], TestClient]:
    """Make browsers that share one app but not their cookies."""
    app = create_app()

    def session_in_test_transaction() -> Iterator[Session]:
        with Session(connection, join_transaction_mode="create_savepoint") as session, session.begin():
            yield session

    app.dependency_overrides[get_session] = session_in_test_transaction
    # https, because the login cookie is only sent over secure connections
    return lambda: TestClient(app, base_url="https://testserver")


@pytest.fixture
def client(new_client: Callable[[], TestClient]) -> TestClient:
    return new_client()
