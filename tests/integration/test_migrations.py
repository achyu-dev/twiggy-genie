from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, inspect, text

from app.database import Base
from scripts.prepare import prepare
from scripts.seed import seed


def test_migrations_create_exactly_the_tables_in_the_code(engine: Engine, alembic_config: Config) -> None:
    assert set(inspect(engine).get_table_names()) == {*Base.metadata.tables, "alembic_version"}
    command.check(alembic_config)  # raises if a model change has no migration


def test_check_constraints_match_the_code(connection: Connection) -> None:
    # Alembic does not compare these, so a new allergen or status without a migration could go unnoticed
    def constraints() -> dict[str, dict[str | None, str]]:
        inspector = inspect(connection)
        return {
            table: {check["name"]: check["sqltext"] for check in inspector.get_check_constraints(table)}
            for table in Base.metadata.tables
        }

    migrated = constraints()
    connection.execute(text("CREATE SCHEMA from_code"))
    connection.execute(text("SET LOCAL search_path TO from_code"))
    connection.dialect.default_schema_name = "from_code"
    try:
        Base.metadata.create_all(connection)
        assert constraints() == migrated
    finally:
        connection.dialect.default_schema_name = "public"
    assert sum(len(checks) for checks in migrated.values()) > 20


def test_migrations_can_be_undone_and_reapplied(engine: Engine, alembic_config: Config) -> None:
    command.downgrade(alembic_config, "base")
    assert inspect(engine).get_table_names() == ["alembic_version"]

    command.upgrade(alembic_config, "head")
    assert "orders" in inspect(engine).get_table_names()
    with engine.begin() as connection:
        seed(connection)  # for the tests that follow


def test_prepare_fills_an_empty_database_and_can_run_again(
    engine: Engine, alembic_config: Config, database_url: str
) -> None:
    command.downgrade(alembic_config, "base")
    for _ in range(2):
        assert prepare(database_url) == "The database is ready, with 120 restaurants and 3000 dishes."
    command.check(alembic_config)


def test_prepare_leaves_a_newer_database_alone(engine: Engine, database_url: str) -> None:
    with engine.begin() as connection:
        current = connection.scalar(text("SELECT version_num FROM alembic_version"))
        connection.execute(text("UPDATE alembic_version SET version_num = '9999'"))
    try:
        assert "newer than this code (9999)" in prepare(database_url)
    finally:
        with engine.begin() as connection:
            connection.execute(text("UPDATE alembic_version SET version_num = :current"), {"current": current})
