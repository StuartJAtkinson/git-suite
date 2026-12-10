# Secrets & authenticated browser work

How to let a Claude Code / Atelier session do authenticated work without
putting your credentials in a chat transcript.

## Four approaches, ranked by what reaches the model

### 1. You stay logged in, I drive (default for browser work)

Nothing reaches me. You open the site in Chrome once and log in. The
`mcp__claude-in-chrome__*` tools drive **your** already-authenticated session.
This works for every storefront login (Steam, GOG, Epic, Xbox, PSN, Battle.net,
Nintendo), GitHub web UI, bank portals, admin consoles, etc. The session
cookies live in your own browser profile and never leave your machine.

Launch pattern:
> "Navigate to <url>, read the page, do X. I'm already logged in."

### 2. Command-backed secret source (API tokens, CLI usage)

Only the plaintext passes to the one tool call that needs it. Pattern already
in use for `GITHUB_LISTS_TOKEN=$(gh auth token)`. Extend it to every CLI:

```bash
# 1Password
op read "op://Personal/Steam/password" | ...
# Bitwarden / Vaultwarden (Atelier's choice)
bw get password 'IGDB client secret'
# gh for anything GitHub
gh auth token
# Windows Credential Manager via git-credential-manager
git credential-manager get <<< 'protocol=https\nhost=github.com\n\n'
```

Atelier's hub config (`~/.project-agent/hub.toml`) already supports a
`password_cmd` field that follows this pattern — any Atelier consumer can
read a secret by running a command, so the secret value never enters a
config file or a transcript.

### 3. Project-scoped `.env` file (local only, gitignored)

For secrets a specific project needs on every run (e.g. `IGDB_CLIENT_ID`,
`IGDB_CLIENT_SECRET` in `game-codex`). Keep one `.env` per project in the
project root, `.env` in `.gitignore`, and load with `python-dotenv` or a
hand-rolled loader. Commit a `.env.example` with the key names (empty values)
so new clones know what's needed.

### 4. Paste in chat (last resort)

You paste a token inline. I use it in exactly one command, then it stays in
the transcript history. Only use for short-lived values you rotate after.

## Decision tree for a given task

```
Is it a browser login?
  → Approach 1 (you log in, I drive via claude-in-chrome)

Is it an API token used by a CLI or script?
  → Approach 2 (command-backed) if the CLI exists
  → Approach 3 (.env) if the project runs scripts that need it

Is it one-shot and short-lived?
  → Approach 4 OK; rotate after
```

## Per-project `SECRETS.md`

Each repo that needs secrets should carry a top-level `SECRETS.md` listing:
- Which secrets the project needs
- Which approach above each one uses
- For approach 2, the exact command
- For approach 3, the exact `.env` key

Never commit the secret value. Reviewers of `SECRETS.md` should see **what**
and **how**, never the **value**.
