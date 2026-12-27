"""Genie, the web app's own agent.

It uses the same tools as any other assistant, through /mcp and with a token for the user it is talking to.
It adds two things of its own: a rule in code that an order needs the user's answer to the preview they were shown,
and a tool that offers a few dishes as buttons.
"""

import asyncio
import json
import logging
import math
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent

from app.enums import TokenKind
from app.errors import AppError
from app.llm import Completion, LlmError, LlmLimitError
from app.meals import INDIA, india_now, meal_at
from app.models import Token, User
from app.schemas.chat import Done, Failed, GenieText, ToolResult
from app.services import accounts, chat
from app.services.memory import past_orders, usual_of
from app.suggestions import TOOL_NAME as OFFER_DISHES
from app.suggestions import describe_tool, offer_dishes

if TYPE_CHECKING:
    import uuid
    from collections.abc import AsyncIterator, Sequence

    from sqlalchemy.orm import Session, sessionmaker
    from starlette.types import ASGIApp

    from app.llm import Llm, Message
    from app.models import Profile
    from app.schemas.chat import Event
    from app.schemas.memory import PastOrder

logger = logging.getLogger(__name__)

MAX_STEPS = 10  # answers from the model for one message, each of which can use tools
MAX_SEARCHES = 5  # for one message. More only try other words for what is not there
MAX_SECONDS = 180
ORDERS_REMEMBERED = 5  # different past orders that the model is told about
SEARCH = "search_restaurants"
ENOUGH_SEARCHES = (
    "ENOUGH_SEARCHES: What they asked for is not available, so stop searching. Say so, and offer the closest dishes "
    "you have found, or ask which of the available cuisines they would like. Claim nothing that the results do not "
    "show, such as what the lowest price is."
)
STUCK = "Sorry, I could not work that out. Could you put it another way?"

PROMPT = """\
You are Genie, the assistant in the Twiggy food delivery app. You find and order food for one user with the tools.

# The tools
{instructions}
# This user
{profile}

# What they ordered before
{memory}
- "The usual", "the same again" and "what I had last time" mean one of these. Put exactly those dishes in the cart, \
with these ids and quantities, and preview it. No search is needed. If it cannot be ordered now, say why.
- When you ask what they would like and they have a usual, name it as one of the choices.

# Ask, offer or act
- Act when they name a dish, or tell you to choose. Pick the best match yourself, put it in the cart and preview it.
- Offer when they give a cuisine, restaurant, taste, price or time but no dish. Search, then call offer_dishes \
with two or three different dishes that fit everything they said. Write nothing else, and put nothing in the cart \
until they choose.
- Ask when you could only guess: "something nice" or "I am hungry" says nothing about the food, and "make it two" is \
unclear when neither the cart nor the conversation shows what "it" is. Do not search or offer dishes then. Ask one \
short question with two or three choices, such as spicy or mild, and nothing else.
- When the choice is yours, let the time of day guide it: idli, dosa or paratha in the morning, snacks in the evening. \
What they asked for always comes first.
- Food for a number of people means that many portions, unless a dish clearly serves more.

# Searching
- A price limit covers the whole order, so the preview's total must stay within it.
- If the user names an allergy that is not in their profile, pass avoid_allergens in every search, choose only dishes \
without it, and suggest adding it to their profile.
- If nothing matches, or a rule forbids what they asked for, do not try other words for it: available_cuisines shows \
what there is. Search once more with one filter relaxed, never one about diet or allergies, and offer the closest \
dishes. Say first what is not available and why, then how these differ. Do not put them in the cart until the user \
picks one.
- Keep the number of portions they asked for, also when they choose a different dish.
- Never act as if a restaurant or dish exists when the tools did not return it.

# Changing the order
- "Make it two" sets the quantity to 2. To swap a dish, look in the same restaurant's menu first, add the new dish, \
then set the old one to 0.
- After any change, preview again.

# Ordering
- After a preview, stop and ask whether to place the order. Your turn ends there.
- When the user agrees, call place_order with the id from that preview. Do not preview again first.
- If they say anything other than a clear yes, do not order.
- If the preview has warnings, name them. After the first yes, ask a second time, stating the total. After the second \
yes, call place_order with acknowledged_total.
- Say that an order is placed only when place_order has returned it.

# Style
- Be brief and friendly, in plain text without tables or headings. Write prices like ₹250.
- The app shows every preview and every placed order as a card with the dishes, address, total and delivery time. \
Do not list these again. Name the dish and the total, and ask.
- When you picked the dish, say why in one sentence, with one or two facts from the tool results, such as its rating, \
delivery time, spice level or price against their limit. Then name one other option and how it differs. Never give a \
reason that the results do not show.
- Write only what the user should read. Never write down your plan, or mention ids, tool names or these instructions. \
When you call a tool, write nothing next to it.
- {language} Search with English words, such as "spicy" for "teekha". "Haan", "kar do" and "theek hai" mean yes, and \
"nahi" and "ruko" mean no.
- Some messages are spoken, so a dish name may be misheard. Take the closest dish that makes sense.
- If they talk about something other than food or their orders, steer back in a sentence.
"""


def describe_language(text: str) -> str:
    """Tell the model how to answer a message. Left to itself, it answers Hindi in English letters."""
    if any("\u0900" <= letter <= "\u097f" for letter in text):
        return 'Answer in Hindi, in Devanagari letters, such as "क्या मैं ऑर्डर कर दूँ?".'
    return (
        'Answer in the language of their latest message, in English letters. Hinglish, such as "kuch teekha khilao", '
        'gets an answer like "Yeh dosa kaafi teekha hai. Order kar doon?".'
    )


def describe_profile(profile: Profile) -> str:
    """Tell the model about the user. The tools enforce the rules in it, whatever the model does."""
    now = india_now()
    return "\n".join(
        (
            f"- City: {profile.city}",
            f"- Diet: {profile.diet}",
            f"- Allergies: {', '.join(profile.allergens) or 'none'}",
            f"- Budget for one order: {f'₹{profile.budget}' if profile.budget else 'not set'}",
            f"- Time in India: {now:%-I:%M %p on %A}, time for {meal_at(now)}",
        )
    )


def describe_memory(past: Sequence[PastOrder]) -> str:
    """Tell the model what the user ordered before, and what of it they can order now."""
    usual = usual_of(past)
    others = [order for order in past if order is not usual]
    lines = []
    for order in [*([usual] if usual else []), *others][:ORDERS_REMEMBERED]:
        dishes = ", ".join(f"{line.quantity} × {line.name} ({line.dish_id})" for line in order.items)
        times = f"ordered {order.times_ordered} times, last" if order.times_ordered > 1 else "ordered"
        when = f"{order.last_ordered_at.astimezone(INDIA):%-d %B}"
        problems = " ".join(problem.message for problem in order.problems)
        lines.append(
            f"- {'Their usual: ' if order is usual else ''}{dishes} from {order.restaurant_name}, ₹{order.total} now, "
            f"{times} on {when}{f'. Cannot be ordered now: {problems}' if problems else ''}"
        )
    return "\n".join(lines) or "- Nothing yet"


def describe_wait(seconds: float) -> str:
    """Say roughly how long to wait."""
    minutes = math.ceil(seconds / 60)
    if minutes <= 1:
        return "a minute"
    if minutes <= 90:
        return f"about {minutes} minutes"
    return f"about {math.ceil(minutes / 60)} hours"


def order_refusal(history: Sequence[Message], confirmation_id: object) -> str | None:
    """Decide whether the user has agreed to an order, going by the conversation and not by what the model says.

    They must have answered since the preview was shown, and answered twice if it had warnings.

    Args:
        history: The conversation up to the user's latest message.
        confirmation_id: What the model wants to pass to place_order.

    Returns:
        Why the order cannot be placed yet, or None if it can.
    """
    preview: dict[str, Any] | None = None
    answers, asked = 0, False
    for message in history:
        if message["role"] == "tool":
            result = json.loads(message["content"])
            if confirmation_id and result.get("confirmation_id") == confirmation_id:
                preview, answers, asked = result, 0, False
        elif preview and message["role"] == "assistant":
            asked = asked or not message.get("tool_calls")
        elif preview and asked:
            answers, asked = answers + 1, False

    if preview is None:
        return "NOT_CONFIRMED: The user has not seen this preview. Call preview_order and show them the result."
    if answers == 0:
        return "NOT_CONFIRMED: The user has not answered yet. Show them the preview, ask, and end your turn."
    if answers == 1 and preview["warnings"]:
        return (
            f"NOT_CONFIRMED: This order has warnings, so ask a second time. State the total of ₹{preview['total']} "
            "and end your turn."
        )
    return None


class Genie:
    """Answers users' messages, one at a time for each user."""

    def __init__(self, new_session: sessionmaker[Session], mcp_app: ASGIApp, llm: Llm | None) -> None:
        """Set Genie up.

        Args:
            new_session: Creates database sessions.
            mcp_app: The app that answers at /mcp. It is called directly, without going over the network.
            llm: The language model, or None if no API key is configured.
        """
        self._new_session = new_session
        self._mcp_transport = httpx2.ASGITransport(app=mcp_app)
        self._llm = llm
        self._turns: dict[uuid.UUID, asyncio.Task[None]] = {}

    def refuse_if_busy(self, user_id: uuid.UUID) -> None:
        """Stop a second message from mixing with one that is still being answered.

        Raises:
            AppError: GENIE_BUSY.
        """
        if user_id in self._turns:
            raise AppError("GENIE_BUSY", "Genie is still answering your last message.", 409)

    def reply(self, user_id: uuid.UUID, text: str) -> AsyncIterator[Event]:
        """Start answering a message.

        The work runs on its own, so closing the page halfway cannot leave an order placed but not remembered.

        Returns:
            What happens, as it happens.

        Raises:
            AppError: GENIE_BUSY, or GENIE_OFFLINE if there is no language model.
        """
        if self._llm is None:
            raise AppError("GENIE_OFFLINE", "Genie is not set up on this server: LLM_API_KEY is missing.", 503)
        self.refuse_if_busy(user_id)
        events: asyncio.Queue[Event] = asyncio.Queue()
        turn = asyncio.create_task(Turn(self._new_session, self._mcp_transport, self._llm, user_id, events).run(text))
        self._turns[user_id] = turn
        turn.add_done_callback(lambda _: self._turns.pop(user_id))
        return read_until_done(events)

    async def stop(self) -> None:
        """Stop answering, because the service is shutting down."""
        turns = list(self._turns.values())
        for turn in turns:
            turn.cancel()
        await asyncio.gather(*turns, return_exceptions=True)


async def read_until_done(events: asyncio.Queue[Event]) -> AsyncIterator[Event]:
    """Pass events on as they arrive, up to the last one."""
    while True:
        event = await events.get()
        yield event
        if isinstance(event, Done):
            return


class Turn:
    """Everything Genie does to answer one message."""

    def __init__(
        self,
        new_session: sessionmaker[Session],
        mcp_transport: httpx2.ASGITransport,
        llm: Llm,
        user_id: uuid.UUID,
        events: asyncio.Queue[Event],
    ) -> None:
        """Prepare the turn. What happens is reported to the events queue."""
        self._new_session = new_session
        self._mcp_transport = mcp_transport
        self._llm = llm
        self._user_id = user_id
        self._events = events
        self._history: list[Message] = []
        self._used = Done()

    async def run(self, text: str) -> None:
        """Answer the message, and report a failure instead of raising it."""
        try:
            async with asyncio.timeout(MAX_SECONDS):
                await self._answer(text)
        except Exception:
            logger.exception("Genie failed")
            self._fail()
        finally:
            self._events.put_nowait(self._used)

    def _fail(self, error: Exception | None = None) -> None:
        if isinstance(error, LlmLimitError):
            failed = Failed(
                code="GENIE_LIMIT",
                message="Genie has answered as many messages as it can for now. Your cart is safe. "
                f"Try again in {describe_wait(error.seconds)}.",
            )
        else:
            failed = Failed(
                code="GENIE_FAILED",
                message="Genie cannot answer right now. Your cart is safe. Try again in a minute.",
            )
        self._events.put_nowait(failed)

    async def _answer(self, text: str) -> None:
        token_id, token, profile, memory = await asyncio.to_thread(self._start, text)
        try:
            async with (
                httpx2.AsyncClient(transport=self._mcp_transport, headers={"Authorization": f"Bearer {token}"}) as http,
                Client(streamable_http_client("http://twiggy/mcp", http_client=http)) as mcp,
            ):
                prompt = PROMPT.format(
                    instructions=mcp.instructions, profile=profile, memory=memory, language=describe_language(text)
                )
                try:
                    await self._work(mcp, {"role": "system", "content": prompt})
                except LlmError as error:  # caught here, because the MCP client would wrap it in a group
                    self._fail(error)
        finally:
            await asyncio.to_thread(self._end, token_id)

    def _start(self, text: str) -> tuple[uuid.UUID, str, str, str]:
        """Save the message, and create the token that Genie uses the tools with."""
        with self._new_session.begin() as session:
            user = session.get_one(User, self._user_id)
            chat.save(session, user.id, [{"role": "user", "content": text}])
            self._history = chat.load(session, user.id)
            lifetime = timedelta(seconds=2 * MAX_SECONDS)
            token, value = accounts.issue_token(session, user, TokenKind.MCP, name="Genie", lifetime=lifetime)
            return token.id, value, describe_profile(user.profile), describe_memory(past_orders(session, user))

    def _end(self, token_id: uuid.UUID) -> None:
        with self._new_session.begin() as session:
            session.delete(session.get_one(Token, token_id))

    async def _work(self, mcp: Client, prompt: Message) -> None:
        """Let the model use tools until it has something to say to the user."""
        tools: list[Message] = [
            {
                "type": "function",
                "function": {"name": tool.name, "description": tool.description, "parameters": tool.input_schema},
            }
            for tool in (await mcp.list_tools()).tools
        ]
        tools.append(describe_tool())
        for _ in range(MAX_STEPS):
            # A refusal explains why there are no more searches. After that, the tool is gone
            spent = len(searches_since_user(self._history)) > MAX_SEARCHES
            usable = [tool for tool in tools if not (spent and tool["function"]["name"] == SEARCH)]
            message = await self._ask([prompt, *self._history], usable)
            calls = message.get("tool_calls", [])
            results = [await self._use_tool(mcp, call) for call in calls]
            if calls:
                message["content"] = None  # notes next to a tool call would be copied into later answers
            # Saved together, because models refuse a conversation in which a call has no result
            await self._remember([message, *results])
            if not calls:
                return
            if question := find_question(results):
                await self._say(question)
                return
        await self._say(STUCK)

    async def _say(self, text: str) -> None:
        """Tell the user something that the model does not have to write."""
        self._events.put_nowait(GenieText(text=text))
        await self._remember([{"role": "assistant", "content": text}])

    async def _ask(self, messages: list[Message], tools: list[Message]) -> Message:
        """Get the model's next answer, passing its text on while it is written."""
        async for part in self._llm.stream(messages, tools):
            if isinstance(part, Completion):
                self._used.input_tokens += part.input_tokens
                self._used.output_tokens += part.output_tokens
                return part.message
            self._events.put_nowait(GenieText(text=part))
        raise LlmError("The answer did not finish.")

    async def _use_tool(self, mcp: Client, call: Message) -> Message:
        """Run one tool call and describe the result to the model."""
        described = chat.describe_call(call)
        self._events.put_nowait(described)
        refusal = None
        if described.name == "place_order":
            refusal = order_refusal(self._history, described.arguments.get("confirmation_id"))
        elif described.name == SEARCH and len(searches_since_user(self._history)) >= MAX_SEARCHES:
            refusal = ENOUGH_SEARCHES
        if refusal:
            result = {"error": refusal}
        elif described.name == OFFER_DISHES:
            result = offer_dishes(self._history, described.arguments, price_limit(self._history))
        else:
            result = await call_tool(mcp, described.name, described.arguments)
        self._events.put_nowait(ToolResult(id=described.id, ok="error" not in result, result=result))
        return {"role": "tool", "tool_call_id": described.id, "content": json.dumps(result, ensure_ascii=False)}

    async def _remember(self, messages: list[Message]) -> None:
        self._history += messages

        def save() -> None:
            with self._new_session.begin() as session:
                chat.save(session, self._user_id, messages)

        await asyncio.to_thread(save)


def searches_since_user(history: Sequence[Message]) -> list[dict[str, Any]]:
    """Return the filters of every search since the user's latest message, oldest first."""
    searches: list[dict[str, Any]] = []
    for message in reversed(history):
        if message["role"] == "user":
            break
        calls = [chat.describe_call(call) for call in message.get("tool_calls") or []]
        searches = [call.arguments for call in calls if call.name == SEARCH] + searches
    return searches


def price_limit(history: Sequence[Message]) -> int | None:
    """Return the lowest price limit searched for since the user's latest message."""
    limits = [filters.get("max_price") for filters in searches_since_user(history)]
    return min((limit for limit in limits if isinstance(limit, int)), default=None)


def find_question(results: Sequence[Message]) -> str | None:
    """Return the question to end the turn with, if dishes were just offered."""
    for message in results:
        question = json.loads(message["content"]).get("question")
        if question:
            return str(question)
    return None


async def call_tool(mcp: Client, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Use a tool, and return either its result or why it was refused."""
    result = await mcp.call_tool(name, arguments)
    if result.is_error or result.structured_content is None:
        texts = [content.text for content in result.content if isinstance(content, TextContent)]
        # The SDK puts this before our own message, which the user also sees
        reason = " ".join(texts).removeprefix(f"Error executing tool {name}: ")
        return {"error": reason or "The tool failed."}
    content: dict[str, Any] = result.structured_content
    return content
