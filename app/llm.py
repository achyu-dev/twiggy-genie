"""Talking to a language model, through the chat API that Gemini, Groq, OpenRouter and others all offer."""

import asyncio
import json
import logging
import re
import time
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

import httpx2

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Sequence

type Message = dict[str, Any]

logger = logging.getLogger(__name__)

RETRY_DELAYS = (1.0, 4.0)  # seconds
LONGEST_PAUSE = 20  # seconds to wait for a limit to pass, while the user watches


class LlmError(Exception):
    """The model could not give a usable answer."""


class LlmLimitError(LlmError):
    """The provider allows no more requests for now."""

    def __init__(self, seconds: float) -> None:
        """Remember how many seconds to wait before asking again."""
        super().__init__(f"No more requests allowed for {seconds:.0f} seconds.")
        self.seconds = seconds


@dataclass(frozen=True)
class Completion:
    """One finished answer: text, tool calls or both."""

    message: Message
    input_tokens: int = 0
    output_tokens: int = 0


class Llm(Protocol):
    """What Genie needs from a model."""

    def stream(self, messages: Sequence[Message], tools: Sequence[Message]) -> AsyncIterator[str | Completion]:
        """Answer a conversation: pieces of text as they are written, then the whole answer."""
        ...


class AnswerBuilder:
    """Puts an answer together from the pieces it is streamed in."""

    def __init__(self) -> None:
        """Start empty."""
        self._text = ""
        self._calls: list[Message] = []
        self._call_at: dict[int, Message] = {}
        self._usage: dict[str, Any] = {}

    def add(self, chunk: dict[str, Any]) -> str:
        """Add one piece, and return the text in it."""
        self._usage = chunk.get("usage") or self._usage
        choices = chunk.get("choices") or [{}]
        delta = choices[0].get("delta") or {}
        for piece in delta.get("tool_calls") or []:
            self._add_call(piece)
        text = delta.get("content") or ""
        self._text += text
        return text

    def _add_call(self, piece: dict[str, Any]) -> None:
        index = piece.get("index") or 0
        call = self._call_at.get(index)
        # Some providers give every call the same index, so a new id also starts a new call
        if call is None or (piece.get("id") and piece["id"] != call["id"]):
            call = {
                "id": piece.get("id") or f"call_{uuid.uuid4().hex}",
                "type": "function",
                "function": {"name": "", "arguments": ""},
            }
            self._call_at[index] = call
            self._calls.append(call)
        function = piece.get("function") or {}
        call["function"]["name"] += function.get("name") or ""
        call["function"]["arguments"] += function.get("arguments") or ""
        # Gemini attaches a signature that it must get back unchanged with the call
        call.update({key: value for key, value in piece.items() if key not in {"index", "id", "type", "function"}})

    def finish(self) -> Completion:
        """Return the whole answer.

        Raises:
            LlmError: The answer is empty, or a tool call's arguments are not valid JSON.
        """
        for call in self._calls:
            call["function"]["arguments"] = call["function"]["arguments"] or "{}"
            try:
                valid = isinstance(json.loads(call["function"]["arguments"]), dict)
            except ValueError:
                valid = False
            if not valid:
                raise LlmError(f"The model called {call['function']['name']} with malformed arguments.")
        if not self._calls and not self._text.strip():
            raise LlmError("The model gave an empty answer.")
        message: Message = {"role": "assistant", "content": self._text or None}
        if self._calls:
            message["tool_calls"] = self._calls
        read = self._usage.get("prompt_tokens") or 0
        # Gemini leaves thinking out of completion_tokens, although it is charged as output. The total includes it
        thought_and_written = (self._usage.get("total_tokens") or 0) - read
        return Completion(message, read, max(thought_and_written, self._usage.get("completion_tokens") or 0))


def seconds_to_wait(response: httpx2.Response) -> float:
    """Read how long a refusal for too many requests lasts. Gemini says so in the body, and others in a header."""
    in_body = re.search(r'"retryDelay":\s*"([\d.]+)s"', response.text)
    said = in_body[1] if in_body else response.headers.get("retry-after", "")
    try:
        return float(said)
    except ValueError:
        return 60


class ChatCompletionsLlm:
    """Models behind an OpenAI-compatible /chat/completions endpoint. If one cannot answer, the next one does."""

    def __init__(self, http: httpx2.AsyncClient, models: Sequence[str], reasoning_effort: str) -> None:
        """Set up the models.

        Args:
            http: Client with the provider's address and the API key.
            models: The provider's names for the models, in the order to try them.
            reasoning_effort: How much a model thinks before it answers. More is slower.
        """
        self._http = http
        self._usable_from = dict.fromkeys(models, 0.0)
        self._reasoning_effort = reasoning_effort

    async def stream(self, messages: Sequence[Message], tools: Sequence[Message]) -> AsyncIterator[str | Completion]:
        """Answer a conversation. A failure is retried, unless part of the answer was already passed on.

        Raises:
            LlmLimitError: Every model has reached a limit that lasts too long to wait for.
            LlmError: No model could be reached, or gave a usable answer.
        """
        for delay in (*RETRY_DELAYS, None):
            for model, usable_from in self._usable_from.items():
                if usable_from > time.monotonic():
                    continue  # asking anyway would count towards the limit
                started = False
                try:
                    async for part in self._attempt(model, messages, tools):
                        started = True
                        yield part
                    return
                except LlmError as error:
                    logger.warning("%s failed: %s", model, error)
                    if started:
                        raise
                    if isinstance(error, LlmLimitError):
                        self._usable_from[model] = time.monotonic() + error.seconds
            limited_for = min(self._usable_from.values()) - time.monotonic()
            if limited_for > LONGEST_PAUSE or (delay is None and limited_for > 0):
                raise LlmLimitError(limited_for)
            if delay is None:
                raise LlmError("Every model failed.")
            await asyncio.sleep(max(delay, limited_for))

    async def _attempt(
        self, model: str, messages: Sequence[Message], tools: Sequence[Message]
    ) -> AsyncIterator[str | Completion]:
        body = {
            "model": model,
            "messages": messages,
            "tools": tools,
            "reasoning_effort": self._reasoning_effort,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        answer = AnswerBuilder()
        try:
            async with self._http.stream("POST", "chat/completions", json=body) as response:
                if response.status_code != 200:
                    await response.aread()
                    if response.status_code == 429:
                        raise LlmLimitError(seconds_to_wait(response))
                    raise LlmError(f"status {response.status_code}: {response.text[:500]}")
                async for line in response.aiter_lines():
                    data = line.removeprefix("data:").strip()
                    if line.startswith("data:") and data != "[DONE]" and (text := answer.add(json.loads(data))):
                        yield text
        except httpx2.HTTPError as error:
            raise LlmError(f"{type(error).__name__}: {error}") from error
        except ValueError as error:
            raise LlmError("The model's answer is not valid JSON.") from error
        yield answer.finish()
