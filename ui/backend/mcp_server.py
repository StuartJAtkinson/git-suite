"""
mcp_server.py — the MCP (Model Context Protocol) server for git-suite.

stdio transport; an agent (Claude Code, opencode, …) drives the portfolio
through tools and resources, backed by the same stores the FastAPI routers
use — this file holds no grouping logic.

Run (from ui/backend, same GIT_SUITE_HOME as the app):

    python -m mcp_server

Surface:

    resources  gitsuite://ledger, gitsuite://summary, gitsuite://clumps/{slug},
               gitsuite://semantics
    tools      list_repos, file_repo, unfile_repo, suggest_concept,
               assign_concept, unassign_concept
"""
from __future__ import annotations

import json

from mcp.server.mcpserver import MCPServer

import grouping_store
import plan_store
from services import considerations, semantics
from routers.suite import REPOS_ROOT, _local_dirs, _read

server = MCPServer(
    name="git-suite",
    title="git-suite portfolio",
    version="0.2.0",
    description=(
        "Operate git-suite's portfolio: read the grouping ledger and the plan, "
        "file repos into leaves, and assign each leaf a Wikidata concept."
    ),
    instructions=(
        "Read gitsuite://summary for the rollup and gitsuite://ledger for every "
        "repo's mark. Use file_repo to move a repo between leaves (a settled "
        "repo stays where it is). Use suggest_concept to see the Wikidata "
        "candidates for a leaf, then assign_concept to confirm one."
    ),
)


# ── resources ───────────────────────────────────────────────────────────────

@server.resource("gitsuite://ledger", description="Full grouping ledger: per-repo status, clumps, pending deltas, answers.")
def read_ledger() -> str:
    return json.dumps(grouping_store.load(), ensure_ascii=False, indent=2)


@server.resource("gitsuite://summary", description="Traffic-light rollup: counts, clump count, round, floor.")
def read_summary() -> str:
    return json.dumps(grouping_store.summary(), ensure_ascii=False, indent=2)


@server.resource("gitsuite://clumps/{slug}", description="One clump: name/description/confidence plus its member repos.")
def read_clump(slug: str) -> str:
    ledger = grouping_store.load()
    clump = ledger["clumps"].get(slug)
    if clump is None:
        return json.dumps({"error": f"unknown clump {slug!r}"})
    members = grouping_store.members_of(ledger, slug)
    return json.dumps({"slug": slug, **clump, "members": members},
                      ensure_ascii=False, indent=2)


@server.resource("gitsuite://semantics", description="The semantic anchors: leaf -> Wikidata concept.")
def read_semantics() -> str:
    return json.dumps(semantics.load_assignments(), ensure_ascii=False, indent=2)


@server.resource("gitsuite://plan", description="The plan: hubs, their satellites, archives and keeps.")
def read_plan() -> str:
    return json.dumps(plan_store.get_plan(), ensure_ascii=False, indent=2)


# ── tools ───────────────────────────────────────────────────────────────────

@server.resource("gitsuite://considerations", description="Local project proposals and approved decisions.")
def read_considerations() -> str:
    return json.dumps(considerations.records(), ensure_ascii=False)


@server.tool(description="Check a proposed project against local hubs before scaffolding. Advisory only.")
def consider_project(title: str, outcome: str, caller: str) -> dict:
    hubs = plan_store.get_plan()["hubs"]
    dirs = _local_dirs(REPOS_ROOT, set(hubs))
    sources = (
        (name, f"{name}/{filename}", _read(folder / filename))
        for name, folder in dirs.items()
        for filename in ("README.md", "ROADMAP.md", "ISSUES.md")
    )
    return considerations.consider(title, outcome, caller, sources)


@server.tool(description="Record a human-approved project decision and rationale. Does not create projects or issues.")
def record_decision(id: str, action: str, rationale: str, target: str | None = None) -> dict:
    return considerations.decide(id, action, rationale, target)

@server.tool(description="List the repos in a leaf (clump), or every leaf with its member count.")
def list_repos(clump: str | None = None) -> dict:
    ledger = grouping_store.load()
    if clump is None:
        return {"clumps": {slug: len(grouping_store.members_of(ledger, slug))
                           for slug in sorted(ledger["clumps"])}}
    if clump not in ledger["clumps"]:
        return {"error": f"unknown clump {clump!r}"}
    return {"clump": clump, "members": grouping_store.members_of(ledger, clump)}


@server.tool(description="File a repo into a leaf, or unplace it (clump=null).")
def file_repo(repo: str, clump: str | None = None) -> dict:
    ledger = grouping_store.load()
    res = grouping_store.settle(ledger, repo, clump, create=True)
    if not res["ok"]:
        return res
    grouping_store.save(ledger)
    return res


@server.tool(description="Suggest Wikidata concepts for a leaf, ranked by the leaf's name and by the repos it holds.")
def suggest_concept(clump: str, k: int = 6) -> dict:
    ledger = grouping_store.load()
    if clump not in ledger["clumps"]:
        return {"error": f"unknown clump {clump!r}"}
    members = grouping_store.members_of(ledger, clump)
    name = ledger["clumps"][clump].get("name", clump)
    repos = [{"key": m, "text": m} for m in members]
    try:
        candidates = semantics.suggest({"name": name, "repos": repos}, k=k)
    except semantics.SemanticsError as exc:
        return {"error": str(exc)}
    return {"clump": clump, "candidates": candidates}


@server.tool(description="Confirm a Wikidata Q-id as the concept for a leaf.")
def assign_concept(clump: str, qid: str) -> dict:
    try:
        return semantics.assign(clump, qid)
    except semantics.SemanticsError as exc:
        return {"error": str(exc)}


@server.tool(description="Remove the Wikidata concept assigned to a leaf.")
def unassign_concept(clump: str) -> dict:
    semantics.unassign(clump)
    return {"clump": clump, "assigned": False}


if __name__ == "__main__":
    server.run(transport="stdio")
