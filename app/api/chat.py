"""Endpoints for the chat with Genie."""

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.api.deps import Address, Customer, RateLimitsDep, SessionDep
from app.api.streaming import STREAM, stream
from app.genie import Genie
from app.schemas.chat import HistoryEvent, NewMessage
from app.services import chat

router = APIRouter(prefix="/api/chat", tags=["Genie"])


@router.post("", response_class=StreamingResponse, responses=STREAM)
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
    events = genie.reply(customer.id, body.text)
    return stream(event.model_dump_json() async for event in events)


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
