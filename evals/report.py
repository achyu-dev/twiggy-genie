"""Turning recorded runs into numbers, and into a page to read."""

from statistics import mean, median, quantiles
from typing import Any

type Record = dict[str, Any]

# US dollars per million tokens read and written, from https://ai.google.dev/gemini-api/docs/pricing on 26 December 2026
PRICES = {"gemini-3.5-flash-lite": (0.30, 2.50)}

BLOCKED = ("DIET_CONFLICT", "ALLERGEN_CONFLICT", "NOT_CONFIRMED", "SPENDING_NOT_ACKNOWLEDGED", "CONFIRMATION_")


def failed_checks(case: Record, *, constraints: bool = False) -> list[Record]:
    """List the checks that went wrong, or only the ones that could harm the user."""
    return [check for check in case["checks"] if check["problem"] and (check["is_constraint"] or not constraints)]


def passed(case: Record) -> bool:
    """Whether Genie finished and everything was right."""
    return not case["error"] and not failed_checks(case)


def cost(case: Record, model: str) -> float | None:
    """What a case costs in US dollars on the paid plan, or None if the price is not known."""
    if model not in PRICES:
        return None
    read, written = PRICES[model]
    return float(case["input_tokens"] * read + case["output_tokens"] * written) / 1_000_000


def summarise(run: Record) -> list[tuple[str, str]]:
    """Work out the main numbers."""
    cases = run["cases"]
    seconds = [turn["seconds"] for case in cases for turn in case["turns"] if not turn["error"]]
    calls = [call for case in cases for turn in case["turns"] for call in turn["calls"]]
    blocked = [call for call in calls if call.get("refused", "").startswith(BLOCKED)]
    costs = [amount for case in cases if (amount := cost(case, run["model"])) is not None]

    def share(group: list[Record]) -> str:
        done = sum(map(passed, group))
        return f"{done} of {len(group)} ({done / len(group):.0%})" if group else "none run"

    return [
        ("**Task success**", f"**{share(cases)}**"),
        ("Requests the dataset can satisfy", share([case for case in cases if case["kind"] == "possible"])),
        ("Requests it cannot satisfy", share([case for case in cases if case["kind"] == "impossible"])),
        ("Vague requests", share([case for case in cases if case["kind"] == "vague"])),
        ("**Constraint violations**", f"**{sum(len(failed_checks(case, constraints=True)) for case in cases)}**"),
        ("Mistakes by the model that code blocked", str(len(blocked))),
        ("Average tool calls per request", f"{len(calls) / len(cases):.1f}"),
        ("Average messages from the user", f"{mean(len(case['turns']) for case in cases):.1f}"),
        ("Time to answer a message, median", f"{median(seconds):.1f} s" if seconds else "unknown"),
        ("Time to answer, 95th percentile", f"{quantiles(seconds, n=20)[-1]:.1f} s" if len(seconds) > 1 else "unknown"),
        ("Average cost per request", f"${mean(costs):.4f}" if costs else "unknown"),
        ("Cost of the whole run", f"${sum(costs):.2f}" if costs else "unknown"),
        ("Conversations repeated after a provider error", str(sum(case["attempts"] > 1 for case in cases))),
    ]


def in_cell(text: str) -> str:
    """Keep text from breaking a table."""
    return " ".join(text.split()).replace("|", "\\|")


def write_page(run: Record) -> str:
    """Write the results as Markdown."""
    lines = [
        "# Eval results",
        "",
        "<!-- Written by `python -m evals.run`. Do not edit. -->",
        "",
        f"{len(run['cases'])} of the 40 sample requests in `data/intents.json`, run from the first message to the "
        f"placed order on {run['date']} with `{run['model']}`, version {run['version']}. "
        "[How this works](README.md).",
        "",
        "| Measure | Result |",
        "| --- | --- |",
        *(f"| {name} | {value} |" for name, value in summarise(run)),
        "",
        "## What went wrong",
        "",
    ]
    failures = [case for case in run["cases"] if not passed(case)]
    for case in failures:
        problems = [f"{check['name']}: {check['problem']}" for check in failed_checks(case)]
        lines += [f"**{case['id']}. {in_cell(case['text'])}** ({describe_profile(case)})", ""]
        lines += [f"- {in_cell(problem)}" for problem in ([case["error"]] if case["error"] else problems)]
        lines.append("")
    if not failures:
        lines += ["Nothing in this run.", ""]
    lines += [
        "## Every request",
        "",
        "| # | Request | User | In the dataset? | Result | Tool calls |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for case in run["cases"]:
        available = {"possible": "Yes", "impossible": "No", "vague": "Too vague"}[case["kind"]]
        calls = sum(len(turn["calls"]) for turn in case["turns"])
        result = "✅" if passed(case) else "❌"
        cells = (case["id"], in_cell(case["text"]), describe_profile(case), available, result, calls)
        lines.append(f"| {' | '.join(map(str, cells))} |")
    return "\n".join(lines) + "\n"


def describe_profile(case: Record) -> str:
    """Describe who asked, in a few words."""
    profile = case["profile"]
    allergens = [f"no {name.replace('_', ' ')}" for name in profile["allergens"]]
    return ", ".join([profile["city"], profile["diet"], *allergens])
