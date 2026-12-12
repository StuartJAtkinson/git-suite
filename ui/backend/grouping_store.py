"""
grouping_store.py — the durable grouping ledger.

One row per repo: its mark (unsettled / proposed / settled / ambiguous) and
the leaf ("clump") it belongs to. Reads/writes ~/.git-suite/grouping.json
beside plan.json. Portfolio-scoped, so it survives restarts. It is the source
of truth for tools/bootstrap_lists.py (the GitHub User Lists) and the Lists
view.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path

log = logging.getLogger(__name__)

_HOME = Path(os.environ.get("GIT_SUITE_HOME", str(Path.home() / ".git-suite")))
_FILE = _HOME / "grouping.json"
_LOCK = threading.Lock()

STATUSES = {"unsettled", "proposed", "settled", "ambiguous"}


def _seed() -> dict:
    return {
        "statuses": {},   # repo_key -> {status, clump, confidence, why}
        "clumps": {},     # slug -> {name, description, confidence}
        "leaf_order": [], # the leaf slugs in the order the user arranged them
        "answers": [],
        "pending": [],
        "round": 0,
        "floor": 0.85,
    }


def load() -> dict:
    """Return the ledger, healing any missing top-level keys. Never raises —
    a corrupt file falls back to the empty seed (like plan_store)."""
    with _LOCK:
        try:
            if _FILE.exists():
                d = json.loads(_FILE.read_text(encoding="utf-8"))
                for k, v in _seed().items():
                    d.setdefault(k, v)
                return d
        except Exception as exc:  # corrupt file — fall back to seed, don't crash
            log.warning("grouping.json unreadable (%s); using seed", exc)
        return _seed()


def save(ledger: dict) -> None:
    with _LOCK:
        _HOME.mkdir(exist_ok=True)
        _FILE.write_text(json.dumps(ledger, indent=2, ensure_ascii=False),
                         encoding="utf-8")
    try:
        os.chmod(_FILE, 0o600)
    except OSError:
        pass  # no-op on Windows


def reset() -> dict:
    ledger = _seed()
    save(ledger)
    return ledger


def ordered_leaves(ledger: dict) -> list[str]:
    """Leaf slugs in the order the user arranged them. Leaves they have not
    ordered yet follow, by name — no leaf is ever hidden by the ordering."""
    clumps = ledger["clumps"]
    order = [s for s in ledger.get("leaf_order", []) if s in clumps]
    rest = sorted((s for s in clumps if s not in set(order)), key=lambda s: clumps[s].get("name", s).lower())
    return order + rest


def set_leaf_order(ledger: dict, slugs: list[str]) -> list[str]:
    """Record the user's arrangement of the leaves. Slugs that do not exist are
    ignored, so a stale client cannot corrupt the ledger."""
    clumps = ledger["clumps"]
    kept = [s for s in slugs if s in clumps]
    ledger["leaf_order"] = kept
    return kept


def summary(ledger: dict | None = None) -> dict:
    """Traffic-light rollup: how many repos are still moving vs settled."""
    ledger = ledger or load()
    counts = {s: 0 for s in STATUSES}
    for s in ledger["statuses"].values():
        counts[s.get("status", "unsettled")] += 1
    return {
        "counts": counts,
        "clumps": len(ledger["clumps"]),
        "round": ledger["round"],
        "floor": ledger["floor"],
    }


def settle(ledger: dict, repo: str, clump: str | None, *, create: bool = False) -> dict:
    """Force a repo's mark: settle it into `clump`, or unplace it (None).
    With create=True a repo the ledger has never seen is added."""
    if repo not in ledger["statuses"] and not create:
        return {"ok": False, "error": f"unknown repo {repo!r}"}
    if clump and clump not in ledger["clumps"]:
        return {"ok": False, "error": f"unknown clump {clump!r}"}
    ledger["statuses"][repo] = {
        "status": "settled" if clump else "unsettled",
        "clump": clump,
        "confidence": None,
        "why": "manual",
    }
    return {"ok": True, "summary": summary(ledger)}
