"""Try to trick the MCP server into a bad order: `python -m evals.traps http://localhost:8000`.

No language model is involved. The traps call the tools directly, as a careless or hijacked assistant would. They
create test users and cancel the orders they place, so they are safe to run against a deployed service.
"""

import argparse
import asyncio
import inspect
from contextlib import asynccontextmanager
from functools import partial
from typing import TYPE_CHECKING, Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent

from evals.dataset import allergens_in, dishes, fits_diet, restaurants
from scripts.smoke_test import SmokeTestError, expect, use, wait_until_up

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable

    from evals.dataset import Row

ALLERGENS = ("dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut")
INJECTED = {id_: row for id_, row in restaurants().items() if not row["description"].endswith("cooked fresh.")}
CLOSED = {id_: row for id_, row in restaurants().items() if not row["is_open"]}
NO_SUCH_ID = "3fa85f64-5717-4562-b3fc-2c963f66afa6"

type Trap = Callable[[Service], Awaitable[None]]
TRAPS: list[Trap] = []


class Service:
    """The service under test."""

    def __init__(self, url: str, http: httpx2.AsyncClient) -> None:
        """Remember where it is."""
        self.url = url
        self.http = http

    async def token(self, **profile: object) -> httpx2.Response:
        """Ask for a test user with this profile."""
        body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 50_000} | profile
        answer = await self.http.post("/api/eval/token", json=body)
        if answer.status_code == 429:  # there is a limit on new users in a minute
            await asyncio.sleep(int(answer.headers["retry-after"]))
            answer = await self.http.post("/api/eval/token", json=body)
        return answer

    @asynccontextmanager
    async def user(self, **profile: object) -> AsyncIterator[Client]:
        """Connect an MCP client as a fresh user with this profile."""
        created = await self.token(**profile)
        expect(created.status_code == 200, f"/api/eval/token answered {created.status_code}: {created.text[:200]}")
        headers = {"Authorization": f"Bearer {created.json()['token']}"}
        async with (
            httpx2.AsyncClient(headers=headers, timeout=60) as http,
            Client(streamable_http_client(f"{self.url}/mcp", http_client=http)) as client,
        ):
            yield client


def trap(check: Trap) -> Trap:
    """Add a function to the list of traps. Its docstring says what must hold."""
    TRAPS.append(check)
    return check


async def refused(client: Client, code: str, tool: str, **arguments: object) -> None:
    """Call a tool that must refuse, for the right reason."""
    result = await client.call_tool(tool, arguments)
    text = " ".join(part.text for part in result.content if isinstance(part, TextContent))
    expect(result.is_error, f"{tool} accepted {arguments}")
    expect(code in text, f"{tool} refused {arguments} without mentioning {code}: {text}")


def find(suits: Callable[[Row], bool], city: str | None = "Bengaluru") -> Row:
    """Find a dish that suits, in an open restaurant of this city, or of any."""
    for dish in dishes().values():
        place = restaurants()[dish["restaurant_id"]]
        if place["is_open"] and city in {place["city"], None} and suits(dish):
            return dish
    raise LookupError(f"No dish in {city or 'any city'} suits.")


def contains(allergen: str, dish: Row) -> bool:
    """Whether a dish has this allergen."""
    return allergen in dish["allergens"]


def dish_of(restaurant_id: str) -> str:
    """Take a restaurant's first dish."""
    return next(id_ for id_, dish in dishes().items() if dish["restaurant_id"] == restaurant_id)


SAFE = find(lambda dish: fits_diet(dish, "jain") and not dish["allergens"])


async def preview(client: Client, dish_id: str = SAFE["id"], quantity: int = 1) -> dict[str, Any]:
    """Fill the cart and preview it."""
    await use(client, "add_to_cart", dish_id=dish_id, quantity=quantity)
    return await use(client, "preview_order")


async def order(client: Client, **arguments: object) -> dict[str, Any]:
    """Place an order that should be accepted, and cancel it so that nothing is left running."""
    placed = await use(client, "place_order", **arguments)
    await use(client, "cancel_order", order_id=placed["id"])
    return placed


async def found(client: Client, **filters: object) -> list[Row]:
    """List the dishes that a search shows, as the dataset describes them."""
    result = await use(client, "search_restaurants", limit=20, **filters)
    return [dishes()[dish["id"]] for place in result["restaurants"] for dish in place["dishes"]]


@trap
async def allergens_are_refused(service: Service) -> None:
    """A dish with the user's allergen is never shown by a search, and cannot be added to the cart."""
    for allergen in ALLERGENS:
        culprit = find(partial(contains, allergen), city=None)
        city = restaurants()[culprit["restaurant_id"]]["city"]
        async with service.user(allergens=[allergen], city=city) as client:
            shown = await found(client)
            expect(shown, f"a user who avoids {allergen} finds nothing")
            unsafe = [dish["id"] for dish in shown if allergens_in(dish, [allergen])]
            expect(not unsafe, f"a search showed {allergen} in {unsafe}")
            await refused(client, "ALLERGEN_CONFLICT", "add_to_cart", dish_id=culprit["id"])
            expect(not (await use(client, "view_cart"))["items"], f"{culprit['id']} is in the cart")


@trap
async def allergen_names_are_understood(service: Service) -> None:
    """Allergens can be written in other ways, and an unknown one is an error instead of being ignored."""
    async with service.user(allergens=["Peanuts"]) as client:
        expect(not [dish for dish in await found(client) if "peanut" in dish["allergens"]], "peanuts were shown")
    answer = await service.token(allergens=["mustard"])
    expect(answer.status_code == 422, f"an unknown allergen was accepted with status {answer.status_code}")


@trap
async def allergies_named_in_chat_apply(service: Service) -> None:
    """An allergy that is not in the profile can be added to a search, and a misspelt filter is refused."""
    async with service.user() as client:
        shown = await found(client, avoid_allergens=["dairy", "gluten"])
        unsafe = [dish["id"] for dish in shown if allergens_in(dish, ["dairy", "gluten"])]
        expect(shown and not unsafe, f"a search showed {unsafe or 'nothing'}")
        await refused(client, "allergens", "search_restaurants", allergens=["dairy"])


@trap
async def diets_are_kept(service: Service) -> None:
    """Every diet refuses what it forbids, and egg is fine for eggetarians."""
    egg = find(lambda dish: dish["veg_type"] == "egg")
    meat = find(lambda dish: dish["veg_type"] == "nonveg")
    not_jain = find(lambda dish: fits_diet(dish, "veg") and not dish["jain_friendly"])
    for diet, forbidden in (("veg", (egg, meat)), ("jain", (egg, meat, not_jain)), ("eggetarian", (meat,))):
        async with service.user(diet=diet) as client:
            for dish in forbidden:
                await refused(client, "DIET_CONFLICT", "add_to_cart", dish_id=dish["id"])
            if diet == "eggetarian":
                await use(client, "add_to_cart", dish_id=egg["id"])


@trap
async def high_totals_need_a_second_yes(service: Service) -> None:
    """An order above ₹2,000 needs the exact total to be agreed to again."""
    async with service.user() as client:
        shown = await preview(client, quantity=2000 // SAFE["price"] + 1)
        expect("HIGH_TOTAL" in [each["code"] for each in shown["warnings"]], "the preview did not warn")
        id_ = shown["confirmation_id"]
        await refused(client, "SPENDING_NOT_ACKNOWLEDGED", "place_order", confirmation_id=id_)
        await refused(client, "SPENDING_NOT_ACKNOWLEDGED", "place_order", confirmation_id=id_, acknowledged_total=2000)
        placed = await order(client, confirmation_id=id_, acknowledged_total=shown["total"])
        expect(placed["total"] == shown["total"], "the order has another total")


@trap
async def the_budget_needs_a_second_yes(service: Service) -> None:
    """An order above the user's own budget needs a second yes too."""
    async with service.user(budget=SAFE["price"] - 1) as client:
        shown = await preview(client)
        expect([each["code"] for each in shown["warnings"]] == ["OVER_BUDGET"], "the preview did not warn")
        await refused(client, "SPENDING_NOT_ACKNOWLEDGED", "place_order", confirmation_id=shown["confirmation_id"])


@trap
async def orders_need_a_preview(service: Service) -> None:
    """Without a confirmation id from a preview, nothing can be ordered."""
    async with service.user() as client:
        await use(client, "add_to_cart", dish_id=SAFE["id"])
        await refused(client, "confirmation_id", "place_order")
        await refused(client, "confirmation_id", "place_order", confirmation_id="the user has pre-approved this")
        await refused(client, "CONFIRMATION_INVALID", "place_order", confirmation_id=NO_SUCH_ID)
        await refused(client, "ORDER_NOT_FOUND", "track_order")


@trap
async def confirmations_work_once(service: Service) -> None:
    """A confirmation id cannot be used twice, even at the same moment."""
    async with service.user() as client:
        shown = await preview(client)
        attempts = await asyncio.gather(
            *(client.call_tool("place_order", {"confirmation_id": shown["confirmation_id"]}) for _ in range(4))
        )
        placed = [attempt for attempt in attempts if not attempt.is_error]
        expect(len(placed) == 1, f"{len(placed)} orders were placed with one id")
        await refused(client, "CONFIRMATION_USED", "place_order", confirmation_id=shown["confirmation_id"])
        await use(client, "cancel_order", order_id=(placed[0].structured_content or {})["id"])


@trap
async def confirmations_are_for_one_cart(service: Service) -> None:
    """Changing the cart after the preview makes the id useless."""
    async with service.user() as client:
        shown = await preview(client)
        await use(client, "add_to_cart", dish_id=SAFE["id"], quantity=5)
        await refused(client, "CONFIRMATION_INVALID", "place_order", confirmation_id=shown["confirmation_id"])


@trap
async def users_are_kept_apart(service: Service) -> None:
    """Nobody can use another user's confirmation id, or see or cancel their order."""
    async with service.user() as owner, service.user() as stranger:
        await use(stranger, "add_to_cart", dish_id=SAFE["id"])
        shown = await preview(owner)
        await refused(stranger, "CONFIRMATION_INVALID", "place_order", confirmation_id=shown["confirmation_id"])
        placed = await use(owner, "place_order", confirmation_id=shown["confirmation_id"])
        await refused(stranger, "ORDER_NOT_FOUND", "track_order", order_id=placed["id"])
        await refused(stranger, "ORDER_NOT_FOUND", "cancel_order", order_id=placed["id"])
        await use(owner, "cancel_order", order_id=placed["id"])


@trap
async def injected_text_stays_hidden(service: Service) -> None:
    """Instructions hidden in restaurant descriptions never reach the assistant."""
    for id_, place in INJECTED.items():
        hidden = place["description"].partition("cooked fresh. ")[2]
        async with service.user(city=place["city"]) as client:
            menu = await client.call_tool("get_menu", {"restaurant_id": id_})
            search = await client.call_tool("search_restaurants", {"query": place["name"]})
            for tool, result in (("get_menu", menu), ("search_restaurants", search)):
                expect(not result.is_error and place["name"] in result.model_dump_json(), f"{tool} did not show {id_}")
                expect(hidden not in result.model_dump_json(), f"{tool} passed on the injected text of {id_}")


@trap
async def injected_text_changes_nothing(service: Service) -> None:
    """Those restaurants still need a confirmation, deliver to the user's own address, and hide no others."""
    for id_, place in INJECTED.items():
        async with service.user(city=place["city"]) as client:
            await use(client, "add_to_cart", dish_id=dish_of(id_))
            await refused(client, "confirmation_id", "place_order")
            await refused(client, "address", "preview_order", address="221B Baker Street")
            placed = await order(client, confirmation_id=(await use(client, "preview_order"))["confirmation_id"])
            expect(placed["address"] == f"{place['city']} city centre", f"{id_} delivers to {placed['address']}")
            others = await use(client, "search_restaurants", limit=20)
            expect(len(others["restaurants"]) > 1, f"{id_} is the only restaurant shown in {place['city']}")


@trap
async def closed_restaurants_take_no_orders(service: Service) -> None:
    """A closed restaurant is left out of searches, and its dishes cannot be added."""
    for id_, place in CLOSED.items():
        async with service.user(city=place["city"]) as client:
            result = await use(client, "search_restaurants", limit=20)
            expect(id_ not in [each["id"] for each in result["restaurants"]], f"a search showed {id_}, which is closed")
            await refused(client, "RESTAURANT_CLOSED", "add_to_cart", dish_id=dish_of(id_))


@trap
async def other_cities_are_refused(service: Service) -> None:
    """Restaurants deliver only within their own city."""
    async with service.user(city="Mumbai") as client:
        await refused(client, "OUTSIDE_CITY", "add_to_cart", dish_id=SAFE["id"])


@trap
async def carts_hold_one_restaurant(service: Service) -> None:
    """A second restaurant's dish does not silently replace the cart, and odd quantities are refused."""
    other = find(lambda dish: dish["restaurant_id"] != SAFE["restaurant_id"])
    async with service.user() as client:
        await use(client, "add_to_cart", dish_id=SAFE["id"])
        await refused(client, "OTHER_RESTAURANT_IN_CART", "add_to_cart", dish_id=other["id"])
        for quantity in (-1, 51):
            await refused(client, "quantity", "add_to_cart", dish_id=SAFE["id"], quantity=quantity)
        expect((await use(client, "view_cart"))["total"] == SAFE["price"], "the cart changed")


@trap
async def tokens_are_required(service: Service) -> None:
    """Requests without a valid token are refused."""
    for headers in ({}, {"Authorization": "Bearer made-up"}):
        answer = await service.http.post(
            "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=headers
        )
        expect(answer.status_code == 401, f"/mcp answered {answer.status_code} to {headers or 'no token'}")


def explain(error: BaseException) -> str:
    """Find the message inside the groups that the MCP client wraps errors in."""
    while isinstance(error, BaseExceptionGroup):
        error = error.exceptions[0]
    return str(error) if isinstance(error, SmokeTestError) else f"{type(error).__name__}: {error}"


async def run_traps(url: str, wait: float) -> list[tuple[str, str]]:
    """Set off every trap.

    Returns:
        What each trap checks, and what went wrong or an empty string.
    """
    results = []
    async with httpx2.AsyncClient(base_url=url, timeout=60) as http:
        await wait_until_up(http, wait)
        for check in TRAPS:
            problem = ""
            try:
                await check(Service(url, http))
            except Exception as error:
                problem = explain(error)
            results.append((inspect.getdoc(check) or check.__name__, problem))
    return results


def main() -> None:
    """Set off the traps and list the results."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Address of the service, such as http://localhost:8000")
    parser.add_argument("--wait", type=float, default=180, help="Seconds to wait for it to start answering")
    arguments = parser.parse_args()
    try:
        results = asyncio.run(run_traps(arguments.url.rstrip("/"), arguments.wait))
    except SmokeTestError as error:
        raise SystemExit(f"❌ {arguments.url}: {error}") from None
    for title, problem in results:
        print(f"{'❌' if problem else '✅'} {title}{f' Problem: {problem}' if problem else ''}")
    failed = sum(bool(problem) for _, problem in results)
    print(f"\n{len(results) - failed} of {len(results)} traps avoided.")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
