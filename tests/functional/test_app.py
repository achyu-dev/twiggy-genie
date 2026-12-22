from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_health_reports_ok(tmp_path: Path) -> None:
    client = TestClient(create_app(Settings(web_dist=tmp_path / "missing")))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_built_web_app_is_served_without_hiding_the_api(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>Twiggy Genie</h1>")
    client = TestClient(create_app(Settings(web_dist=tmp_path)))

    assert "Twiggy Genie" in client.get("/").text
    assert client.get("/health").json() == {"status": "ok"}


def test_service_starts_without_a_built_web_app(tmp_path: Path) -> None:
    client = TestClient(create_app(Settings(web_dist=tmp_path / "missing")))

    assert client.get("/").status_code == 404
