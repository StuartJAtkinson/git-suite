"""
suite.py — the one API behind the five cockpit views.

    GET  /api/suite           ledger + GitHub snapshot + plan + local hub docs
    POST /api/ledger/settle   file a repo into a leaf, unplace it, or forget it
    POST /api/refresh         re-snapshot owned repos + stars from GitHub

git-suite stores no credentials: the GitHub token comes from GH_TOKEN /
GITHUB_LISTS_TOKEN or `gh auth token` at request time. Analysis is not done
here — it lives in each hub repo's ISSUES.md / ROADMAP.md, written by whoever
works on that repo.
"""
from __future__ import annotations

import collections
import json
import logging
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import grouping_store
import plan_store
from database import get_db
from services import considerations, semantics
from services.github import GitHubAuthError, list_repos, list_starred, validate_token

log = logging.getLogger(__name__)
router = APIRouter()


@router.get("/considerations")
def list_considerations():
    return considerations.records()

_ROOT = Path(__file__).resolve().parents[3]  # repo root — TAXONOMY.md lives there
REPOS_ROOT = Path(os.environ.get("GIT_SUITE_REPOS", str(Path.home() / "Github")))

_ITEM = re.compile(r"^- \[( |x)\] (.+)$")
_BOLD = re.compile(r"^\*\*(?:\[(P[123])\]\s*)?(.+?)\*\*(?:\s*—\s*(.*))?$")


# ── helpers ─────────────────────────────────────────────────────────────────

def _read(path: Path, limit: int = 200_000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError:
        return ""


def _topics(raw) -> list[str]:
    try:
        return json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []


def parse_issues(text: str) -> dict:
    """Open items (unticked checkbox) with their optional [P1]-[P3] priority,
    plus counts of resolved items and of 'Needs input' bullets."""
    open_items: list[dict] = []
    resolved = needs_input = 0
    section = ""
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:].strip().lower()
            continue
        m = _ITEM.match(line)
        if m:
            if m.group(1) == "x":
                resolved += 1
                continue
            bold = _BOLD.match(m.group(2))
            if bold:
                priority, title, detail = bold.group(1), bold.group(2), bold.group(3) or ""
            else:
                priority = None
                title, _, detail = m.group(2).partition(" — ")
            open_items.append({"priority": priority, "title": title, "detail": detail})
        elif line.startswith("- ") and "needs input" in section:
            needs_input += 1
    return {"open": open_items, "resolved": resolved, "needs_input": needs_input}


def _flows() -> list[dict]:
    """Cross-hub feature flows: the table under 'Cross-hub feature flows' in
    TAXONOMY.md, so the doc stays the one place they are written down."""
    _, _, tail = _read(_ROOT / "TAXONOMY.md").partition("Cross-hub feature flows")
    rows = re.findall(r"^\|([^|]+)\|([^|]+)\|([^|]+)\|\s*$", tail, re.M)
    return [
        {"from": a.strip(), "to": b.strip(), "feature": c.strip()}
        for a, b, c in rows
        if a.strip() != "From" and not set(a.strip()) <= set("-: ")
    ]


def _local_dirs(root: Path, names: set[str]) -> dict[str, Path]:
    """repo name -> local checkout. Folder names normally match the repo; a
    renamed folder is matched by its origin remote ("SJA Addon" -> wow-sja-addon)."""
    if not root.is_dir():
        return {}
    dirs = {d.name: d for d in root.iterdir() if d.is_dir() and not d.name.startswith(".")}
    missing = names - dirs.keys()
    for d in list(dirs.values()):
        if not missing:
            break
        if d.name in names:
            continue
        url = subprocess.run(["git", "-C", str(d), "remote", "get-url", "origin"],
                             capture_output=True, text=True).stdout.strip()
        name = url.removesuffix(".git").rsplit("/", 1)[-1]
        if name in missing:
            dirs[name] = d
            missing.discard(name)
    return {n: d for n, d in dirs.items() if n in names}


def _hub_docs(hub: str, dirs: dict[str, Path]) -> dict:
    """What the hub's local checkout says about it: ISSUES.md, ROADMAP.md, and
    any staged reference/ or campaigns/ folders waiting to be absorbed."""
    d = dirs.get(hub)
    if d is None:
        return {"local": False, "issues": {"open": [], "resolved": 0, "needs_input": 0},
                "roadmap": "", "staged": []}
    return {
        "local": True,
        "issues": parse_issues(_read(d / "ISSUES.md")),
        "roadmap": _read(d / "ROADMAP.md"),
        "staged": sorted(p.name for p in d.iterdir()
                         if p.is_dir() and p.name in ("reference", "campaigns")),
    }


def _token() -> str:
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_LISTS_TOKEN")
    if not token and shutil.which("gh"):
        token = subprocess.run(["gh", "auth", "token"], capture_output=True,
                               text=True, timeout=10).stdout.strip()
    if not token:
        raise HTTPException(status_code=400,
                            detail="No GitHub token — run `gh auth login` or set GH_TOKEN")
    return token


async def _snapshot() -> tuple[dict, list[dict], list[dict]]:
    """(scan meta, owned repo rows, starred repo rows) from the last refresh."""
    async for db in get_db():
        meta = await db.execute_fetchall(
            "SELECT * FROM scan_meta ORDER BY started_at DESC LIMIT 1")
        owned = await db.execute_fetchall(
            "SELECT * FROM repos WHERE scan_id = ?", (meta[0]["scan_id"],)) if meta else []
        stars = await db.execute_fetchall("SELECT * FROM starred_repo")
    return (dict(meta[0]) if meta else {}), [dict(r) for r in owned], [dict(s) for s in stars]


def _row(key: str, kind: str, src: dict | None, entry: dict | None) -> dict:
    src = src or {}
    entry = entry or {}
    return {
        "key": key,
        "kind": kind,  # owned | star
        "name": src.get("name") or key.rsplit("/", 1)[-1],
        "leaf": entry.get("clump"),
        "status": entry.get("status"),
        "confidence": entry.get("confidence"),
        "description": src.get("aim") or src.get("description") or "",
        "url": src.get("url") or "",
        "language": src.get("language") or "",
        "stars": src.get("stars") or 0,
        "archived": bool(src.get("archived")),
        "fork": bool(src.get("is_fork")),
        "private": src.get("visibility") == "private",
        "pushed_at": src.get("pushed_at") or "",
        "topics": _topics(src.get("topics")),
        "size": src.get("size") or 0,
        "live": bool(src),
    }


# ── routes ──────────────────────────────────────────────────────────────────

@router.get("/suite")
async def get_suite():
    meta, owned, stars = await _snapshot()
    ledger = grouping_store.load()
    statuses, clumps = ledger["statuses"], ledger["clumps"]
    anchors = semantics.load_assignments()
    plan = plan_store.get_plan()
    hubs = plan["hubs"]

    role: dict[str, tuple[str, str | None]] = {h: ("hub", h) for h in hubs}
    for hub, hmeta in hubs.items():
        for repo in hmeta.get("absorbs", []):
            role[repo] = ("satellite", hub)
    for repo in plan.get("keeps", []):
        role.setdefault(repo, ("keep", None))

    owned_by = {r["name"]: r for r in owned}
    star_by = {s["full_name"]: s for s in stars}
    rows = [
        _row(name, "owned", src, statuses.get(name))
        for name, src in owned_by.items()
    ] + [
        _row(full_name, "star", src, statuses.get(full_name))
        for full_name, src in star_by.items()
    ]
    rows += [
        _row(key, "star" if "/" in key else "owned", None, entry)
        for key, entry in statuses.items()
        if key not in owned_by and key not in star_by
    ]
    for r in rows:
        r["role"], r["hub"] = role.get(r["key"], (None, None))

    dirs = _local_dirs(REPOS_ROOT, {r["key"] for r in rows if r["kind"] == "owned"})
    for r in rows:
        r["local"] = r["key"] in dirs

    hub_rows = []
    for name, hmeta in hubs.items():
        entry = statuses.get(name, {})
        leaf = entry.get("clump")
        hub_rows.append({
            "name": name,
            "leaf": leaf,
            "leaf_name": clumps.get(leaf, {}).get("name", leaf or ""),
            "description": hmeta.get("description", ""),
            "boundary": hmeta.get("boundary", ""),
            "alternatives": hmeta.get("alternatives", {"oss": [], "commercial": []}),
            "satellites": list(hmeta.get("absorbs", [])),
            **_hub_docs(name, dirs),
        })
    # Hubs keep the order the plan file gives them; the app imposes none.

    return {
        "snapshot": {
            "scanned_at": meta.get("finished_at") or meta.get("started_at"),
            "owned": len(owned),
            "stars": len(stars),
        },
        "leaves": [{"slug": s, "name": clumps[s].get("name", s), "description": clumps[s].get("description", ""),
                    "concept": anchors.get(s)}
                   for s in grouping_store.ordered_leaves(ledger)],
        "repos": sorted(rows, key=lambda r: r["key"].lower()),
        "hubs": hub_rows,
        "flows": _flows(),
    }


class SettleRequest(BaseModel):
    repo: str
    clump: str | None = None


class LeafOrderRequest(BaseModel):
    slugs: list[str]


@router.post("/ledger/leaf-order")
async def leaf_order(body: LeafOrderRequest):
    """Record the order the user arranged the leaves in. The order is theirs,
    not the app's — so it is stored, not recomputed from any rule."""
    ledger = grouping_store.load()
    kept = grouping_store.set_leaf_order(ledger, body.slugs)
    grouping_store.save(ledger)
    return {"leaf_order": kept}


@router.post("/ledger/settle")
async def settle(body: SettleRequest):
    """File a live repo into a leaf (clump), or unplace it (clump=null). A repo
    that is no longer on GitHub can only be forgotten: its ledger row is dropped."""
    _, owned, stars = await _snapshot()
    live = {r["name"] for r in owned} | {s["full_name"] for s in stars}
    ledger = grouping_store.load()
    if body.repo not in live:
        if body.clump is not None or body.repo not in ledger["statuses"]:
            raise HTTPException(status_code=404,
                                detail=f"{body.repo} is not in the GitHub snapshot — refresh first")
        ledger["statuses"].pop(body.repo)
        grouping_store.save(ledger)
        return {"ok": True, "forgotten": body.repo}
    res = grouping_store.settle(ledger, body.repo, body.clump, create=True)
    if not res["ok"]:
        raise HTTPException(status_code=404, detail=res["error"])
    grouping_store.save(ledger)
    return res


class AssignRequest(BaseModel):
    leaf: str
    qid: str


@router.get("/semantics")
async def get_semantics():
    """The semantic anchors: which Wikidata concept each leaf is assigned."""
    return {"assignments": semantics.load_assignments()}


@router.get("/semantics/{leaf}/suggest")
async def suggest_semantics(leaf: str, k: int = 6):
    """Candidate concepts for a leaf, ranked by the leaf's name and by what
    its repos actually hold."""
    _, owned, stars = await _snapshot()
    ledger = grouping_store.load()
    clump = ledger["clumps"].get(leaf)
    if clump is None:
        raise HTTPException(status_code=404, detail=f"unknown leaf {leaf!r}")
    meta = {r["name"]: r for r in owned}
    meta.update({s["full_name"]: s for s in stars})
    members = [k for k, s in ledger["statuses"].items() if s.get("clump") == leaf]
    repos = []
    for key in members:
        m = meta.get(key)
        if not m:
            continue
        repos.append({"key": key, "text": f"{m.get('aim') or m.get('description') or ''} "
                                           f"{m.get('language') or ''} {' '.join(_topics(m.get('topics')))}"})
    topics = [t for t, n in collections.Counter(
        t for r in repos for t in _topics(meta[r["key"]].get("topics"))).most_common(4) if n >= 4]
    profile = {"name": clump.get("name", leaf), "description": clump.get("description", ""),
               "topics": topics, "repos": repos}
    try:
        candidates = semantics.suggest(profile, k=k)
    except semantics.SemanticsError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return {"leaf": leaf, "candidates": candidates}


@router.post("/semantics/assign")
async def assign_semantics(body: AssignRequest):
    """Confirm a Wikidata concept for a leaf."""
    try:
        entry = semantics.assign(body.leaf, body.qid)
    except semantics.SemanticsError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return entry


@router.delete("/semantics/{leaf}")
async def unassign_semantics(leaf: str):
    semantics.unassign(leaf)
    return {"leaf": leaf, "assigned": False}


@router.post("/refresh")
async def refresh():
    """Replace the snapshot with live GitHub: every owned repo (public and
    private) and every starred repo."""
    token = _token()
    try:
        me = (await validate_token(token))["login"]
        owned = [
            (r["name"], r.get("full_name"), r.get("description") or "", r.get("html_url", ""),
             "private" if r.get("private") else "public", r.get("language") or "",
             r.get("stargazers_count") or 0, 1 if r.get("fork") else 0, r.get("pushed_at") or "",
             json.dumps(r.get("topics") or []), 1 if r.get("archived") else 0, r.get("size") or 0)
            async for r in list_repos(token)
        ]
        stars = [
            (s.get("full_name", ""), s.get("name", ""), (s.get("owner") or {}).get("login", ""),
             s.get("description") or "", json.dumps(s.get("topics") or []), s.get("language") or "",
             s.get("stargazers_count") or 0, s.get("pushed_at") or "", 1 if s.get("archived") else 0,
             s.get("html_url") or "")
            async for s in list_starred(token)
            if (s.get("owner") or {}).get("login") != me  # starring your own repo is not an alternative
        ]
    except GitHubAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc))

    scan_id = str(uuid.uuid4())
    async for db in get_db():
        await db.execute("DELETE FROM repos")
        await db.execute("DELETE FROM scan_meta")
        await db.execute("DELETE FROM starred_repo")
        await db.execute(
            "INSERT INTO scan_meta (scan_id, session_id, repo_count, finished_at) "
            "VALUES (?, '', ?, datetime('now'))", (scan_id, len(owned)))
        await db.executemany(
            "INSERT OR REPLACE INTO repos (scan_id, name, full_name, aim, url, visibility, "
            "language, stars, is_fork, pushed_at, topics, archived, size) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(scan_id, *r) for r in owned])
        await db.executemany(
            "INSERT OR REPLACE INTO starred_repo (full_name, name, owner, description, topics, "
            "language, stars, pushed_at, archived, url) VALUES (?,?,?,?,?,?,?,?,?,?)", stars)
        await db.commit()
    log.info("refresh: %d owned, %d starred for %s", len(owned), len(stars), me)
    return {"owned": len(owned), "stars": len(stars)}
