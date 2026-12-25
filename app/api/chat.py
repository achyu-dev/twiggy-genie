"""Endpoints for the chat with Genie."""

from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.api.deps import Address, Customer, RateLimitsDep, SessionDep
from app.genie import Genie
from app.schemas.chat import Event, HistoryEvent, NewMessage
from app.services import chat

router = APIRouter(prefix="/api/chat", tags=["Genie"])


async def as_server_sent_events(events: AsyncIterator[Event]) -> AsyncIterator[str]:
    """Write events in the format browsers and proxies know how to stream."""
    async for event in events:
        yield f"data: {event.model_dump_json()}\n\n"


@router.post("", response_class=StreamingResponse, responses={200: {"content": {"text/event-stream": {}}}})
async def send_message(
    body: NewMessage, request: Request, customer: Customer, limits: RateLimitsDep, address: Address
) -> StreamingResponse:
    """Tell Genie something, and stream the answer.

    Each line that starts with `data:` holds one JSON event. Its `type` is `text`, `tool_call`, `tool_result`,
    `error` or `done`, which is always the last.
    """
    limits.chat.count(str(customer.id))
    limits.chat_address.count(address)
    genie: Genie = request.app.state.genie
    return StreamingResponse(
        as_server_sent_events(genie.reply(customer.id, body.text)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},  # so that proxies do not hold it back
    )


@router.get("")
def read_conversation(customer: Customer, session: SessionDep) -> list[HistoryEvent]:
    """Show your conversation with Genie, as the same events that were streamed."""
    return chat.describe(chat.load(session, customer.id))


@router.delete("", status_code=204)
def start_over(request: Request, customer: Customer, session: SessionDep) -> None:
    """Forget the conversation. Your cart and orders stay."""
    genie: Genie = request.app.state.genie
    genie.refuse_if_busy(customer.id)
    chat.clear(session, customer.id)
