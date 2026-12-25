"""Tells open pages about a user's orders the moment they change, whoever changed them."""

import asyncio
from collections import defaultdict
from typing import TYPE_CHECKING

from sqlalchemy import event

from app.models import User
from app.services import orders

if TYPE_CHECKING:
    import uuid
    from collections.abc import AsyncIterator

    from sqlalchemy.orm import Session, sessionmaker

    from app.schemas.orders import OrderInfo

# Proxies close connections that stay silent for too long
SECONDS_BETWEEN_SIGNS_OF_LIFE = 25


class OrderFeed:
    """Lets each open page wait for changes, without asking the database again and again."""

    def __init__(self, new_session: sessionmaker[Session]) -> None:
        """Watch for orders changed through this session factory."""
        self._new_session = new_session
        self._watchers: defaultdict[uuid.UUID, set[asyncio.Event]] = defaultdict(set)
        self._loop: asyncio.AbstractEventLoop | None = None
        event.listen(new_session, "after_commit", self._after_commit)

    def _after_commit(self, session: Session) -> None:
        """Pass on changes once they are really saved. Runs in the thread that made them."""
        changed: set[uuid.UUID] = session.info.pop(orders.CHANGED_FOR, set())
        if changed and self._loop:
            self._loop.call_soon_threadsafe(self._wake, changed)

    def _wake(self, user_ids: set[uuid.UUID]) -> None:
        for user_id in user_ids & self._watchers.keys():
            for watcher in self._watchers[user_id]:
                watcher.set()

    def _read(self, user_id: uuid.UUID) -> list[OrderInfo]:
        with self._new_session.begin() as session:
            return orders.list_orders(session, session.get_one(User, user_id))

    async def watch(self, user_id: uuid.UUID) -> AsyncIterator[list[OrderInfo] | None]:
        """Give the user's latest orders now and after every change, and None as a sign of life in between."""
        self._loop = asyncio.get_running_loop()
        changed = asyncio.Event()
        self._watchers[user_id].add(changed)
        try:
            while True:
                changed.clear()
                yield await asyncio.to_thread(self._read, user_id)
                while not changed.is_set():
                    try:
                        await asyncio.wait_for(changed.wait(), SECONDS_BETWEEN_SIGNS_OF_LIFE)
                    except TimeoutError:
                        yield None
        finally:
            self._watchers[user_id].discard(changed)
            if not self._watchers[user_id]:
                del self._watchers[user_id]
