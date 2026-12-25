"""Bring the database up to date before the service starts: `python -m scripts.prepare`.

The container runs this every time it starts, because free hosting plans have no separate release step.
"""

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine

from app.config import PROJECT_ROOT, Settings
from scripts.seed import seed


def prepare(database_url: str) -> str:
    """Create or update the tables and load the dataset.

    After a rollback, older code meets a database that newer code has already changed. It cannot undo
    that, so it leaves the database alone. Migrations must therefore keep working with the previous release.

    Returns:
        What was done, for the log.
    """
    config = Config(toml_file=PROJECT_ROOT / "pyproject.toml")
    config.attributes["database_url"] = database_url
    known = {revision.revision for revision in ScriptDirectory.from_config(config).walk_revisions()}

    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            current = set(MigrationContext.configure(connection).get_current_heads())
        if not current <= known:
            return f"The database is newer than this code ({', '.join(sorted(current))}), so it was left as it is."
        command.upgrade(config, "head")
        with engine.begin() as connection:
            counts = seed(connection)
    finally:
        engine.dispose()
    return f"The database is ready, with {counts['restaurants']} restaurants and {counts['dishes']} dishes."


if __name__ == "__main__":
    print(prepare(Settings().database_url))
