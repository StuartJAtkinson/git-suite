"""
cluster.py (router) — one-shot LLM topic grouping across the whole scan.

  GET  /api/cluster/{session_id}?recompute=true    group every orphan into
                                                    themes via a single LLM
                                                    call (bundle → fit →
                                                    discover_themes). Returns
                                                    the same cluster-card
                                                    shape the page renders.

The page does one thing: build the themes bundle, fire one LLM call, render
the result. K-means / anchor / orphan-snap / refresh-forks are gone.
"""
import json
import logging
import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import plan_store
import grouping_store
from grouping_store import _slugify
from database import get_db
from routers.reconcile import reconcile

log = logging.getLogger(__name__)
router = APIRouter()


def _member_key(m: dict) -> str:
    return m.get("full_name") or m.get("repo") or m.get("name") or ""


async def _ensure_ids(session_id: str, payload: dict) -> dict:
    """Assign a stable id (and slug) to every cluster, once. Persisted
    immediately so rename calls that reference an id from a prior GET keep
    resolving after this."""
    clusters = payload.get("clusters") or []
    changed = False
    for c in clusters:
        if not c.get("id"):
            c["id"] = uuid.uuid4().hex[:12]
            changed = True
        if not c.get("slug"):
            c["slug"] = _slugify(c.get("suggested_name", ""))
    if changed:
        await _save_result(session_id, payload)
    return payload


def _own_member_dicts(orphans: list[dict]) -> list[dict]:
    """Normalise the reconcile `orphans` rows into the bundle's per-repo shape
    (name, aim, topics, stars)."""
    out = []
    for r in orphans:
        topics = r.get("topics")
        if isinstance(topics, str):
            try:
                topics = json.loads(topics)
            except Exception:
                topics = []
        out.append({
            "name": r.get("name", ""),
            "aim": r.get("aim") or "",
            "topics": topics or [],
            "stars": r.get("stars") or 0,
        })
    return out


async def _star_member_dicts() -> list[dict]:
    """Every starred repo, same per-repo shape as _own_member_dicts. Stars
    are a first-class dedup input (a starred project may already cover what
    an owned repo would do), so they ride the same cluster/bundle pipeline —
    not a separate, second-class path."""
    from routers.stars import _load_stars
    stars = await _load_stars()
    out = []
    for s in stars:
        out.append({
            "name": s.get("name", ""),
            "full_name": s.get("full_name", ""),
            "aim": s.get("description") or "",
            "topics": s.get("topics") or [],
            "stars": s.get("stars") or 0,
        })
    return out


async def _save_result(session_id: str, payload: dict) -> None:
    async for db in get_db():
        await db.execute(
            # `threshold` column is legacy; we store the cluster count k in it.
            "INSERT OR REPLACE INTO cluster_result (session_id, threshold, source, result) "
            "VALUES (?,?,?,?)",
            (session_id, payload.get("k"), payload.get("source"),
             json.dumps(payload)),
        )
        await db.commit()


async def _invalidate(session_id: str) -> None:
    """Drop the cached cluster_result for this session — the next GET re-runs
    the LLM one-shot."""
    async for db in get_db():
        await db.execute(
            "DELETE FROM cluster_result WHERE session_id = ?", (session_id,)
        )
        await db.commit()


async def _pool_by_name(orphans: list[dict]) -> tuple[list[dict], dict[str, dict]]:
    """Owned orphans + every starred repo, merged into one pool. Owned entries
    are keyed by their bare name (unique within one GitHub account); starred
    entries are keyed by full `owner/repo` (bare names collide freely across
    different starred orgs — two different "server" repos is a real thing).
    `pool` (the flat list) is what `distill.records()` consumes; `pool_by_name`
    (keyed dict) is what `topic_llm.themes_to_clusters()` resolves LLM-returned
    repo_names against."""
    pool: list[dict] = []
    pool_by_name: dict[str, dict] = {}

    for p in _own_member_dicts(orphans):
        nm = p.get("name", "")
        if not nm:
            continue
        entry = {
            "name": nm, "full_name": nm, "source": "owned",
            "stars": p.get("stars", 0), "aim": p.get("aim", ""),
        }
        pool.append(entry)
        pool_by_name[nm] = entry

    for s in await _star_member_dicts():
        fn = s.get("full_name", "")
        if not fn:
            continue
        entry = {
            "name": s.get("name", ""), "full_name": fn, "source": "star",
            "stars": s.get("stars", 0), "aim": s.get("aim", ""),
        }
        pool.append(entry)
        pool_by_name[fn] = entry

    return pool, pool_by_name


def _pool_counts(pool: list[dict]) -> dict[str, int]:
    out = {"owned": 0, "star": 0}
    for p in pool:
        out[p.get("source", "owned")] = out.get(p.get("source", "owned"), 0) + 1
    return out


async def _propose_themes(session_id: str, orphans: list[dict],
                          hubs: list[str], answers: list[dict] | None = None,
                          round_: int = 0) -> dict:
    """One-shot LLM topic discovery (with iterative answer steering).

    Bundler flow: build the full scan+README bundle, trim iteratively to the
    active model's 70% token budget (summarising top-25% largest READMEs each
    pass), then ask the LLM to organise the trimmed bundle into themes. On a
    refinement round the already-persisted bundle for this session is reused
    (READMEs are unchanged; only the answers change). Falls back to the light
    `records()` path if the bundler raises.
    """
    from services import distill, topic_llm, themes_bundle

    pool, pool_by_name = await _pool_by_name(orphans)

    bundle_meta = None
    try:
        path = themes_bundle._BUNDLE_PATH
        artefact = None
        try:
            artefact = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            artefact = None
        if not artefact or artefact.get("session_id") != session_id:
            bundle_meta = await themes_bundle.build_and_persist(session_id)
            artefact = json.loads(path.read_text(encoding="utf-8"))
        else:
            bundle_meta = artefact.get("meta") or {}
        records_in = themes_bundle.to_prompt_records(artefact)
    except Exception as exc:
        # Bundler can fail (token not loaded, readmes 404, etc.) — fall back
        # to the lightweight records-only path so the user still gets themes.
        log.warning("themes bundler failed, falling back: %s", str(exc)[:200])
        records_in: list[dict] = []
        for nm in pool_by_name:
            records_in.append({"name": nm, "purpose": "",
                                "entities": [], "domain": ""})
        record_map, _ = await distill.records(pool, stop_on_error=False)
        for r in records_in:
            rec = record_map.get(r["name"]) or {}
            r["purpose"] = rec.get("purpose", "")
            r["entities"] = rec.get("entities", [])
            r["domain"] = rec.get("domain", "")

    themes, questions = await topic_llm.discover_themes(records_in, answers=answers)
    if not themes:
        return {
            "available": False,
            "saved": False,
            "reason": ("LLM topic discovery returned no themes — check Setup → "
                       "LLM Providers and ensure at least one model is reachable."),
            "clusters": [], "hubs": hubs, "orphans_returned": [],
            "mode": "themes",
            "counts": _pool_counts(pool),
            "bundle": bundle_meta,
            "questions": [],
            "answers": answers or [],
            "round": round_,
        }
    clusters, orphans_returned = topic_llm.themes_to_clusters(themes, pool_by_name)

    payload = {
        "available": True,
        "mode": "themes",
        "k": len(clusters),
        "clusters": clusters,
        "hubs": hubs,
        "orphan_count": len(orphans_returned),
        "orphans_returned": orphans_returned,
        "counts": _pool_counts(pool),
        "bundle": bundle_meta,
        "questions": questions,
        "answers": answers or [],
        "round": round_,
    }
    grouping_store.seed_from_clusters(payload)
    await _save_result(session_id, payload)
    return payload


async def _load_result(session_id: str) -> dict | None:
    async for db in get_db():
        rows = await db.execute_fetchall(
            "SELECT result FROM cluster_result WHERE session_id = ?", (session_id,)
        )
    if not rows:
        return None
    try:
        result = json.loads(rows[0]["result"])
    except Exception:
        return None
    if isinstance(result, dict) and result.get("clusters"):
        grouping_store.sync_clusters(result)
        seen: set[str] = set()
        kept_clusters = []
        for g in result["clusters"]:
            kept = []
            for m in g.get("members", []):
                k = _member_key(m)
                if not k or k in seen:
                    continue
                seen.add(k)
                kept.append(m)
            if kept:
                g["members"] = kept
                g["size"] = len(kept)
                kept_clusters.append(g)
        result["clusters"] = kept_clusters
        if result.get("orphans_returned"):
            result["orphans_returned"] = [
                o for o in result["orphans_returned"] if _member_key(o) not in seen
            ]
    return result


@router.get("/cluster/{session_id}")
async def propose(
    session_id: str,
    recompute: bool = False,
    saved_only: bool = False,
):
    """One-shot LLM topic grouping.

    recompute=true  fresh bundle + LLM call (the page calls this on click)
    saved_only=true return cached result or {available:false} WITHOUT calling
                   the LLM (so the page can rehydrate without burning tokens)
    """
    if not recompute:
        saved = await _load_result(session_id)
        if saved is not None:
            saved["saved"] = True
            if saved.get("available") and saved.get("clusters"):
                saved = await _ensure_ids(session_id, saved)
            return saved
        if saved_only:
            return {"available": False, "saved": False,
                    "reason": "Press ✨ Group by themes (single-shot LLM) "
                              "to organise the scan.",
                    "clusters": []}

    recon = await reconcile(session_id)
    orphans = recon["orphans"]
    plan = plan_store.get_plan()
    hubs = list(plan.get("hubs", {}).keys())
    payload = await _propose_themes(session_id, orphans, hubs=hubs)
    if payload.get("available") and payload.get("clusters"):
        payload = await _ensure_ids(session_id, payload)
    return payload


@router.delete("/cluster/{session_id}")
async def reset(session_id: str):
    """Forget the saved grouping so the next visit re-runs the LLM call."""
    async for db in get_db():
        await db.execute(
            "DELETE FROM cluster_result WHERE session_id = ?", (session_id,)
        )
        await db.commit()
    return {"reset": True}


@router.get("/cluster/{session_id}/prompt")
async def export_prompt(session_id: str):
    """Build (if missing) + return the full external-LLM prompt as text/plain."""
    from fastapi.responses import PlainTextResponse
    from services import themes_bundle

    path = themes_bundle._BUNDLE_PATH
    artefact = None
    try:
        artefact = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        pass

    if not artefact or artefact.get("session_id") != session_id:
        await themes_bundle.build_and_persist(session_id)
        artefact = json.loads(path.read_text(encoding="utf-8"))

    prompt = themes_bundle.render_external_prompt(artefact)
    return PlainTextResponse(prompt, media_type="text/plain; charset=utf-8")


class ImportRequest(BaseModel):
    text: str    # the raw text pasted back from the external LLM


@router.post("/cluster/{session_id}/import")
async def import_themes(session_id: str, body: ImportRequest):
    """Take the JSON an external LLM produced and turn it into the same
    cluster-card shape the internal one-shot LLM call produces."""
    from services import topic_llm

    recon = await reconcile(session_id)
    orphans = recon["orphans"]
    pool, pool_by_name = await _pool_by_name(orphans)
    known = set(pool_by_name.keys())

    try:
        themes = topic_llm.parse_external_response(body.text, known)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400,
                            detail=f"couldn't parse themes JSON: {exc}")
    except Exception as exc:
        raise HTTPException(status_code=400,
                            detail=f"invalid JSON: {str(exc)[:200]}")
    if not themes:
        raise HTTPException(status_code=400,
                            detail="parsed but no valid themes survived "
                                   "validation (check repo names match "
                                   "exactly)")

    clusters, orphans_returned = topic_llm.themes_to_clusters(themes, pool_by_name)
    plan = plan_store.get_plan()
    payload = {
        "available": True,
        "mode": "themes",
        "source": "external-import",
        "k": len(clusters),
        "clusters": clusters,
        "hubs": list(plan.get("hubs", {}).keys()),
        "orphan_count": len(orphans_returned),
        "orphans_returned": orphans_returned,
        "counts": _pool_counts(pool),
        "bundle": None,
    }
    grouping_store.seed_from_clusters(payload)
    await _save_result(session_id, payload)
    return await _ensure_ids(session_id, payload)


async def _load_saved_or_404(session_id: str) -> dict:
    saved = await _load_result(session_id)
    if saved is None or not saved.get("available") or not saved.get("clusters"):
        raise HTTPException(status_code=404,
                            detail="no saved clustering to edit — group or import one first")
    return await _ensure_ids(session_id, saved)


def _find_cluster(payload: dict, cluster_id: str) -> dict:
    for c in payload.get("clusters", []):
        if c["id"] == cluster_id:
            return c
    raise HTTPException(status_code=404, detail=f"unknown cluster id {cluster_id!r}")


class RenameRequest(BaseModel):
    cluster_id: str
    name: str


@router.post("/cluster/{session_id}/rename")
async def rename_cluster(session_id: str, body: RenameRequest):
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="name required")
    payload = await _load_saved_or_404(session_id)
    c = _find_cluster(payload, body.cluster_id)
    old_slug = c.get("slug") or _slugify(c.get("suggested_name", ""))
    c["suggested_name"] = name
    c["slug"] = _slugify(name)
    ledger = grouping_store.load()
    if old_slug in ledger.get("clumps", {}):
        ledger["clumps"][old_slug]["name"] = name
        grouping_store.save(ledger)
    await _save_result(session_id, payload)
    return payload


class AnswerRequest(BaseModel):
    answers: list[dict]    # [{"question": str, "answer": str}] — this round's replies


@router.post("/cluster/{session_id}/answer")
async def answer(session_id: str, body: AnswerRequest):
    """Iterative refinement: record the user's answers to the clarifying
    questions, then re-run the one-shot grouping with every prior answer
    folded back in as steering context."""
    saved = await _load_result(session_id)
    if saved is None or not saved.get("available") or not saved.get("clusters"):
        raise HTTPException(status_code=404,
                            detail="no saved clustering to refine — group first")

    prior = list(saved.get("answers") or [])
    for a in body.answers:
        q = (a.get("question") or "").strip()
        ans = (a.get("answer") or "").strip()
        if q and ans:
            prior.append({"question": q, "answer": ans})
    if not prior:
        raise HTTPException(status_code=400, detail="no answers provided")

    round_ = int(saved.get("round") or 0) + 1
    recon = await reconcile(session_id)
    orphans = recon["orphans"]
    hubs = list(plan_store.get_plan().get("hubs", {}).keys())
    payload = await _propose_themes(session_id, orphans, hubs=hubs,
                                    answers=prior, round_=round_)
    if payload.get("available") and payload.get("clusters"):
        payload = await _ensure_ids(session_id, payload)
    return payload


class FormRequest(BaseModel):
    # priority is emergent — left unset at form time; hub order derives from
    # size until someone sets a manual override (promote/order).
    hub_name: str
    priority: int | None = None
    description: str = ""
    boundary: str = ""
    members: list[str]
    promote: str | None = None     # a member repo that becomes the hub itself


# -- iterative refinement over the grouping ledger (step 2) -------------------
# Round 0 (propose/answer/import above) seeds the ledger. From there refinement
# is targeted deltas over the ledger, not a full re-cluster: the LLM proposes
# merge/split/move/rename (or a question), the human approves, and approving
# settles the touched repos so they freeze.


async def _distilled_records(session_id: str) -> list[dict]:
    """Per-repo distilled records (name/purpose/entities/domain) for the
    session, reusing the persisted bundle when it matches this session."""
    from services import distill, themes_bundle
    recon = await reconcile(session_id)
    pool, pool_by_name = await _pool_by_name(recon["orphans"])
    try:
        path = themes_bundle._BUNDLE_PATH
        artefact = json.loads(path.read_text(encoding="utf-8"))
        if artefact.get("session_id") != session_id:
            await themes_bundle.build_and_persist(session_id)
            artefact = json.loads(path.read_text(encoding="utf-8"))
        return themes_bundle.to_prompt_records(artefact)
    except Exception:
        records = []
        for nm in pool_by_name:
            records.append({"name": nm, "purpose": "", "entities": [], "domain": ""})
        rec_map, _ = await distill.records(pool, stop_on_error=False)
        for r in records:
            rec = rec_map.get(r["name"]) or {}
            r["purpose"] = rec.get("purpose", "")
            r["entities"] = rec.get("entities", [])
            r["domain"] = rec.get("domain", "")
        return records


@router.post("/cluster/{session_id}/propose")
async def propose_refinement(session_id: str):
    """Ask the LLM for targeted deltas over the current ledger. Writes the
    deltas into `ledger.pending` and returns them alongside any questions."""
    from services import topic_llm

    ledger = grouping_store.load()
    if not ledger.get("clumps"):
        raise HTTPException(status_code=404,
                            detail="no grouping ledger — group (round 0) first")
    records = await _distilled_records(session_id)
    deltas, questions = await topic_llm.propose_deltas(
        records, ledger, ledger.get("answers"))
    for i, d in enumerate(deltas):
        d["id"] = f"d{i}"
    ledger["pending"] = deltas
    grouping_store.save(ledger)
    return {"deltas": deltas, "questions": questions,
            "summary": grouping_store.summary(ledger)}


class ApplyRequest(BaseModel):
    delta_id: str
    approve: bool = True
    edits: dict | None = None       # optional override (e.g. new_name)


@router.post("/cluster/{session_id}/apply")
async def apply_refinement(session_id: str, body: ApplyRequest):
    """Approve (commit) or reject one pending delta. Approving settles the
    repos it places; settled repos are then frozen out of future deltas."""
    ledger = grouping_store.load()
    pending = ledger.get("pending") or []
    delta = next((d for d in pending if d.get("id") == body.delta_id), None)
    if delta is None:
        raise HTTPException(status_code=404, detail="unknown delta id")
    ledger["pending"] = [d for d in pending if d.get("id") != body.delta_id]

    if not body.approve:
        grouping_store.save(ledger)
        return {"applied": False, "summary": grouping_store.summary(ledger),
                "ledger": ledger}

    if body.edits:
        delta = {**delta, **body.edits}
    res = grouping_store.apply_delta(ledger, delta)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error"))
    grouping_store.save(ledger)
    return {"applied": True, "changed": res.get("changed", []),
            "summary": grouping_store.summary(ledger), "ledger": ledger}


@router.post("/cluster/form/{session_id}")
async def form(session_id: str, body: FormRequest):
    """Form a hub from a theme's members. Used by Promote/Hub pages that need
    to commit a cluster to plan_store. The cluster page itself is read-only."""
    name = body.hub_name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="hub_name required")
    plan = plan_store.get_plan()

    if name not in plan.get("hubs", {}):
        plan_store.upsert_hub(name, body.priority,
                              body.description, body.boundary)

    absorbed = []
    for m in body.members:
        if m == name or m == body.promote:
            continue                       # the hub repo itself isn't absorbed
        plan_store.set_verdict(m, "absorb", name)
        absorbed.append(m)
    log.info("formed hub %s from cluster (%d absorbed)", name, len(absorbed))
    await _invalidate(session_id)
    return {"hub": name, "absorbed": absorbed, "promoted": body.promote}
