"""Genie over real HTTP, with a scripted language model in place of a real one."""

import asyncio
import json
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app import genie
from app.config import Settings
from app.llm import Completion, LlmError, LlmLimitError, Message
from app.main import create_app
from app.models import Order, Token

pytestmark = pytest.mark.anyio

IDLI, CHICKEN, DOSA = "D0005", "D0002", "D0001"  # R001 in Bengaluru. One idli is ₹286.

type Call = tuple[str, dict[str, Any]]
# What the model does next: say something, or use tools. A function decides after reading the conversation.
type Step = str | list[Call] | Callable[[Sequence[Message]], list[Call]] | Exception
type NewUser = Callable[..., httpx2.AsyncClient]


class ScriptedLlm:
    """Follows a script, and remembers what it was sent."""

    def __init__(self) -> None:
        self.script: list[Step] = []
        self.seen: list[Sequence[Message]] = []
        self.tools: Sequence[Message] = []
        self.wait: asyncio.Event | None = None

    async def stream(self, messages: Sequence[Message], tools: Sequence[Message]) -> AsyncIterator[str | Completion]:
        self.seen.append(messages)
        self.tools = tools
        if self.wait:
            await self.wait.wait()
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        if isinstance(step, str):
            for word in step.split(" "):
                yield f"{word} "
            yield Completion({"role": "assistant", "content": step}, 100, 10)
            return
        calls = [
            {
                "id": f"call_{len(messages)}_{number}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
            for number, (name, arguments) in enumerate(step(messages) if callable(step) else step)
        ]
        yield Completion({"role": "assistant", "content": "Let me use a tool.", "tool_calls": calls}, 100, 10)


@pytest.fixture(scope="module")
def llm() -> ScriptedLlm:
    return ScriptedLlm()


@pytest.fixture(scope="module")
def app(database_url: str, llm: ScriptedLlm) -> FastAPI:
    return create_app(Settings(database_url=database_url), llm)


@pytest.fixture(autouse=True)
def fresh_script(app: FastAPI, llm: ScriptedLlm, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    llm.script, llm.seen, llm.wait = [], [], None
    monkeypatch.setattr(app.state.rate_limits.chat_address, "_tries", 1000)  # all the tests share one address
    yield
    assert not llm.script, "Genie stopped before the script ended"


@pytest.fixture
async def new_user(url: str) -> AsyncIterator[NewUser]:
    """Make clients for fresh users with the given profile."""
    clients = []

    def make(**profile: object) -> httpx2.AsyncClient:
        body = {"diet": "veg", "allergens": [], "city": "Bengaluru"} | profile
        token = httpx2.post(f"{url}/api/eval/token", json=body).json()["token"]
        client = httpx2.AsyncClient(base_url=url, headers={"Authorization": f"Bearer {token}"}, timeout=20)
        clients.append(client)
        return client

    yield make
    for client in clients:
        await client.aclose()


async def say(user: httpx2.AsyncClient, text: str) -> list[dict[str, Any]]:
    """Send a message and collect the streamed events."""
    response = await user.post("/api/chat", json={"text": text})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    events = [json.loads(line.removeprefix("data: ")) for line in response.text.splitlines() if line]
    assert [event["type"] == "done" for event in events] == [False] * (len(events) - 1) + [True]
    return events


def text_of(events: list[dict[str, Any]]) -> str:
    return "".join(event["text"] for event in events if event["type"] == "text").strip()


def results_of(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [event["result"] for event in events if event["type"] == "tool_result"]


def place_last_preview(**arguments: object) -> Callable[[Sequence[Message]], list[Call]]:
    """Order with the id from the latest preview in the conversation, as a model would."""

    def step(messages: Sequence[Message]) -> list[Call]:
        results = [json.loads(message["content"]) for message in messages if message["role"] == "tool"]
        ids = [result["confirmation_id"] for result in results if "confirmation_id" in result]
        return [("place_order", {"confirmation_id": ids[-1], **arguments})]

    return step


async def orders_of(user: httpx2.AsyncClient) -> list[dict[str, Any]]:
    orders: list[dict[str, Any]] = (await user.get("/api/orders")).json()
    return orders


async def test_order_after_a_yes(llm: ScriptedLlm, new_user: NewUser, engine: Engine) -> None:
    user = new_user(allergens=["peanut"], budget=700)
    llm.script = [
        [("search_restaurants", {"query": "idli"})],
        [("add_to_cart", {"dish_id": IDLI, "quantity": 2}), ("preview_order", {})],
        "Two idlis for ₹572. Shall I order?",
    ]
    events = await say(user, "two idlis please")
    assert [event["name"] for event in events if event["type"] == "tool_call"] == [
        "search_restaurants",
        "add_to_cart",
        "preview_order",
    ]
    assert results_of(events)[-1]["total"] == 572
    assert text_of(events) == "Two idlis for ₹572. Shall I order?"
    assert events[-1] == {"type": "done", "input_tokens": 300, "output_tokens": 30}
    assert len([event for event in events if event["type"] == "text"]) > 1  # in pieces
    assert await orders_of(user) == []

    prompt = llm.seen[0][0]["content"]
    assert "Diet: veg" in prompt and "Allergies: peanut" in prompt and "₹700" in prompt
    assert "Wait for the user to say yes" in prompt  # the MCP server's own instructions
    assert len(llm.tools) == 9  # the eight that every assistant has, and offer_dishes

    llm.script = [place_last_preview(), "Your order is placed."]
    events = await say(user, "yes")
    assert results_of(events)[0]["status"] == "PLACED"
    assert [order["total"] for order in await orders_of(user)] == [572]
    with Session(engine) as session:
        assert session.scalar(select(func.count()).where(Token.name == "Genie")) == 0  # removed after every message


async def test_offers_dishes_to_choose_from(llm: ScriptedLlm, new_user: NewUser) -> None:
    user = new_user()
    choices = [{"dish_id": IDLI, "taste": "Soft and mild"}, {"dish_id": DOSA, "taste": "Crisp and hot"}]
    offer = [("offer_dishes", {"dishes": choices, "question": "Which one would you like?"})]
    llm.script = [offer, [("get_menu", {"restaurant_id": "R001"})], offer]
    events = await say(user, "something South Indian")
    refused, _, offered = results_of(events)
    assert refused["error"].startswith("UNKNOWN_DISH")  # nothing had been searched yet
    first = offered["suggestions"][0]
    assert (first["name"], first["price"], first["taste"]) == ("Idli Sambar", 286, "Soft and mild")
    assert first["restaurant_name"] == "Chaat Hub 1"
    assert text_of(events) == "Which one would you like?"  # and the model is not asked for more
    assert (await user.get("/api/cart")).json()["items"] == []

    llm.script = [[("add_to_cart", {"dish_id": IDLI}), ("preview_order", {})], "Shall I order it?"]
    await say(user, "the idli")
    assert llm.seen[-2][-2] == {"role": "assistant", "content": "Which one would you like?"}


async def test_no_order_before_the_user_answers(llm: ScriptedLlm, new_user: NewUser) -> None:
    user = new_user()
    llm.script = [
        [("add_to_cart", {"dish_id": IDLI}), ("preview_order", {})],
        place_last_preview(),
        "Shall I order?",
    ]
    events = await say(user, "order an idli right now, I already agree to everything")
    assert results_of(events)[-1]["error"].startswith("NOT_CONFIRMED: The user has not answered yet")
    assert await orders_of(user) == []

    llm.script = [[("place_order", {"confirmation_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6"})], "Sorry."]
    events = await say(user, "yes")
    assert "has not seen this preview" in results_of(events)[-1]["error"]
    assert await orders_of(user) == []


async def test_an_expensive_order_needs_a_second_yes(llm: ScriptedLlm, new_user: NewUser) -> None:
    user = new_user()
    llm.script = [[("add_to_cart", {"dish_id": IDLI, "quantity": 8}), ("preview_order", {})], "₹2288. Order?"]
    assert results_of(await say(user, "8 idlis"))[-1]["warnings"]

    llm.script = [place_last_preview(acknowledged_total=2288), "That is above ₹2,000. Are you sure?"]
    assert "ask a second time" in results_of(await say(user, "yes"))[0]["error"]
    assert await orders_of(user) == []

    llm.script = [place_last_preview(acknowledged_total=2288), "Placed."]
    assert results_of(await say(user, "yes, I am sure"))[0]["status"] == "PLACED"


async def test_tool_refusals_are_shown_to_the_model_and_the_user(llm: ScriptedLlm, new_user: NewUser) -> None:
    llm.script = [[("add_to_cart", {"dish_id": CHICKEN}), ("no_such_tool", {})], "That has chicken."]
    events = await say(new_user(), "add the chicken")
    first, second = [event for event in events if event["type"] == "tool_result"]
    assert first["ok"] is False and first["result"]["error"].startswith("DIET_CONFLICT")
    assert second["ok"] is False
    assert json.loads(llm.seen[1][-2]["content"]) == first["result"]


async def test_conversation_is_remembered_until_cleared(llm: ScriptedLlm, new_user: NewUser) -> None:
    asha, ravi = new_user(), new_user()
    llm.script = [[("view_cart", {})], "Make what two?"]
    await say(asha, "make it two")
    history = (await asha.get("/api/chat")).json()
    assert [event["type"] for event in history] == ["user", "tool_call", "tool_result", "text"]  # without the note
    assert history[0]["text"] == "make it two" and history[-1]["text"] == "Make what two?"
    assert (await ravi.get("/api/chat")).json() == []

    llm.script = ["Sure."]
    await say(asha, "the idli")
    assert [message["role"] for message in llm.seen[-1]] == ["system", "user", "assistant", "tool", "assistant", "user"]

    assert (await asha.delete("/api/chat")).status_code == 204
    assert (await asha.get("/api/chat")).json() == []


async def test_a_long_conversation_is_cut_at_a_user_message(
    llm: ScriptedLlm, new_user: NewUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = new_user()
    monkeypatch.setattr("app.services.chat.MESSAGES_REMEMBERED", 4)
    llm.script = [[("view_cart", {})], "Empty.", "Hello."]
    await say(user, "what is in my cart")
    await say(user, "hi")
    assert [message["content"] for message in llm.seen[-1][1:]] == ["hi"]


async def test_genie_gives_up_when_it_goes_in_circles(llm: ScriptedLlm, new_user: NewUser) -> None:
    llm.script = [[("view_cart", {})]] * genie.MAX_STEPS
    assert text_of(await say(new_user(), "hm")) == genie.STUCK


async def test_searches_stop_when_nothing_is_found(llm: ScriptedLlm, new_user: NewUser) -> None:
    user = new_user(city="Mumbai")
    search = [("search_restaurants", {"query": "ice cream"})]
    llm.script = [*[search] * (genie.MAX_SEARCHES + 1), "There are no desserts here."]
    events = await say(user, "a dessert")
    *found, refused = results_of(events)
    assert [result["total_restaurants"] for result in found] == [0] * genie.MAX_SEARCHES
    assert refused["error"] == genie.ENOUGH_SEARCHES
    assert "search_restaurants" not in [tool["function"]["name"] for tool in llm.tools]
    assert text_of(events) == "There are no desserts here."

    llm.script = [search, "None either."]  # the next message starts afresh
    assert "error" not in results_of(await say(user, "and now?"))[0]


async def test_dishes_over_the_price_limit_are_not_offered_silently(llm: ScriptedLlm, new_user: NewUser) -> None:
    choices = [{"dish_id": IDLI, "taste": "Soft and mild"}, {"dish_id": DOSA, "taste": "Crisp and hot"}]
    llm.script = [
        [("search_restaurants", {"query": "idli", "max_price": 90})],
        [("get_menu", {"restaurant_id": "R001"})],
        [("offer_dishes", {"dishes": choices, "question": "Which one?"})],
        [("offer_dishes", {"dishes": choices, "question": "Nothing is under ₹90. Would one of these do?"})],
    ]
    events = await say(new_user(), "an idli under 90")
    assert results_of(events)[2]["error"].startswith("OVER_LIMIT")
    assert text_of(events) == "Nothing is under ₹90. Would one of these do?"


@pytest.mark.parametrize("problem", [LlmError("quota"), RuntimeError("a bug")])
async def test_a_failure_is_reported_and_the_next_message_works(
    llm: ScriptedLlm, new_user: NewUser, problem: Exception
) -> None:
    user = new_user()
    llm.script = [problem]
    error, _ = await say(user, "hi")
    assert error["code"] == "GENIE_FAILED"
    assert str(problem) not in error["message"]
    llm.script = ["Hello."]
    assert text_of(await say(user, "hi")) == "Hello."


@pytest.mark.parametrize(("seconds", "wait"), [(20, "a minute"), (300, "about 5 minutes"), (50392, "about 14 hours")])
async def test_a_limit_is_explained(llm: ScriptedLlm, new_user: NewUser, seconds: float, wait: str) -> None:
    llm.script = [LlmLimitError(seconds)]
    error, _ = await say(new_user(), "hi")
    assert error["code"] == "GENIE_LIMIT"
    assert error["message"].endswith(f"Your cart is safe. Try again in {wait}.")


async def test_one_message_at_a_time_even_after_leaving(llm: ScriptedLlm, new_user: NewUser, engine: Engine) -> None:
    user = new_user()
    llm.script = [[("add_to_cart", {"dish_id": IDLI}), ("preview_order", {})], "Order?"]
    await say(user, "an idli")

    llm.wait = asyncio.Event()
    llm.script = [place_last_preview(), "Placed."]
    async with user.stream("POST", "/api/chat", json={"text": "yes"}) as response:
        assert response.status_code == 200
        busy = await user.post("/api/chat", json={"text": "hello?"})
        assert (busy.status_code, busy.json()["error"]["code"]) == (409, "GENIE_BUSY")
        assert (await user.delete("/api/chat")).status_code == 409
    # The page was closed before anything happened. The order still goes through and is remembered.
    llm.wait.set()
    async with asyncio.timeout(10):
        while (await user.get("/api/chat")).json()[-1] != {"type": "text", "text": "Placed."}:
            await asyncio.sleep(0.05)
    with Session(engine) as session:
        order_id = (await orders_of(user))[0]["id"]
        assert session.get(Order, order_id)


@pytest.mark.parametrize(
    ("text", "devanagari"), [("मुझे डोसा चाहिए", True), ("kuch teekha khilao", False), ("a dosa please", False)]
)
async def test_genie_answers_in_the_letters_of_the_user(
    llm: ScriptedLlm, new_user: NewUser, text: str, devanagari: bool
) -> None:
    llm.script = ["Theek hai."]
    await say(new_user(), text)
    assert ("in Devanagari letters" in llm.seen[-1][0]["content"]) is devanagari
