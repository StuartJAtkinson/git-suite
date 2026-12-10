"""
semantics.py — semantic anchors: which Wikidata concept each leaf is.

A leaf (a list of repos) is matched to a concept by combining two signals:

  Wikidata  — the candidate concepts, their labels, and their subclass
               hierarchy (P279 / P361), fetched from the query service
  Nomic     — embeddings of the leaf's name and of its member repos, so a
               generic leaf name ("Database") is ranked by what it actually
               holds rather than by three words

Both are local: the embedding model runs in Ollama (`ollama pull
nomic-embed-text`) and nothing needs an API key. Fetched data is cached in
~/.git-suite/semantics.db — derived data, safe to delete. Confirmed
assignments live in ~/.git-suite/semantics.json.
"""
from __future__ import annotations

import array
import json
import logging
import math
import operator
import os
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

_HOME = Path(os.environ.get("GIT_SUITE_HOME", str(Path.home() / ".git-suite")))
_CACHE_DB = _HOME / "semantics.db"
_ASSIGN_FILE = _HOME / "semantics.json"

WDQS = "https://query.wikidata.org/sparql"
WD_API = "https://www.wikidata.org/w/api.php"
# Wikimedia rejects a User-Agent with no contact URL (HTTP 429 on every call).
_HEADERS = {
    "User-Agent": "git-suite/0.2 (https://github.com/StuartJAtkinson/git-suite)",
    "Accept": "application/sparql-results+json",
}
OLLAMA = "http://localhost:11434/api/embed"
EMBED_MODEL = "nomic-embed-text"

MIN_SITELINKS = 3   # a concept has articles in at least this many Wikipedias
# Scoring weights: lexical overlap of the leaf's words with the concept's
# label, the leaf name's embedding, the leaf's repo centroid, and Wikidata's
# own search rank. Lexical overlap dominates — it is the only signal that
# reliably separates "machine learning" from "Python".
W_LEXICAL, W_NAME, W_CENTROID, W_PRIOR = 0.44, 0.17, 0.00, 0.27
W_CLASS = 0.12   # a concept beats a product of the same name
VOCAB_ROOTS = {
    "Q7397": "software", "Q166142": "application software", "Q11660": "artificial intelligence",
    "Q1914636": "activity", "Q11410": "game", "Q9081": "knowledge", "Q11028": "information",
    "Q11016": "technology", "Q223557": "physical object", "Q336": "science", "Q43229": "organization",
}
_last_call = 0.0


class SemanticsError(Exception):
    """A dependency (Wikidata, Ollama) is unavailable — the message says how to fix it."""


# ── network ─────────────────────────────────────────────────────────────────

def _sparql(query: str) -> list[dict[str, str]]:
    """One SPARQL query, politely: at most two calls a second, backing off on
    429/5xx for as long as the server asks."""
    global _last_call
    for attempt in range(4):
        time.sleep(max(0.0, 0.5 - (time.time() - _last_call)))
        _last_call = time.time()
        try:
            r = httpx.get(WDQS, params={"query": query, "format": "json"},
                          headers=_HEADERS, timeout=60)
        except (httpx.TimeoutException, httpx.ConnectError):
            time.sleep(2 ** attempt)
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(min(300.0, float(r.headers.get("Retry-After") or 2 ** attempt)))
            continue
        r.raise_for_status()
        return [{k: v["value"] for k, v in row.items()}
                for row in r.json()["results"]["bindings"]]
    raise SemanticsError("Wikidata's query service is not responding — try again in a minute")


def _embed(texts: list[str]) -> list[array.array]:
    out: list[array.array] = []
    try:
        with httpx.Client(timeout=300) as client:
            for i in range(0, len(texts), 32):
                r = client.post(OLLAMA, json={"model": EMBED_MODEL, "input": texts[i:i + 32]})
                if r.status_code != 200:
                    raise SemanticsError(
                        f"Ollama returned {r.status_code} for {EMBED_MODEL}: {r.text[:200]} — "
                        f"run `ollama pull {EMBED_MODEL}`")
                out += [array.array("f", v) for v in r.json()["embeddings"]]
    except httpx.ConnectError:
        raise SemanticsError(
            f"Ollama is not running at {OLLAMA} — start it and run `ollama pull {EMBED_MODEL}`")
    return out


def _cos(a: array.array, b: array.array) -> float:
    return (sum(map(operator.mul, a, b))
            / math.sqrt(sum(map(operator.mul, a, a)) * sum(map(operator.mul, b, b))))


def _mean(vecs: list[array.array]) -> array.array:
    n = len(vecs)
    return array.array("f", [sum(v[i] for v in vecs) / n for i in range(len(vecs[0]))])


_STOPWORDS = set("""the a an and or of for to in on with without data system systems software tools
tooling content material reference general other misc all any more most used using new old core based
related things stuff lists collection platform projects project apps app tool group groups category
categories area areas domain domains set sets""".split())


def _words(text: str) -> set[str]:
    return {w for w in re.split(r"[^a-z0-9]+", (text or "").lower())
            if len(w) > 2 and w not in _STOPWORDS and not w.isdigit()}


def _stem(w: str) -> str:
    return w[:-1] if w.endswith("s") and len(w) > 4 else w


def _lexical(leaf_words: set[str], label: str) -> float:
    """How much of the concept's label the leaf's own words cover.

    Containment, not Jaccard: a long leaf description would otherwise dilute
    a perfect match ("agent harness" inside a 30-word description).
    """
    label_words = {_stem(w) for w in _words(label)}
    if not label_words:
        return 0.0
    return len(label_words & leaf_words) / len(label_words)


# ── cache ───────────────────────────────────────────────────────────────────

def _db() -> sqlite3.Connection:
    _HOME.mkdir(exist_ok=True)
    con = sqlite3.connect(_CACHE_DB)
    con.executescript("""
        CREATE TABLE IF NOT EXISTS concept (
            qid TEXT PRIMARY KEY, label TEXT, description TEXT,
            sitelinks INTEGER, vec BLOB, is_class INTEGER
        );
        CREATE TABLE IF NOT EXISTS repo (key TEXT PRIMARY KEY, vec BLOB);
        CREATE TABLE IF NOT EXISTS term (term TEXT PRIMARY KEY, qids TEXT);
    """)
    return con


def _qid(uri: str) -> str:
    return uri.rsplit("/", 1)[-1]


# ── candidates ──────────────────────────────────────────────────────────────

def _candidates(term: str, limit: int = 12) -> list[str]:
    """Q-ids Wikidata offers for `term`, cached. The class filter (has a
    subclass) is applied later, once the claims are fetched."""
    with _db() as con:
        row = con.execute("SELECT qids FROM term WHERE term = ?", (term,)).fetchone()
        if row:
            return json.loads(row[0])
    global _last_call
    for attempt in range(4):
        time.sleep(max(0.0, 0.4 - (time.time() - _last_call)))
        _last_call = time.time()
        try:
            r = httpx.get(WD_API, headers={"User-Agent": _HEADERS["User-Agent"]}, params={
                "action": "wbsearchentities", "search": term, "language": "en",
                "uselang": "en", "type": "item", "limit": limit, "format": "json"}, timeout=60)
        except (httpx.TimeoutException, httpx.ConnectError):
            time.sleep(2 ** attempt)
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(min(300.0, float(r.headers.get("Retry-After") or 2 ** attempt)))
            continue
        r.raise_for_status()
        qids = [s["id"] for s in r.json().get("search", [])]
        break
    else:
        raise SemanticsError("Wikidata is not responding — try again in a minute")
    with _db() as con:
        con.execute("INSERT OR REPLACE INTO term VALUES (?,?)", (term, json.dumps(qids)))
        con.commit()
    return qids


def _details(qids: list[str]) -> dict[str, dict]:
    """Label, description, sitelinks and parents for each Q-id (cached)."""
    with _db() as con:
        known = {q for (q,) in con.execute("SELECT qid FROM concept")}
    todo = [q for q in qids if q not in known]
    for i in range(0, len(todo), 40):
        chunk = todo[i:i + 40]
        # rdfs:label rather than the label service: the service does not tag
        # its bindings, so FILTER(LANG(?cLabel)="en") drops every row.
        rows = _sparql(f"""
            SELECT ?c ?cLabel ?cDescription ?n WHERE {{
              VALUES ?c {{ {" ".join("wd:" + q for q in chunk)} }}
              ?c rdfs:label ?cLabel ; wikibase:sitelinks ?n .
              FILTER(LANG(?cLabel) = "en")
              OPTIONAL {{ ?c schema:description ?cDescription . FILTER(LANG(?cDescription) = "en") }}
            }}""")
        seen = set()
        for r in rows:
            qid = _qid(r["c"])
            if qid in seen:
                continue
            seen.add(qid)
            label = r.get("cLabel", qid)
            desc = r.get("cDescription", "")
            with _db() as con:
                con.execute("INSERT OR REPLACE INTO concept VALUES (?,?,?,?,NULL,NULL)",
                            (qid, label, "" if desc == label else desc, int(r["n"])))
        with _db() as con:
            con.executemany("INSERT OR IGNORE INTO concept VALUES (?,?,?,?,NULL,NULL)",
                            [(q, q, "", 0) for q in chunk if q not in seen])
            con.commit()
    with _db() as con:
        return {r[0]: dict(label=r[1], description=r[2], sitelinks=r[3])
                for r in con.execute("SELECT qid, label, description, sitelinks FROM concept")}


def _parents(qid: str) -> list[dict]:
    """Direct superclasses of `qid` (P279)."""
    rows = _sparql(f"""
        SELECT ?p ?pLabel WHERE {{ VALUES ?c {{ wd:{qid} }} ?c wdt:P279 ?p .
          ?p rdfs:label ?pLabel . FILTER(LANG(?pLabel) = "en") }}""")
    return [{"qid": _qid(r["p"]), "label": r.get("pLabel", "")} for r in rows]


def _concept_vectors(concepts: dict[str, dict]) -> dict[str, array.array]:
    """One embedding per concept, cached."""
    with _db() as con:
        have = {q: array.array("f", v) for q, v in
                con.execute("SELECT qid, vec FROM concept WHERE vec IS NOT NULL")}
    todo = [q for q in concepts if q not in have]
    if todo:
        texts = []
        for q in todo:
            c = concepts[q]
            desc = "" if c["description"] == c["label"] else c["description"]
            texts.append(f"search_document: {c['label']}: {desc}")
        fresh = _embed(texts)
        with _db() as con:
            con.executemany("UPDATE concept SET vec = ? WHERE qid = ?",
                            [(v.tobytes(), q) for q, v in zip(todo, fresh)])
            con.commit()
        have.update(dict(zip(todo, fresh)))
    return have


def _vocabulary() -> dict[str, dict]:
    """The subclasses of the broad roots, with their labels — the concepts a
    leaf can plausibly belong to. Fetched once, then cached."""
    with _db() as con:
        rows = con.execute(
            "SELECT c.qid, c.label, c.description, c.sitelinks FROM concept c "
            "JOIN term t ON 1=1 WHERE t.term = '__vocabulary__'").fetchall()
        if rows:
            return {r[0]: dict(label=r[1], description=r[2], sitelinks=r[3]) for r in rows}
    qids: list[str] = []
    for root in VOCAB_ROOTS:
        qids += _children(root)
    concepts = _details(qids)
    with _db() as con:
        con.execute("INSERT OR REPLACE INTO term VALUES (?,?)",
                    ("__vocabulary__", json.dumps(sorted(concepts))))
        con.commit()
    return concepts


def _children(parent: str) -> list[str]:
    """Direct subclasses of `parent` with enough sitelinks."""
    key = f"children:{parent}"
    with _db() as con:
        row = con.execute("SELECT qids FROM term WHERE term = ?", (key,)).fetchone()
        if row:
            return json.loads(row[0])
    rows = _sparql(f"""
        SELECT ?c WHERE {{ ?c wdt:P279 wd:{parent} ; wikibase:sitelinks ?n .
          FILTER(?n >= {MIN_SITELINKS}) }}""")
    qids = [_qid(r["c"]) for r in rows]
    with _db() as con:
        con.execute("INSERT OR REPLACE INTO term VALUES (?,?)", (key, json.dumps(qids)))
        con.commit()
    return qids


def _is_class(qids: list[str]) -> dict[str, bool]:
    """Is each item a class (has subclasses) rather than a product or a person?
    A leaf is a category, so its concept should be a class."""
    with _db() as con:
        known = {q: bool(v) for q, v in con.execute("SELECT qid, is_class FROM concept "
                                                  "WHERE is_class IS NOT NULL")}
    todo = [q for q in qids if q not in known]
    for i in range(0, len(todo), 40):
        chunk = todo[i:i + 40]
        rows = _sparql(f"""
            SELECT ?c ?p WHERE {{ VALUES ?c {{ {" ".join("wd:" + q for q in chunk)} }}
              ?c ?p ?v . FILTER(?p IN (wdt:P279, wdt:P31)) }}""")
        kinds: dict[str, set[str]] = {}
        for r in rows:
            kinds.setdefault(_qid(r["c"]), set()).add(r["p"].rsplit("/", 1)[-1])
        with _db() as con:
            con.executemany("UPDATE concept SET is_class = ? WHERE qid = ?",
                            [(1 if "P279" in kinds.get(q, ()) else 0, q) for q in chunk])
            con.commit()
        known.update({q: "P279" in kinds.get(q, ()) for q in chunk})
    return {q: known.get(q, False) for q in qids}


def _repo_vectors(repos: list[dict]) -> dict[str, array.array]:
    """One embedding per repo, cached by repo key."""
    with _db() as con:
        have = {k: array.array("f", v) for k, v in
                con.execute("SELECT key, vec FROM repo WHERE vec IS NOT NULL")}
    todo = [r for r in repos if r["key"] not in have]
    if todo:
        fresh = _embed([f"search_document: {r['key']}: {r['text']}" for r in todo])
        with _db() as con:
            con.executemany("INSERT OR REPLACE INTO repo VALUES (?,?)",
                            [(r["key"], v.tobytes()) for r, v in zip(todo, fresh)])
            con.commit()
        have.update({r["key"]: v for r, v in zip(todo, fresh)})
    return have


# ── the assignment ──────────────────────────────────────────────────────────

def suggest(profile: dict, k: int = 8) -> list[dict]:
    """Rank Wikidata concepts for one leaf.

    `profile` carries the leaf's name, its description, its repos (key +
    text) and its common topics. Candidates come from Wikidata's own search
    over the leaf's name and topics, plus the vocabulary of the broad roots;
    they are ranked by lexical overlap first, then by embedding and by
    Wikidata's search rank. Every candidate is returned with its signals, so
    the choice stays the human's.
    """
    name = profile.get("name", "")
    description = profile.get("description", "")
    repos = profile.get("repos") or []

    base = name.split(" — ", 1)[1] if " — " in name else name
    terms = [base] + [t for t in (profile.get("topics") or [])[:5]]
    terms += [p.strip() for p in re.split(r"\s*(?:&|,|\+|/)\s*", base) if len(p.strip()) >= 4]
    terms = [t for t in dict.fromkeys(terms) if t]

    prior: dict[str, float] = {}
    for t in terms:
        for i, q in enumerate(_candidates(t, limit=8)):
            prior.setdefault(q, 1.0 / (1 + i))

    concepts = _details(list(prior))
    concepts.update(_vocabulary())
    concepts = {q: c for q, c in concepts.items()
                if c["label"] and c["label"] != q and c["sitelinks"] >= MIN_SITELINKS}

    leaf_words = {_stem(w) for w in _words(f"{name} {description}")}
    leaf_words |= {_stem(w) for w in _words(" ".join(
        profile.get("topics") or []))}

    name_vec = _embed([f"search_query: {name}. {description}"])[0]
    vecs = _concept_vectors(concepts)
    rv = _repo_vectors(repos)
    centroid = _mean(list(rv.values())) if rv else name_vec

    scored = []
    for q, c in concepts.items():
        s_lex = _lexical(leaf_words, c["label"])
        s_name = _cos(name_vec, vecs[q])
        s_centroid = _cos(centroid, vecs[q])
        p = prior.get(q, 0.0)
        scored.append({
            "qid": q,
            "label": c["label"],
            "description": c["description"],
            "sitelinks": c["sitelinks"],
            "lexical_score": round(s_lex, 3),
            "name_score": round(s_name, 3),
            "centroid_score": round(s_centroid, 3),
            "score": W_LEXICAL * s_lex + W_NAME * s_name
                     + W_CENTROID * s_centroid + W_PRIOR * p,
        })
    # Type the shortlist, then re-rank: a category's concept is a class
    # (something with subclasses), not a product or a company.
    shortlist = sorted(scored, key=lambda s: -s["score"])[:40]
    classes = _is_class([s["qid"] for s in shortlist])
    for s in shortlist:
        s["is_class"] = classes.get(s["qid"], False)
        s["score"] = round(s["score"] + (W_CLASS if s["is_class"] else 0.0), 3)
    shortlist.sort(key=lambda s: -s["score"])
    return shortlist[:k]


def ancestors(qid: str, depth: int = 4) -> list[dict]:
    """The concept's superclass chain — the semantic hierarchy above a leaf."""
    out: list[dict] = []
    seen = {qid}
    frontier = [qid]
    for _ in range(depth):
        nxt = []
        for q in frontier:
            for p in _parents(q):
                if p["qid"] in seen:
                    continue
                seen.add(p["qid"])
                out.append({**p, "depth": len(out)})
                nxt.append(p["qid"])
        if not nxt:
            break
        frontier = nxt
    return out


def describe(qid: str) -> dict:
    """Label, description, sitelinks and parents of any Q-id."""
    concepts = _details([qid])
    c = concepts.get(qid)
    if not c or not c["label"] or c["label"] == qid:
        raise SemanticsError(f"Wikidata has no English label for {qid}")
    return {**c, "qid": qid, "parents": _parents(qid)}


def load_assignments() -> dict:
    """leaf slug -> assigned concept, as stored in semantics.json."""
    try:
        return json.loads(_ASSIGN_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def assign(leaf: str, qid: str) -> dict:
    """Confirm `qid` as the concept for `leaf` and remember its parents."""
    node = describe(qid)
    entry = {
        "qid": qid,
        "label": node["label"],
        "description": node["description"],
        "parents": node["parents"],
        "assigned_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    data = load_assignments()
    data[leaf] = entry
    _ASSIGN_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return entry


def unassign(leaf: str) -> None:
    data = load_assignments()
    if data.pop(leaf, None) is not None:
        _ASSIGN_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
