"""What the endpoints share: a database session and the logged-in user."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Cookie, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.enums import TokenKind
from app.models import User
from app.services import accounts

SESSION_COOKIE = "twiggy_session"


def get_session(request: Request) -> Iterator[Session]:
    """Give the endpoint one transaction: saved if it returns, undone if it raises."""
    with request.app.state.new_session.begin() as session:
        yield session


# "function" saves before the response is sent, so a client is never told about a change that then fails
SessionDep = Annotated[Session, Depends(get_session, scope="function")]
SessionCookie = Annotated[str | None, Cookie(alias=SESSION_COOKIE, include_in_schema=False)]


def get_current_user(session: SessionDep, cookie: SessionCookie = None) -> User:
    """Identify the logged-in user from their session cookie."""
    return accounts.authenticate(session, cookie, TokenKind.SESSION)


CurrentUser = Annotated[User, Depends(get_current_user, scope="function")]


mcp_token = HTTPBearer(auto_error=False, description="An MCP token. Not needed when you are logged in.")


def get_customer(
    session: SessionDep,
    bearer: Annotated[HTTPAuthorizationCredentials | None, Depends(mcp_token)],
    cookie: SessionCookie = None,
) -> User:
    """Identify the user from an MCP token or a login.

    Only for endpoints that do what the MCP tools do. Account settings need a login: see CurrentUser.
    """
    if bearer:
        return accounts.authenticate(session, bearer.credentials, TokenKind.MCP)
    return accounts.authenticate(session, cookie, TokenKind.SESSION)


Customer = Annotated[User, Depends(get_customer, scope="function")]
