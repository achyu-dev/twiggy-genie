"""The web service: one FastAPI app that serves the API and the built web app."""

import asyncio
from contextlib import asynccontextmanager, suppress
from typing import TYPE_CHECKING

import httpx2
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from starlette.routing import Route

from app.api import accounts, catalogue, chat, orders
from app.config import Settings
from app.errors import AppError
from app.genie import Genie
from app.llm import ChatCompletionsLlm
from app.mcp_server import create_mcp_app, create_mcp_server
from app.order_feed import OrderFeed
from app.rate_limits import RateLimits
from app.simulator import Simulator

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from app.llm import Llm


class Health(BaseModel):
    """What /health returns."""

    status: str


def error_response(code: str, message: str, status: int) -> JSONResponse:
    """Give the errors we raise one shape."""
    return JSONResponse({"error": {"code": code, "message": message}}, status)


def handle_app_error(_: Request, error: AppError) -> JSONResponse:
    """Report an error the service raised on purpose."""
    response = error_response(error.code, error.message, error.status)
    if error.retry_after is not None:
        response.headers["Retry-After"] = str(error.retry_after)
    return response


def handle_invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
    """Say which fields are wrong. FastAPI's own version repeats the input, which may include a password."""
    problems = []
    for problem in error.errors():
        if problem["type"] == "json_invalid":
            reason, position = problem["ctx"]["error"], problem["loc"][-1]
            message = f"The request is not valid JSON, near character {position}: {reason}. Look for an extra comma."
            return error_response("INVALID_JSON", message, 422)
        field = ".".join(str(part) for part in problem["loc"][1:]) or "request"
        problems.append(f"{field}: {problem['msg'].removeprefix('Value error, ')}")
    return error_response("INVALID_REQUEST", "; ".join(problems), 422)


def create_app(settings: Settings | None = None, llm: Llm | None = None) -> FastAPI:
    """Build the app.

    Args:
        settings: Settings to use. Read from the environment when omitted.
        llm: The language model behind Genie. Built from the settings when omitted.

    Returns:
        The configured FastAPI app.
    """
    settings = settings or Settings()
    # Connects on first use. The ping replaces connections the database closed while idle, as Neon does.
    new_session = sessionmaker(create_engine(settings.database_url, pool_pre_ping=True))
    simulator = Simulator(new_session, settings.simulator_speed)
    rate_limits = RateLimits()
    mcp_server = create_mcp_server(new_session, settings.simulator_speed, rate_limits.customer)
    mcp_app = create_mcp_app(mcp_server)
    llm_http = httpx2.AsyncClient(base_url=settings.llm_base_url, timeout=30)
    if llm is None and settings.llm_api_key:
        llm_http.headers["Authorization"] = f"Bearer {settings.llm_api_key.get_secret_value()}"
        llm = ChatCompletionsLlm(llm_http, settings.llm_models, settings.llm_reasoning_effort)
    genie = Genie(new_session, mcp_app, llm)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        """Run the order simulator, the MCP server and Genie for as long as the service runs."""
        task = asyncio.create_task(simulator.run())
        async with llm_http, mcp_server.session_manager.run():
            yield
            await genie.stop()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    app = FastAPI(title="Twiggy Genie", description="Order food from any AI assistant, over MCP.", lifespan=lifespan)
    app.state.settings = settings
    app.state.new_session = new_session
    app.state.rate_limits = rate_limits
    app.state.genie = genie
    app.state.order_feed = OrderFeed(new_session)

    app.exception_handler(AppError)(handle_app_error)
    app.exception_handler(RequestValidationError)(handle_invalid_request)
    app.include_router(accounts.router)
    app.include_router(catalogue.router)
    app.include_router(orders.router)
    app.include_router(chat.router)

    # A route and not a mount, which would answer /mcp with a redirect to /mcp/ that some clients refuse
    app.router.routes.append(Route("/mcp", mcp_app))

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
