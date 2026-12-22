"""The web service: one FastAPI app that serves the API and the built web app."""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import Settings


class Health(BaseModel):
    """What /health returns."""

    status: str


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the app.

    Args:
        settings: Settings to use. Read from the environment when omitted.

    Returns:
        The configured FastAPI app.
    """
    settings = settings or Settings()
    app = FastAPI(title="Twiggy Genie", description="Order food from any AI assistant, over MCP.")

    @app.get("/health", tags=["system"])
    def health() -> Health:
        """Say that the service is running."""
        return Health(status="ok")

    # Mounted last, so it only handles paths that no route above has claimed. It is missing in local
    # development, where Vite serves the web app instead.
    if settings.web_dist.is_dir():
        app.mount("/", StaticFiles(directory=settings.web_dist, html=True), name="web")

    return app


app = create_app()
