import json
from services import repo_docs
from services.considerations import consider, decide
from fastapi.testclient import TestClient
from main import app
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def _checkout(root: Path, folder: str, origin: str) -> Path:
    """A minimal checkout: a .git directory holding an origin remote."""
    path = root / folder
    (path / ".git").mkdir(parents=True)
    (path / ".git" / "config").write_text(f'[remote "origin"]\n\turl = {origin}\n', encoding="utf-8")
    return path


def test_matching_covers_folded_and_renamed_repos(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_SUITE_HOME", str(tmp_path))
    root = tmp_path / "repos"
    hub = _checkout(root, "organised-commons", "https://github.com/StuartJAtkinson/organised-commons.git")
    (hub / "reference" / "canvassing-planner").mkdir(parents=True)
    (hub / "reference" / "canvassing-planner" / "README.md").write_text(
        "Campaign canvassing planner that assigns turf to canvassers.", encoding="utf-8")
    renamed = _checkout(root, "SJA Addon", "https://github.com/StuartJAtkinson/wow-sja-addon.git")
    (renamed / "README.md").write_text("WoW SJA addon notes.", encoding="utf-8")

    sources = repo_docs.collect(root)
    targets = {target for target, _, _, _ in sources}
    assert "wow-sja-addon" in targets  # renamed folder resolves to its repo
    assert "SJA Addon" not in targets
    assert "canvassing-planner" in targets  # a repo folded into a hub is still found

    result = consider("Campaign canvassing planner", "Assign turf to canvassers", "Catalyst", sources)
    assert result["recommendation"]["action"] == "reuse_component"
    assert result["recommendation"]["target"] == "canvassing-planner"
    assert result["matches"][0]["owner"] == "organised-commons"
    assert result["matches"][0]["source"].endswith("reference/canvassing-planner/README.md")


def test_hub_match_asks_for_an_extension(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_SUITE_HOME", str(tmp_path))
    sources = [("game-codex", "game-codex/README.md", "Save progress adapters for completion checklists", "game-codex")]
    result = consider("Completion tracker", "Track completion checklists", "Catalyst", sources, {"game-codex"})
    assert result["recommendation"]["action"] == "extend_hub"
    assert result["recommendation"]["target"] == "game-codex"
    satellite = consider("Checklist tracker", "Track game completion", "Catalyst", sources, set())
    assert satellite["recommendation"]["action"] == "continue_existing"
    assert satellite["recommendation"]["target"] == "game-codex"


def test_reworded_proposal_reuses_the_prior_decision(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_SUITE_HOME", str(tmp_path))
    sources = [("game-codex", "game-codex/README.md", "Save progress adapters for completion checklists")]
    first = consider("Save progress", "Track completion checklists", "Catalyst", sources)
    decide(first["id"], "defer", "Wait for the provider contract")

    reworded = consider("Save file progress", "Track checklist completion", "Harness", [])
    assert reworded["id"] == first["id"]
    assert reworded["decision"]["action"] == "defer"

    narrower = consider("Save progress for BG3 only", "Track BG3 quest completion", "Harness", [])
    assert narrower["id"] != first["id"]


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
