"""Running the real service for an eval, on its own data and with a metered language model."""

import asyncio
import secrets
import time
from contextlib import asynccontextmanager, contextmanager
from typing import TYPE_CHECKING

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text

from app.config import PROJECT_ROOT, Settings
from app.llm import Completion
from app.main import create_app
from scripts.seed import seed

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator, Sequence

    from app.llm import Llm, Message


class MeteredLlm:
    """Passes everything on to a model, counts what is used, and keeps to a number of requests a minute."""

    def __init__(self, llm: Llm, per_minute: float) -> None:
        """Start with nothing used."""
        self._llm = llm
        self._gap = 60 / per_minute
        self._next_at = 0.0
        self.requests = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.seconds_held = 0.0  # spent keeping to the limit, which is not the service's own speed

    async def stream(self, messages: Sequence[Message], tools: Sequence[Message]) -> AsyncIterator[str | Completion]:
        """Answer a conversation, after waiting for its turn."""
        wait = max(0.0, self._next_at - time.monotonic())
        self._next_at = time.monotonic() + wait + self._gap
        self.seconds_held += wait
        await asyncio.sleep(wait)
        self.requests += 1
        async for part in self._llm.stream(messages, tools):
            if isinstance(part, Completion):
                self.input_tokens += part.input_tokens
                self.output_tokens += part.output_tokens
            yield part


@contextmanager
def temporary_data(database_url: str) -> Iterator[str]:
    """Load the dataset into a new schema, and remove it afterwards. Nothing else in the database is touched.

    Yields:
        The address of the database, set to use that schema.
    """
    schema = f"twiggy_eval_{secrets.token_hex(4)}"
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            connection.execute(text(f"CREATE SCHEMA {schema}"))
        address = make_url(database_url).update_query_dict({"options": f"-csearch_path={schema}"})
        config = Config(toml_file=PROJECT_ROOT / "pyproject.toml")
        config.attributes["database_url"] = address
        command.upgrade(config, "head")
        scoped = create_engine(address)
        with scoped.begin() as connection:
            seed(connection)
        scoped.dispose()
        yield address.render_as_string(hide_password=False)
    finally:
        with engine.begin() as connection:
            connection.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        engine.dispose()


@asynccontextmanager
async def running_service(settings: Settings, llm: Llm) -> AsyncIterator[str]:
    """Serve the app on a free port, and yield its address."""
    app = create_app(settings, llm)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    task = asyncio.create_task(server.serve())
    try:
        while not server.started:
            if task.done():
                raise RuntimeError("The service did not start.")
            await asyncio.sleep(0.02)
        yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    finally:
        server.should_exit = True
        await task
