"""The semantic assignment: a leaf -> a Wikidata concept."""
import json

import pytest

from services import semantics


@pytest.fixture(autouse=True)
def isolated_semantics(tmp_path, monkeypatch):
    """The cache db and the assignment file, both in a tmp dir."""
    monkeypatch.setattr(semantics, "_HOME", tmp_path)
    monkeypatch.setattr(semantics, "_CACHE_DB", tmp_path / "semantics.db")
    monkeypatch.setattr(semantics, "_ASSIGN_FILE", tmp_path / "semantics.json")
    return semantics


def test_assign_records_the_concept_and_its_parents(isolated_semantics, monkeypatch):
    monkeypatch.setattr(isolated_semantics, "describe", lambda qid: {
        "qid": qid, "label": "tabletop role-playing game", "description": "form of role-playing game",
        "sitelinks": 29, "parents": [{"qid": "Q160738", "label": "role-playing game"}]})
    entry = isolated_semantics.assign("tabletop-role-playing", "Q1643932")
    assert entry["label"] == "tabletop role-playing game"
    assert entry["parents"] == [{"qid": "Q160738", "label": "role-playing game"}]
    assert isolated_semantics.load_assignments()["tabletop-role-playing"]["qid"] == "Q1643932"


def test_unassign_removes_the_leaf(isolated_semantics, monkeypatch):
    monkeypatch.setattr(isolated_semantics, "describe", lambda qid: {
        "qid": qid, "label": "x", "description": "", "sitelinks": 1, "parents": []})
    isolated_semantics.assign("leaf-a", "Q1")
    isolated_semantics.unassign("leaf-a")
    assert isolated_semantics.load_assignments() == {}


def test_load_assignments_survives_a_corrupt_file(isolated_semantics):
    isolated_semantics._ASSIGN_FILE.write_text("{not json", encoding="utf-8")
    assert isolated_semantics.load_assignments() == {}


def test_suggest_ranks_by_name_and_centroid(isolated_semantics, monkeypatch):
    """Two candidates; one matches the leaf name, the other the repos."""
    monkeypatch.setattr(isolated_semantics, "_candidates", lambda term, limit=12: ["Q1", "Q2"])
    monkeypatch.setattr(isolated_semantics, "_details", lambda qids: {
        "Q1": {"label": "containerization", "description": "isolated execution", "sitelinks": 24},
        "Q2": {"label": "spreadsheet", "description": "table program", "sitelinks": 68}})
    monkeypatch.setattr(isolated_semantics, "_vocabulary", lambda: {})
    monkeypatch.setattr(isolated_semantics, "_embed", lambda texts: [
        [1.0, 0.0] if "search_query" in texts[0] else
        ([1.0, 0.0] if "containerization" in texts[0] else [0.0, 1.0]) for _ in texts])
    monkeypatch.setattr(isolated_semantics, "_repo_vectors", lambda repos: {})
    monkeypatch.setattr(isolated_semantics, "_concept_vectors", lambda concepts: {
        "Q1": [1.0, 0.0], "Q2": [0.0, 1.0]})
    monkeypatch.setattr(isolated_semantics, "_cos", lambda a, b: a[0] * b[0] + a[1] * b[1])

    out = isolated_semantics.suggest({"name": "Containerization", "description": "", "repos": []})
    assert out[0]["qid"] == "Q1"
    assert out[0]["label"] == "containerization"
    assert out[0]["score"] > out[1]["score"]


def test_suggest_drops_candidates_without_an_english_label(isolated_semantics, monkeypatch):
    monkeypatch.setattr(isolated_semantics, "_candidates", lambda term, limit=12: ["Q1", "Q2"])
    monkeypatch.setattr(isolated_semantics, "_details", lambda qids: {
        "Q1": {"label": "Q1", "description": "", "sitelinks": 99},   # no English label
        "Q2": {"label": "genealogy", "description": "study of families", "sitelinks": 104}})
    monkeypatch.setattr(isolated_semantics, "_vocabulary", lambda: {})
    monkeypatch.setattr(isolated_semantics, "_embed", lambda texts: [[1.0, 0.0] for _ in texts])
    monkeypatch.setattr(isolated_semantics, "_repo_vectors", lambda repos: {})
    monkeypatch.setattr(isolated_semantics, "_concept_vectors", lambda concepts: {
        q: [1.0, 0.0] for q in concepts})

    out = isolated_semantics.suggest({"name": "Genealogy", "repos": []})
    assert [c["qid"] for c in out] == ["Q2"]


def test_ancestors_walks_up_the_hierarchy(isolated_semantics, monkeypatch):
    parents = {"Q1643932": [{"qid": "Q160738", "label": "role-playing game"}],
               "Q160738": [{"qid": "Q11410", "label": "game"}]}
    monkeypatch.setattr(isolated_semantics, "_parents", lambda qid: parents.get(qid, []))
    out = isolated_semantics.ancestors("Q1643932", depth=3)
    assert [p["qid"] for p in out] == ["Q160738", "Q11410"]
    assert out[1]["label"] == "game"


def test_the_assignment_file_is_json(isolated_semantics, tmp_path):
    isolated_semantics._ASSIGN_FILE.write_text(json.dumps({"a": {"qid": "Q1"}}), encoding="utf-8")
    assert isolated_semantics.load_assignments() == {"a": {"qid": "Q1"}}
