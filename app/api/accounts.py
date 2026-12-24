"""Endpoints for accounts, profiles and MCP tokens."""

import uuid

from fastapi import APIRouter, Request, Response

from app.api.deps import SESSION_COOKIE, Address, CurrentUser, RateLimitsDep, SessionCookie, SessionDep
from app.enums import TokenKind
from app.models import User
from app.schemas.accounts import (
    Account,
    CreatedToken,
    EvalToken,
    FoodRules,
    LogIn,
    NewToken,
    ProfileInput,
    SignUp,
    TokenInfo,
)
from app.services import accounts

router = APIRouter(prefix="/api")


def start_session(request: Request, response: Response, session: SessionDep, user: User) -> None:
    """Log a user in by giving their browser a session cookie that page scripts cannot read."""
    _, value = accounts.issue_token(session, user, TokenKind.SESSION, lifetime=accounts.SESSION_LIFETIME)
    response.set_cookie(
        SESSION_COOKIE,
        value,
        max_age=int(accounts.SESSION_LIFETIME.total_seconds()),
        httponly=True,
        secure=request.app.state.settings.cookie_secure,
        samesite="lax",  # not sent when another site posts to us
    )


@router.post("/auth/signup", status_code=201, tags=["account"])
def sign_up(
    body: SignUp, request: Request, response: Response, session: SessionDep, limits: RateLimitsDep, address: Address
) -> Account:
    """Create an account and log in."""
    limits.new_users.count(address)
    user = accounts.sign_up(session, body.email, body.password, body.profile)
    start_session(request, response, session, user)
    return Account.model_validate(user)


@router.post("/auth/login", tags=["account"])
def log_in(
    body: LogIn, request: Request, response: Response, session: SessionDep, limits: RateLimitsDep, address: Address
) -> Account:
    """Log in."""
    limits.login_address.count(address)
    limits.login.count(f"{address} {body.email}")
    user = accounts.log_in(session, body.email, body.password)
    start_session(request, response, session, user)
    return Account.model_validate(user)


@router.post("/auth/logout", status_code=204, tags=["account"])
def log_out(response: Response, session: SessionDep, cookie: SessionCookie = None) -> None:
    """Log out of this browser."""
    if cookie:
        accounts.log_out(session, cookie)
    response.delete_cookie(SESSION_COOKIE)


@router.get("/me", tags=["account"])
def read_account(user: CurrentUser) -> Account:
    """Show the logged-in user and their profile."""
    return Account.model_validate(user)


@router.put("/me/profile", tags=["account"])
def replace_profile(body: ProfileInput, user: CurrentUser, session: SessionDep) -> Account:
    """Replace the whole profile."""
    accounts.update_profile(session, user, body)
    return Account.model_validate(user)


@router.get("/tokens", tags=["MCP tokens"])
def list_tokens(user: CurrentUser, session: SessionDep) -> list[TokenInfo]:
    """List your MCP tokens."""
    return [TokenInfo.model_validate(token) for token in accounts.list_mcp_tokens(session, user)]


@router.post("/tokens", status_code=201, tags=["MCP tokens"])
def create_token(body: NewToken, user: CurrentUser, session: SessionDep) -> CreatedToken:
    """Create an MCP token. Copy it now: it is not shown again."""
    token, value = accounts.issue_token(session, user, TokenKind.MCP, name=body.name)
    return CreatedToken(id=token.id, name=token.name, created_at=token.created_at, token=value)


@router.delete("/tokens/{token_id}", status_code=204, tags=["MCP tokens"])
def revoke_token(token_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    """Revoke one of your MCP tokens."""
    accounts.revoke_mcp_token(session, user, token_id)


@router.post("/eval/token", tags=["evaluation"])
def create_eval_token(body: FoodRules, session: SessionDep, limits: RateLimitsDep, address: Address) -> EvalToken:
    """Create a fresh test user with this profile, and return an MCP token for them."""
    limits.new_users.count(address)
    user = accounts.create_eval_user(session, body)
    _, value = accounts.issue_token(
        session, user, TokenKind.MCP, name="Evaluation", lifetime=accounts.EVAL_TOKEN_LIFETIME
    )
    return EvalToken(token=value)
