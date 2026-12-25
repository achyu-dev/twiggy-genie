"""What the endpoints share: a database session, the logged-in user and the rate limits."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Cookie, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.enums import TokenKind
from app.models import User
from app.rate_limits import RateLimits
from app.services import accounts

SESSION_COOKIE = "twiggy_session"


def get_session(request: Request) -> Iterator[Session]:
    """Give the endpoint one transaction: saved if it returns, undone if it raises."""
    with request.app.state.new_session.begin() as session:
        yield session


# "function" saves before the response is sent, so a client is never told about a change that then fails
SessionDep = Annotated[Session, Depends(get_session, scope="function")]
SessionCookie = Annotated[str | None, Cookie(alias=SESSION_COOKIE, include_in_schema=False)]


def get_rate_limits(request: Request) -> RateLimits:
    """Give the endpoint the counts that all requests share."""
    limits: RateLimits = request.app.state.rate_limits
    return limits


RateLimitsDep = Annotated[RateLimits, Depends(get_rate_limits)]


def get_address(request: Request) -> str:
    """Tell visitors apart by their IP address. Behind a proxy, the connection itself comes from the proxy."""
    header = request.app.state.settings.client_ip_header
    if header and (address := request.headers.get(header)):
        return str(address)
    return request.client.host if request.client else "unknown"


Address = Annotated[str, Depends(get_address)]


def get_current_user(session: SessionDep, cookie: SessionCookie = None) -> User:
    """Identify the logged-in user from their session cookie."""
    return accounts.authenticate(session, cookie, TokenKind.SESSION)


CurrentUser = Annotated[User, Depends(get_current_user, scope="function")]


mcp_token = HTTPBearer(auto_error=False, description="An MCP token. Not needed when you are logged in.")


def get_customer(
    session: SessionDep,
    limits: RateLimitsDep,
    bearer: Annotated[HTTPAuthorizationCredentials | None, Depends(mcp_token)],
    cookie: SessionCookie = None,
) -> User:
    """Identify the user from an MCP token or a login.

    Only for endpoints that do what the MCP tools do. Account settings need a login: see CurrentUser.
    """
    if bearer:
        user = accounts.authenticate(session, bearer.credentials, TokenKind.MCP)
    else:
        user = accounts.authenticate(session, cookie, TokenKind.SESSION)
    limits.customer.count(str(user.id))
    return user


Customer = Annotated[User, Depends(get_customer, scope="function")]
