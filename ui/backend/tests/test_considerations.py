import json
from services.considerations import consider, decide
from fastapi.testclient import TestClient
from main import app
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def test_consideration_reuses_decision_across_callers(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_SUITE_HOME", str(tmp_path))
    sources = [("game-codex", "game-codex/README.md", "Save progress adapters for completion checklists")]
    initial = consider("Save progress", "Track completion checklists", "Catalyst", sources)
    assert initial["recommendation"]["target"] == "game-codex"
    assert initial["matches"][0]["source"] == "game-codex/README.md"
    decide(initial["id"], "defer", "Wait until the provider contract is ready")
    repeated = consider("Save progress", "Track completion checklists", "Harness", [])
    assert repeated["id"] == initial["id"]
    assert repeated["decision"]["action"] == "defer"
    distinct = consider("Novel garden irrigation", "Control sprinklers", "Harness", sources)
    assert distinct["matches"] == []


def test_review_queue_exposes_saved_proposal(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_SUITE_HOME", str(tmp_path))
    client = TestClient(app)
    assert client.get("/api/considerations").json() == []
    item = consider("Save progress", "Track checklist", "Catalyst", [])
    decide(item["id"], "defer", "Wait for more evidence")
    response = client.get("/api/considerations")
    assert response.status_code == 200
    assert response.json()[0]["decision"]["action"] == "defer"


@pytest.mark.asyncio
async def test_cross_app_decision_round_trip_over_stdio(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_SUITE_HOME", str(tmp_path))
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "mcp_server"],
        cwd=Path(__file__).resolve().parents[1],
        env={"GIT_SUITE_HOME": str(tmp_path)},
    )
    args = {"title": "Save progress", "outcome": "Track game completion"}
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            created = await client.call_tool("consider_project", {**args, "caller": "Atelier-Catalyst"})
            assert not created.is_error, created.content
            item_id = json.loads(created.content[0].text)["id"]
            decided = await client.call_tool("record_decision", {
                "id": item_id, "action": "defer", "rationale": "Wait for a save sample",
            })
            assert not decided.is_error, decided.content
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            repeated = await client.call_tool("consider_project", {**args, "caller": "Atelier-Harness"})
            assert not repeated.is_error, repeated.content
            assert json.loads(repeated.content[0].text)["id"] == item_id
            assert json.loads(repeated.content[0].text)["decision"]["action"] == "defer"
    assert TestClient(app).get("/api/considerations").json()[0]["id"] == item_id
