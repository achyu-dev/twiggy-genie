"""Password hashing and token creation."""

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

# OWASP's recommended Argon2id settings. The library's defaults use over three times the memory for
# each login, which a small server cannot spare when several people log in at once.
_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)

# Checked when there is no account, so that a login takes as long as it would for a real one
_NO_ACCOUNT_HASH = _hasher.hash(secrets.token_urlsafe())


def hash_password(password: str) -> str:
    """Hash a password for storage."""
    return _hasher.hash(password)


def password_matches(password: str, stored_hash: str | None) -> bool:
    """Check a password. Pass None as the hash when there is no such account."""
    try:
        _hasher.verify(stored_hash or _NO_ACCOUNT_HASH, password)
    except VerifyMismatchError:
        return False
    return stored_hash is not None


def new_token() -> str:
    """Create a random token. The prefix lets people and secret scanners recognise it."""
    return f"twiggy_{secrets.token_urlsafe(32)}"


def hash_token(token: str) -> str:
    """Hash a token for storage. A fast hash is safe here, because tokens are too random to guess."""
    return hashlib.sha256(token.encode()).hexdigest()
