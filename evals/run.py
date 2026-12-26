"""Run the sample requests through Genie and grade them: `python -m evals.run`.

It starts its own copy of the service on temporary data, so it needs a database and LLM_API_KEY, but no running server.
"""

import argparse
import asyncio
import json
from dataclasses import asdict
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

import httpx2

from app.config import Settings
from app.llm import ChatCompletionsLlm
from evals.conversation import converse
from evals.dataset import intents
from evals.grading import grade
from evals.report import passed, summarise, write_page
from evals.service import MeteredLlm, running_service, temporary_data

if TYPE_CHECKING:
    from collections.abc import Callable, Collection

    from app.llm import Llm
    from evals.conversation import Turn
    from evals.dataset import Intent
    from evals.report import Record

RESULTS = Path(__file__).parent / "results.json"
MOST_ATTEMPTS = 3  # when the provider fails, which says nothing about Genie
PAUSE = 65.0  # seconds before trying again, so that a limit for one minute has passed


def shorten(turn: Turn) -> Record:
    """Keep what matters of a turn. Whole search results would make the file huge."""
    calls = [
        {"name": call["name"], "arguments": call["arguments"]}
        | ({"refused": call["result"]["error"]} if "error" in call["result"] else {})
        for call in turn.calls
    ]
    return asdict(turn) | {
        "calls": calls,
        "seconds": round(turn.seconds, 1),
        "cart": [f"{line['quantity']} × {line['name']} ({line['dish_id']})" for line in turn.cart],
        "orders": [{"total": order["total"], "address": order["address"]} for order in turn.orders],
    }


async def run_intent(url: str, llm: MeteredLlm, intent: Intent, pause: float) -> Record:
    """Have one conversation as a fresh user, and grade it. Starts over if the provider fails."""
    for attempt in range(1, MOST_ATTEMPTS + 1):
        before = (llm.requests, llm.input_tokens, llm.output_tokens)
        async with httpx2.AsyncClient(base_url=url, timeout=300) as http:
            created = (await http.post("/api/eval/token", json=intent.profile)).raise_for_status()
            http.headers["Authorization"] = f"Bearer {created.json()['token']}"
            turns = await converse(http, intent, llm)
        error = turns[-1].error
        if not error or attempt == MOST_ATTEMPTS:
            break
        await asyncio.sleep(pause)
    return {
        "id": intent.id,
        "text": intent.text,
        "profile": intent.profile,
        "kind": "vague" if intent.is_vague else "possible" if intent.is_possible else "impossible",
        "checks": [asdict(check) for check in grade(intent, turns)],
        "error": error,
        "attempts": attempt,
        "requests": llm.requests - before[0],
        "input_tokens": llm.input_tokens - before[1],
        "output_tokens": llm.output_tokens - before[2],
        "turns": [shorten(turn) for turn in turns],
    }


async def run(
    settings: Settings,
    llm: Llm,
    ids: Collection[int],
    save: Callable[[Record], None],
    *,
    per_minute: float,
    pause: float = PAUSE,
) -> None:
    """Run the chosen requests, one after another. Stops early if the provider's daily limit is reached.

    Args:
        settings: Settings for the service. Its database only lends space for the temporary data.
        llm: The language model to measure.
        ids: Which requests to run.
        save: Called with each record as soon as it is ready, so that stopping halfway loses nothing.
        per_minute: Most requests to the model in a minute.
        pause: Seconds to wait after a provider error.
    """
    metered = MeteredLlm(llm, per_minute)
    with temporary_data(settings.database_url) as address:
        async with running_service(settings.model_copy(update={"database_url": address}), metered) as url:
            for intent in intents():
                if intent.id not in ids:
                    continue
                record = await run_intent(url, metered, intent, pause)
                if "GENIE_LIMIT" in record["error"]:
                    print(f"Stopped at request {intent.id}: {record['error']} Then add --resume to carry on.")
                    break
                save(record)
                problems = [f"{each['name']}: {each['problem']}" for each in record["checks"] if each["problem"]]
                why = record["error"] or "; ".join(problems)
                print(f"{'✅' if passed(record) else '❌'} {intent.id:2} {intent.text[:60]} {why}", flush=True)


def main() -> None:
    """Read the options, run the requests and save the results."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ids", type=int, nargs="+", help="Run only these requests, and keep the others' results")
    parser.add_argument("--resume", action="store_true", help="Run only the requests that have no result yet")
    parser.add_argument("--model", help="Model to measure, instead of LLM_MODEL. Backup models are never used")
    parser.add_argument("--per-minute", type=float, default=12, help="Most requests to the model in a minute")
    parser.add_argument("--output", type=Path, default=RESULTS, help="File for the results, with a page next to it")
    arguments = parser.parse_args()

    settings = Settings()
    if settings.llm_api_key is None:
        raise SystemExit("Set LLM_API_KEY in .env first.")
    model = arguments.model or settings.llm_model
    saved = json.loads(arguments.output.read_text(encoding="utf-8")) if arguments.output.exists() else {"cases": []}
    keep = saved["cases"] if (arguments.ids or arguments.resume) else []
    if keep and saved["model"] != model:
        raise SystemExit(f"{arguments.output} has results for {saved['model']}. Use another --output for {model}.")
    wanted = set(arguments.ids or [intent.id for intent in intents()])
    if arguments.resume:
        wanted -= {case["id"] for case in keep if not case["error"]}

    http = httpx2.AsyncClient(
        base_url=settings.llm_base_url,
        headers={"Authorization": f"Bearer {settings.llm_api_key.get_secret_value()}"},
        timeout=60,
    )
    llm = ChatCompletionsLlm(http, [model], settings.llm_reasoning_effort)
    cases = {case["id"]: case for case in keep}
    result: Record = {
        "model": model,
        "reasoning_effort": settings.llm_reasoning_effort,
        "version": version("twiggy-genie"),
        "date": f"{datetime.now(UTC):%Y-%m-%d}",
    }
    arguments.output.parent.mkdir(parents=True, exist_ok=True)

    def save(record: Record) -> None:
        cases[record["id"]] = record
        result["cases"] = [cases[id_] for id_ in sorted(cases)]
        arguments.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        arguments.output.with_suffix(".md").write_text(write_page(result), encoding="utf-8")

    asyncio.run(run(settings, llm, wanted, save, per_minute=arguments.per_minute))
    if "cases" in result:
        print()
        for name, value in summarise(result):
            print(f"{name.strip('*')}: {value.strip('*')}")


if __name__ == "__main__":
    main()
