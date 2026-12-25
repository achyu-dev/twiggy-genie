"""Limits on how often one visitor or user can do something, to stop password guessing and runaway assistants.

Counts are kept in memory, because the service runs as a single process. A restart clears them.
"""

import math
import time
from threading import Lock
from typing import TYPE_CHECKING

from app.errors import AppError

if TYPE_CHECKING:
    from collections.abc import Callable


class RateLimit:
    """Allows each key a number of tries in every period.

    Periods start at the same moment for all keys, so forgetting old counts is just emptying one dictionary.
    """

    def __init__(self, tries: int, seconds: int, clock: Callable[[], float] = time.monotonic) -> None:
        """Set the limit.

        Args:
            tries: How many are allowed per key in one period.
            seconds: Length of a period.
            clock: Returns the current time in seconds.
        """
        self._tries = tries
        self._seconds = seconds
        self._clock = clock
        self._period = -1
        self._counts: dict[str, int] = {}
        self._lock = Lock()  # requests run in several threads

    def count(self, key: str) -> None:
        """Count one try.

        Raises:
            AppError: TOO_MANY_REQUESTS if the key has used up its tries.
        """
        with self._lock:
            now = self._clock()
            period = int(now // self._seconds)
            if period != self._period:
                self._period = period
                self._counts.clear()
            used = self._counts.get(key, 0)
            if used >= self._tries:
                wait = math.ceil((period + 1) * self._seconds - now)
                raise AppError(
                    "TOO_MANY_REQUESTS", f"Too many requests. Try again in {wait} seconds.", 429, retry_after=wait
                )
            self._counts[key] = used + 1


class RateLimits:
    """Every limit in the service."""

    def __init__(self) -> None:
        """Start with nothing counted."""
        # For one account from one address, so that nobody can lock the real owner out from elsewhere
        self.login = RateLimit(tries=10, seconds=300)
        # For one address over all accounts. Checking a password is slow on purpose, so this also protects the CPU
        self.login_address = RateLimit(tries=50, seconds=300)
        # Sign-ups and test tokens, for one address
        self.new_users = RateLimit(tries=60, seconds=60)
        # Search, cart and order requests, for one user, from the web and from assistants together
        self.customer = RateLimit(tries=300, seconds=60)
        # Messages to Genie, for one user and for one address. Each uses up some of the language model's quota
        self.chat = RateLimit(tries=15, seconds=60)
        self.chat_address = RateLimit(tries=30, seconds=60)
