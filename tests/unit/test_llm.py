"""The language model adapter, against recorded styles of provider answers."""

import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from app import llm
from app.llm import ChatCompletionsLlm, Completion, LlmError, LlmLimitError

pytestmark = pytest.mark.anyio

HELLO = {"choices": [{"delta": {"content": "Hello"}}]}

type Answer = Callable[[httpx2.Request], httpx2.Response]


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "RETRY_DELAYS", (0, 0))


def sse(*chunks: dict[str, Any] | str) -> httpx2.Response:
    lines = [chunk if isinstance(chunk, str) else json.dumps(chunk) for chunk in chunks]
    return httpx2.Response(200, text="".join(f"data: {line}\n\n" for line in lines))


def calls(*pieces: dict[str, Any]) -> dict[str, Any]:
    return {"choices": [{"delta": {"tool_calls": list(pieces)}}]}


def new_llm(answer: Answer, *models: str) -> ChatCompletionsLlm:
    http = httpx2.AsyncClient(base_url="https://llm.test/v1/", transport=httpx2.MockTransport(answer))
    return ChatCompletionsLlm(http, models, "medium")


async def ask(answer: Answer, model: ChatCompletionsLlm | None = None) -> list[str | Completion]:
    model = model or new_llm(answer, "a-model")
    return [part async for part in model.stream([{"role": "user", "content": "hi"}], [])]


async def test_text_is_passed_on_in_pieces() -> None:
    requests = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        usage = {"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 2}}
        return sse(HELLO, {"choices": [{"delta": {"content": " there"}}]}, usage, "[DONE]")

    message = {"role": "assistant", "content": "Hello there"}
    assert await ask(answer) == ["Hello", " there", Completion(message, 7, 2)]
    assert str(requests[0].url) == "https://llm.test/v1/chat/completions"
    body = json.loads(requests[0].content)
    assert (body["model"], body["stream"], body["reasoning_effort"]) == ("a-model", True, "medium")


async def test_thinking_counts_as_output() -> None:
    usage = {"choices": [], "usage": {"prompt_tokens": 37, "completion_tokens": 12, "total_tokens": 489}}
    *_, done = await ask(lambda _: sse(HELLO, usage, "[DONE]"))
    assert isinstance(done, Completion)
    assert (done.input_tokens, done.output_tokens) == (37, 452)


async def test_parallel_calls_with_one_index_and_a_signature() -> None:
    signature = {"google": {"thought_signature": "abc"}}
    first = {"index": 0, "id": "a", "function": {"name": "view_cart", "arguments": ""}, "extra_content": signature}
    second = {"index": 0, "id": "b", "function": {"name": "get_menu", "arguments": '{"restaurant_id": "R001"}'}}
    (done,) = await ask(lambda _: sse(calls(first, second), "[DONE]"))
    assert isinstance(done, Completion)
    assert done.message["tool_calls"] == [
        {
            "id": "a",
            "type": "function",
            "function": {"name": "view_cart", "arguments": "{}"},
            "extra_content": signature,
        },
        {"id": "b", "type": "function", "function": {"name": "get_menu", "arguments": '{"restaurant_id": "R001"}'}},
    ]


async def test_calls_streamed_in_pieces() -> None:
    chunks = [
        calls({"index": 0, "id": "a", "function": {"name": "add_to_cart", "arguments": '{"dish_id"'}}),
        calls({"index": 0, "function": {"arguments": ': "D0005"}'}}),
        calls({"index": 1, "function": {"name": "view_cart"}}),  # without an id
    ]
    (done,) = await ask(lambda _: sse(*chunks))
    assert isinstance(done, Completion)
    first, second = done.message["tool_calls"]
    assert first["function"]["arguments"] == '{"dish_id": "D0005"}'
    assert second["id"].startswith("call_")


BAD_ARGUMENTS = calls({"index": 0, "id": "a", "function": {"name": "view_cart", "arguments": "{"}})


@pytest.mark.parametrize(
    "bad", [httpx2.Response(503, text="busy"), sse("[DONE]"), sse("{not json"), sse(BAD_ARGUMENTS)]
)
async def test_bad_answers_are_retried(bad: httpx2.Response) -> None:
    answers = [bad, sse(HELLO)]
    assert (await ask(lambda _: answers.pop(0)))[0] == "Hello"


async def test_gives_up_after_three_tries() -> None:
    tries = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        tries.append(request)
        raise httpx2.ConnectError("no network")

    with pytest.raises(LlmError, match="Every model failed"):
        await ask(answer)
    assert len(tries) == 3


async def test_text_already_shown_is_never_repeated() -> None:
    answers = [sse(HELLO, "{broken")]
    with pytest.raises(LlmError):
        await ask(lambda _: answers.pop(0))


def model_of(request: httpx2.Request) -> str:
    model: str = json.loads(request.content)["model"]
    return model


async def test_a_backup_answers_and_a_used_up_model_is_left_alone() -> None:
    asked = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        asked.append(model_of(request))
        if asked[-1] == "best":
            return httpx2.Response(429, text='[{"error": {"details": [{"retryDelay": "50392s"}]}}]')
        return httpx2.Response(503) if asked[-1] == "busy" else sse(HELLO)

    model = new_llm(answer, "best", "busy", "spare")
    for _ in range(2):
        assert (await ask(answer, model))[0] == "Hello"
    assert asked == ["best", "busy", "spare", "busy", "spare"]


@pytest.mark.parametrize(
    ("refusal", "seconds"),
    [
        (httpx2.Response(429, text='{"retryDelay": "50392.5s"}'), 50392),
        (httpx2.Response(429, headers={"Retry-After": "120"}), 120),
        (httpx2.Response(429, text="slow down"), 60),
    ],
)
async def test_says_how_long_the_limit_lasts(refusal: httpx2.Response, seconds: int) -> None:
    with pytest.raises(LlmLimitError) as limit:
        await ask(lambda _: refusal)
    assert limit.value.seconds == pytest.approx(seconds, abs=1)


async def test_waits_for_a_short_limit() -> None:
    answers = [httpx2.Response(429, headers={"Retry-After": "0.1"}), sse(HELLO)]
    assert (await ask(lambda _: answers.pop(0)))[0] == "Hello"
