# Grouping — git-suite

The ledger of what has been decided: **every owned repo and every starred repo,
filed into exactly one leaf**. It is the result of a manual walk (see
[TAXONOMY.md](./TAXONOMY.md)) and the input to everything else — the Lists view
shows it, and `tools/bootstrap_lists.py` syncs its leaves to GitHub User Lists.

## The ledger

`~/.git-suite/grouping.json`, beside `plan.json`:

```
statuses:  repo_key -> { status, clump, confidence, why }
clumps:    slug -> { name, description, confidence }
```

- `repo_key` is the bare repo name for a repo you own, `owner/repo` for a star.
- `clump` is the slug of the leaf the repo is filed under; `null` means unplaced.
- `status` is `settled` once a placement is confirmed. `unsettled`, `proposed` and
  `ambiguous` are marks from the walk; they carry no behaviour of their own.
- A leaf's `description` is the one-line definition written during the walk
  ("Rung 5 / Data & Content: …").

## Changing it

- **Lists view** — pick a leaf for a repo, unplace it, or forget a repo that is
  no longer on GitHub (`POST /api/ledger/settle`).
- **By hand or by an agent** — edit the JSON. New leaves are added by writing a
  `clumps` entry and pointing repos at its slug.

Filing a repo never touches `plan.json`: the ledger says which *leaf* a repo
belongs to, the plan says which owned repos are *hub leaders and satellites*.
The walk is manual and stays manual — nothing in the app re-clusters.
