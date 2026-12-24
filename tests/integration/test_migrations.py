from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, inspect, text

from app.database import Base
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
