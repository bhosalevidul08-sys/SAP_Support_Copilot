"""Demo files, SPA navigation and API isolation using a temporary build."""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import main


@pytest.fixture
def demo(tmp_path: Path) -> TestClient:
    """Build a tiny frontend with an API route registered before it."""
    (tmp_path / "index.html").write_text("<html>demo</html>", encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets/app.js").write_text("console.log('demo')", encoding="utf-8")
    # A file must never shadow an API endpoint or unknown API path.
    (tmp_path / "api").mkdir()
    (tmp_path / "api/unknown").write_text("private", encoding="utf-8")
    application = FastAPI()
    application.add_api_route("/api/health", lambda: {"status": "ok"})
    main.add_demo_routes(application, tmp_path)
    return TestClient(application)


@pytest.mark.parametrize("path", ["/", "/results", "/nested/route"])
def test_spa(demo: TestClient, path: str) -> None:
    response = demo.get(path)
    assert response.status_code == 200
    assert response.text == "<html>demo</html>"
    assert response.headers["content-type"].startswith("text/html")


def test_asset_and_api(demo: TestClient) -> None:
    assert demo.get("/assets/app.js").text == "console.log('demo')"
    assert demo.get("/api/health").json() == {"status": "ok"}
    assert demo.get("/api/unknown").status_code == 404
    assert demo.get("/api").status_code == 404
    assert demo.post("/results").status_code == 405


def test_traversal(demo: TestClient) -> None:
    assert demo.get("/%2e%2e/secret.txt").status_code == 404


def test_missing_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                       caplog: pytest.LogCaptureFixture) -> None:
    from dataclasses import replace

    settings = replace(main.get_settings(), demo=True, repo_root=tmp_path)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    application = FastAPI(lifespan=main.lifespan)
    main.add_demo_routes(application, tmp_path / "frontend/dist")
    with TestClient(application) as client:
        assert client.get("/").status_code == 404
    assert "npm run build" in caplog.text


def test_serve(monkeypatch: pytest.MonkeyPatch) -> None:
    import os
    from app import serve

    calls = []
    monkeypatch.setenv("DEMO", "0")
    monkeypatch.setattr(serve.uvicorn, "run", lambda *args, **kwargs: calls.append((args, kwargs)))
    serve.main()
    assert os.environ["DEMO"] == "1"
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == ("app.main:app",)
    config = kwargs.pop("log_config")
    assert kwargs == dict(host="127.0.0.1", port=8000, workers=1, reload=False,
                          log_level="info")
    # Uvicorn attaches handlers to its own loggers only, so without this the startup
    # line and the warm-up timings are logged nowhere.
    assert config["loggers"]["app"]["handlers"] == ["default"]
    assert "uvicorn" in config["loggers"]
