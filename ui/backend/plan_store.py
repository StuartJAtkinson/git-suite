"""
plan_store.py — the canonical plan (~/.git-suite/plan.json).

The plan is data, not code: which owned repos are hub leaders, which are
satellites of a hub, and which are standalone keeps. It is edited by hand or
by an agent; this module only loads and heals it.

    {
      "hubs": {
        "<leader repo>": {
          "priority": int|null, "description": str, "boundary": str,
          "absorbs": [repo, ...],
          "alternatives": {"oss": [...], "commercial": [...]},
          "wikidata_id": str|null
        }
      },
      "archives": { "<repo>": "<hub|null>" },
      "keeps":    [repo, ...]
    }
"""
from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path

log = logging.getLogger(__name__)

_CONFIG_DIR = Path(os.environ.get("GIT_SUITE_HOME", str(Path.home() / ".git-suite")))
_PLAN_FILE = _CONFIG_DIR / "plan.json"
_LOCK = threading.Lock()


def _seed_plan() -> dict:
    return {"hubs": {}, "archives": {}, "keeps": []}


def _heal(plan: dict) -> dict:
    """Structural-only self-heal: ensure the top-level keys and per-hub fields
    exist so older plan.json files keep working, without ever inventing content.
    Drops legacy keys from older plans."""
    plan.setdefault("hubs", {})
    plan.setdefault("archives", {})
    plan.setdefault("keeps", [])
    for key in ("layer_names", "forbids"):
        plan.pop(key, None)
    for hub in plan["hubs"].values():
        hub.pop("layer", None)
        hub.setdefault("priority", None)
        hub.setdefault("description", "")
        hub.setdefault("boundary", "")
        hub.setdefault("alternatives", {"oss": [], "commercial": []})
        hub.setdefault("absorbs", [])
        hub.setdefault("wikidata_id", None)
    return plan


def get_plan() -> dict:
    """Return the current canonical plan (always read fresh from disk)."""
    with _LOCK:
        try:
            if _PLAN_FILE.exists():
                return _heal(json.loads(_PLAN_FILE.read_text(encoding="utf-8")))
        except Exception as exc:  # corrupt file — fall back to seed, don't crash
            log.warning("plan.json unreadable (%s); using seed", exc)
        return _seed_plan()
