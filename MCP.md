# MCP — git-suite

The MCP (Model Context Protocol) server for git-suite. An agent (Claude Code,
opencode, …) drives the portfolio through it.

```bash
cd ui/backend && python -m mcp_server     # stdio transport
```

It is a thin adapter over the same stores the web app uses — `grouping_store.py`
(the ledger), `plan_store.py` (the plan) and `services/semantics.py` (the
Wikidata anchors). It holds no grouping logic of its own and never pushes
anything to GitHub.

## Resources

| URI | What it returns |
|---|---|
| `gitsuite://ledger` | the full ledger — every repo's mark, the clumps, pending deltas, answers |
| `gitsuite://summary` | the traffic-light rollup: counts, clump count, round, floor |
| `gitsuite://clumps/{slug}` | one clump: name, description, confidence, member repos |
| `gitsuite://semantics` | the semantic anchors: leaf → Wikidata concept |
| `gitsuite://plan` | the plan: hubs, their satellites, archives, keeps |
| `gitsuite://considerations` | local proposals, matching evidence, and recorded decisions |

## Tools

| Tool | What it does |
|---|---|
| `list_repos(clump?)` | the repos in a leaf, or every leaf with its member count |
| `file_repo(repo, clump?)` | file a repo into a leaf, or unplace it (`clump: null`) |
| `suggest_concept(clump, k?)` | Wikidata candidates for a leaf, ranked |
| `assign_concept(clump, qid)` | confirm a Wikidata Q-id as the leaf's concept |
| `unassign_concept(clump)` | remove the leaf's concept |
| `consider_project(title, outcome, caller)` | return an advisory recommendation and evidence, or retrieve a prior proposal |
| `record_decision(id, action, rationale, target?)` | record the user's approved decision without creating a repo or writing an issue |

## Atelier preflight

Before scaffolding, call `consider_project`, show the recommendation and evidence, then call `record_decision` only after the user approves an action. Valid actions are `continue_existing`, `extend_hub`, `reuse_component`, `create_new`, and `defer`. The first three require a target. If the call fails, show **Not checked**; no hits are not clearance to create a repo.

Catalyst, Harness, and the frontend must use the same git-suite state directory to share decisions. Use the same title and outcome to replay a consideration from another app. Review it under **Distribute → Project considerations**.

## What matching covers

Matching reads the markdown of every local checkout, not only the hubs. It assumes no file or folder names: a folder that holds a README is a project in its own right and its markdown is filed under that project's name, so a repo folded into a hub is found under the hub that holds it. Folders holding a vault of notes rather than documentation are left out. A folder renamed away from its repo still resolves to that repo through its origin remote.

Terms are weighted by rarity across the corpus, so a word in most docs cannot carry a match on its own, and a reworded proposal retrieves the earlier record rather than creating a second one. The recommendation names the hub to extend when the match is a hub, the existing project to continue when it is a satellite, and the folded repo to reuse when it is retired work inside a hub.

A proposal the matcher cannot place is `defer`, not a clearance to create a repo. Matching reads local checkouts only: a repo that has never been cloned here, or work that exists only in a discussion, will not be found.

## What it deliberately cannot do

Archiving repos, creating hubs and pushing READMEs are outward GitHub actions;
they stay out of an agent's reach, and out of git-suite entirely since the
December 2026 refactor. The agent records intent; the human runs the GitHub
side.
