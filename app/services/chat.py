"""Remembering each user's conversation with Genie, in the format the language model reads."""

import json
from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from app.models import ChatMessage
from app.schemas.chat import GenieText, HistoryEvent, ToolCall, ToolResult, UserText

if TYPE_CHECKING:
    import uuid
    from collections.abc import Iterable, Sequence

    from sqlalchemy.orm import Session

    from app.llm import Message

MESSAGES_REMEMBERED = 100


def load(session: Session, user_id: uuid.UUID) -> list[Message]:
    """Read the latest messages, oldest first. They start with one from the user, as models require."""
    latest = session.scalars(
        select(ChatMessage.content)
        .where(ChatMessage.user_id == user_id)
        .order_by(ChatMessage.id.desc())
        .limit(MESSAGES_REMEMBERED)
    ).all()
    messages = list(reversed(latest))
    while messages and messages[0]["role"] != "user":
        del messages[0]
    return messages


def save(session: Session, user_id: uuid.UUID, messages: Iterable[Message]) -> None:
    """Add messages to the conversation."""
    for message in messages:
        session.add(ChatMessage(user_id=user_id, content=message))
        session.flush()  # one at a time, so their ids keep this order


def clear(session: Session, user_id: uuid.UUID) -> None:
    """Forget the conversation."""
    session.execute(delete(ChatMessage).where(ChatMessage.user_id == user_id))


def describe(messages: Sequence[Message]) -> list[HistoryEvent]:
    """Turn stored messages into the events that the web app shows."""
    events: list[HistoryEvent] = []
    for message in messages:
        if message["role"] == "tool":
            result = json.loads(message["content"])
            events.append(ToolResult(id=message["tool_call_id"], ok="error" not in result, result=result))
            continue
        if message["content"]:
            text = message["content"]
            events.append(UserText(text=text) if message["role"] == "user" else GenieText(text=text))
        events.extend(describe_call(call) for call in message.get("tool_calls", []))
    return events


def describe_call(call: Message) -> ToolCall:
    """Describe a tool call the way the web app shows it."""
    function = call["function"]
    return ToolCall(id=call["id"], name=function["name"], arguments=json.loads(function["arguments"]))
