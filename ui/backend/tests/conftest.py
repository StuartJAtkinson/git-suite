"""Shared fixtures. Tests isolate plan.json, grouping.json and state.db into
tmp dirs so they never touch the real ~/.git-suite."""
import asyncio
import sys
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parent.parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """database backed by a throwaway sqlite file with the schema applied."""
    import database
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "state.db")
    asyncio.run(database.init_db())
    return database


@pytest.fixture
def isolated_plan(tmp_path, monkeypatch):
    """plan_store backed by a throwaway plan.json (the test writes the plan)."""
    import plan_store
    monkeypatch.setattr(plan_store, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(plan_store, "_PLAN_FILE", tmp_path / "plan.json")
    return plan_store


@pytest.fixture(autouse=True)
def isolated_grouping(tmp_path, monkeypatch):
    """grouping_store backed by a throwaway grouping.json. Autouse so no test
    can reach — and overwrite — the real ledger."""
    import grouping_store
    monkeypatch.setattr(grouping_store, "_HOME", tmp_path)
    monkeypatch.setattr(grouping_store, "_FILE", tmp_path / "grouping.json")
    grouping_store.reset()
    return grouping_store
