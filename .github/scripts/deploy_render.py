#!/usr/bin/env python3
"""Deploy one exact commit to a Render service and wait until it is live.

Used by the deploy workflows. Reads the API key from RENDER_API_KEY. Writes `url` (the service's address) and
`previous_commit` (what was live before, to roll back to) to the file named in GITHUB_OUTPUT.
"""

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

API = "https://api.render.com/v1"
SECONDS_BETWEEN_CHECKS = 10
FAILED = {"build_failed", "update_failed", "pre_deploy_failed", "canceled", "deactivated"}


def call(method: str, path: str, body: dict[str, str] | None = None) -> Any:  # noqa: ANN401 - JSON
    """Send one request to Render.

    Raises:
        SystemExit: If Render refuses it.
    """
    request = urllib.request.Request(
        f"{API}{path}",
        method=method,
        data=json.dumps(body).encode() if body else None,
        headers={
            "Authorization": f"Bearer {os.environ['RENDER_API_KEY']}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read() or "null")
    except urllib.error.HTTPError as error:
        raise SystemExit(f"❌ Render answered {error.code} to {method} {path}: {error.read().decode()[:300]}") from None


def live_commit(service_id: str) -> str:
    """Find the commit that is live now, or an empty string before the first deploy."""
    deploys = call("GET", f"/services/{service_id}/deploys?status=live&limit=1")
    return str(deploys[0]["deploy"].get("commit", {}).get("id", "")) if deploys else ""


def start_deploy(service_id: str, commit: str) -> str:
    """Ask Render to build and deploy a commit, and return the deploy's id."""
    deploy = call("POST", f"/services/{service_id}/deploys", {"commitId": commit})
    if not deploy:
        # Render sends no details when it queues the deploy behind another one
        deploy = call("GET", f"/services/{service_id}/deploys?limit=1")[0]["deploy"]
    return str(deploy["id"])


def wait_until_live(service_id: str, deploy_id: str, timeout: float) -> None:
    """Wait for a deploy to finish.

    Raises:
        SystemExit: If it fails or takes too long. Render then keeps the previous version running.
    """
    deadline = time.monotonic() + timeout
    status = ""
    while True:
        latest = call("GET", f"/services/{service_id}/deploys/{deploy_id}")["status"]
        if latest != status:
            status = latest
            print(f"Deploy {deploy_id}: {status}", flush=True)
        if status == "live":
            return
        if status in FAILED:
            raise SystemExit(f"❌ The deploy ended as {status}. Its log is in the Render dashboard.")
        if time.monotonic() > deadline:
            raise SystemExit(f"❌ The deploy was still {status} after {timeout:.0f} seconds.")
        time.sleep(SECONDS_BETWEEN_CHECKS)


def main(arguments: list[str] | None = None) -> None:
    """Deploy the commit named on the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--service-id", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--timeout", type=float, default=1500, help="Seconds to wait")
    options = parser.parse_args(arguments)
    if not options.service_id or not os.environ.get("RENDER_API_KEY"):
        raise SystemExit("❌ Set the RENDER_API_KEY secret and the service id variables. See docs/deploy.md.")

    url = call("GET", f"/services/{options.service_id}")["serviceDetails"]["url"]
    previous = live_commit(options.service_id)
    if output := os.environ.get("GITHUB_OUTPUT"):
        with Path(output).open("a", encoding="utf-8") as file:
            file.write(f"url={url}\nprevious_commit={previous}\n")

    wait_until_live(options.service_id, start_deploy(options.service_id, options.commit), options.timeout)
    print(f"✅ {options.commit[:7]} is live at {url}")


if __name__ == "__main__":
    main()
