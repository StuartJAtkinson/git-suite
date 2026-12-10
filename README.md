# git-suite

**Canonical home:** https://github.com/StuartJAtkinson/git-suite

A local cockpit for a GitHub portfolio that has been grouped into **domain hubs**.
It reads three stores and shows them five ways:

| Store | What it holds |
|---|---|
| `~/.git-suite/grouping.json` | the ledger — every owned repo and star, filed into a leaf |
| `~/.git-suite/plan.json` | which owned repos are hub leaders, satellites of a hub, or standalone keeps |
| `~/.git-suite/state.db` | the last snapshot of GitHub: owned repos (public + private) and stars |

git-suite **stores no credentials and runs no AI**. The GitHub token comes from
`gh auth token` (or `GH_TOKEN`) at request time. The analysis lives in each hub
repo's own `ISSUES.md` / `ROADMAP.md`, written by whoever works on that repo —
git-suite reads those files and shows them next to the portfolio.

## The five views

| View | What it answers |
|---|---|
| **Lists** | Every repo and star by leaf, with drift: what is new and unlisted, what is gone. Change a repo's leaf here; `tools/bootstrap_lists.py` syncs the leaves to GitHub User Lists. |
| **Hubs & Satellites** | Each owned repo's role — hub leader, satellite, keep — with its local checkout, leaf and last push. |
| **Features** | What each hub still needs, read from the open items in its `ISSUES.md`. |
| **Distribute** | The prioritised (`[P1]`–`[P3]`) work across every hub, in order, with a launch prompt to copy for the hub's own repo. |
| **Semantics** | The Wikidata concept behind each leaf. Candidates come from Wikidata and are ranked by the leaf's own words, its embeddings and its repos; you confirm the one that fits. |
| **Domain Suite** | The software each domain is heading towards: the hub's scope and boundary, what it builds on, cross-hub flows, satellites, open items, and its `ROADMAP.md`. |

## Semantic anchors

Each leaf can be assigned a Wikidata concept — the formal thing the group *is*,
not just the repos in it. The candidates come from Wikidata (labels, subclass
hierarchy) and are ranked by a synthesis of signals: how much of the concept's
label the leaf's own words cover, the leaf's embedding, and what its repos
point at. The embeddings are computed locally by Ollama
(`ollama pull nomic-embed-text`) — no API key, nothing leaves the machine.

```bash
ollama pull nomic-embed-text
```

An agent can drive the same thing over MCP (`python -m mcp_server`): see
[MCP.md](./MCP.md).

## Running it

Local dev only. Two processes:

```bash
# backend (port 2801)
cd ui/backend
pip install -r requirements-dev.txt
python -m uvicorn main:app --port 2801

# frontend (port 2173, proxies /api to :2801)
cd ui/frontend
npm install
npm run dev
```

Open `http://localhost:2173`. **Refresh GitHub** re-snapshots owned repos and stars
(needs `gh auth login` or `GH_TOKEN`); everything else works off the last snapshot.

`GIT_SUITE_HOME` overrides `~/.git-suite`; `GIT_SUITE_REPOS` overrides the folder of
local checkouts (default `~/Github`).

### Tests

```bash
cd ui/backend && python -m pytest
```

## Layout

```
ui/backend/
  main.py            FastAPI app: one router, /health
  routers/suite.py   GET /api/suite · POST /api/ledger/settle · POST /api/refresh
                     GET/POST/DELETE /api/semantics…
  grouping_store.py  the ledger (grouping.json)
  plan_store.py      the plan (plan.json)
  database.py        SQLite schema: repos, starred_repo, scan_meta
  mcp_server.py      the MCP server (stdio): the ledger and the anchors
  services/github.py read-only GitHub REST: owned repos, stars, token check
  services/semantics.py  Wikidata candidates + local Nomic embeddings
ui/frontend/src/
  routes/            lists · hubs · features · distribute · semantics · suite
  lib/               api.js, stores.js (shared payload), Repo.svelte, Issue.svelte
tools/
  bootstrap_lists.py ledger -> GitHub User Lists
  game_template/     the universal game-<title> template (Info · Checklists · Mods)
```

State: `~/.git-suite/plan.json` (the plan), `~/.git-suite/grouping.json` (the
ledger), `~/.git-suite/semantics.json` (confirmed anchors),
`~/.git-suite/semantics.db` (the Wikidata/embedding cache — derived, safe to
delete), `~/.git-suite/state.db` (the GitHub snapshot).

## Documentation

- [ui/ROADMAP.md](./ui/ROADMAP.md) — how the app is put together; read this one first.
- [TAXONOMY.md](./TAXONOMY.md) — the leaf tree and the hub leaders, walked by hand.
- [GROUPING.md](./GROUPING.md) — the ledger: what a leaf is and how repos get filed.
- [ISSUES.md](./ISSUES.md) — running open/resolved issue log.
- [UX.md](./UX.md) — the UI's visual conventions.

---

*Last updated: 2026-12-08 — refactored from the nine-stage pipeline (Setup → Scan →
Cluster → Own → Order → Triage → Execute → Install → Summary) into the five views
above. Removed: in-app LLM and embedding chains, API-key and PAT storage, fork
promotion, hub-repo/README generation, the Wikidata install DAG, the drift
scheduler, and the MCP server. The portfolio data (`grouping.json`, `plan.json`,
the GitHub snapshot) was kept as-is.*
