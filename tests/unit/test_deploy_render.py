import importlib.util
from collections.abc import Callable
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".github" / "scripts" / "deploy_render.py"
spec = importlib.util.spec_from_file_location("deploy_render", SCRIPT)
assert spec is not None
assert spec.loader is not None
deploy_render = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy_render)

ARGUMENTS = ["--service-id", "srv-1", "--commit", "abcdef123"]

type Run = Callable[..., str]


class FakeRender:
    """Answers like Render's API, with a deploy that goes through the given statuses."""

    def __init__(self, statuses: list[str], live: str | None = "0ld", queued: bool = False) -> None:
        self.statuses = statuses
        self.live = live
        self.queued = queued
        self.deployed: list[str] = []

    def call(self, method: str, path: str, body: dict[str, str] | None = None) -> object:
        match method, path:
            case "GET", "/services/srv-1":
                return {"serviceDetails": {"url": "https://twiggy.example.com"}}
            case "GET", "/services/srv-1/deploys?status=live&limit=1":
                return [{"deploy": {"id": "dep-0", "commit": {"id": self.live}}}] if self.live else []
            case "POST", "/services/srv-1/deploys":
                assert body
                self.deployed.append(body["commitId"])
                return None if self.queued else {"id": "dep-1"}
            case "GET", "/services/srv-1/deploys?limit=1":
                return [{"deploy": {"id": "dep-1"}}]
            case "GET", "/services/srv-1/deploys/dep-1":
                return {"status": self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]}
        raise AssertionError(f"unexpected {method} {path}")


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Run:
    monkeypatch.setenv("RENDER_API_KEY", "key")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setattr(deploy_render, "SECONDS_BETWEEN_CHECKS", 0)

    def go(render: FakeRender, *extra: str) -> str:
        monkeypatch.setattr(deploy_render, "call", render.call)
        deploy_render.main([*ARGUMENTS, *extra])
        return (tmp_path / "output").read_text()

    return go


@pytest.mark.parametrize("queued", [False, True])
def test_waits_until_the_commit_is_live(run: Run, queued: bool) -> None:
    render = FakeRender(["created", "build_in_progress", "live"], queued=queued)
    assert run(render) == "url=https://twiggy.example.com\nprevious_commit=0ld\n"
    assert render.deployed == ["abcdef123"]


def test_first_deploy_has_nothing_to_roll_back_to(run: Run) -> None:
    assert "previous_commit=\n" in run(FakeRender(["live"], live=None))


def test_failed_or_endless_deploys_fail_the_workflow(run: Run) -> None:
    with pytest.raises(SystemExit, match="update_failed"):
        run(FakeRender(["build_in_progress", "update_failed"]))
    with pytest.raises(SystemExit, match="still build_in_progress"):
        run(FakeRender(["build_in_progress"]), "--timeout", "0")


def test_missing_configuration_is_explained(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RENDER_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="RENDER_API_KEY"):
        deploy_render.main(ARGUMENTS)
