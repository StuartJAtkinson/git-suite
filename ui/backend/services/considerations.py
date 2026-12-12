"""Local, advisory project consideration records shared by MCP callers."""
import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

ACTIONS = {"continue_existing", "extend_hub", "reuse_component", "create_new", "defer"}
STOP = set("the and for with from this that project build want into using should have".split())


def words(text):
    return set(re.findall(r"[a-z0-9]{3,}", text.lower())) - STOP


def _db():
    home = Path(os.environ.get("GIT_SUITE_HOME", Path.home() / ".git-suite"))
    home.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(home / "considerations.db")
    db.execute("CREATE TABLE IF NOT EXISTS considerations (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
    return db


def records():
    with closing(_db()) as db:
        return [json.loads(row[0]) for row in db.execute("SELECT body FROM considerations ORDER BY rowid DESC")]


def consider(title, outcome, caller, sources):
    if not all(s.strip() for s in (title, outcome, caller)):
        raise ValueError("title, outcome and caller are required")
    query = words(f"{title} {outcome}")
    prior = next((r for r in records() if (words(r["title"]), words(r["outcome"])) ==
                  (words(title), words(outcome))), None)
    if prior:
        return prior
    matches = []
    for target, path, content in sources:
        for line in content.splitlines():
            overlap = query & words(line)
            if len(overlap) >= 2:
                matches.append(dict(target=target, source=path, excerpt=line.strip()[:300], terms=sorted(overlap)))
    matches.sort(key=lambda m: (-len(m["terms"]), m["target"], m["source"], m["excerpt"]))
    matches = list({m["target"]: m for m in reversed(matches)}.values())
    matches.sort(key=lambda m: (-len(m["terms"]), m["target"]))
    matches = matches[:5]
    recommendation = ({"action": "extend_hub", "target": matches[0]["target"], "reason": "Review the cited overlap before scaffolding."}
                      if matches else {"action": "defer", "reason": "No strong text match; check coverage before creating a project."})
    result = dict(id=uuid4().hex, title=title, outcome=outcome, caller=caller,
                  matches=matches, recommendation=recommendation, decision=None)
    with closing(_db()) as db, db:
        db.execute("INSERT INTO considerations VALUES (?, ?)", (result["id"], json.dumps(result)))
    return result


def decide(id, action, rationale, target=None):
    if action not in ACTIONS or not rationale.strip():
        raise ValueError("A valid action and a rationale are required")
    if action in {"continue_existing", "extend_hub", "reuse_component"} and not (target or "").strip():
        raise ValueError("This action requires a target")
    with closing(_db()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT body FROM considerations WHERE id = ?", (id,)).fetchone()
        if not row:
            raise ValueError("Unknown consideration")
        result = json.loads(row[0])
        result["decision"] = dict(action=action, target=target, rationale=rationale)
        db.execute("UPDATE considerations SET body = ? WHERE id = ?", (json.dumps(result), id))
    return result
