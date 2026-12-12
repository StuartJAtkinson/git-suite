"""The suite API: ledger + GitHub snapshot + plan + local hub docs behind the five views."""
import asyncio
import json
import subprocess

import pytest
from fastapi.testclient import TestClient

import grouping_store
import plan_store
from main import app
from routers import suite

ISSUES = """# Issues — hub-a

## Open
- [ ] **[P1] Portfolio consolidation — absorb staged `reference/x/`** — body text here.
- [ ] **Plain defect** — what is broken.
- [ ] Unbolded item — more detail

## Resolved
- [x] **Fixed thing** — done.

## Needs input (Auto Continue)
- Decide this thing?
"""

PLAN = {
    "hubs": {"hub-a": {"description": "A hub", "boundary": "In scope", "absorbs": ["sat-b"],
                       "alternatives": {"oss": ["oss-x"], "commercial": ["com-y"]}}},
    "archives": {}, "keeps": ["keep-c"],
}

LEDGER = {
    "statuses": {
        "hub-a": {"status": "settled", "clump": "alpha", "confidence": 1.0, "why": ""},
        "sat-b": {"status": "settled", "clump": "alpha", "confidence": 1.0, "why": ""},
        "keep-c": {"status": "settled", "clump": "beta", "confidence": 1.0, "why": ""},
        "gone/repo": {"status": "settled", "clump": "beta", "confidence": 1.0, "why": ""},
    },
    "clumps": {"alpha": {"name": "Alpha", "description": "first", "confidence": 1.0},
               "beta": {"name": "Beta", "description": "second", "confidence": 1.0}},
}

OWNED = [
    {"name": "hub-a", "full_name": "me/hub-a", "aim": "the hub", "visibility": "private",
     "url": "https://github.com/me/hub-a", "language": "Python", "topics": '["x"]'},
    {"name": "sat-b", "full_name": "me/sat-b"},
    {"name": "keep-c", "full_name": "me/keep-c"},
]

STARS = [
    {"full_name": "you/star-1", "description": "a star"},
    {"full_name": "you/new-star"},  # starred since the last walk — not in the ledger yet
]


def seed(database, owned, stars):
    async def _go():
        async for db in database.get_db():
            await db.execute(
                "INSERT INTO scan_meta (scan_id, session_id, repo_count, finished_at) "
                "VALUES ('sc1', '', ?, '2026-12-07 10:00:00')", (len(owned),))
            await db.executemany(
                "INSERT INTO repos (scan_id, name, full_name, aim, url, visibility, language, "
                "stars, is_fork, pushed_at, topics, archived, size) "
                "VALUES ('sc1',?,?,?,?,?,?,?,?,?,?,?,?)",
                [(r["name"], r.get("full_name"), r.get("aim", ""), r.get("url", ""),
                  r.get("visibility", "public"), r.get("language", ""), r.get("stars", 0),
                  r.get("is_fork", 0), r.get("pushed_at", ""), r.get("topics", "[]"),
                  r.get("archived", 0), r.get("size", 0)) for r in owned])
            await db.executemany(
                "INSERT INTO starred_repo (full_name, name, owner, description, topics, "
                "language, stars, pushed_at, archived, url) VALUES (?,?,?,?,?,?,?,?,?,?)",
                [(s["full_name"], s["full_name"].split("/")[-1], s["full_name"].split("/")[0],
                  s.get("description", ""), "[]", s.get("language", ""), s.get("stars", 0),
                  "", 0, s.get("url", "")) for s in stars])
            await db.commit()

    asyncio.run(_go())


@pytest.fixture
def client(temp_db, isolated_plan, isolated_grouping, tmp_path, monkeypatch):
    monkeypatch.setattr(suite, "REPOS_ROOT", tmp_path / "repos")
    isolated_plan._PLAN_FILE.write_text(json.dumps(PLAN), encoding="utf-8")
    ledger = isolated_grouping.load()
    ledger.update(LEDGER)
    isolated_grouping.save(ledger)
    seed(temp_db, OWNED, STARS)
    hub = tmp_path / "repos" / "hub-a"
    (hub / "reference" / "x").mkdir(parents=True)
    (hub / "ISSUES.md").write_text(ISSUES, encoding="utf-8")
    (hub / "ROADMAP.md").write_text("# Roadmap\n", encoding="utf-8")
    with TestClient(app) as c:
        yield c


def test_parse_issues():
    out = suite.parse_issues(ISSUES)
    assert out["resolved"] == 1
    assert out["needs_input"] == 1
    assert [(i["priority"], i["title"], i["detail"]) for i in out["open"]] == [
        ("P1", "Portfolio consolidation — absorb staged `reference/x/`", "body text here."),
        (None, "Plain defect", "what is broken."),
        (None, "Unbolded item", "more detail"),
    ]


def test_suite_payload(client):
    data = client.get("/api/suite").json()
    rows = {r["key"]: r for r in data["repos"]}
    assert set(rows) == {"hub-a", "sat-b", "keep-c", "you/star-1", "you/new-star", "gone/repo"}
    assert rows["hub-a"]["role"] == "hub" and rows["hub-a"]["hub"] == "hub-a"
    assert rows["hub-a"]["local"] is True and rows["hub-a"]["private"] is True
    assert rows["hub-a"]["topics"] == ["x"]
    assert rows["sat-b"]["role"] == "satellite" and rows["sat-b"]["hub"] == "hub-a"
    assert rows["keep-c"]["role"] == "keep"
    assert rows["you/new-star"]["leaf"] is None and rows["you/new-star"]["live"] is True
    assert rows["gone/repo"]["live"] is False and rows["gone/repo"]["kind"] == "star"

    assert [leaf["slug"] for leaf in data["leaves"]] == ["alpha", "beta"]
    hub = data["hubs"][0]
    assert hub["leaf_name"] == "Alpha" and hub["satellites"] == ["sat-b"]
    assert hub["staged"] == ["reference"] and hub["roadmap"] == "# Roadmap\n"
    assert hub["issues"]["open"][0]["priority"] == "P1"
    # flows are read from the real TAXONOMY.md, so this also guards the path to it
    assert ("place-time", "map-merch") in {(f["from"], f["to"]) for f in data["flows"]}
    assert all(f["feature"] for f in data["flows"])
    assert data["snapshot"]["owned"] == 3 and data["snapshot"]["stars"] == 2
    assert data["snapshot"]["scanned_at"] == "2026-12-07 10:00:00"


def test_leaf_order_is_the_users(client, isolated_grouping):
    """The order of the leaves is the user's, not the app's."""
    assert client.post("/api/ledger/leaf-order", json={"slugs": ["beta", "alpha"]}).status_code == 200
    assert [leaf["slug"] for leaf in client.get("/api/suite").json()["leaves"]] == ["beta", "alpha"]

    ledger = isolated_grouping.load()
    assert ledger["leaf_order"] == ["beta", "alpha"]

    # a slug that is not a leaf is ignored, and no leaf is dropped
    client.post("/api/ledger/leaf-order", json={"slugs": ["beta", "nonsense"]})
    assert [leaf["slug"] for leaf in client.get("/api/suite").json()["leaves"]] == ["beta", "alpha"]

    # a leaf the user has not ordered yet still appears, after the ordered ones
    ledger = isolated_grouping.load()
    ledger["clumps"]["gamma"] = {"name": "Gamma", "description": "third", "confidence": 1.0}
    isolated_grouping.save(ledger)
    assert [leaf["slug"] for leaf in client.get("/api/suite").json()["leaves"]] == ["beta", "alpha", "gamma"]


def test_settle_files_a_new_star(client, isolated_grouping):
    assert client.post("/api/ledger/settle",
                       json={"repo": "you/new-star", "clump": "beta"}).status_code == 200
    assert isolated_grouping.load()["statuses"]["you/new-star"]["clump"] == "beta"


def test_settle_unplaces_a_live_repo_and_forgets_a_gone_one(client, isolated_grouping):
    assert client.post("/api/ledger/settle",
                       json={"repo": "sat-b", "clump": None}).status_code == 200
    assert isolated_grouping.load()["statuses"]["sat-b"]["status"] == "unsettled"
    assert client.post("/api/ledger/settle",
                       json={"repo": "gone/repo", "clump": None}).status_code == 200
    assert "gone/repo" not in isolated_grouping.load()["statuses"]


def test_settle_rejects_unknown_repo_and_clump(client):
    assert client.post("/api/ledger/settle",
                       json={"repo": "nope/nope", "clump": "beta"}).status_code == 404
    assert client.post("/api/ledger/settle",
                       json={"repo": "nope/nope", "clump": None}).status_code == 404
    assert client.post("/api/ledger/settle",
                       json={"repo": "sat-b", "clump": "nope"}).status_code == 404


def test_refresh_replaces_the_snapshot(client, monkeypatch):
    async def fake_validate(token):
        return {"login": "me"}

    async def fake_repos(token):
        yield {"name": "hub-a", "full_name": "me/hub-a", "private": True, "topics": ["t"]}

    async def fake_stars(token):
        yield {"full_name": "you/star-1", "name": "star-1", "owner": {"login": "you"}}
        yield {"full_name": "me/hub-a", "name": "hub-a", "owner": {"login": "me"}}  # own repo: skipped

    monkeypatch.setattr(suite, "_token", lambda: "tok")
    monkeypatch.setattr(suite, "validate_token", fake_validate)
    monkeypatch.setattr(suite, "list_repos", fake_repos)
    monkeypatch.setattr(suite, "list_starred", fake_stars)

    assert client.post("/api/refresh").json() == {"owned": 1, "stars": 1}
    data = client.get("/api/suite").json()
    assert data["snapshot"]["owned"] == 1 and data["snapshot"]["stars"] == 1
    assert [r["key"] for r in data["repos"] if r["live"]] == ["hub-a", "you/star-1"]
    assert next(r for r in data["repos"] if r["key"] == "hub-a")["private"] is True


def test_refresh_without_a_token_is_400(client, monkeypatch):
    monkeypatch.setattr(suite.shutil, "which", lambda _: None)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_LISTS_TOKEN", raising=False)
    assert client.post("/api/refresh").status_code == 400


def test_local_dirs_match_a_renamed_folder_by_its_origin(tmp_path):
    d = tmp_path / "Renamed"
    d.mkdir()
    subprocess.run(["git", "init", "-q", str(d)], check=True)
    subprocess.run(["git", "-C", str(d), "remote", "add", "origin",
                    "https://github.com/me/wow-sja-addon.git"], check=True)
    assert suite._local_dirs(tmp_path, {"wow-sja-addon", "other"}) == {"wow-sja-addon": d}
    assert suite._local_dirs(tmp_path / "missing", {"wow-sja-addon"}) == {}


def test_ledger_settle_needs_a_known_repo_unless_create(isolated_grouping):
    ledger = isolated_grouping.load()
    ledger["clumps"]["alpha"] = {"name": "Alpha", "description": "", "confidence": 1.0}
    assert grouping_store.settle(ledger, "x", "alpha")["ok"] is False
    assert grouping_store.settle(ledger, "x", "nope", create=True)["ok"] is False
    assert grouping_store.settle(ledger, "x", "alpha", create=True)["ok"] is True
    assert ledger["statuses"]["x"] == {"status": "settled", "clump": "alpha",
                                       "confidence": None, "why": "manual"}
    assert grouping_store.summary(ledger)["counts"]["settled"] == 1


def test_plan_heals_a_hand_written_file(isolated_plan):
    isolated_plan._PLAN_FILE.write_text(json.dumps({"hubs": {"h": {"absorbs": ["r"]}}}),
                                        encoding="utf-8")
    plan = plan_store.get_plan()
    assert plan["hubs"]["h"]["boundary"] == "" and plan["hubs"]["h"]["wikidata_id"] is None
    assert plan["keeps"] == [] and plan["archives"] == {}
    assert plan_store.get_plan()["hubs"]["h"]["absorbs"] == ["r"]  # read fresh, not cached
