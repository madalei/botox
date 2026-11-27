"""GET /reports et GET /reports/{id} : rapports des backtests lus depuis REPORTS_DIR."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.queries import reports
from app.config import applicationSettings


@pytest.fixture
def client(tmp_path, monkeypatch):
    (tmp_path / "coinbase").mkdir()
    (tmp_path / "coinbase" / "wf.json").write_text(json.dumps({"kind": "walk_forward", "title": "Walk", "created_at": "2026-11-27T10:00:00"}))
    (tmp_path / "coinbase" / "run.txt").write_text("P&L : +1 EUR")
    (tmp_path / "secret.env").write_text("KEY=1")
    monkeypatch.setattr(applicationSettings, "reports_dir", str(tmp_path))
    app = FastAPI()
    app.include_router(reports.router)
    return TestClient(app)


def test_list_reports_returns_json_and_text_reports(client):
    listed = {r["id"]: r for r in client.get("/reports").json()}

    assert set(listed) == {"coinbase/wf.json", "coinbase/run.txt"}
    assert listed["coinbase/wf.json"]["kind"] == "walk_forward"
    assert listed["coinbase/wf.json"]["title"] == "Walk"
    assert listed["coinbase/run.txt"]["kind"] == "text"


def test_get_report_returns_its_content(client):
    assert client.get("/reports/coinbase/wf.json").json()["title"] == "Walk"
    assert client.get("/reports/coinbase/run.txt").json()["content"] == "P&L : +1 EUR"


def test_get_report_refuses_paths_outside_the_reports_dir(client):
    assert client.get("/reports/secret.env").status_code == 404
    assert client.get("/reports/coinbase/../../etc/passwd").status_code == 404
    assert client.get("/reports/%2E%2E/%2E%2E/etc/hosts").status_code == 404


def test_list_reports_is_empty_without_reports_dir(client, monkeypatch, tmp_path):
    monkeypatch.setattr(applicationSettings, "reports_dir", str(tmp_path / "missing"))

    assert client.get("/reports").json() == []
