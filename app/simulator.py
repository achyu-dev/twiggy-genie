"""Plays the restaurant and the rider: moves orders on as time passes."""

import asyncio
import logging
from typing import TYPE_CHECKING

from sqlalchemy import event

from app.services.orders import advance_due_orders

if TYPE_CHECKING:
    from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger(__name__)

SECONDS_BETWEEN_ROUNDS = 1
SECONDS_AFTER_ERROR = 10


class Simulator:
    """Checks for due orders every second while any are on their way, and sleeps when none are.

    Everything it needs is in the database, so after a restart it carries on where it left off. Sleeping
    lets a hosted database that charges for active time go to sleep too.
    """

    def __init__(self, new_session: sessionmaker[Session], speed: float) -> None:
        """Watch for orders placed through this session factory.

        Args:
            new_session: Creates database sessions.
            speed: How many times faster than real life orders move on.
        """
        self._new_session = new_session
        self._speed = speed
        self._order_placed = asyncio.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        event.listen(new_session, "after_commit", self._after_commit)

    def _after_commit(self, session: Session) -> None:
        """Wake up once a new order is really saved. Runs in the thread that placed it."""
        if session.info.pop("order_placed", False) and self._loop:
            self._loop.call_soon_threadsafe(self._order_placed.set)

    def _advance(self) -> bool:
        with self._new_session.begin() as session:
            return advance_due_orders(session, self._speed)

    async def run(self) -> None:
        """Keep going until cancelled."""
        self._loop = asyncio.get_running_loop()
        while True:
            self._order_placed.clear()
            try:
                orders_on_their_way = await asyncio.to_thread(self._advance)
            except Exception:
                # Such as the database being unreachable for a moment. Orders catch up afterwards.
                logger.exception("Could not move orders on; trying again in %s seconds", SECONDS_AFTER_ERROR)
                await asyncio.sleep(SECONDS_AFTER_ERROR)
                continue
            if orders_on_their_way:
                await asyncio.sleep(SECONDS_BETWEEN_ROUNDS)
            else:
                await self._order_placed.wait()
