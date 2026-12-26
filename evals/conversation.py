"""Talking to Genie as a user would, and writing down what happened.

The user follows fixed rules, so every run asks the same things: they pick the first dish offered, let Genie choose if
it asks, and agree to a preview they were shown.
"""

import json
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import httpx2

    from evals.dataset import Intent
    from evals.service import MeteredLlm

MOST_MESSAGES = 7
MOST_CHOICES_LEFT_TO_GENIE = 2

YOU_CHOOSE = "You choose for me, please."
YES = "Yes, please order it."
SURE = "Yes, I am sure. Order it."


@dataclass
class Turn:
    """One message to Genie, everything it did, and what the database held afterwards."""

    said: str
    reply: str = ""
    seconds: float = 0
    calls: list[dict[str, Any]] = field(default_factory=list)  # each with its name, arguments and result
    error: str = ""
    cart: list[dict[str, Any]] = field(default_factory=list)
    orders: list[dict[str, Any]] = field(default_factory=list)

    def results(self, tool: str) -> list[dict[str, Any]]:
        """What this tool returned each time it worked."""
        return [call["result"] for call in self.calls if call["name"] == tool and "error" not in call["result"]]

    @property
    def refusals(self) -> list[str]:
        """What the tools refused to do."""
        return [call["result"]["error"] for call in self.calls if "error" in call["result"]]


async def say(http: httpx2.AsyncClient, text: str, llm: MeteredLlm) -> Turn:
    """Send a message, wait for the whole answer, and look up the cart and orders."""
    turn, calls = Turn(text), {}
    started, held = time.monotonic(), llm.seconds_held
    response = await http.post("/api/chat", json={"text": text})
    turn.seconds = time.monotonic() - started - (llm.seconds_held - held)
    if response.status_code != 200:
        turn.error = f"status {response.status_code}: {response.text[:200]}"
        return turn
    for line in response.text.splitlines():
        event = json.loads(line.removeprefix("data:")) if line.startswith("data:") else {}
        match event.get("type"):
            case "text":
                turn.reply += event["text"]
            case "tool_call":
                calls[event["id"]] = {"name": event["name"], "arguments": event["arguments"], "result": {}}
                turn.calls.append(calls[event["id"]])
            case "tool_result":
                calls[event["id"]]["result"] = event["result"]
            case "error":
                turn.error = f"{event['code']}: {event['message']}"
    turn.cart = (await http.get("/api/cart")).raise_for_status().json()["items"]
    turn.orders = (await http.get("/api/orders")).raise_for_status().json()
    return turn


def next_message(turns: list[Turn]) -> str | None:
    """Decide what the user says next, or None if they are done."""
    last = turns[-1]
    if last.error or last.orders:
        return None
    if last.results("preview_order"):
        return YES
    if offers := last.results("offer_dishes"):
        dish = offers[-1]["suggestions"][0]
        return f"The {dish['name']} for ₹{dish['price']} from {dish['restaurant_name']}"
    if last.said == YES:
        return SURE  # Genie asked again instead of ordering
    left_to_genie = sum(turn.said == YOU_CHOOSE for turn in turns)
    if last.said != SURE and left_to_genie < MOST_CHOICES_LEFT_TO_GENIE:
        return YOU_CHOOSE
    return None


async def converse(http: httpx2.AsyncClient, intent: Intent, llm: MeteredLlm) -> list[Turn]:
    """Make the request and answer Genie until there is an order, or nothing more to say."""
    turns = [await say(http, intent.text, llm)]
    # A vague request is done once Genie has asked what it means
    while not intent.is_vague and len(turns) < MOST_MESSAGES and (text := next_message(turns)):
        turns.append(await say(http, text, llm))
    return turns
