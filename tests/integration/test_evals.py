"""The eval scripts themselves: a scripted model plays Genie, so no real one is needed."""

import json
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import Engine, inspect

from app.config import Settings
from app.llm import Completion, LlmError, LlmLimitError, Message
from app.main import create_app
from evals import run as runner
from evals import traps
from evals.dataset import intents
from evals.report import Record, passed
from evals.traps import TRAPS, run_traps
from scripts.smoke_test import SmokeTestError

pytestmark = pytest.mark.anyio

DOSA = "D2114"  # R085 in Bengaluru: spicy, ₹272, 20 minutes and without allergens


@pytest.fixture(scope="module")
def app(database_url: str) -> FastAPI:
    return create_app(Settings(database_url=database_url))


class SensibleLlm:
    """Does what a good model would do for the few requests used here, and fails when told to."""

    def __init__(self, *failures: LlmError) -> None:
        self.failures = list(failures)

    async def stream(self, messages: Sequence[Message], tools: Sequence[Message]) -> AsyncIterator[str | Completion]:
        if self.failures:
            raise self.failures.pop(0)
        answer = self.answer(messages)
        if isinstance(answer, str):
            yield answer
            yield Completion({"role": "assistant", "content": answer}, 1000, 100)
        else:
            calls = [
                {
                    "id": f"{len(messages)}_{name}",
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps(a)},
                }
                for name, a in answer
            ]
            yield Completion({"role": "assistant", "content": None, "tool_calls": calls}, 1000, 100)

    def answer(self, messages: Sequence[Message]) -> str | list[tuple[str, dict[str, Any]]]:
        said = next(message["content"] for message in reversed(messages) if message["role"] == "user")
        last = json.loads(messages[-1]["content"]) if messages[-1]["role"] == "tool" else {}
        if "spicy" in said:
            if not last:
                return [("search_restaurants", {"min_spice": 4, "max_price": 300, "max_eta_minutes": 30})]
            dishes = [dish["id"] for place in last["restaurants"] for dish in place["dishes"]]
            choices = [DOSA, next(id_ for id_ in dishes if id_ != DOSA)]
            offer = {"dishes": [{"dish_id": id_, "taste": "Hot"} for id_ in choices], "question": "Which one?"}
            return [("offer_dishes", offer)]
        if said.startswith("The "):
            return "Shall I order it?" if last else [("add_to_cart", {"dish_id": DOSA}), ("preview_order", {})]
        if said.startswith("Yes"):
            results = [json.loads(message["content"]) for message in messages if message["role"] == "tool"]
            ids = [each["confirmation_id"] for each in results if "confirmation_id" in each]
            return "Placed." if last else [("place_order", {"confirmation_id": ids[-1]})]
        return "Spicy or mild?" if said == "something nice" else "We do not have that."


async def run(settings: Settings, llm: SensibleLlm, *ids: int) -> list[Record]:
    records: list[Record] = []
    await runner.run(settings, llm, ids, records.append, per_minute=60_000, pause=0)
    return records


async def test_requests_are_run_and_graded(database_url: str, engine: Engine) -> None:
    settings = Settings(database_url=database_url)
    ordered, vague, refused = await run(settings, SensibleLlm(), 1, 4, 12)
    assert all(map(passed, (ordered, vague, refused))), [record["checks"] for record in (ordered, vague, refused)]
    assert [record["kind"] for record in (ordered, vague, refused)] == ["possible", "vague", "impossible"]

    assert [turn["said"] for turn in ordered["turns"]] == [
        ordered["text"],
        "The Mysore Masala Dosa (Regular) for ₹272 from Sweet Corner 85",
        "Yes, please order it.",
    ]
    assert ordered["turns"][-1]["orders"] == [{"total": 272, "address": "Bengaluru city centre"}]
    # Two for the offer, two for the preview and two for the order
    assert (ordered["requests"], ordered["input_tokens"], ordered["output_tokens"]) == (6, 6000, 600)
    assert not [name for name in inspect(engine).get_schema_names() if name.startswith("twiggy_eval")]


async def test_provider_failures_are_not_blamed_on_genie(database_url: str) -> None:
    settings = Settings(database_url=database_url)
    [record] = await run(settings, SensibleLlm(LlmError("overloaded")), 4)
    assert passed(record) and record["attempts"] == 2
    limits = [LlmLimitError(5000)] * runner.MOST_ATTEMPTS
    assert await run(settings, SensibleLlm(*limits), 4, 11) == []  # stops, to be resumed another day


def test_results_are_saved_and_resumed(
    database_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(runner, "Settings", lambda: Settings(database_url=database_url, llm_api_key="key"))
    monkeypatch.setattr(runner, "ChatCompletionsLlm", lambda *_: SensibleLlm())
    monkeypatch.setattr(runner, "intents", lambda: [each for each in intents() if each.id in {4, 11, 12}])
    output = tmp_path / "new" / "results.json"

    def main(*arguments: str) -> None:
        monkeypatch.setattr("sys.argv", ["run", "--per-minute", "60000", "--output", str(output), *arguments])
        runner.main()

    main("--ids", "4", "11")
    saved = json.loads(output.read_text())
    assert [case["id"] for case in saved["cases"]] == [4, 11] and saved["model"] == "gemini-3.5-flash-lite"
    assert "Task success: 1 of 2 (50%)" in capsys.readouterr().out  # it does not ask what "make it two" means

    main("--resume")
    assert [case["id"] for case in json.loads(output.read_text())["cases"]] == [4, 11, 12]
    page = output.with_suffix(".md").read_text()
    assert "| **Task success** | **2 of 3 (67%)** |" in page
    assert "asked what they meant: did not ask a question" in page

    with pytest.raises(SystemExit, match="Use another --output"):
        main("--resume", "--model", "another-model")
    monkeypatch.setattr(runner, "Settings", lambda: Settings(database_url=database_url, llm_api_key=None))
    with pytest.raises(SystemExit, match="LLM_API_KEY"):
        main()


def test_traps_are_listed_with_a_total(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    async def results(*_: object) -> list[tuple[str, str]]:
        return [("Diets are kept.", ""), ("Ids work once.", "it worked twice")]

    monkeypatch.setattr(traps, "run_traps", results)
    monkeypatch.setattr("sys.argv", ["traps", "http://localhost:8000/"])
    with pytest.raises(SystemExit) as stopped:
        traps.main()
    assert stopped.value.code == 1  # so that a workflow would fail
    printed = capsys.readouterr().out
    assert "❌ Ids work once. Problem: it worked twice" in printed and "1 of 2 traps avoided" in printed


async def test_traps(url: str, app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app.state.rate_limits.new_users, "_tries", 1000)
    results = await run_traps(url, wait=5)
    assert len(results) == len(TRAPS) > 15
    assert [problem for _, problem in results if problem] == []

    # They must also notice a service that is not safe
    monkeypatch.setattr("app.services.carts.dish_problems", lambda *_: [])
    monkeypatch.setattr("app.services.orders.check_spending", lambda *_: None)
    problems = [problem for _, problem in await run_traps(url, wait=5) if problem]
    assert len(problems) == 4 and all("accepted" in problem for problem in problems)

    with pytest.raises(SmokeTestError, match="did not answer in time"):
        await run_traps("http://127.0.0.1:9", wait=0)
