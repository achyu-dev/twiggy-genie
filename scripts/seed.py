"""Load the dataset into the database: `python -m scripts.seed`.

Safe to run again. Rows are matched by id and brought back to the dataset's values, and nothing else is touched.
"""

import json
from typing import TYPE_CHECKING, Any

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import insert

from app.config import PROJECT_ROOT, Settings
from app.models import Dish, Restaurant

if TYPE_CHECKING:
    from pathlib import Path

    from sqlalchemy import Connection

    from app.database import Base

DATA_DIR = PROJECT_ROOT / "data"


def upsert(connection: Connection, model: type[Base], rows: list[dict[str, Any]]) -> None:
    """Insert rows, or update the ones whose id already exists."""
    statement = insert(model)
    updates = {column: statement.excluded[column] for column in rows[0] if column != "id"}
    connection.execute(statement.on_conflict_do_update(index_elements=["id"], set_=updates), rows)


def seed(connection: Connection, data_dir: Path = DATA_DIR) -> dict[str, int]:
    """Load restaurants, then the dishes that refer to them.

    Args:
        connection: An open connection. The caller commits.
        data_dir: Folder with restaurants.json and dishes.json.

    Returns:
        How many rows of each kind were loaded.
    """
    counts = {}
    for model, name in ((Restaurant, "restaurants"), (Dish, "dishes")):
        rows = json.loads((data_dir / f"{name}.json").read_text(encoding="utf-8"))
        upsert(connection, model, rows)
        counts[name] = len(rows)
    return counts


def main() -> None:
    """Seed the database named in the settings, all or nothing."""
    engine = create_engine(Settings().database_url)
    with engine.begin() as connection:
        counts = seed(connection)
    engine.dispose()
    print(f"Loaded {counts['restaurants']} restaurants and {counts['dishes']} dishes.")


if __name__ == "__main__":
    main()
