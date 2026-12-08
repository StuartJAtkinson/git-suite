# git-suite UI — Architecture & Usage

A local cockpit over a GitHub portfolio that has already been grouped into domain
hubs. It answers five questions — what is in each list, what each owned repo is,
what each hub still needs, what to hand out next, and what each domain is heading
towards — and it does so by reading, not by deciding.

> Status: refactored 2026-12-08. The nine-stage pipeline this replaced (Setup →
> Scan → Cluster → Own → Order → Triage → Execute → Install → Summary) is gone,
> along with everything that only existed to serve it. This doc describes what
> exists now.

---

## Run it

```powershell
# backend (port 2801)
cd ui/backend
pip install -r requirements-dev.txt
python -m uvicorn main:app --port 2801

# frontend (port 2173) — separate terminal, proxies /api to :2801
cd ui/frontend
npm install
npm run dev          # http://localhost:2173
```

### Tests

```bash
cd ui/backend && python -m pytest
```

Health: `http://localhost:2801/health`. API docs: `/docs`.

---

## Principles

1. **The stores are the source of truth.** `grouping.json` (ledger), `plan.json`
   (roles), `state.db` (GitHub snapshot), and each hub repo's `ISSUES.md` /
   `ROADMAP.md`. The app reads them on every request; nothing is cached in memory.
2. **No secrets.** The GitHub token comes from `GH_TOKEN` / `GITHUB_LISTS_TOKEN`
   or `gh auth token` when a refresh is requested, and is never written down.
3. **No in-app AI.** Analysis is done by the agent or person working in the hub
   repo and recorded there. git-suite shows it; it does not generate it.
4. **Local checkouts count.** A hub's open items, roadmap and staged
   `reference/` · `campaigns/` folders are read from `GIT_SUITE_REPOS`
   (default `~/Github`). A folder whose name differs from the repo is matched by
   its `origin` remote.
5. **Outward actions stay deliberate.** The only write to GitHub-adjacent state is
   the snapshot refresh; the only write to the portfolio is filing a repo into a
   leaf. Syncing leaves to GitHub User Lists is `tools/bootstrap_lists.py`, run
   by hand.

---

## The five views

| Page | Reads | Does |
|---|---|---|
| **Lists** | ledger + snapshot | Every repo and star by leaf; search and filter (owned / stars / unlisted / gone); change a repo's leaf, unplace it, or forget a repo that is gone |
| **Hubs & Satellites** | plan + ledger + snapshot + local dirs | Per hub: its leaf, description, satellites with checkout / language / last push, staged folders, open items by priority. Plus keeps and any owned repo with no role |
| **Features** | hub `ISSUES.md` | Every open item per hub, with its `[P1]`–`[P3]` priority |
| **Distribute** | hub `ISSUES.md` | The prioritised items across all hubs, P1 first, with a launch prompt to copy for the hub's own repo |
| **Domain Suite** | plan + `TAXONOMY.md` + hub docs | One hub in depth: leaf, scope and boundary, OSS/commercial alternatives, cross-hub flows, satellites, open items, `ROADMAP.md` |

The nav's **Refresh GitHub** button replaces the snapshot with live GitHub
(owned repos, public and private, and stars) and reloads every view.

---

## API (`ui/backend/routers/suite.py`)

| Route | Purpose |
|---|---|
| `GET /api/suite` | The whole payload behind the five views: `snapshot`, `leaves`, `repos`, `hubs`, `flows` |
| `POST /api/ledger/settle` | `{repo, clump}` — file a live repo into a leaf, unplace it (`clump: null`), or forget a repo that is no longer on GitHub |
| `POST /api/refresh` | Re-snapshot owned repos and stars from GitHub |

`repos[]` rows carry: `key`, `kind` (owned / star), `leaf`, `status`, `role`,
`hub`, `local`, `live`, and the snapshot metadata (description, language, stars,
topics, archived, fork, private, pushed_at, size). `flows[]` is the
"Cross-hub feature flows" table parsed from `TAXONOMY.md`.

## State

| File | Written by |
|---|---|
| `~/.git-suite/grouping.json` | `POST /api/ledger/settle`, by hand, or by an agent |
| `~/.git-suite/plan.json` | by hand or by an agent |
| `~/.git-suite/state.db` | `POST /api/refresh` (tables: `repos`, `starred_repo`, `scan_meta`) |

Older tables in an existing `state.db` (sessions, cluster results, hub order,
drift snapshots, …) are left on disk untouched; nothing reads them.

---

*Last updated: 2026-12-08 — five-view refactor. Removed: `routers/` for auth,
config, scan, cluster, promote, order, recommend, execute, migration, absorb,
installer, wikidata, drift, reconcile, plan, hubs, stars, grouping; `services/`
for llm, distill, themes_bundle, topic_llm, models, columns, migration, absorb,
promote, drift, wikidata; `mcp_server.py`; `llm_providers.py`; and the frontend
routes `setup`, `scan`, `cluster`, `promote`, `order`, `triage`, `execute`,
`install`, `summary`. `d3-force`, `websockets` and `mcp` are no longer
dependencies.*
