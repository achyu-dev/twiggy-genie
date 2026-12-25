"""Accounts, profiles, login sessions and MCP tokens."""

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError

from app.enums import TokenKind
from app.errors import AppError
from app.models import Profile, Token, User
from app.security import hash_password, hash_token, new_token, password_matches
from app.services.carts import void_confirmations

if TYPE_CHECKING:
    import uuid
    from collections.abc import Sequence

    from sqlalchemy.orm import Session

    from app.schemas.accounts import FoodRules, ProfileData

SESSION_LIFETIME = timedelta(days=30)
EVAL_TOKEN_LIFETIME = timedelta(days=7)


def sign_up(session: Session, email: str, password: str, profile: ProfileData) -> User:
    """Create an account.

    Raises:
        AppError: EMAIL_TAKEN if the email already has an account.
    """
    user = User(email=email, password_hash=hash_password(password), profile=Profile(**profile.model_dump()))
    try:
        # The unique constraint decides, so two sign-ups at the same moment cannot both succeed
        with session.begin_nested():
            session.add(user)
    except IntegrityError as error:
        if "uq_users_email" not in str(error.orig):
            raise
        raise AppError("EMAIL_TAKEN", "An account with this email already exists.", 409) from error
    return user


def create_eval_user(session: Session, rules: FoodRules) -> User:
    """Create a user for automated tests. Without an email or password, nobody can log in as them."""
    user = User(profile=Profile(**rules.model_dump()))
    session.add(user)
    session.flush()
    return user


def log_in(session: Session, email: str, password: str) -> User:
    """Find the user with this email and password.

    Raises:
        AppError: INVALID_LOGIN, without saying which of the two was wrong.
    """
    user = session.scalar(select(User).where(User.email == email))
    if not password_matches(password, user.password_hash if user else None) or user is None:
        raise AppError("INVALID_LOGIN", "The email or password is wrong.", 401)
    return user


def update_profile(session: Session, user: User, profile: ProfileData) -> None:
    """Replace every field of a user's profile. Earlier previews stop working, as they showed the old address."""
    void_confirmations(session, user)
    for field, value in profile.model_dump().items():
        setattr(user.profile, field, value)


def issue_token(
    session: Session, user: User, kind: TokenKind, *, name: str | None = None, lifetime: timedelta | None = None
) -> tuple[Token, str]:
    """Create a token for a user.

    Returns:
        The stored row, and the token itself. Only its hash is kept, so this is the one chance to read it.
    """
    value = new_token()
    expires_at = datetime.now(UTC) + lifetime if lifetime else None
    token = Token(user_id=user.id, kind=kind, name=name, token_hash=hash_token(value), expires_at=expires_at)
    session.add(token)
    session.flush()
    return token, value


def authenticate(session: Session, value: str | None, kind: TokenKind) -> User:
    """Find who a token belongs to.

    Args:
        session: Database session.
        value: The token as the client sent it, or None if it sent nothing.
        kind: The kind this endpoint accepts. An MCP token must not work as a login: an assistant
            holding one could otherwise edit the diet and allergens that are meant to limit it.

    Raises:
        AppError: NOT_AUTHENTICATED if the token is missing, unknown, expired, revoked or of another kind.
    """
    user = None
    if value:
        user = session.scalar(
            select(User)
            .join(Token, Token.user_id == User.id)
            .where(
                Token.token_hash == hash_token(value),
                Token.kind == kind,
                Token.revoked_at.is_(None),
                or_(Token.expires_at.is_(None), Token.expires_at > datetime.now(UTC)),
            )
        )
    if user is None:
        raise AppError("NOT_AUTHENTICATED", "Log in first, or check that your token is still valid.", 401)
    return user


def log_out(session: Session, value: str) -> None:
    """End a login session. Does nothing if it has already ended."""
    session.execute(
        update(Token)
        .where(Token.token_hash == hash_token(value), Token.kind == TokenKind.SESSION, Token.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


def list_mcp_tokens(session: Session, user: User) -> Sequence[Token]:
    """List a user's working MCP tokens, newest first."""
    return session.scalars(
        select(Token)
        .where(
            Token.user_id == user.id,
            Token.kind == TokenKind.MCP,
            Token.revoked_at.is_(None),
            or_(Token.expires_at.is_(None), Token.expires_at > datetime.now(UTC)),
        )
        .order_by(Token.created_at.desc(), Token.id)
    ).all()


def revoke_mcp_token(session: Session, user: User, token_id: uuid.UUID) -> None:
    """Stop one of the user's own MCP tokens from working.

    Raises:
        AppError: TOKEN_NOT_FOUND, also when the token belongs to someone else.
    """
    revoked = session.scalar(
        update(Token)
        .where(Token.id == token_id, Token.user_id == user.id, Token.kind == TokenKind.MCP, Token.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
        .returning(Token.id)
    )
    if revoked is None:
        raise AppError("TOKEN_NOT_FOUND", "You have no such token.", 404)
