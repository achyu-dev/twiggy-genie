"""Sending events to a browser as they happen."""

from collections.abc import AsyncIterator
from typing import Any

from fastapi.responses import StreamingResponse

# Describes a streaming endpoint in /docs
STREAM: dict[int | str, dict[str, Any]] = {200: {"content": {"text/event-stream": {}}}}


async def _as_events(items: AsyncIterator[str | None]) -> AsyncIterator[str]:
    async for item in items:
        # A line that starts with a colon is ignored by browsers, and only keeps the connection open
        yield ": still here\n\n" if item is None else f"data: {item}\n\n"


def stream(items: AsyncIterator[str | None]) -> StreamingResponse:
    """Stream JSON texts as server-sent events. None sends a sign of life."""
    return StreamingResponse(
        _as_events(items),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},  # so that proxies do not hold it back
    )
