"""Local, advisory project consideration records shared by MCP callers."""
import json
import math
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

ACTIONS = {"continue_existing", "extend_hub", "reuse_component", "create_new", "defer"}
STOP = set("the and for with from this that project build want into using should have".split())
DF_SAMPLE = 20_000


def _singular(word: str) -> str:
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def words(text):
    """Content words, plurals folded, so "checklists" and "checklist" are one
    term wherever they are compared."""
    return {_singular(w) for w in re.findall(r"[a-z0-9]{3,}", text.lower())} - STOP


def _sim(a: str, b: str) -> float:
    x, y = words(a), words(b)
    return len(x & y) / len(x | y) if x and y else 0.0


def _same_idea(prior: dict, title: str, outcome: str) -> bool:
    """Whether a proposal is the same idea as an earlier one.

    The title carries the identity. A near-identical title is enough on its
    own; a looser title match also needs the outcome to agree, so a
    narrower proposal ("for BG3 only") is not read as the general one.
    """
    title_score = _sim(prior["title"], title)
    if title_score >= 0.6:
        return True
    return title_score >= 0.4 and _sim(prior["outcome"], outcome) >= 0.6


def _rarity(sources) -> tuple[dict[str, float], dict[str, int], int]:
    """Inverse document frequency over the source set, so a word in most docs
    ("their", "data") carries no weight and a distinctive one carries most."""
    df: dict[str, int] = {}
    for source in sources:
        for term in words(source[2][:DF_SAMPLE]):
            df[term] = df.get(term, 0) + 1
    total = len(sources) or 1
    idf = {term: math.log(total / (1 + count)) for term, count in df.items()}
    return idf, df, total


def _db():
    home = Path(os.environ.get("GIT_SUITE_HOME", Path.home() / ".git-suite"))
    home.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(home / "considerations.db")
    db.execute("CREATE TABLE IF NOT EXISTS considerations (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
    return db


def records():
    with closing(_db()) as db:
        return [json.loads(row[0]) for row in db.execute("SELECT body FROM considerations ORDER BY rowid DESC")]


def consider(title, outcome, caller, sources, hubs=()):
    if not all(s.strip() for s in (title, outcome, caller)):
        raise ValueError("title, outcome and caller are required")
    query = words(f"{title} {outcome}")
    prior = next((r for r in records() if _same_idea(r, title, outcome)), None)
    if prior:
        return prior
    matches = []
    idf, df, total = _rarity(sources)
    common = max(3, total // 8)  # a term in more than ~1/8 of the docs is too common to stand alone
    for source in sources:
        target, path, content = source[:3]
        owner = source[3] if len(source) > 3 else target
        for line in content.splitlines():
            overlap = query & words(line)
            if len(overlap) < 2 or not any(df.get(term, total) <= common for term in overlap):
                continue
            matches.append(dict(target=target, owner=owner, source=path, excerpt=line.strip()[:300],
                                terms=sorted(overlap), score=round(sum(idf.get(t, 0.0) for t in overlap), 2)))
    matches.sort(key=lambda m: (-m["score"], m["target"], m["source"], m["excerpt"]))
    matches = list({m["target"]: m for m in reversed(matches)}.values())
    matches.sort(key=lambda m: (-m["score"], m["target"]))
    matches = matches[:5]
    if not matches:
        recommendation = {"action": "defer", "reason": "No strong text match; check coverage before creating a project."}
    else:
        best = matches[0]
        if best["owner"] != best["target"]:
            recommendation = {"action": "reuse_component", "target": best["target"],
                              "reason": f"{best['target']} already exists, staged in {best['owner']}. Reuse it rather than scaffolding a new project."}
        elif best["target"] in hubs:
            recommendation = {"action": "extend_hub", "target": best["target"],
                              "reason": "Review the cited overlap before scaffolding."}
        else:
            recommendation = {"action": "continue_existing", "target": best["target"],
                              "reason": "Review the cited overlap before scaffolding."}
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
