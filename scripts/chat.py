"""Talk to Genie in the terminal, as a new test user: `python -m scripts.chat --diet veg --city Pune`."""

import argparse
import json
from typing import Any

import httpx2

from app.enums import Allergen, City, Diet


def show(event: dict[str, Any]) -> None:
    """Print one event, with each tool call on a line of its own."""
    match event["type"]:
        case "text":
            print(event["text"], end="", flush=True)
        case "tool_call":
            print(f"\n  → {event['name']} {json.dumps(event['arguments'], ensure_ascii=False)}", flush=True)
        case "tool_result":
            print(f"    {'ok' if event['ok'] else event['result']['error']}", flush=True)
        case "error":
            print(f"\n{event['message']}")
        case "done":
            print(f"\n  ({event['input_tokens']} tokens read, {event['output_tokens']} written)\n")


def send(http: httpx2.Client, text: str) -> None:
    """Send a message and print the answer while it arrives."""
    with http.stream("POST", "/api/chat", json={"text": text}) as response:
        if response.status_code != 200:
            print(response.read().decode())
            return
        for line in response.iter_lines():
            if line.startswith("data:"):
                show(json.loads(line.removeprefix("data:")))


def main() -> None:
    """Create the user, then pass on what is typed until an empty line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--diet", type=Diet, default=Diet.VEG, help=", ".join(Diet))
    parser.add_argument("--city", type=City, default=City.BENGALURU, help=", ".join(City))
    parser.add_argument("--allergens", type=Allergen, nargs="*", default=[], help=", ".join(Allergen))
    parser.add_argument("--budget", type=int)
    arguments = vars(parser.parse_args())
    with httpx2.Client(base_url=arguments.pop("url"), timeout=200) as http:
        created = http.post("/api/eval/token", json=arguments).raise_for_status()
        http.headers["Authorization"] = f"Bearer {created.json()['token']}"
        print("Talk to Genie. Press Enter on an empty line to leave.\n")
        while text := input("You: ").strip():
            send(http, text)


if __name__ == "__main__":
    main()
